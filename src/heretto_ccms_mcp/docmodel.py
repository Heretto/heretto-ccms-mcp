"""A document as an agent works on it: parsed once, with a handle on every
element.

Handles (``e1``, ``e2``, ...) are assigned by this server and never written
into the content, so every element can be addressed whether or not it has a
DITA ``@id``. They stay valid across the agent's own edits. When someone else
changes the document, each handle is found again by what its element holds
(name, attributes other than ``class``, and content) and where it was; a
handle whose element was changed is refused as out of date, so an edit never
lands on content the agent hasn't seen.
"""

from __future__ import annotations

import copy as copying
import hashlib
import multiprocessing
from collections import OrderedDict
from typing import Optional

from lxml import etree

from .content import ContentError
from .xmltree import (
    CData,
    Comment,
    Document,
    Element,
    Node,
    Text,
    element_path,
    elements,
    parse,
    render,
    text_content,
)

MAX_XPATH_LENGTH = 2000
XPATH_TIMEOUT = 10  # seconds; the search process is killed after this
IGNORED_ATTRIBUTES = ("class",)


class HandleError(ContentError):
    """A handle that doesn't name an element of the document."""


class StaleHandle(HandleError):
    """A handle whose element someone else has changed."""


def _fingerprints(root: Element) -> dict[int, str]:
    """A hash of each element's name, attributes (except class) and content,
    keyed by id(element). Formatting Heretto changes on save doesn't count."""
    prints: dict[int, str] = {}

    def visit(element: Element) -> str:
        parts = [element.name]
        for attr in sorted(element.attrs, key=lambda a: a.name):
            if attr.name not in IGNORED_ATTRIBUTES:
                parts.append(f"@{attr.name}={attr.value}")
        for child in element.children:
            if isinstance(child, Element):
                parts.append("E" + visit(child))
            elif isinstance(child, (Text, CData)):
                parts.append("T" + child.value)
            elif isinstance(child, Comment):
                parts.append("C" + child.raw)
            else:
                parts.append(f"P{child.target} {child.data}")
        digest = hashlib.sha1("\x00".join(parts).encode()).hexdigest()
        prints[id(element)] = digest
        return digest

    visit(root)
    return prints


def _paths(root: Element) -> dict[int, tuple]:
    paths: dict[int, tuple] = {id(root): ()}
    for element in elements(root):
        children = [c for c in element.children if isinstance(c, Element)]
        for i, child in enumerate(children):
            paths[id(child)] = paths[id(element)] + (i,)
    return paths


class DocSession:
    def __init__(self, content: bytes):
        self.stored = content
        self.doc: Document = self._parse(content)
        self._next = 1
        self.stale: set[str] = set()
        self._assign()

    @staticmethod
    def _parse(content: bytes) -> Document:
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            raise ContentError("The document isn't UTF-8 text") from None
        return parse(text)

    def _assign(self) -> None:
        for element in elements(self.doc.root):
            if element.handle is None:
                element.handle = f"e{self._next}"
                self._next += 1

    # Handles

    def element(self, handle: str) -> Element:
        for element in elements(self.doc.root):
            if element.handle == handle:
                return element
        if handle in self.stale:
            raise StaleHandle(
                f"{handle} is out of date: that element was changed by someone else "
                "since you read it. Read it again (read_document or "
                "find_in_document) to get current handles."
            )
        raise HandleError(
            f"{handle!r} isn't a handle in this document. Handles look like e12 and "
            "come from read_document, find_in_document or declare_scope for this "
            "document."
        )

    def copy(self) -> "DocSession":
        """An independent copy to edit; the original stays as it was."""
        duplicate = copying.copy(self)
        try:
            duplicate.doc = copying.deepcopy(self.doc)
        except RecursionError:
            raise ContentError("The document is nested too deeply to edit") from None
        duplicate.stale = set(self.stale)
        return duplicate

    def sync(self, content: bytes, ours: bool = False) -> None:
        """Bring the session up to date with the document's current content.

        ``ours`` means the content is what this session just wrote, as Heretto
        stored it: elements then correspond one to one, in order."""
        if content == self.stored:
            return
        new = self._parse(content)
        old_elements = list(elements(self.doc.root))
        new_elements = list(elements(new.root))
        if ours and [e.name for e in old_elements] == [e.name for e in new_elements]:
            for old, fresh in zip(old_elements, new_elements):
                fresh.handle = old.handle
        else:
            self._remap(old_elements, new)
        self.doc = new
        self.stored = content
        self._assign()

    def _remap(self, old_elements: list[Element], new: Document) -> None:
        """Find each handle's element again by what it holds. When identical
        elements were added or removed, which one is which can't be known, so
        all of them become stale rather than risk a wrong match."""
        old_prints = _fingerprints(self.doc.root)
        new_prints = _fingerprints(new.root)
        before: dict[str, list[Element]] = {}
        for element in old_elements:
            before.setdefault(old_prints[id(element)], []).append(element)
        after: dict[str, list[Element]] = {}
        for element in elements(new.root):
            after.setdefault(new_prints[id(element)], []).append(element)
        old_paths, new_paths = _paths(self.doc.root), _paths(new.root)
        for fingerprint, olds in before.items():
            news = after.get(fingerprint, [])
            if len(news) == len(olds):
                for old, fresh in zip(olds, news):
                    # Identical elements are told apart only by where they are.
                    if len(olds) > 1 and old_paths[id(old)] != new_paths[id(fresh)]:
                        if old.handle:
                            self.stale.add(old.handle)
                        continue
                    fresh.handle = old.handle
            else:
                self.stale.update(o.handle for o in olds if o.handle)

    # Showing and finding

    def render(self, node: Node, limit: Optional[int] = None) -> str:
        return render(node, limit)

    def find_xpath(self, expression: str, timeout: float = XPATH_TIMEOUT) -> dict:
        """Evaluate XPath 1.0 against the document. Returns the matching
        elements, (element, attribute name) pairs, or a plain value. Text,
        comments and processing instructions are reported as the element
        that contains them.

        It runs in a separate process that is killed at the time limit:
        libxml2 can't be interrupted, so a thread would run on regardless.
        """
        if len(expression) > MAX_XPATH_LENGTH:
            raise ContentError(
                f"The XPath is too long (over {MAX_XPATH_LENGTH} characters)"
            )
        context = multiprocessing.get_context("spawn")
        receiver, sender = context.Pipe(duplex=False)
        worker = context.Process(
            target=_xpath_worker, args=(sender, self.stored, expression), daemon=True
        )
        worker.start()
        sender.close()
        try:
            if not receiver.poll(timeout):
                raise ContentError(
                    f"The XPath took too long (over {timeout:g} seconds); make it "
                    "more specific"
                )
            try:
                status, payload = receiver.recv()
            except EOFError:
                raise ContentError("The XPath search failed") from None
        finally:
            receiver.close()
            if worker.is_alive():
                worker.kill()
            worker.join()
        if status == "error":
            raise ContentError(payload)
        if "value" in payload:
            return payload
        ours = list(elements(self.doc.root))
        if len(ours) != payload["count"]:
            raise ContentError("The document can't be searched with XPath")
        found: list[Element] = []
        for index in payload["elements"]:
            if ours[index] not in found:
                found.append(ours[index])
        return {
            "elements": found,
            "attributes": [(ours[i], name) for i, name in payload["attributes"]],
            "values": payload["values"],
        }

    def find_text(
        self, needle: str, match_case: bool = False
    ) -> list[tuple[Element, int]]:
        """Elements whose text contains ``needle`` (also across inline markup),
        each reported only where the match isn't wholly inside a child
        element, with the number of matches it adds."""
        if not needle:
            raise ContentError("The text to find must not be empty")
        wanted = needle if match_case else needle.casefold()
        found = []

        def count(element: Element) -> int:
            text = text_content(element)
            return (text if match_case else text.casefold()).count(wanted)

        def visit(element: Element) -> int:
            total = count(element)
            if total == 0:
                return 0
            inner = sum(visit(c) for c in element.children if isinstance(c, Element))
            if total > inner:
                found.append((element, total - inner))
            return total

        visit(self.doc.root)
        order = {id(e): i for i, e in enumerate(elements(self.doc.root))}
        return sorted(found, key=lambda item: order[id(item[0])])


def describe(element: Element) -> dict:
    return {
        "handle": element.handle,
        "element": element.name,
        "path": element_path(element),
    }


class Sessions:
    """The documents agents are working on, kept so handles stay stable from
    one call to the next. The least recently used are dropped beyond
    ``limit``; their handles then have to be read again."""

    def __init__(self, limit: int = 32):
        self.limit = limit
        self._items: "OrderedDict[str, DocSession]" = OrderedDict()

    def get(self, document_id: str, content: bytes) -> DocSession:
        """The session for a document, brought up to date with ``content``."""
        session = self._items.get(document_id)
        if session is None:
            session = DocSession(content)
        else:
            session.sync(content)
        self.put(document_id, session)
        return session

    def put(self, document_id: str, session: DocSession) -> None:
        self._items[document_id] = session
        self._items.move_to_end(document_id)
        while len(self._items) > self.limit:
            self._items.popitem(last=False)

    def current(self, document_id: str) -> Optional[DocSession]:
        """The session as last seen, without reading the document again."""
        return self._items.get(document_id)

    def drop(self, document_id: str) -> None:
        self._items.pop(document_id, None)


def _xpath_worker(connection, stored: bytes, expression: str) -> None:
    """Runs in a child process: send back ("ok", positions) or ("error", text)."""
    try:
        connection.send(("ok", _xpath_positions(stored, expression)))
    except ContentError as e:
        connection.send(("error", str(e)))
    finally:
        connection.close()


def _xpath_positions(stored: bytes, expression: str) -> dict:
    """XPath results as document-order element positions, so the parent can
    map them back to its own elements and handles."""
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False
    )
    try:
        tree = etree.fromstring(stored, parser).getroottree()
    except etree.XMLSyntaxError as e:
        raise ContentError(f"The document can't be searched with XPath ({e})") from None
    theirs = list(tree.getroot().iter(etree.Element))
    position = {element: i for i, element in enumerate(theirs)}
    try:
        result = tree.xpath(expression)
    except (etree.XPathError, TypeError) as e:
        raise ContentError(
            f"Invalid XPath ({e}). Use XPath 1.0 with unprefixed element names "
            "(or local-name() for namespaced ones)."
        ) from None
    if not isinstance(result, list):
        return {"value": result}
    found: list[int] = []
    attributes: list[tuple[int, str]] = []
    values: list[str] = []
    for item in result:
        if isinstance(item, etree._Element):
            target = item if isinstance(item.tag, str) else item.getparent()
            if target is not None and target in position:
                found.append(position[target])
        elif getattr(item, "is_attribute", False):
            if item.getparent() in position:
                attributes.append((position[item.getparent()], str(item.attrname)))
        elif getattr(item, "is_text", False) or getattr(item, "is_tail", False):
            parent = item.getparent()
            if getattr(item, "is_tail", False) and parent is not None:
                parent = parent.getparent()
            if parent is not None and parent in position:
                found.append(position[parent])
        else:
            values.append(str(item))
    return {
        "count": len(theirs),
        "elements": found,
        "attributes": attributes,
        "values": values,
    }
