"""Impact analysis: which other documents a change to a document can affect.

Heretto's where-used list (inbound links) says which documents link to a
document and which of its elements they target, but not how. Each linking
document is read to classify the link: reuse (``conref``: the change shows up
there too), map (the document is part of that deliverable) or reference. Links
to elements that no longer exist are reported, since they break on publish.
"""

from __future__ import annotations

import logging
from urllib.parse import unquote

import httpx
from lxml import etree

from .policy import PolicyDenied

logger = logging.getLogger(__name__)

MAX_DEPTH = 3
MAX_IMPACTED = 50
MAX_DOCUMENTS = 20
REUSE_ATTRIBUTES = ("conref", "conrefend")
MAP_ROOTS = {"map", "bookmap"}
_PARSER = etree.XMLParser(
    resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False
)


async def analyze_impact(client, document_ids: list[str], depth: int = 1) -> dict:
    """What links to ``document_ids``, followed ``depth`` links out.

    Documents the policy hides are left out by the client. At most
    MAX_IMPACTED documents are reported; ``truncated`` says if there were more.
    """
    if not isinstance(depth, int) or not 1 <= depth <= MAX_DEPTH:
        raise ValueError(f"depth must be from 1 to {MAX_DEPTH}")
    if len(document_ids) > MAX_DOCUMENTS:
        raise ValueError(f"At most {MAX_DOCUMENTS} documents at a time")
    seen = set(document_ids)
    documents, impacted, errors = [], [], []
    truncated = False
    frontier = list(dict.fromkeys(document_ids))
    for level in range(1, depth + 1):
        next_frontier = []
        for target in frontier:
            try:
                links = await client.get_inbound_links(target)
            except Exception as e:
                errors.append({"document_id": target, "error": _describe(e)})
                continue
            ids = await _element_ids(client, target)
            name = await _file_name(client, target)
            sources: dict[str, dict] = {}
            for link in links:
                source = link.get("source-file-id")
                if not source:
                    continue
                entry = sources.setdefault(
                    source, {"path": link.get("source-file-uri"), "targets": []}
                )
                if link.get("link-target"):
                    entry["targets"].append(link["link-target"])
            missing = sorted(
                {t for s in sources.values() for t in s["targets"] if _broken(t, ids)}
            )
            if level == 1:
                documents.append({"document_id": target, "missing_targets": missing})
            for source, entry in sources.items():
                if source in seen:
                    continue
                if len(impacted) >= MAX_IMPACTED:
                    truncated = True
                    break
                seen.add(source)
                targets = sorted(set(entry["targets"]))
                impacted.append(
                    {
                        "document_id": source,
                        "path": entry["path"],
                        "via": target,
                        "depth": level,
                        "kinds": await _kinds(client, source, name),
                        "targets": targets,
                        "broken_targets": [t for t in targets if _broken(t, ids)],
                        "writable": _writable(client, entry["path"]),
                    }
                )
                next_frontier.append(source)
        frontier = next_frontier
    return {
        "documents": documents,
        "impacted": impacted,
        "truncated": truncated,
        "errors": errors,
    }


async def _file_name(client, document_id: str) -> str | None:
    try:
        info = await client.get_document_info(document_id)
    except (PolicyDenied, httpx.HTTPError):
        return None
    return (info.get("name") or {}).get("_text")


async def _element_ids(client, document_id: str) -> set[str] | None:
    """The element IDs in a document, or None if it can't be read as XML."""
    root = await _read(client, document_id)
    if root is None:
        return None
    return {e.get("id") for e in root.iter(etree.Element) if e.get("id")}


def _broken(link_target: str, ids: set[str] | None) -> bool:
    """Whether a link target such as ``topic-1/step-2`` names a missing element."""
    if ids is None:
        return False
    return any(part not in ids for part in link_target.split("/") if part)


async def _kinds(client, source: str, name: str | None) -> list[str]:
    root = await _read(client, source)
    if root is None:
        return ["unknown"]
    kinds = []
    if etree.QName(root).localname in MAP_ROOTS or " map/map " in root.get("class", ""):
        kinds.append("map")
    if name and any(
        _names(e.get(a), name)
        for e in root.iter(etree.Element)
        for a in REUSE_ATTRIBUTES
    ):
        kinds.append("reuse")
    return kinds or ["reference"]


def _names(value: str | None, name: str) -> bool:
    """Whether an href-like value points at a file called ``name``."""
    if not value:
        return False
    path = unquote(value).split("#", 1)[0]
    return path.rsplit("/", 1)[-1] == name if path else False


async def _read(client, document_id: str):
    try:
        content = await client.get_document_content(document_id)
        return etree.fromstring(content, _PARSER)
    except (etree.XMLSyntaxError, ValueError, PolicyDenied, httpx.HTTPError) as e:
        logger.info(f"Impact: could not read {document_id}: {_describe(e)}")
        return None


def _writable(client, raw_path: str | None) -> bool:
    path = client._try_path(raw_path)
    if path is None:
        return False
    try:
        return client.policy.check("update_document_content", path).allowed
    except ValueError:
        return False


def _describe(error: Exception) -> str:
    """A short description without URLs, for the agent."""
    if isinstance(error, httpx.HTTPStatusError):
        return f"Heretto answered {error.response.status_code}"
    if isinstance(error, PolicyDenied):
        return str(error)
    return type(error).__name__
