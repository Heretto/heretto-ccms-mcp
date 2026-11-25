"""Reading DITA content the way a reader of one model's output would."""

from __future__ import annotations

import re
from xml.etree import ElementTree as ET

# Heretto-added and review markup that isn't reader-visible text.
_PI = re.compile(rb"<\?[^>]*\?>")
_DOCTYPE = re.compile(rb"<!DOCTYPE[^>]*>")


def _root(content: bytes) -> ET.Element:
    return ET.fromstring(_DOCTYPE.sub(b"", _PI.sub(b"", content)))


def text_for(content: bytes, model: str | None = None) -> str:
    """The text a reader sees, whitespace-normalized. With ``model``, content
    marked product= for the other model is left out (as its ditaval does).
    conkeyref'd and keyref'd content isn't resolved: it shows as empty."""
    root = _root(content)

    def visible(element) -> bool:
        product = element.get("product")
        return model is None or product is None or model in product.split()

    def walk(element) -> list[str]:
        if not visible(element):
            return []
        parts = [element.text or ""]
        for child in element:
            parts += walk(child)
            parts.append(child.tail or "")
        return parts

    return " ".join("".join(walk(root)).split())


def element_text(content: bytes, element_id: str) -> str | None:
    """The text of the element with this id, or None if it's gone."""
    for element in _root(content).iter():
        if element.get("id") == element_id:
            return " ".join("".join(element.itertext()).split())
    return None


def element_title(content: bytes) -> str | None:
    """The topic's title text."""
    title = _root(content).find("title")
    return None if title is None else " ".join("".join(title.itertext()).split())


def attribute_of(content: bytes, element_id: str, attribute: str) -> str | None:
    """An attribute of the element with this id."""
    for element in _root(content).iter():
        if element.get("id") == element_id:
            return element.get(attribute)
    return None


def attributes(content: bytes, attribute: str) -> list[str]:
    """Every value of ``attribute`` in the document, in order."""
    return [e.get(attribute) for e in _root(content).iter() if e.get(attribute)]


def inline_notes(content: bytes) -> int:
    """Notes written in the topic rather than reused by conkeyref."""
    return sum(
        1 for e in _root(content).iter() if e.tag == "note" and not e.get("conkeyref")
    )


_INSERTION = re.compile(
    rb"<\?ezd-review-start\s+([^:\s]+):ct-(?:ins|move-to|split):[^?]*\?>"
)
_DRAFT = re.compile(rb"<draft-comment\b.*?</draft-comment>", re.S)


def without_review(content: bytes) -> bytes:
    """The content as it was before review markup: suggested insertions (and
    the destinations of suggested moves) and draft comments removed,
    suggested deletions kept."""
    while True:
        start = _INSERTION.search(content)
        if not start:
            break
        end = re.compile(
            rb"<\?ezd-review-end\s+" + re.escape(start.group(1)) + rb"\s*\?>"
        )
        stop = end.search(content, start.end())
        content = content[: start.start()] + (content[stop.end() :] if stop else b"")
    return _DRAFT.sub(b"", content)


_CHANGE_START = re.compile(rb"<\?ezd-review-start\s+([^:\s]+):(ct-[a-z-]+):[^?]*\?>")


def tracked_kinds(content: bytes) -> set[str]:
    """The kinds of tracked change in the content (ct-ins, ct-del, ...)."""
    return {m.group(2).decode() for m in _CHANGE_START.finditer(content)}


def with_changes_accepted(content: bytes) -> bytes:
    """The content as it reads once every tracked change is accepted:
    suggested deletions removed, insertions kept, review markup dropped."""
    position = 0
    while True:
        start = _CHANGE_START.search(content, position)
        if not start:
            break
        if start.group(2).decode() not in ("ct-del", "ct-move-from"):
            position = start.end()
            continue
        end = re.compile(
            rb"<\?ezd-review-end\s+" + re.escape(start.group(1)) + rb"\s*\?>"
        )
        stop = end.search(content, start.end())
        content = content[: start.start()] + (content[stop.end() :] if stop else b"")
        position = start.start()
    return _DRAFT.sub(b"", content)
