"""Agent edits: atomic operations on elements named by handle.

Each operation names its target element by handle and must fall inside a
scope the agent declared beforehand (an element and everything in it, or one
attribute). Operations are applied in order to a copy of the document, either
directly or as tracked changes, using the same operations Heretto's editor
uses; if any operation fails, none is applied.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from .content import ContentError
from .docmodel import DocSession
from .tracking import (
    END,
    START,
    PlainMutator,
    TrackingMutator,
    as_point,
    as_range,
    attached_points,
    change_ids,
    changes_inside,
    is_end,
    points_inside,
    resolve,
    split_markup,
    wrapping_change,
)
from .xmltree import (
    MAX_DEPTH,
    PI,
    Attr,
    CData,
    Comment,
    Element,
    Node,
    Text,
    clone,
    iter_tree,
    merge_text,
    parse_fragment,
    split_text,
    text_content,
)

POSITIONS = ("before", "after", "first_child", "last_child")
# How a tracked change to an element's attributes is recorded: as Heretto's
# attribute-change markup ("attribute"), which its editor shows but can't
# accept or reject, or as a replacement of the whole element
# ("element_replacement"), which it can.
ATTRIBUTE_MODES = ("attribute", "element_replacement")
# An XML name, possibly prefixed (no colon at either end).
_NAME = re.compile(r"^[A-Za-z_][\w.-]*(:[A-Za-z_][\w.-]*)?$")
_TOKENS = re.compile(r"\s+|\S+")

# Each operation's fields: required, then optional.
OPERATIONS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "insert_element": (("target", "position", "xml"), ()),
    "replace_element": (("target", "xml"), ()),
    "replace_content": (("target", "xml"), ()),
    "remove_element": (("target",), ()),
    "move_element": (("target", "to", "position"), ()),
    "rename_element": (("target", "name"), ()),
    "insert_text": (("target", "text"), ("at", "after", "before")),
    "remove_text": (("target", "text"), ()),
    "replace_text": (("target", "find", "replace_with"), ("all",)),
    "set_attribute": (("target", "name", "value"), ()),
    "remove_attribute": (("target", "name"), ()),
    # Review actions (always direct, never themselves tracked):
    "comment": (("target", "text"), ("after", "before")),
    "resolve_comment": (("disposition",), ("target", "comment_id")),
    "resolve_suggestion": (("suggestion_id", "action"), ()),
}
REVIEW_OPS = ("comment", "resolve_comment", "resolve_suggestion")
MAX_REPLACEMENTS = 1000


class ScopeError(ContentError):
    """An operation outside the declared scope."""


@dataclass
class Target:
    handle: str
    attribute: Optional[str] = None

    def describe(self) -> str:
        return f"{self.handle}/@{self.attribute}" if self.attribute else self.handle


@dataclass
class Scope:
    id: str
    document_id: str
    reason: str
    # None means an open scope: operations aren't confined to named elements
    # (they're still checked for everything else). A list confines them.
    targets: Optional[list[Target]] = None


def _check_name(name: Any, what: str) -> str:
    if not isinstance(name, str) or not _NAME.match(name):
        raise ContentError(f"{name!r} isn't a valid {what} name")
    return name


def _fragment(xml: Any) -> list[Node]:
    if not isinstance(xml, str):
        raise ContentError("xml must be a string of XML")
    nodes = parse_fragment(xml)
    for node in nodes:
        for inner in iter_tree(node):
            if isinstance(inner, PI) and inner.target.startswith("ezd-review"):
                raise ContentError(
                    "New content can't contain review markup; to make a tracked "
                    "change, set track_changes"
                )
            if isinstance(inner, Element):
                if inner.get("mcp:collapsed") is not None:
                    raise ContentError(
                        f"<{inner.name}> is a collapsed placeholder from an outline, "
                        "not its content. Read that element by its handle and send "
                        "its full content, or leave it out of the operation."
                    )
                for attr in [a for a in inner.attrs if a.name.startswith("mcp:")]:
                    inner.remove_attr(attr.name)
    return nodes


def _one_element(xml: Any) -> Element:
    nodes = [
        n for n in _fragment(xml) if not (isinstance(n, Text) and not n.value.strip())
    ]
    if len(nodes) != 1 or not isinstance(nodes[0], Element):
        raise ContentError(
            "xml must be exactly one element (use one operation per element)"
        )
    return nodes[0]


def _blank(node: Node) -> bool:
    return isinstance(node, Text) and not node.value.strip()


def _pair(old: list[Node], new: list[Node]) -> Optional[list[tuple]]:
    """Old and new content matched node for node (text with text, elements
    with elements of the same name, identical comments), or None. Text-only
    content always pairs; blank text between elements is ignored if that's
    what it takes."""
    old_text = [n for n in old if isinstance(n, Text)]
    if all(isinstance(n, Text) for n in [*old, *new]) and len(old_text) <= 1:
        value = "".join(n.value for n in new)
        if not old_text:
            return [(None, Text(value))] if value else []
        return [(old_text[0], Text(value))]

    def matches(a: list[Node], b: list[Node]) -> bool:
        return len(a) == len(b) and all(
            (isinstance(x, Text) and isinstance(y, Text))
            or (isinstance(x, Element) and isinstance(y, Element) and x.name == y.name)
            or (isinstance(x, Comment) and isinstance(y, Comment) and x.raw == y.raw)
            or (isinstance(x, CData) and isinstance(y, CData) and x.value == y.value)
            for x, y in zip(a, b)
        )

    if matches(old, new):
        return list(zip(old, new))
    if not any(isinstance(n, Text) and n.value.strip() for n in [*old, *new]):
        a = [n for n in old if not _blank(n)]
        b = [n for n in new if not _blank(n)]
        if matches(a, b):
            return list(zip(a, b))
    return None


def _split_words(old: str, new: str) -> tuple[str, str, str, str]:
    """Common prefix, removed middle, added middle, common suffix (by word)."""
    a, b = _TOKENS.findall(old), _TOKENS.findall(new)
    head = 0
    while head < min(len(a), len(b)) and a[head] == b[head]:
        head += 1
    tail = 0
    while tail < min(len(a), len(b)) - head and a[-1 - tail] == b[-1 - tail]:
        tail += 1
    return (
        "".join(a[:head]),
        "".join(a[head : len(a) - tail]),
        "".join(b[head : len(b) - tail]),
        "".join(a[len(a) - tail :]),
    )


class _Editor:
    def __init__(
        self,
        session: DocSession,
        scope: Scope,
        track: bool,
        account: str,
        when: Optional[Callable[[], str]] = None,
        attributes: str = "attribute",
    ):
        self.session = session
        self.scope = scope
        self.track = track
        self.account = account
        self.attributes = attributes
        # Elements this call replaced whole (element_replacement), old -> new
        # and new -> old by id(), so later operations naming the old handle
        # act on the new element and scope checks follow it.
        self._replaced: dict[int, tuple[Element, Element]] = {}
        self._origin: dict[int, tuple[Element, Element]] = {}
        self.note: Optional[str] = None  # for the current operation's result
        # The element last inserted at (target, position), so that several
        # insertions after (or as first child of) one target keep their order.
        self._inserted: dict[tuple[int, str], tuple[Element, Element]] = {}
        self.when = when or (
            lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
        )
        self.plain = PlainMutator()
        self.mutator = TrackingMutator(account) if track else self.plain
        self.resolved: set[str] = set()  # suggestion ids accepted/rejected here
        # Whether the document has any review markup; worked out when first
        # needed. Untracked edits can't add any (new content may not carry it).
        self._review_markup: Optional[bool] = None

    # Scope

    def _scope_elements(self) -> list[tuple[Element, Optional[str]]]:
        """The scope's targets that still exist. Targets someone else changed
        no longer cover anything; if none is left, the scope can't be used."""
        resolved, problem = [], None
        for target in self.scope.targets:
            try:
                resolved.append((self.session.element(target.handle), target.attribute))
            except ContentError as e:
                problem = problem or f"{target.describe()}: {e}"
        if not resolved:
            raise ScopeError(
                f"The scope can't be used ({problem}). Declare a new scope."
            )
        return resolved

    def _lineage(self, element: Element) -> list[Element]:
        """``element`` and the elements it replaced in this call."""
        found = [element]
        entry = self._origin.get(id(element))
        while entry is not None and entry[0] is found[-1]:
            found.append(entry[1])
            entry = self._origin.get(id(entry[1]))
        return found

    def _covers(self, element: Element, attribute: Optional[str] = None) -> bool:
        if self.scope.targets is None:  # open scope: nothing is out of bounds
            return True
        for scoped, scoped_attribute in self._scope_elements():
            for candidate in self._lineage(element):
                if scoped_attribute is None:
                    node: Optional[Node] = candidate
                    while node is not None:
                        if node is scoped:
                            return True
                        node = node.parent
                elif scoped is candidate and scoped_attribute == attribute:
                    return True
        return False

    def _require(
        self, element: Element, attribute: Optional[str] = None, what: str = ""
    ) -> None:
        if not self._covers(element, attribute):
            place = f"@{attribute} on {element.handle}" if attribute else element.handle
            declared = ", ".join(t.describe() for t in self.scope.targets)
            raise ScopeError(
                f"{what or 'This change'} at {place} (<{element.name}>) is outside the "
                f"declared scope ({declared}). Declare a scope that covers it, with a "
                "reason."
            )

    # Guards for untracked edits (the tracking mutator has its own)

    def _not_inside_others(self, node: Node) -> None:
        if self._review_markup is None:
            self._review_markup = any(
                isinstance(n, PI) and n.target.startswith("ezd-review-")
                for n in iter_tree(self.session.doc.root)
            )
        if not self._review_markup:  # nothing to be inside: skip the walk
            return
        rng = wrapping_change(node)
        if rng is not None and rng.user.casefold() != self.account.casefold():
            raise ContentError(
                f"That's inside {rng.describe()}. Ask them to resolve it, or accept or "
                "reject it first."
            )

    def _mine(self, user: str) -> bool:
        return user.casefold() == self.account.casefold()

    def _detachable(self, element: Element) -> None:
        """Refuse removing, moving or replacing an element that review markup
        depends on: half of a comment or change, or someone else's pending
        attribute change (which applies to the element after it)."""
        self._holds_no_others(element)
        for rng in split_markup(element):
            what = "comment" if rng.kind == "comment" else "tracked change"
            raise ContentError(
                f"<{element.name}> {element.handle} holds one end of {rng.user}'s "
                f"{what} ({rng.id}); the other end is outside it. Leave the element "
                "in place and change its content instead."
            )
        for point in attached_points(element):
            if not self._mine(point.user):
                raise ContentError(
                    f"<{element.name}> {element.handle} has {point.user}'s pending "
                    f"change to @{point.params.get('att-name')} ({point.id}); it must "
                    "be resolved first."
                )

    def _holds_no_others(self, element: Element) -> None:
        mine = self.account.casefold()
        for item in [*changes_inside(element), *points_inside(element)]:
            if item.user.casefold() != mine:
                raise ContentError(
                    f"<{element.name}> {element.handle} holds {item.user}'s tracked change "
                    f"({item.id}); resolve it first."
                )
        for node in iter_tree(element):
            rng = as_range(node)
            if (
                rng is not None
                and rng.kind == "comment"
                and rng.user.casefold() != mine
            ):
                raise ContentError(
                    f"<{element.name}> {element.handle} holds {rng.user}'s comment "
                    f"({rng.id}); it would be lost. Leave that part in place."
                )

    # Locating

    def _element(self, op: dict, key: str = "target") -> Element:
        handle = op[key]
        if not isinstance(handle, str):
            raise ContentError(f"{key} must be an element handle such as e12")
        element = self.session.element(handle)
        # An element this call replaced whole: act on its replacement.
        entry = self._replaced.get(id(element))
        while entry is not None and entry[0] is element:
            element = entry[1]
            entry = self._replaced.get(id(element))
        return element

    def _place(self, target: Element, position: Any) -> tuple[Element, Optional[Node]]:
        if position not in POSITIONS:
            raise ContentError(f"position must be one of {', '.join(POSITIONS)}")
        if position in ("before", "after"):
            if target.parent is None:
                raise ContentError(
                    "Nothing can be placed before or after the root element"
                )
            if position == "after":
                return target.parent, target.next
            # Before any attribute changes recorded for the target, which must
            # stay right in front of it.
            points = attached_points(target)
            return target.parent, points[-1].pi if points else target
        if position == "first_child":
            return target, target.children[0] if target.children else None
        return target, None

    def _text_nodes(self, element: Element) -> list[Text]:
        return [n for n in iter_tree(element) if isinstance(n, Text)]

    def _find(
        self, element: Element, needle: Any, every: bool = False
    ) -> list[tuple[Text, int]]:
        if not isinstance(needle, str) or not needle:
            raise ContentError("The text to find must be a non-empty string")
        hits = []
        for node in self._text_nodes(element):
            at = node.value.find(needle)
            while at >= 0:
                hits.append((node, at))
                at = node.value.find(needle, at + len(needle))
        if not hits:
            if needle in text_content(element):
                raise ContentError(
                    f"{needle!r} isn't in the text of {element.handle} as one piece: it "
                    "crosses markup (an inline element or a review marker). Find text "
                    "within one element, or use replace_content."
                )
            raise ContentError(f"{needle!r} isn't in the text of {element.handle}")
        if len(hits) > 1 and not every:
            raise ContentError(
                f"{needle!r} was found {len(hits)} times in {element.handle}; include more "
                "of the surrounding text, target a smaller element, or set all"
            )
        return hits

    # Operations

    def insert_element(self, op: dict) -> dict:
        target = self._element(op)
        self._require(target, what="Inserting")
        position = op["position"]
        parent, before = self._place(target, position)
        # Several insertions after one target (or as its first child) land in
        # the order given: each goes right after the one before it, as
        # Heretto's editor places a batch of insertions (EttoActionTxnBuilder.
        # doInsert), inside our own tracked insertion if it's one.
        key = (id(target), position)
        last = self._inserted.get(key)
        if (
            position in ("after", "first_child")
            and last is not None
            and last[0] is target
            and last[1].parent is parent
        ):
            before = last[1].next
        new = _one_element(op["xml"])
        self.mutator.insert_node(parent, new, before)
        if not self.track:
            self._not_inside_others(new)
        self._inserted[key] = (target, new)
        return {"element": new}

    def replace_element(self, op: dict) -> dict:
        target = self._element(op)
        self._require(target, what="Replacing")
        new = _one_element(op["xml"])
        if target.parent is None:
            if self.track:
                raise ContentError(
                    "Replacing the whole document can't be tracked; replace its content "
                    "instead, or set track_changes off"
                )
            self._holds_no_others(target)
            self.session.doc.root = new
            return {"element": new}
        if not self.track:
            self._not_inside_others(target)
            self._detachable(target)
            self._drop_own_points(target)
        elif new.name == target.name:
            # Tracked in place, as the editor would: attribute and content
            # changes. A second copy of the element could make the document
            # invalid (two titles, say) until the change is resolved. With
            # element_replacement, a change to its attributes replaces it whole.
            return {"element": self._replace_element_tracked(target, new)}
        parent, before = self._place(target, "before")
        self.mutator.insert_node(parent, new, before)
        self.mutator.remove_node(target)
        return {"element": new}

    def _drop_own_points(self, element: Element) -> None:
        for point in attached_points(element):
            self.plain.remove_node(point.pi)

    def replace_content(self, op: dict) -> dict:
        target = self._element(op)
        self._require(target, what="Replacing the content")
        nodes = _fragment(op["xml"])
        if not self.track:
            self._not_inside_others(target)
            self._holds_no_others(target)
            for child in list(target.children):
                self.plain.remove_node(child)
            for node in nodes:
                self.plain.insert_node(target, node)
            return {}
        self._replace_children_tracked(target, nodes)
        return {}

    def _replace_element_tracked(self, target: Element, new: Element) -> Element:
        """Mark ``target`` changed to look like ``new`` (same name). Returns
        the element that now stands for it: ``target``, or with
        element_replacement and changed attributes, ``new`` replacing it."""
        for attr in [*new.attrs, *target.attrs]:
            if attr.name.startswith("xmlns") and new.get(attr.name) != target.get(
                attr.name
            ):
                raise ContentError(
                    f"<{target.name}> {target.handle}: namespace declarations "
                    f"(@{attr.name}) can't be changed"
                )
        if self._replaces_whole(target) and _attributes(target) != _attributes(new):
            return self._replace_whole(target, new)
        for attr in new.attrs:
            if attr.name != "class" and target.get(attr.name) != attr.value:
                self.mutator.set_attribute(target, attr.name, attr.value)
        names = {a.name for a in new.attrs}
        for attr in list(target.attrs):
            if attr.name != "class" and attr.name not in names:
                self.mutator.remove_attribute(target, attr.name)
        children = list(new.children)
        for child in children:
            new.remove(child)
        self._replace_children_tracked(target, children)
        return target

    def _replaces_whole(self, element: Element) -> bool:
        """Whether an attribute change to ``element`` is recorded by replacing
        it whole: element_replacement, unless it's our own new content (which
        is simply changed)."""
        if not (self.track and self.attributes == "element_replacement"):
            return False
        rng = wrapping_change(element)
        return not (rng is not None and rng.is_insert and self._mine(rng.user))

    def _replace_whole(self, target: Element, new: Element) -> Element:
        """Record ``target`` replaced by ``new`` as Heretto's editor records a
        replacement it can accept or reject: the old element marked deleted
        and the new one inserted right after it, as one change with one ID
        (EttoActionTxnBuilder.doRemoveInsertReplace). Accepting it keeps the
        new element; rejecting it, the old one."""
        if target.parent is None:
            raise ContentError(
                "The root element can't be replaced as a tracked change; make "
                "changes to its attributes with track_changes off"
            )
        ranges = [r for n in iter_tree(target) if (r := as_range(n)) is not None]
        for rng in ranges:
            if rng.kind != "comment":
                raise ContentError(
                    f"{rng.describe()} is inside <{target.name}> {target.handle}: "
                    "accepting a replacement would discard it. It must be "
                    "resolved first"
                )
        held = [
            n
            for n in iter_tree(target)
            if (isinstance(n, PI) and as_point(n) is not None)
            or (isinstance(n, Element) and n.name == "draft-comment")
        ]
        if held or attached_points(target):
            raise ContentError(
                f"<{target.name}> {target.handle} holds draft comments or "
                "attribute changes, which a tracked replacement would duplicate. "
                "They must be resolved first"
            )
        if ranges:
            # As Heretto's editor replaces an element: the old one, marked
            # deleted, keeps the Review panel comments; the copy holds none.
            ids = {r.id for r in ranges}
            for node in list(iter_tree(new)):
                if (r := as_range(node)) is not None and r.id in ids or (
                    is_end(node) and node.data.strip() in ids
                ):
                    node.parent.remove(node)
            people = ", ".join(sorted({r.user for r in ranges}))
            self.note = (
                f"Review panel comments by {people} stay on the old "
                f"<{target.name}>, which is marked deleted. If a reviewer accepts "
                "the replacement, the comments lose their place in the text; if "
                "they reject it, the comments stay where they are. Tell the user."
            )
        self.mutator.remove_node(target)
        rng = wrapping_change(target)
        end = rng.end if rng is not None else None
        if end is not None:
            parent, before = end.parent, end.next
        else:
            parent, before = target.parent, target.next
        self.mutator.insert_node(parent, new, before)
        self._replaced[id(target)] = (target, new)
        self._origin[id(new)] = (new, target)
        return new

    def _replace_children_tracked(self, target: Element, nodes: list[Node]) -> None:
        """Mark the element's content replaced by ``nodes``, as precisely as
        possible: matching child elements are compared one by one, and text
        word by word; anything else is marked deleted and inserted whole.
        Review markup already in the element stays where it is."""
        old = [n for n in target.children if not isinstance(n, PI)]
        pairs = _pair(old, nodes)
        if pairs is None:
            first = target.children[0] if target.children else None
            for node in nodes:
                self.mutator.insert_node(target, node, first)
            for child in old:
                if child.parent is target:
                    self.mutator.remove_node(child)
            return
        for before, after in pairs:
            if before is None:
                self.mutator.insert_node(target, after)
            elif isinstance(before, Element):
                self._replace_element_tracked(before, after)
            elif isinstance(before, Text) and before.value != after.value:
                head, removed, added, _ = _split_words(before.value, after.value)
                self._tracked_replace(before, len(head), removed, added)

    def remove_element(self, op: dict) -> dict:
        target = self._element(op)
        if target.parent is None:
            raise ContentError("The root element can't be removed")
        self._require(target, what="Removing")
        if not self.track:
            self._not_inside_others(target)
            self._detachable(target)
            self._drop_own_points(target)
        self.mutator.remove_node(target)
        return {}

    def move_element(self, op: dict) -> dict:
        target = self._element(op)
        destination = self._element(op, "to")
        if target.parent is None:
            raise ContentError("The root element can't be moved")
        self._require(target, what="Moving")
        self._require(destination, what="Moving to")
        node: Optional[Node] = destination
        while node is not None:
            if node is target:
                raise ContentError("An element can't be moved inside itself")
            node = node.parent
        parent, before = self._place(destination, op["position"])
        for rng in split_markup(target):
            what = "comment" if rng.kind == "comment" else "tracked change"
            raise ContentError(
                f"<{target.name}> {target.handle} holds one end of {rng.user}'s "
                f"{what} ({rng.id}); moving it would separate the two ends."
            )
        if self.track:
            self.mutator.move_node(target, parent, before)
            return {}
        self._not_inside_others(target)
        self._detachable(target)
        points = [p.pi for p in reversed(attached_points(target))]
        self.plain.move_node(target, parent, before)
        for pi in points:
            self.plain.move_node(pi, target.parent, target)
        self._not_inside_others(target)
        return {}

    def rename_element(self, op: dict) -> dict:
        target = self._element(op)
        self._require(target, what="Renaming")
        name = _check_name(op["name"], "element")
        if not self.track:
            self._not_inside_others(target)
        self.mutator.rename_element(target, name)
        return {}

    def _insert_text_at(self, node: Text, offset: int, text: str) -> None:
        if not self.track:
            self._not_inside_others(node)
        self.mutator.insert_text(node, offset, text)

    def insert_text(self, op: dict) -> dict:
        target = self._element(op)
        self._require(target, what="Inserting text")
        text = op["text"]
        if not isinstance(text, str) or not text:
            raise ContentError("text must be a non-empty string")
        places = [k for k in ("at", "after", "before") if k in op]
        if len(places) != 1:
            raise ContentError(
                "insert_text needs exactly one of at (start or end), after or before"
            )
        if "at" in op:
            if op["at"] not in ("start", "end"):
                raise ContentError("at must be start or end")
            children = target.children
            edge = (
                (children[0] if op["at"] == "start" else children[-1])
                if children
                else None
            )
            if isinstance(edge, Text):
                self._insert_text_at(
                    edge, 0 if op["at"] == "start" else len(edge.value), text
                )
            else:
                new = Text(text)
                self.mutator.insert_node(
                    target, new, edge if op["at"] == "start" else None
                )
                if not self.track:
                    self._not_inside_others(new)
            return {}
        quote = op.get("after", op.get("before"))
        ((node, at),) = self._find(target, quote)
        self._insert_text_at(node, at + len(quote) if "after" in op else at, text)
        return {}

    def remove_text(self, op: dict) -> dict:
        target = self._element(op)
        self._require(target, what="Removing text")
        ((node, at),) = self._find(target, op["text"])
        if not self.track:
            self._not_inside_others(node)
        self.mutator.remove_text(node, at, len(op["text"]))
        return {}

    def replace_text(self, op: dict) -> dict:
        target = self._element(op)
        self._require(target, what="Replacing text")
        find, replacement = op["find"], op["replace_with"]
        if not isinstance(replacement, str):
            raise ContentError("replace_with must be a string")
        every = op.get("all", False)
        if not isinstance(every, bool):
            raise ContentError("all must be true or false")
        if find == replacement:
            raise ContentError("The replacement is the same as the original text")
        hits = self._find(target, find, every)
        if len(hits) > MAX_REPLACEMENTS:
            raise ContentError(
                f"That would make {len(hits)} replacements; one operation can make at "
                f"most {MAX_REPLACEMENTS}. Target smaller elements."
            )
        head, removed, added, _ = _split_words(find, replacement)
        for node, at in reversed(hits):
            if not self.track:
                self._not_inside_others(node)
                self.plain.remove_text(node, at + len(head), len(removed))
                self.plain.insert_text(node, at + len(head), added)
                continue
            self._tracked_replace(node, at + len(head), removed, added)
        return {"replaced": len(hits)}

    def _tracked_replace(
        self, node: Text, offset: int, removed: str, added: str
    ) -> None:
        """Mark a replacement the way the editor does when typing over a
        selection: the deletion, then the insertion just before it."""
        rng = wrapping_change(node)
        if rng is not None:
            if rng.is_insert and self._mine(rng.user):
                # Our own new text: just change it.
                if added:
                    self.mutator.insert_text(node, offset, added)
                if removed:
                    self.mutator.remove_text(node, offset + len(added), len(removed))
                return
            self.mutator._refuse_inside(rng, "change text")
        if not removed:
            self.mutator.insert_text(node, offset, added)
            return
        if offset > 0:
            node = self.plain.split_text(node, offset)
        self.mutator.remove_text(node, 0, len(removed))
        if not added:
            return
        rng = wrapping_change(node)
        anchor = rng.start if rng is not None else node.next
        self.mutator.insert_node(anchor.parent, Text(added), anchor)

    def set_attribute(self, op: dict) -> dict:
        target = self._element(op)
        name = _check_name(op["name"], "attribute")
        if name == "class" or name.startswith(("xmlns", "mcp:")):
            raise ContentError(f"@{name} is managed by Heretto and can't be set")
        self._require(target, name, what=f"Setting @{name}")
        value = op["value"]
        if not isinstance(value, str):
            raise ContentError("value must be a string")
        if not self.track:
            self._not_inside_others(target)
            self._no_pending_change(target, name)
        elif self._replaces_whole(target):
            if target.get(name) == value:
                return {}
            new = clone(target)
            new.set(name, value)
            return {"element": self._replace_whole(target, new)}
        self.mutator.set_attribute(target, name, value)
        return self._in_own_insertion(target)

    def _no_pending_change(self, element: Element, name: str) -> None:
        for point in attached_points(element):
            if point.params.get("att-name") == name and not self._mine(point.user):
                raise ContentError(
                    f"{point.user} has a pending change to @{name} on "
                    f"{element.handle} ({point.id}); it must be resolved first"
                )

    def remove_attribute(self, op: dict) -> dict:
        target = self._element(op)
        name = _check_name(op["name"], "attribute")
        if name == "class" or name.startswith("xmlns"):
            raise ContentError(f"@{name} is managed by Heretto and can't be removed")
        self._require(target, name, what=f"Removing @{name}")
        if not self.track:
            self._not_inside_others(target)
            self._no_pending_change(target, name)
        elif self._replaces_whole(target):
            if target.get(name) is None:
                return {}
            new = clone(target)
            new.remove_attr(name)
            return {"element": self._replace_whole(target, new)}
        self.mutator.remove_attribute(target, name)
        return self._in_own_insertion(target)

    def _in_own_insertion(self, element: Element) -> dict:
        """After a tracked attribute change to our own new content (made
        directly): report that suggestion as the one the change went into,
        and the element's handle (it may be the replacement of the one named)."""
        rng = wrapping_change(element) if self.track else None
        if rng is None or not (rng.is_insert and self._mine(rng.user)):
            return {}
        self.mutator.touched.add(rng.id)
        return {"element": element}

    # Review actions — always applied directly (a comment or a resolution is
    # not itself a tracked change), independent of track_changes.

    def comment(self, op: dict) -> dict:
        target = self._element(op)
        self._require(target, what="Commenting on")
        text = op["text"]
        if not isinstance(text, str) or not text.strip():
            raise ContentError("The comment text must not be empty")
        comment_id = f"dc-{uuid.uuid4().hex[:12]}"
        element = Element(
            "draft-comment",
            [
                Attr("id", comment_id),
                Attr("author", self.account),
                Attr("time", self.when()),
                Attr("disposition", "open"),
            ],
            [Text(text)],
        )
        places = [k for k in ("after", "before") if k in op]
        if places:
            quote = op.get("after", op.get("before"))
            ((node, at),) = self._find(target, quote)
            self._not_inside_others(node)
            after = split_text(node, at + len(quote) if "after" in op else at)
            node.parent.insert(after.index, element)
        else:
            self._not_inside_others(target)
            target.append(element)
        return {"comment_id": comment_id, "element": element}

    def resolve_comment(self, op: dict) -> dict:
        disposition = op["disposition"]
        if disposition not in DISPOSITIONS:
            raise ContentError(f"disposition must be one of {', '.join(DISPOSITIONS)}")
        if ("target" in op) == ("comment_id" in op):
            raise ContentError("Give exactly one of target or comment_id")
        if "target" in op:
            element = self._element(op)
            if element.name != "draft-comment":
                raise ContentError(
                    f"{op['target']} is <{element.name}>, not a <draft-comment>"
                )
        else:
            matches = [
                e
                for e in iter_tree(self.session.doc.root)
                if isinstance(e, Element)
                and e.name == "draft-comment"
                and e.get("id") == op["comment_id"]
            ]
            if len(matches) != 1:
                raise ContentError(f"No draft comment with id {op['comment_id']!r}")
            element = matches[0]
        self._require(element, what="Resolving this draft comment")
        element.set("disposition", disposition)
        return {"comment_id": element.get("id"), "disposition": disposition}

    def resolve_suggestion(self, op: dict) -> dict:
        action = op["action"]
        if action not in ("accept", "reject"):
            raise ContentError("action must be accept or reject")
        # Every anchor of the suggestion must be inside the scope.
        for node in iter_tree(self.session.doc.root):
            if (
                isinstance(node, PI)
                and node.target.startswith("ezd-review-")
                and node.data.startswith(op["suggestion_id"])
                and node.parent is not None
            ):
                self._require(node.parent, what="Resolving this suggestion")
        resolve(self.session.doc.root, op["suggestion_id"], action == "accept")
        self.resolved.add(op["suggestion_id"])
        return {"suggestion_id": op["suggestion_id"], "action": action}


def _validate(op: Any, number: int) -> dict:
    if not isinstance(op, dict):
        raise ContentError(f"Operation {number} must be an object")
    name = op.get("op")
    if name not in OPERATIONS:
        raise ContentError(
            f"Unknown operation {name!r} (operation {number}); use one of "
            f"{', '.join(OPERATIONS)}"
        )
    required, optional = OPERATIONS[name]
    missing = [k for k in required if k not in op]
    if missing:
        raise ContentError(f"{name} (operation {number}) needs {', '.join(missing)}")
    extra = sorted(set(op) - {"op", *required, *optional})
    if extra:
        raise ContentError(
            f"{name} (operation {number}) doesn't take {', '.join(extra)}"
        )
    return op


MAX_OPERATIONS = 50
ATTRIBUTE_NOTE = (
    "Heretto's editor shows tracked attribute changes but can't accept or reject "
    "them: reviewers would have to resolve them with resolve_suggestion. For a "
    "change reviewers can accept or reject in the editor, set track_attributes_as "
    "to element_replacement (the element is marked deleted and its changed copy "
    "inserted); otherwise make attribute changes without track_changes and "
    "explain them in the reason."
)


def _attributes(element: Element) -> dict[str, str]:
    """An element's attributes, without @class (which Heretto manages)."""
    return {a.name: a.value for a in element.attrs if a.name != "class"}


def apply_operations(
    session: DocSession,
    scope: Scope,
    operations: list,
    track: bool,
    account: str,
    clock: Optional[Callable[[], int]] = None,
    when: Optional[Callable[[], str]] = None,
    attributes: str = "attribute",
) -> tuple[DocSession, list[dict]]:
    """Apply ``operations`` to a copy of ``session``; returns the edited copy
    and a result per operation. Raises (applying nothing) on any problem.
    ``attributes`` (ATTRIBUTE_MODES) is how tracked attribute changes are
    recorded."""
    if not isinstance(operations, list) or not operations:
        raise ContentError("operations must be a non-empty list")
    if len(operations) > MAX_OPERATIONS:
        raise ContentError(f"At most {MAX_OPERATIONS} operations per call")
    if attributes not in ATTRIBUTE_MODES:
        raise ContentError(
            f"track_attributes_as must be one of {', '.join(ATTRIBUTE_MODES)}"
        )
    if attributes != "attribute" and not track:
        raise ContentError(
            "track_attributes_as applies only with track_changes; untracked "
            "attribute changes are made directly"
        )
    ops = [_validate(op, n) for n, op in enumerate(operations, 1)]
    edited = session.copy()
    editor = _Editor(edited, scope, track, account, when=when, attributes=attributes)
    if clock is not None and track:
        editor.mutator.clock = clock
    results = []
    for number, op in enumerate(ops, 1):
        before = set(change_ids(edited.doc.root))
        if track:
            editor.mutator.new_transaction()
        try:
            detail = getattr(editor, op["op"])(op)
        except ContentError as e:
            prefix = f"Operation {number} ({op['op']}"
            prefix += (
                f" on {op['target']})" if isinstance(op.get("target"), str) else ")"
            )
            raise type(e)(f"{prefix}: {e}") from None
        for element in iter_tree(edited.doc.root):
            if isinstance(element, Element):
                merge_text(element)
        edited._assign()
        result = {"op": op["op"]}
        if isinstance(op.get("target"), str):
            result["target"] = op["target"]
        new_element = detail.pop("element", None)
        if new_element is not None:
            result["handle"] = new_element.handle
        result.update(detail)
        if editor.note:
            result["note"], editor.note = editor.note, None
        if track and op["op"] not in REVIEW_OPS:
            # New changes, and our own existing ones the edit joined (adjacent
            # changes of a kind merge, as in the editor).
            touched = editor.mutator.touched
            result["suggestion_ids"] = [
                i
                for i in change_ids(edited.doc.root)
                if i not in before or i in touched
            ]
            points = {p.id for p in points_inside(edited.doc.root)}
            if points & set(result["suggestion_ids"]):
                result["note"] = ATTRIBUTE_NOTE
        results.append(result)
    if _depth(edited.doc.root) > MAX_DEPTH:
        raise ContentError(
            f"The result would be nested too deeply (more than {MAX_DEPTH} levels), "
            "and couldn't be read again"
        )
    return edited, results


def _depth(root: Element) -> int:
    deepest, stack = 0, [(root, 1)]
    while stack:
        node, level = stack.pop()
        deepest = max(deepest, level)
        stack.extend(
            (child, level + 1) for child in node.children if isinstance(child, Element)
        )
    return deepest


# Precise edits named by text: suggestions and draft comments

DISPOSITIONS = ("open", "accepted", "rejected", "completed", "deferred", "duplicate")


def _locate_once(
    root: Element, find: Any, commenting: bool = False, whole: bool = True
) -> tuple[Text, int]:
    """The one place ``find`` occurs in the document's text, within a single
    text node and outside tracked changes."""
    if not isinstance(find, str) or not find.strip():
        raise ContentError("The text to find must not be empty")
    hits, changes = [], []
    for node in iter_tree(root):
        if not isinstance(node, Text):
            continue
        at = node.value.find(find)
        while at >= 0:
            change = wrapping_change(node)
            if change is not None:
                changes.append(change)
            else:
                hits.append((node, at))
            at = node.value.find(find, at + 1)
    if len(hits) == 1:
        return hits[0]
    if hits:
        hint = ", or give within (the handle of the element)" if commenting else ""
        raise ContentError(
            f"{find!r} was found {len(hits)} times; include more surrounding text"
            f"{hint} so it matches exactly once"
        )
    if changes and commenting:
        # Heretto's editor refuses a comment that starts or ends inside a
        # suggestion; people comment on one by replying to its card.
        raise ContentError(
            f"{find!r} is inside a suggestion, {changes[0].describe()}. Heretto "
            "doesn't allow a comment inside a suggestion: to comment on it, reply "
            f"to the suggestion with reply_to_comment, comment_id {changes[0].id}. "
            "Or anchor the comment on text outside the suggestion"
        )
    if changes:
        raise ContentError(
            f"{find!r} is inside an existing tracked change (review anchor); it "
            "can't be changed again until that one is accepted or rejected"
        )
    where = "the document's" if whole else f"<{root.name}> {root.handle}'s"
    raise ContentError(
        f"{find!r} isn't in {where} text. Match the text exactly, within "
        "one element and without markup"
    )


def suggest(
    session: DocSession,
    find: str,
    replace_with: str,
    account: str,
    clock: Optional[Callable[[], int]] = None,
) -> tuple[DocSession, dict]:
    """Mark replacing ``find`` with ``replace_with`` as a tracked change,
    covering only the words that differ."""
    if not isinstance(replace_with, str):
        raise ContentError("replace_with must be a string")
    if find == replace_with:
        raise ContentError("The replacement is the same as the original text")
    edited = session.copy()
    node, at = _locate_once(edited.doc.root, find)
    root = edited.doc.root
    editor = _Editor(
        edited, Scope("suggestion", "", "", [Target(root.handle)]), True, account
    )
    if clock is not None:
        editor.mutator.clock = clock
    before = set(change_ids(root))
    head, removed, added, _ = _split_words(find, replace_with)
    editor._tracked_replace(node, at + len(head), removed, added)
    for element in iter_tree(edited.doc.root):
        if isinstance(element, Element):
            merge_text(element)
    edited._assign()
    touched = editor.mutator.touched
    ids = [i for i in change_ids(edited.doc.root) if i not in before or i in touched]
    return edited, {
        "suggestion_id": ids[0] if ids else None,
        "deleted": removed,
        "inserted": added,
    }


def add_draft_comment(
    session: DocSession,
    find: str,
    comment: str,
    author: str,
    when: str,
    comment_id: str,
) -> DocSession:
    """Insert a DITA draft comment right after ``find``."""
    if not isinstance(comment, str) or not comment.strip():
        raise ContentError("The comment must not be empty")
    edited = session.copy()
    node, at = _locate_once(edited.doc.root, find, commenting=True)
    after = split_text(node, at + len(find))
    element = Element(
        "draft-comment",
        [
            Attr("id", comment_id),
            Attr("author", author),
            Attr("time", when),
            Attr("disposition", "open"),
        ],
        [Text(comment)],
    )
    node.parent.insert(after.index, element)
    merge_text(node.parent)
    edited._assign()
    return edited


def anchor_comment(
    session: DocSession,
    find: str,
    comment_id: str,
    author: str,
    millis: int,
    within: Optional[str] = None,
) -> DocSession:
    """Mark ``find`` as the text a Review panel comment is about: where it
    occurs once in the document, or in the element ``within`` names."""
    edited = session.copy()
    root = edited.doc.root if within is None else edited.element(within)
    node, at = _locate_once(root, find, commenting=True, whole=within is None)
    parent = node.parent
    middle = split_text(node, at) if at else node
    after = split_text(middle, len(find))
    parent.insert(middle.index, PI(START, f"{comment_id}:comment:{author}:{millis}"))
    parent.insert(after.index, PI(END, comment_id))
    merge_text(parent)
    edited._assign()
    return edited


def unanchor_comment(session: DocSession, comment_id: str) -> DocSession:
    """Remove a Review panel comment's anchor, changing nothing else, as
    Heretto's editor does when the comment is archived (CommentArchiver): its
    start and end markers go, untracked, and the text either side joins."""
    edited = session.copy()
    starts = [
        r.start
        for node in iter_tree(edited.doc.root)
        if (r := as_range(node)) is not None
        and r.id == comment_id
        and r.kind == "comment"
    ]
    if not starts:
        raise ContentError(f"No comment anchor with id {comment_id!r}")
    for start in starts:
        end = as_range(start).end
        for marker in (end, start):
            if marker is not None and marker.parent is not None:
                parent = marker.parent
                parent.remove(marker)
                merge_text(parent)
    edited._assign()
    return edited


def relabel_change(session: DocSession, change_id: str, new_id: str) -> DocSession:
    """Give one tracked change a new ID, changing nothing else: every start,
    end and attribute-change marker carrying it. Its Review panel card in
    Heretto's store must have the same ID, and the store chooses card IDs."""
    edited = session.copy()
    found = False
    for node in iter_tree(edited.doc.root):
        marker = as_range(node) or as_point(node)
        if marker is not None and marker.id == change_id and marker.kind != "comment":
            node.set_data(new_id + node.data.strip()[len(change_id) :])
            found = True
        elif is_end(node) and node.data.strip() == change_id:
            node.set_data(new_id)
    if not found:
        raise ContentError(f"No suggestion with id {change_id!r}")
    edited._assign()
    return edited


def relabel_changes(session: DocSession, new_ids: dict[str, str]) -> DocSession:
    """relabel_change for several changes at once (old ID -> new ID)."""
    edited = session
    for change_id, new_id in new_ids.items():
        edited = relabel_change(edited, change_id, new_id)
    return edited


# A suggestion's Review panel card, as Heretto's editor writes it
# (SurroundingReviewMarkup / PointReviewMarkup.getTrackedChangeLabel and
# getChangeAsFriendlyText; TrackedChangeMutationEvent's default label).
CARD_LABELS = {
    "ct-ins": "Add:",
    "ct-del": "Delete:",
    "ct-move-from": "Change Placeholder",
    "ct-move-to": "Change Placeholder",
    "ct-att-ins": "Add Attribute",
    "ct-att-del": "Remove Attribute:",
    "ct-att-update": "Change Attribute:",
}
# ReviewParam's order, by which the editor lists an attribute change's values.
_PARAM_ORDER = ("att-name", "att-value", "prev-value")


def _node_name(node: Node) -> str:
    if isinstance(node, Element):
        return node.name
    if isinstance(node, PI):
        return node.target
    return "#comment"


def _friendly_text(start: PI, change_id: str) -> str:
    """The editor's excerpt of a range: its text, with each element it enters
    shown as <name> and each it leaves as </name> (an empty element is just
    <name>), walking forward from the start marker to the end marker."""
    out: list[str] = []
    last: list[Optional[Node]] = [None]

    def enter(node: Node) -> None:
        if isinstance(node, (Text, CData)):
            out.append(node.value)
        else:
            out.append(f"<{_node_name(node)}>")
        last[0] = node

    def leave(node: Node) -> None:
        if not isinstance(node, (Text, CData)) and last[0] is not node:
            out.append(f"</{_node_name(node)}>")

    def visit(node: Node) -> bool:
        if is_end(node) and node.data.strip() == change_id:
            return True
        enter(node)
        if isinstance(node, Element):
            for child in list(node.children):
                if visit(child):
                    return True
        leave(node)
        return False

    current: Node = start
    while True:
        following = current.next
        while following is None:
            current = current.parent
            if current is None:
                return "".join(out)
            leave(current)
            following = current.next
        if visit(following):
            return "".join(out)
        current = following


def _ancestors(node: Node) -> list[Node]:
    found = []
    parent = node.parent
    while parent is not None:
        found.append(parent)
        parent = parent.parent
    return found[::-1]


def own_changes(root: Element, account: str) -> dict[str, tuple]:
    """``account``'s tracked changes under ``root``, by ID, each with what it
    covers, so an edit's new and changed suggestions can be told apart."""
    found: dict[str, list] = {}
    for node in iter_tree(root):
        rng, point = as_range(node), as_point(node)
        change = rng or point
        if change is None or change.kind == "comment":
            continue
        if change.user.casefold() != account.casefold():
            continue
        what = (
            _friendly_text(rng.start, rng.id)
            if rng is not None
            else tuple(sorted(point.params.items()))
        )
        found.setdefault(change.id, []).append((change.kind, what))
    return {i: tuple(parts) for i, parts in found.items()}


def card_text(root: Element, change_id: str) -> tuple[str, str]:
    """The label and excerpt Heretto's editor gives a suggestion's Review
    panel card. A replacement's card is for its insertion."""
    ranges, point = [], None
    for node in iter_tree(root):
        rng = as_range(node)
        if rng is not None and rng.id == change_id and rng.kind != "comment":
            ranges.append(rng)
        found = as_point(node)
        if found is not None and found.id == change_id:
            point = found
    if point is not None:
        order = {name: n for n, name in enumerate(_PARAM_ORDER)}
        params = sorted(
            point.params.items(), key=lambda kv: order.get(kv[0], len(order))
        )
        values = ",".join(f"{k}='{v}'" for k, v in params)
        return CARD_LABELS.get(point.kind, "Change Placeholder"), f"[{values}]"
    if not ranges:
        raise ContentError(f"No suggestion with id {change_id!r}")
    rng = next((r for r in ranges if r.kind in ("ct-ins", "ct-move-to")), ranges[0])
    label = CARD_LABELS.get(rng.kind, "Change Placeholder")
    if rng.kind == "ct-split":
        label = f"Split {_node_name(rng.start.parent)}"
        end = rng.end
        if end is not None:
            for mine, theirs in zip(_ancestors(rng.start), _ancestors(end)):
                if mine is not theirs:
                    label = f"Split {_node_name(mine)}"
                    break
    return label, _friendly_text(rng.start, change_id)


def set_disposition(
    session: DocSession, comment_id: str, disposition: str
) -> DocSession:
    """Set a draft comment's disposition, changing nothing else."""
    if disposition not in DISPOSITIONS:
        raise ContentError(f"disposition must be one of {', '.join(DISPOSITIONS)}")
    edited = session.copy()
    matches = [
        e
        for e in iter_tree(edited.doc.root)
        if isinstance(e, Element)
        and e.name == "draft-comment"
        and e.get("id") == comment_id
    ]
    if len(matches) != 1:
        raise ContentError(f"No draft comment with id {comment_id!r}")
    matches[0].set("disposition", disposition)
    return edited
