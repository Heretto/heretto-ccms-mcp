"""A stateful fake of the Heretto REST API, modelling behaviour observed live.

* POST /lock by the holder re-issues the lock (200); by anyone else, 400.
* Writes during a collaborative lock fail with 400; another user's exclusive
  lock gives 405.
* Writes attached to a commit become a revision only when it is finalized.
* Validity metadata is set on save: content containing ``INVALID`` is
  invalid, content containing ``BROKEN`` has broken links. Any content is
  stored, so the server's own checks are what's tested.
"""

from __future__ import annotations

import base64
import hashlib
import itertools
import json
import uuid
from dataclasses import dataclass, field
from typing import Optional
from xml.etree import ElementTree as ET

import httpx

ORG_ROOT = "dev/docs/documents"


@dataclass
class Doc:
    id: str
    path: str
    content: bytes = b""
    meta: dict = field(default_factory=dict)
    lock: Optional[tuple[str, str]] = None  # (kind, user): "exclusive"/"collaborative"
    folder: bool = False
    mime_type: str = "application/xml"


@dataclass
class Commit:
    id: str
    message: str
    open: bool = True
    final_message: Optional[str] = None
    writes: list = field(default_factory=list)


class FakeHeretto:
    def __init__(self):
        self.docs: dict[str, Doc] = {}
        self.commits: dict[str, Commit] = {}
        self.revisions: list[dict] = []  # {"doc", "commit", "message"}
        self.links: list[tuple[str, str, str]] = []  # (source, target, link-target)
        self.requests: list[httpx.Request] = []
        self._ids = itertools.count(1)

    # Setup helpers

    def add_folder(self, name: str = "sandbox", parent_path: str = ORG_ROOT) -> str:
        fid = f"folder-{next(self._ids)}"
        self.docs[fid] = Doc(fid, f"{parent_path}/{name}", folder=True)
        return fid

    def add_doc(
        self, folder_id: str, name: str, content=b"<topic/>", mime_type=None, **meta
    ) -> str:
        did = f"doc-{next(self._ids)}"
        meta = {**self._signals(content), **meta}
        self.docs[did] = Doc(
            did,
            f"{self.docs[folder_id].path}/{name}",
            content,
            meta,
            mime_type=mime_type or "application/xml",
        )
        return did

    @staticmethod
    def _signals(content: bytes) -> dict:
        invalid = b"INVALID" in content
        return {
            "is-valid": "false" if invalid else "true",
            "validation-err-msg": (
                "Encountered an unexpected element: x" if invalid else ""
            ),
            "__has_broken_links": "true" if b"BROKEN" in content else "false",
            "normalized-checksum": hashlib.md5(content).hexdigest(),
        }

    def link(self, source: str, target: str, link_target: str = "") -> None:
        """Record that ``source`` links to ``target`` (Heretto's where-used)."""
        self.links.append((source, target, link_target))

    def lock(self, doc_id: str, kind: str, user: str) -> None:
        self.docs[doc_id].lock = (kind, user)

    # Inspection helpers

    def writes(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.method in ("PUT", "POST", "DELETE")]

    # Transport

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        user = (
            base64.b64decode(request.headers["Authorization"].split()[1])
            .decode()
            .split(":")[0]
        )
        parts = request.url.path.strip("/").split("/")
        if parts[:2] == ["ezdnxtgen", "api"] and parts[2] == "version-info":
            return httpx.Response(200, json={"implementationVersion": "2026.10.23"})
        if parts[:2] == ["rest", "commits"]:
            return self._commits(request, parts[2:])
        if parts[:2] == ["rest", "all-files"]:
            return self._files(request, parts[2:], user)
        return httpx.Response(404)

    def _commits(self, request, rest):
        body = json.loads(request.content or b"{}")
        if not rest or rest == [""]:
            cid = str(uuid.uuid4())
            self.commits[cid] = Commit(cid, body.get("message", ""))
            return httpx.Response(201, json={"uuid": cid})
        commit = self.commits.get(rest[0])
        if commit is None:
            return httpx.Response(500)
        if commit.open:
            commit.open = False
            commit.final_message = body.get("message") or commit.message
            for doc_id in commit.writes:
                self.revisions.append(
                    {
                        "doc": doc_id,
                        "commit": commit.id,
                        "message": commit.final_message,
                    }
                )
        return httpx.Response(200)

    def _files(self, request, rest, user):
        doc = self.docs.get(rest[0])
        if doc is None:
            return httpx.Response(404)
        sub = rest[1] if len(rest) > 1 else None
        method = request.method

        if sub is None and method == "GET":
            return httpx.Response(200, text=self._info_xml(doc))
        if sub is None and method == "POST":  # create in folder
            el = ET.fromstring(request.content)
            name = el.findtext("name")
            new_id = f"{'folder' if el.tag == 'folder' else 'doc'}-{next(self._ids)}"
            meta = {m.get("name"): m.text for m in el.iter("meta")}
            self.docs[new_id] = Doc(
                new_id,
                f"{doc.path}/{name}",
                meta=meta,
                folder=el.tag == "folder",
                mime_type=el.findtext("mime-type") or "application/xml",
            )
            return httpx.Response(201, text=f'<{el.tag} id="{new_id}"/>')
        if sub == "lock":
            return self._lock(request, doc, user)
        if sub == "links" and rest[2:] == ["inbound"] and method == "GET":
            links = "".join(
                f'<link source-file-id="{s}" '
                f'source-file-uri="{self.docs[s].path}" link-target="{t}"/>'
                for s, target, t in self.links
                if target == doc.id and s in self.docs
            )
            return httpx.Response(
                200,
                text=f'<incoming-links target-resource-id="{doc.id}" '
                f'target-resource-uri="{doc.path}">{links}</incoming-links>',
            )
        if sub == "content" and method == "GET":
            return httpx.Response(200, content=doc.content)
        if sub in ("content", "metadata") and method == "PUT":
            if doc.lock and doc.lock[0] == "collaborative":
                return httpx.Response(400)
            if doc.lock and doc.lock[1] != user:
                return httpx.Response(405)
            if sub == "content":
                doc.content = request.content
                doc.meta.update(self._signals(request.content))
            else:
                for m in ET.fromstring(request.content).iter("meta"):
                    doc.meta[m.get("name")] = m.text
            commit_id = request.url.params.get("commit")
            if commit_id:
                if commit_id not in self.commits:
                    return httpx.Response(500)
                self.commits[commit_id].writes.append(doc.id)
            else:
                self.revisions.append({"doc": doc.id, "commit": None, "message": None})
            return httpx.Response(200)
        return httpx.Response(404)

    def _lock(self, request, doc, user):
        if request.method == "GET":
            if not doc.lock:
                return httpx.Response(200, text="<lock />")
            kind, holder = doc.lock
            prefix = "checked-out" if kind == "exclusive" else "collaborative"
            return httpx.Response(
                200,
                text=f'<lock locking-user="{holder}" '
                f'token="acme-{prefix}-lock#{uuid.uuid4()}" />',
            )
        if request.method == "POST":
            if not request.content:
                return httpx.Response(500)
            holder = ET.fromstring(request.content).get("locking-user")
            if doc.lock and doc.lock[1] != holder:
                return httpx.Response(400, text="lock from another user")
            doc.lock = ("exclusive", holder)
            return httpx.Response(200)
        if request.method == "DELETE":
            doc.lock = None
            return httpx.Response(200)
        return httpx.Response(405)

    def _info_xml(self, doc: Doc) -> str:
        tag = "folder" if doc.folder else "resource"
        metas = "".join(f'<meta name="{k}">{v}</meta>' for k, v in doc.meta.items())
        children = ""
        if doc.folder:
            children = (
                "<children>"
                + "".join(
                    f'<{"folder" if d.folder else "resource"} '
                    f'name="{d.path.rsplit("/", 1)[-1]}" id="{d.id}"/>'
                    for d in self.docs.values()
                    if d.path.rsplit("/", 1)[0] == doc.path
                )
                + "</children>"
            )
        mime = "" if doc.folder else f"<mime-type>{doc.mime_type}</mime-type>"
        return (
            f'<{tag} id="{doc.id}"><name>{doc.path.rsplit("/", 1)[-1]}</name>'
            f"<xmldb-uri>{doc.path}</xmldb-uri>{mime}<metadata>{metas}</metadata>"
            f"{children}</{tag}>"
        )
