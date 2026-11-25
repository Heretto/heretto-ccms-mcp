"""Records from Heretto's review store, which holds Review panel comment text,
replies and status. A document's XML holds only the anchors that place them.

The store's REST API answers many failures with an empty 200, so every write
has to be proved from what comes back, or by reading the store again.
"""

from __future__ import annotations

from xml.etree import ElementTree as ET

from .content import ContentError

STATUS_CHOICES = ("open", "resolved", "accepted", "rejected", "closed")
STATUSES = frozenset(STATUS_CHOICES)
CLOSED_STATUSES = STATUSES - {"open"}


def _reply(element: ET.Element) -> dict:
    return {
        "id": element.get("id"),
        "author": element.get("user"),
        "created": element.get("created-dateTime"),
        "text": "".join(element.itertext()),
    }


def _record(element: ET.Element) -> dict:
    return {
        "id": element.get("id"),
        "type": element.get("type"),
        "status": element.get("status"),
        "author": element.get("user"),
        "created": element.get("created-dateTime"),
        "archived": element.get("archived") == "true",
        "text": element.findtext("comment") or "",
        "quote": element.findtext("original_text") or "",
        "in_content": element.findtext("inContent") == "true",
        "replies": [_reply(r) for r in element.findall("replies/reply")],
        "history": [
            {"status": s.get("to"), "by": s.get("by-user"), "at": s.get("dateTime")}
            for s in element.findall("history/status-set")
        ],
    }


def parse_records(xml: str) -> list[dict]:
    return [_record(r) for r in ET.fromstring(xml).findall("record")]


def _parse_one(xml: str, read, what: str) -> dict:
    try:
        item = read(ET.fromstring(xml))
    except ET.ParseError:
        item = {}
    if not item.get("id"):
        raise ContentError(f"Heretto didn't confirm the {what}")
    return item


def parse_record(xml: str) -> dict:
    """The one record a write returned, or ContentError if there's none."""
    return _parse_one(xml, _record, "comment change")


def parse_reply(xml: str) -> dict:
    """The reply a write returned, or ContentError if there's none."""
    return _parse_one(xml, _reply, "reply")


def open_comments(records: list[dict]) -> list[dict]:
    return [
        r
        for r in records
        if r["type"] == "comment" and r["status"] not in CLOSED_STATUSES
    ]
