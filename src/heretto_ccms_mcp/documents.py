"""Reading XML documents the way agents edit them: as trees whose elements
carry handles, shown whole or in parts, and searched by XPath or text."""

from __future__ import annotations

import asyncio
from typing import Optional

from .content import ContentError
from .docmodel import DocSession, Sessions, describe

MAX_CONTENT_BYTES = 5 * 1024 * 1024  # largest document read or edited
# Characters of content returned to the agent at once.
READ_LIMIT = 40_000
FIND_LIMIT = 30_000
XPATH_TIMEOUT = 10  # seconds


class Documents:
    """Documents with handles, shared by read tools and edits. Calls take
    turns (``lock``), so a document's handles never change during a call."""

    def __init__(self, client, sessions: Optional[Sessions] = None):
        self.client = client
        self.sessions = sessions or Sessions()
        self.lock = asyncio.Lock()
        self.xpath_timeout = XPATH_TIMEOUT

    async def session(self, document_id: str) -> DocSession:
        """The document's current content as a session (caller holds the lock)."""
        content = await self.client.get_document_content(document_id)
        if len(content) > MAX_CONTENT_BYTES:
            raise ContentError(
                f"Document is too large ({len(content) // 1024} KB, limit "
                f"{MAX_CONTENT_BYTES // 1024} KB)"
            )
        try:
            return self.sessions.get(document_id, content)
        except ContentError as e:
            raise ContentError(
                f"This tool works on XML documents ({e}). For other files use "
                "get_document_content."
            ) from None

    async def read(
        self, document_id: str, handle: Optional[str] = None, limit: int = READ_LIMIT
    ) -> dict:
        """The document, or one element of it, with handles on every element."""
        async with self.lock:
            session = await self.session(document_id)
            element = session.element(handle) if handle else session.doc.root
            shown = session.render(element, limit)
        result = {"document_id": document_id, **describe(element), "content": shown}
        if 'mcp:collapsed="' in shown:
            result["note"] = (
                "Too large to show whole: elements marked mcp:collapsed are "
                "summarized. Read one by passing its handle, or use find_in_document."
            )
        return result

    async def find(
        self,
        document_id: str,
        xpath: Optional[str] = None,
        text: Optional[str] = None,
        match_case: bool = False,
        max_results: int = 20,
        limit: int = FIND_LIMIT,
    ) -> dict:
        """Elements matching an XPath or containing text, with handles."""
        if (xpath is None) == (text is None):
            raise ContentError("Give exactly one of xpath or text")
        result: dict = {"document_id": document_id}
        async with self.lock:
            session = await self.session(document_id)
            if xpath is not None:
                # Off the event loop and time-limited: an expensive expression
                # on a large document mustn't stall the server.
                found = await asyncio.to_thread(
                    session.find_xpath, xpath, self.xpath_timeout
                )
                if "value" in found:
                    value = found["value"]
                    if isinstance(value, str) and len(value) > limit:
                        return {**result, "value": value[:limit], "truncated": True}
                    return {**result, "value": value}
                hits = [(e, None, None) for e in found["elements"]]
                hits += [(e, name, None) for e, name in found["attributes"]]
                if found["values"]:
                    each = max(
                        500, limit // max(1, min(len(found["values"]), max_results))
                    )
                    values = found["values"][:max_results]
                    if any(isinstance(v, str) and len(v) > each for v in values):
                        result["truncated"] = True
                    result["values"] = [
                        v[:each] if isinstance(v, str) else v for v in values
                    ]
            else:
                hits = [(e, None, n) for e, n in session.find_text(text, match_case)]
            each = max(500, limit // max(1, min(len(hits), max_results)))
            matches = []
            for element, attribute, count in hits[:max_results]:
                match = describe(element)
                if attribute is not None:
                    match.update(attribute=attribute, value=element.get(attribute))
                else:
                    match["xml"] = session.render(element, each)
                if count is not None:
                    match["matches"] = count
                matches.append(match)
        result["matches"] = matches
        if len(hits) > max_results:
            result["note"] = (
                f"{len(hits)} matches; showing the first {max_results}. Narrow the "
                "search, or raise max_results."
            )
        return result
