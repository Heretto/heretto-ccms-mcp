"""A stateful fake of the Heretto REST API, modelling behaviour observed live.

* POST /lock by the holder re-issues the lock (200); by anyone else, 400.
* Writes during a collaborative lock fail with 400; another user's exclusive
  lock gives 405.
* Writes attached to a commit become a revision only when it is finalized.
* The review store keeps comment records by document. Like the real API, it
  answers a write to a comment it doesn't know with an empty 200. A record's
  type is "comment" or "tracked_change" (a suggestion's card); Heretto picks
  every record's ID. Setting status "closed" archives a record and any other
  status unarchives it; each status change is in the history by its setter.
* Localization follows the v2 API as recorded live (localization_examples.json):
  a translation is current while the source's normalized checksum matches the
  one it was translated from; the per-locale dependency list leaves out
  documents never translated; the job list is empty unless a status is given;
  an unknown locale answers as if untranslated.
* File types as observed live (2026-11-29): the REST create stores binary
  files (images, PDF, video) as application/octet-stream, whatever
  <mime-type> says, and a REST content write keeps the stored type. The web
  app's upload (POST /ezdnxtgen/database-upload) stores the type the
  extension gives, and with ``overwrite`` replaces a same-named file in place,
  type included; ``commit=false`` leaves no revision. Heretto keeps each
  distinct content once with the type it was first stored with, so bytes
  already stored take that type, whichever way they're written.
* Validity metadata is set on save: content containing ``INVALID`` is
  invalid, content containing ``BROKEN`` has broken links. Any content is
  stored, so the server's own checks are what's tested.
* The organization's configuration (editor-config, create-files-config) is the
  test tenant's as recorded live on 2026-11-22: its eight statuses with their
  editing modes, some content types, and templates kept outside the documents
  folder, in ``dev/__configuration``. ``config_status`` makes both endpoints
  answer with another status instead.
"""

from __future__ import annotations

import base64
import copy
import csv
import email.parser
import email.policy
import hashlib
import io
import itertools
import json
import pathlib
import posixpath
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

import httpx

from heretto_ccms_mcp.files import BINARY_TYPES, stored_type

ORG_ROOT = "dev/docs/documents"
TEMPLATE_ROOT = "dev/__configuration/documents/templates"
ORG = "test-org"
L10N = ["ezdnxtgen", "api", "v2", "localization-jobs"]
EXAMPLES = json.loads(
    (pathlib.Path(__file__).parent / "localization_examples.json").read_text()
)


def _status(name, label, mode=None):
    return {
        "@class": "com.jorsek.api.shared.metadata.impl.StatusImpl",
        "name": name,
        "displayName": label,
        "color": "#142FB2",
        "settingsMap": {"editing.max-editing-mode": mode} if mode else {},
    }


# The test tenant's statuses, in configured order.
STATUSES = [
    _status("draft", "Draft"),
    _status("in_progress", "In Progress"),
    _status("in_review", "In Review", "suggesting"),
    _status("ready_publishing", "Ready for Publishing", "suggesting"),
    _status("published", "Published", "suggesting"),
    _status("needs_reevaluation", "Needs Reevaluation"),
    _status("archived", "Archived", "commenting"),
    _status("obsoleted", "Obsolete", "viewing"),
]
CONTENT_TYPES = [
    {"name": name, "grammarURI": f"/db/sdk2/{name}.scm", "isCreateable": creatable}
    for name, creatable in [
        ("Concept", True),
        ("Task", True),
        ("Troubleshooting Topic", True),
        ("Map", True),
        ("Glossary Group", False),
    ]
]
# Template contents, with the placeholders Heretto's own templates use.
TEMPLATES = {
    "tpl-task": (
        "Task",
        "A procedure",
        "Task",
        "task.dita",
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<!DOCTYPE task PUBLIC "-//OASIS//DTD DITA Task//EN" "task.dtd">\n'
        b'<task id="task-[RANDOM]"><title>[REQUESTED_FILE_NAME_WITHOUT_EXTENSION]'
        b"</title><prolog><author>[CURRENT_USERNAME]</author><critdates>"
        b'<created date="[CURRENT_DATETIME_FORMATTED_BY_yyyy-MM-dd]"/></critdates>'
        b'<resourceid appid="[FILE_UUID]"/><data name="u" value="[RANDOM_UUID]"/>'
        b"</prolog><taskbody><steps><step><cmd/></step></steps></taskbody></task>",
    ),
    "tpl-trouble": (
        "Troubleshooting",
        "Symptom, cause and remedy",
        "Troubleshooting Topic",
        "troubleshooting.dita",
        b'<!DOCTYPE troubleshooting PUBLIC "-//OASIS//DTD DITA Troubleshooting//EN"'
        b' "troubleshooting.dtd">\n<troubleshooting id="t-[RANDOM]"><title>'
        b"[REQUESTED_FILE_NAME_WITHOUT_EXTENSION]</title><prolog><author>"
        b"[CURRENT_USER_FIRSTNAME] [CURRENT_USER_LASTNAME]</author></prolog>"
        b"<troublebody><condition><p>[PRODUCT_NAME]</p></condition></troublebody>"
        b"</troubleshooting>",
    ),
}


@dataclass
class Doc:
    id: str
    path: str
    content: bytes = b""
    meta: dict = field(default_factory=dict)
    lock: Optional[tuple[str, str]] = None  # (kind, user): "exclusive"/"collaborative"
    folder: bool = False
    mime_type: str = "application/xml"
    owner: Optional[str] = None  # the account that owns it (<owner>)


@dataclass
class Commit:
    id: str
    message: str
    open: bool = True
    final_message: Optional[str] = None
    writes: list = field(default_factory=list)


class FakeHeretto:
    def __init__(self):
        self.comments: dict[str, list[dict]] = {}  # document id -> records
        self.upload_busy = 0  # web uploads to refuse as "too many open requests"
        self.upload_error = ""  # a 412 failure message for every web upload
        # How comment writes answer: "normal"; "swallowed", an empty 200 and no
        # change, as the real API does when a write fails; or "quiet", an empty
        # 200 for a write that did land.
        self.comment_writes = "normal"
        self.comment_updates: list[bytes] = []  # PUT /comments/update bodies
        # Quality report issues, as Heretto's rows, for every folder or map.
        self.quality_issues: list[dict] = []
        self.content_detail: list[dict] = []
        # document id -> relative URIs of what it depends on
        self.dependencies: dict[str, list[str]] = {}
        self.docs: dict[str, Doc] = {}
        self.extra_branches: list[str] = []
        self.commits: dict[str, Commit] = {}
        self.revisions: list[dict] = []  # {"doc", "commit", "message"}
        self.links: list[tuple[str, str, str]] = []  # (source, target, link-target)
        self.requests: list[httpx.Request] = []
        # sha256 of content -> the type it was first stored with
        self.stored_types: dict[str, str] = {}
        self.web_uploads: list[dict] = []  # {"name", "part_type"} per upload part
        self.web_upload_refusal: Optional[str] = None  # refuse every part, so
        self._ids = itertools.count(1)
        self.locales: list[dict] = EXAMPLES["system_locales"]
        # (document id, locale) -> the checksum it was translated from, and when
        self.translations: dict[tuple[str, str], tuple[str, int]] = {}
        self.l10n_jobs: list[dict] = []  # LocalizationJobDto, plus "_status"
        self.config_status = 200
        self.statuses = copy.deepcopy(STATUSES)
        self.content_types = copy.deepcopy(CONTENT_TYPES)
        self.templates = []
        for tid, (label, desc, ctype, name, content) in TEMPLATES.items():
            self.docs[tid] = Doc(tid, f"{TEMPLATE_ROOT}/{name}", content)
            self.templates.append(
                {
                    "@class": "com.jorsek.datamodels.document.TemplateImpl",
                    "label": label,
                    "desc": desc,
                    "canRead": False,
                    "instance": {
                        "name": name,
                        "canRead": True,
                        "contentTypeName": ctype,
                        "ID": tid,
                        "URI": f"/db/organizations/{ORG}/repositories/"
                        f"{TEMPLATE_ROOT}/{name}",
                    },
                    "ID": None,
                }
            )

    # Setup helpers

    def add_folder(self, name: str = "sandbox", parent_path: str = ORG_ROOT) -> str:
        fid = f"folder-{next(self._ids)}"
        self.docs[fid] = Doc(fid, f"{parent_path}/{name}", folder=True)
        return fid

    def add_doc(
        self,
        folder_id: str,
        name: str,
        content=b"<topic/>",
        mime_type=None,
        owner: str = "writer@acme.com",
        **meta,
    ) -> str:
        """A document someone else owns, unless ``owner`` says otherwise."""
        did = f"doc-{next(self._ids)}"
        meta = {**self._signals(content), **meta}
        self.docs[did] = Doc(
            did,
            f"{self.docs[folder_id].path}/{name}",
            content,
            meta,
            mime_type=self._content_type(content, mime_type or "application/xml"),
            owner=owner,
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

    def translate(self, doc_id: str, *locales: str) -> None:
        """Record a translation of the document as it is now."""
        for locale in locales:
            self.translations[(doc_id, locale)] = (
                self.docs[doc_id].meta["normalized-checksum"],
                int(time.time() * 1000),
            )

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
        self.current_user = user  # owns what this request creates
        parts = request.url.path.strip("/").split("/")
        if parts[:4] == L10N:
            return self._localization(request, parts[4:], user)
        if parts[:2] == ["ezdnxtgen", "api"] and parts[2] == "version-info":
            return httpx.Response(200, json={"implementationVersion": "2026.10.23"})
        if parts[:3] == ["ezdnxtgen", "api", "config"] and request.method == "GET":
            return self._config(parts[3:])
        if parts[:5] == ["ezdnxtgen", "api", "turbo", "proxy", "insights"]:
            return self._insights(request, "/".join(parts[5:]))
        if parts[:2] == ["ezdnxtgen", "api"] and parts[2] in ("file", "comments"):
            if request.method != "GET" and self.comment_writes == "swallowed":
                return httpx.Response(200, text="")
            response = self._comments(request, parts[2:], user)
            if request.method != "GET" and self.comment_writes == "quiet":
                return httpx.Response(200, text="")
            return response
        if parts == ["ezdnxtgen", "database-upload"] and request.method == "POST":
            # Heretto refuses uploads beyond a few at once per session, and
            # answers 412 with the reason for any other failure.
            if self.upload_busy > 0:
                self.upload_busy -= 1
                return httpx.Response(
                    412, json={"message": "too many open requests [3] in progress"}
                )
            if self.upload_error:
                return httpx.Response(412, json={"message": self.upload_error})
            return self._web_upload(request, user)
        if parts[:2] == ["rest", "commits"]:
            return self._commits(request, parts[2:])
        if parts[:2] == ["rest", "all-files"]:
            return self._files(request, parts[2:], user)
        if parts[:2] == ["rest", "branches"]:
            return self._branches()
        return httpx.Response(404)

    def _config(self, rest):
        if self.config_status != 200:
            return httpx.Response(self.config_status)
        if rest == ["editor-config"]:
            return httpx.Response(
                200,
                json={
                    "statuses": self.statuses,
                    "statusByName": {s["name"]: s for s in self.statuses},
                    "contentTypes": self.content_types,
                    "contentTypesByName": {c["name"]: c for c in self.content_types},
                },
            )
        if rest == ["create-files-config"]:
            return httpx.Response(
                200,
                json={
                    "fileNameScript": "return data.title.trim();",
                    "replaceableTagsConfiguration": {"tags": []},
                    "customReplaceableTags": {"tags": []},
                    "customReplaceableTagsByName": None,
                    "templates": self.templates,
                },
            )
        return httpx.Response(404)

    def _branches(self):
        """Every branch a document or folder is in, plus ``extra_branches``."""
        names = sorted({d.path.split("/")[0] for d in self.docs.values()})
        names = sorted(set(names) | set(self.extra_branches))
        body = "".join(f'<branch name="{n}"/>' for n in names)
        return httpx.Response(200, text=f"<branches>{body}</branches>")

    def _insights(self, request, path):
        """Reports: the quality report from ``quality_issues``, and empty pages
        for the rest. Only reads are modelled."""
        if path == "quality/session" and request.method == "POST":
            return httpx.Response(
                200,
                json={
                    "sessionId": "s1",
                    "branchName": "dev",
                    "totalIssues": len(self.quality_issues),
                    "totalResources": len(
                        {i["resourceUuid"] for i in self.quality_issues}
                    ),
                },
            )
        if path == "quality/issues" and request.method == "POST":
            return httpx.Response(
                200, json={"content": self.quality_issues, "page": {"number": 0}}
            )
        if path == "quality/export/csv" and request.method == "POST":
            columns = json.loads(request.content)["columns"]
            out = io.StringIO()
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(c["displayName"] for c in columns)
            for issue in self.quality_issues:
                writer.writerow(issue.get(c["id"], "") for c in columns)
            return httpx.Response(200, text=out.getvalue())
        if path == "content/detail" and request.method == "POST":
            return httpx.Response(
                200, json={"content": self.content_detail, "page": {"number": 0}}
            )
        if path == "overview" and request.method == "GET":
            return httpx.Response(200, json={"files": len(self.docs)})
        if request.method == "POST":
            return httpx.Response(200, json={"sessionId": "s2", "content": []})
        return httpx.Response(404)

    def _comments(self, request, rest, user):
        """The review store: records keyed by document, as the REST API does."""

        def xml(record):
            replies = "".join(
                f'<reply created-dateTime="t" id="{r["id"]}" user="{r["user"]}">'
                f'{escape(r["text"])}</reply>'
                for r in record["replies"]
            )
            # Entries are a status, or (status, who set it); newest first.
            steps = [
                (h, record["user"]) if isinstance(h, str) else h
                for h in record["history"]
            ]
            history = "".join(
                f'<status-set by-user="{by}" dateTime="t" to="{status}"/>'
                for status, by in reversed(steps)
            )
            status = steps[-1][0]
            archived = record.get("archived", status == "closed")
            archived = "true" if archived else "false"
            suggestion = (
                f'<suggestion>{escape(record["suggestion"])}</suggestion>'
                if record.get("suggestion") is not None
                else ""
            )
            return (
                f'<record archived="{archived}" created-dateTime="t" '
                f'id="{record["id"]}" status="{status}" '
                f'type="{record.get("type", "comment")}" '
                f'user="{record["user"]}"><comment>{escape(record["text"])}</comment>'
                f"<history>{history}</history><inContent>true</inContent>"
                f'<original_text>{escape(record["quote"])}</original_text>'
                f"<replies>{replies}</replies>{suggestion}</record>"
            )

        def find(comment_id):
            for records in self.comments.values():
                for record in records:
                    if record["id"] == comment_id:
                        return records, record
            return [], None

        if rest[0] == "file" and rest[2:] == ["comments"]:
            records = self.comments.setdefault(rest[1], [])
            if request.method == "GET":
                body = "".join(xml(r) for r in records)
                return httpx.Response(200, text=f"<records>{body}</records>")
            root = ET.fromstring(request.content)
            # Like the real API: Heretto picks the ID (one sent is ignored),
            # and a user sent is taken as the author.
            record = {
                "id": str(uuid.uuid4()),
                "type": root.get("type") or "comment",
                "user": root.get("user") or user,
                "text": root.findtext("comment"),
                "quote": root.findtext("original_text") or "",
                "history": ["open"],
                "replies": [],
            }
            records.append(record)
            return httpx.Response(200, text=xml(record))
        if rest == ["comments", "update"] and request.method == "PUT":
            # Like the real route: the record named by the body's id gets the
            # body's text, original text, suggestion, archived flag, type and
            # user (the caller if none); an unknown id is swallowed. No answer.
            self.comment_updates.append(request.content)
            root = ET.fromstring(request.content)
            _, record = find(root.get("id"))
            if record is not None:
                record.update(
                    type=root.get("type"),
                    user=root.get("user") or user,
                    text=root.findtext("comment"),
                    quote=root.findtext("original_text"),
                    suggestion=root.findtext("suggestion"),
                    archived=root.get("archived") == "true",
                )
            return httpx.Response(204)
        if rest[0] == "comments" and len(rest) >= 3:
            records, record = find(rest[1])
            if record is None:
                return httpx.Response(200, text="")  # the real API swallows this
            if rest[2] == "replies":
                reply = {
                    "id": str(uuid.uuid4()),
                    "user": user,
                    "text": ET.fromstring(request.content).text,
                }
                record["replies"].append(reply)
                return httpx.Response(
                    200,
                    text=f'<reply created-dateTime="t" id="{reply["id"]}" '
                    f'user="{user}">{escape(reply["text"])}</reply>',
                )
            if rest[2] == "status":
                # Like the real store: "closed" archives, any other unarchives.
                status = request.url.params["status"]
                record["history"].append((status, user))
                record["archived"] = status == "closed"
                return httpx.Response(200, text=xml(record))
            if rest[2] == "delete":
                records.remove(record)
                return httpx.Response(200)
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
                mime_type=self._rest_type(el.findtext("mime-type"), name),
                owner=self.current_user,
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
        if sub == "links" and rest[2:] == ["dependencies"] and method == "GET":
            deps = "".join(
                f'<dependency relative-uri="{uri}"'
                + (f' id="{dep_id}"' if dep_id else "")
                + "/>"
                for uri, dep_id in self._dependency_ids(doc)
            )
            return httpx.Response(
                200,
                text=f'<dependencies target-resource-uri="{doc.path}">'
                f"{deps}</dependencies>",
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
                doc.mime_type = self._content_type(request.content, doc.mime_type)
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

    def _content_type(self, content: bytes, new_type: str) -> str:
        """The type content is stored with: the one it first had."""
        return self.stored_types.setdefault(
            hashlib.sha256(content).hexdigest(), new_type
        )

    @staticmethod
    def _rest_type(given: Optional[str], name: str) -> str:
        # Seen live for PNG; assumed for the other binary types. Text types
        # (XML, SVG, Markdown) haven't been seen to change and are kept.
        if (given or "") in BINARY_TYPES.values():
            return "application/octet-stream"
        return given or "application/xml"

    def _web_upload(self, request, user):
        """The web app's upload: one multipart ``files`` part per file."""
        params = request.url.params
        prefix = f"/db/organizations/{ORG}/repositories/"
        location = params.get("location", "")
        folder = next(
            (
                d
                for d in self.docs.values()
                if d.folder
                and location.startswith(prefix)
                and d.path == location[len(prefix) :]
            ),
            None,
        )
        if folder is None:
            return httpx.Response(412, json={"message": "Failed to process request"})
        overwrite = params.get("overwrite", "[]")[1:-1].split(",")
        message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
            b"Content-Type: "
            + request.headers["Content-Type"].encode()
            + b"\r\n\r\n"
            + request.content
        )
        uploaded, exceptions = [], {}
        for part in message.iter_parts():
            name = part.get_filename()
            data = part.get_payload(decode=True)
            self.web_uploads.append(
                {"name": name, "part_type": part.get_content_type()}
            )
            path = f"{folder.path}/{name}"
            existing = next(
                (d for d in self.docs.values() if d.path == path and not d.folder), None
            )
            if existing and name not in overwrite:
                stem, ext = posixpath.splitext(name)
                path = f"{folder.path}/{stem}_1{ext}"  # as seen live
                existing = None
            if self.web_upload_refusal:
                exceptions[name] = {"exception": self.web_upload_refusal}
                continue
            if existing and existing.lock and existing.lock[1] != user:
                exceptions[name] = {"exception": "locked by another user"}
                continue
            doc = existing or Doc(f"doc-{next(self._ids)}", path, owner=user)
            doc.content = data
            doc.meta.update(self._signals(data))
            doc.mime_type = self._content_type(
                data, stored_type(name) or "application/octet-stream"
            )
            self.docs[doc.id] = doc
            uploaded.append(doc.id)
            if params.get("commit") != "false":
                self.revisions.append({"doc": doc.id, "commit": None, "message": None})
        return httpx.Response(
            200, json={"uploaded-files": uploaded, "exceptions": exceptions}
        )

    def _dependency_ids(self, doc: Doc) -> list[tuple[str, Optional[str]]]:
        """(relative URI, id or None) of what a document depends on."""
        folder = doc.path.rsplit("/", 1)[0]
        by_path = {d.path: d.id for d in self.docs.values()}
        out = []
        for uri in self.dependencies.get(doc.id, []):
            parts = folder.split("/")
            for seg in uri.split("/"):
                if seg == "..":
                    parts.pop()
                elif seg not in ("", "."):
                    parts.append(seg)
            out.append((uri, by_path.get("/".join(parts))))
        return out

    # Localization (v2)

    def _l10n_status(self, doc: Doc, locale: str) -> str:
        translated = self.translations.get((doc.id, locale))
        if translated is None:
            return "UNAVAILABLE"
        if translated[0] == doc.meta.get("normalized-checksum"):
            return "CURRENT"
        return "OUT_OF_DATE"

    def _l10n_detail(self, doc: Doc, locale: str) -> dict:
        detail = copy.deepcopy(EXAMPLES["detail"])
        detail["fileDto"].update(
            uri=f"/db/organizations/{ORG}/repositories/{doc.path}",
            uuid=doc.id,
            title=doc.path.rsplit("/", 1)[-1],
        )
        detail["status"] = self._l10n_status(doc, locale)
        translated = self.translations.get((doc.id, locale))
        detail["lastUpdated"] = translated[1] if translated else 0
        return detail

    def _l10n_job(self, raw: dict) -> dict:
        return {k: v for k, v in raw.items() if not k.startswith("_")}

    def _localization(self, request, rest, user):
        method = request.method
        if any(":" in part for part in rest):
            return httpx.Response(404)  # action routes aren't modelled
        if rest == ["system-locales"] and method == "GET":
            return httpx.Response(200, json=self.locales)
        if not rest and method == "GET":
            statuses = request.url.params.get_list("status")
            context = request.url.params.get("context-id")
            jobs = [
                self._l10n_job(j)
                for j in reversed(self.l10n_jobs)
                if j["_status"] in statuses
                and (context is None or context in j["_resources"])
            ]
            page = {**EXAMPLES["jobs_page"], "content": jobs}
            page.update(numberOfElements=len(jobs), totalElements=len(jobs))
            return httpx.Response(200, json=page)
        if not rest and method == "POST":
            body = json.loads(request.content)
            prefix = f"/db/organizations/{ORG}/repositories/"
            path = body["contextUri"][len(prefix) :]
            doc = next((d for d in self.docs.values() if d.path == path), None)
            if doc is None:
                return httpx.Response(400)
            job = {
                **copy.deepcopy(EXAMPLES["jobs_page"]["content"][0]),
                "id": 2000 + len(self.l10n_jobs),
                "type": body["jobType"].upper().replace("PACKAGE", "_PACKAGE"),
                "resourceUuid": doc.id,
                "content": body["contextUri"],
                "locales": sorted(body["locales"]),
                "completed": None,
                "manager": body["manager"],
                "projectNotes": body.get("notes"),
                "_status": "ACTIVE",
                "_resources": [doc.id] + [i for _, i in self._dependency_ids(doc) if i],
                "_body": body,
            }
            self.l10n_jobs.append(job)
            return httpx.Response(200, json=self._l10n_job(job))
        if rest == ["locales-status"] and method == "GET":
            doc = self.docs.get(request.url.params.get("context-id"))
            if doc is None:
                return httpx.Response(500)
            deps = [doc] + [
                self.docs[i] for _, i in self._dependency_ids(doc) if i and i != doc.id
            ]
            out = []
            for entry in self.locales:
                code = entry["localeName"]
                if (doc.id, code) not in self.translations:
                    continue
                statuses = [self._l10n_status(d, code) for d in deps]

                def share(status):
                    return 100.0 * statuses.count(status) / len(statuses)

                out.append(
                    {
                        "localeDto": entry,
                        "status": self._l10n_status(doc, code),
                        "dependencyStatusDetail": {
                            "currentPercentage": share("CURRENT"),
                            "outOfDatePercentage": share("OUT_OF_DATE"),
                            "unavailablePercentage": share("UNAVAILABLE"),
                            "invalidPercentage": 0.0,
                        },
                    }
                )
            return httpx.Response(200, json=out)
        if len(rest) == 5 and rest[0] == "resources" and rest[2] == "locales":
            doc = self.docs.get(rest[1])
            if doc is None:
                return httpx.Response(500)
            locale = rest[3]
            if rest[4] == "detail":
                return httpx.Response(200, json=self._l10n_detail(doc, locale))
            if rest[4] == "dependencies":
                out = {}
                for d in [doc] + [
                    self.docs[i] for _, i in self._dependency_ids(doc) if i
                ]:
                    if (d.id, locale) in self.translations:
                        out[f"{d.id}-{locale}"] = self._l10n_detail(d, locale)
                return httpx.Response(200, json=out)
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
        if doc.owner:
            mime += f"<owner>{doc.owner}</owner>"
        return (
            f'<{tag} id="{doc.id}"><name>{doc.path.rsplit("/", 1)[-1]}</name>'
            f"<xmldb-uri>{doc.path}</xmldb-uri>{mime}<metadata>{metas}</metadata>"
            f"{children}</{tag}>"
        )
