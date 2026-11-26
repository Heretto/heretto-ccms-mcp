"""Atomic edits, with or without tracked changes, as Heretto's editor makes them.

``PlainMutator`` applies the editor's atomic operations (insert, remove and
move a node, insert and remove text, set and remove an attribute, rename an
element) to an ``xmltree``. ``TrackingMutator`` takes the same calls and
records them as tracked changes instead, the way the editor's change-tracking
layer does: it wraps them in Heretto's review markup using ordinary
operations, so tracked and untracked edits share one vocabulary.

The tracking rules follow the editor's, including how adjacent changes by the
same person merge. Where the editor's behaviour is a known bug, the edit is
refused or done the safe way instead:

- edits inside another person's tracked change are refused (the editor
  refuses most of these too), as is anything inside a deletion;
- deleting next to another person's deletion doesn't join it;
- elements holding another person's changes can't be deleted, and elements
  holding any tracked change can't be moved; resolve those first;
- adjacent changes merge only when they are the same type (the editor also
  merges, for example, a deletion into a "moved from");
- attribute values Heretto's markup can't hold (with , = or ?>) are refused;
- renames are refused, because Heretto doesn't track them.

``resolve`` accepts or rejects one change by its ID, like the editor's
Accept and Reject. Rejecting a split keeps content that was added between the
two parts (the editor drops it), and a deletion spanning elements is left for
the editor.
"""

from __future__ import annotations

import itertools
import time
import uuid
from dataclasses import dataclass
from typing import Callable, Iterator, Optional

from .content import ContentError
from .xmltree import (
    PI,
    Element,
    Node,
    Text,
    clone,
    delete_text,
    following_nodes,
    insert_text,
    iter_tree,
    preceding_nodes,
    split_text,
    text_content,
)

START = "ezd-review-start"
END = "ezd-review-end"
CHANGE = "ezd-review-change"
INSERTS = ("ct-ins", "ct-move-to", "ct-split")
DELETES = ("ct-del", "ct-move-from")
TRACKED = INSERTS + DELETES
ATTRIBUTE_TYPES = ("ct-att-ins", "ct-att-del", "ct-att-update")
# Inline formatting that is removed once accepting a deletion empties it.
INLINE = {"b", "i", "u", "sup", "sub", "tt", "line-through", "overline", "ph"}


class TrackingError(ContentError):
    """An edit that can't be made (or tracked) safely."""


@dataclass
class Range:
    start: PI
    id: str
    kind: str
    user: str
    millis: int

    @property
    def end(self) -> Optional[PI]:
        for node in following_nodes(self.start):
            if is_end(node) and node.data.strip() == self.id:
                return node
        return None

    @property
    def is_insert(self) -> bool:
        return self.kind in INSERTS

    @property
    def is_delete(self) -> bool:
        return self.kind in DELETES

    @property
    def split_wrapped(self) -> bool:
        end = self.end
        return end is None or end.parent is not self.start.parent

    def describe(self) -> str:
        what = "deletion" if self.is_delete else "insertion"
        return f"{self.user}'s {what} ({self.id})"


@dataclass
class Point:
    pi: PI
    id: str
    kind: str
    user: str
    millis: int
    params: dict


def is_start(node: Node) -> bool:
    return isinstance(node, PI) and node.target == START


def is_end(node: Node) -> bool:
    return isinstance(node, PI) and node.target == END


def is_point(node: Node) -> bool:
    return isinstance(node, PI) and node.target == CHANGE


def as_range(node: Node) -> Optional[Range]:
    if not is_start(node):
        return None
    parts = node.data.strip().split(":")
    if len(parts) < 3:
        return None
    millis = parts[3] if len(parts) == 4 else ""
    return Range(
        node, parts[0], parts[1], parts[2], int(millis) if millis.isdigit() else 0
    )


def as_point(node: Node) -> Optional[Point]:
    if not is_point(node):
        return None
    parts = node.data.strip().split(":", 4)
    if len(parts) < 5:
        return None
    params = {}
    inner = parts[4].strip()[1:-1]
    for pair in filter(None, inner.split(",")):
        key, _, value = pair.partition("=")
        params[key] = value[1 : value.rfind("'")] if value.startswith("'") else value
    millis = int(parts[3]) if parts[3].isdigit() else 0
    return Point(node, parts[0], parts[1], parts[2], millis, params)


def _comment_ids(node: Node) -> set[str]:
    root = node
    while root.parent is not None:
        root = root.parent
    return {
        r.id
        for n in iter_tree(root)
        if (r := as_range(n)) is not None and r.kind == "comment"
    }


def wrapping_change(node: Node) -> Optional[Range]:
    """The tracked change (not a comment) that contains ``node``, if any.

    Ranges never nest, so this is the nearest tracked start before the node
    with no tracked end in between. Comments, attribute changes and other
    processing instructions are skipped (the editor stops at them)."""
    comments = None
    for candidate in itertools.chain((node,), preceding_nodes(node)):
        if not isinstance(candidate, PI):
            continue
        found = as_range(candidate)
        if found is not None:
            if found.kind == "comment":
                continue
            return found if found.end is not None else None
        if is_end(candidate):
            if comments is None:
                comments = _comment_ids(node)
            if candidate.data.strip() in comments:
                continue
            return None
    return None


def changes_inside(node: Node) -> list[Range]:
    """Tracked changes (not comments) starting inside ``node``."""
    return [
        r
        for n in iter_tree(node)
        if n is not node and (r := as_range(n)) is not None and r.kind != "comment"
    ]


def points_inside(node: Node) -> list[Point]:
    """Attribute changes inside ``node``."""
    return [p for n in iter_tree(node) if (p := as_point(n)) is not None]


def attached_points(element: Element) -> list[Point]:
    """Attribute changes recorded for ``element``: the markers right before
    it (an attribute change applies to the element that follows it)."""
    points = []
    node = element.previous
    while isinstance(node, PI):
        point = as_point(node)
        if point is not None:
            points.append(point)
        node = node.previous
    return points


def split_markup(element: Element) -> list[Range]:
    """Comments and tracked changes with one end inside ``element`` and the
    other outside it."""
    starts = {r.id: r for n in iter_tree(element) if (r := as_range(n)) is not None}
    ends = {n.data.strip() for n in iter_tree(element) if is_end(n)}
    found = [r for id_, r in starts.items() if id_ not in ends]
    missing = ends - starts.keys()
    if missing:
        root = element
        while root.parent is not None:
            root = root.parent
        found += [
            r
            for n in iter_tree(root)
            if (r := as_range(n)) is not None and r.id in missing
        ]
    return found


def wrapped_nodes(rng: Range) -> list[Node]:
    """Nodes between a change's start and end, except empty text."""
    end = rng.end
    nodes = []
    for node in _walk_from(rng.start):
        if node is end:
            break
        if node is not rng.start and not (isinstance(node, Text) and not node.value):
            nodes.append(node)
    return nodes


def _walk_from(start: Node) -> Iterator[Node]:
    """``start`` and every node after it in document order, entering
    elements (but never re-entering ancestors)."""
    yield from iter_tree(start)
    yield from following_nodes(start)


def change_ids(root: Node) -> list[str]:
    """IDs of the tracked changes in ``root``, in document order."""
    ids = []
    for node in iter_tree(root):
        found = as_range(node) or as_point(node)
        if found is not None and found.kind != "comment" and found.id not in ids:
            ids.append(found.id)
    return ids


class PlainMutator:
    """The editor's atomic operations, applied directly."""

    def insert_node(
        self, parent: Element, node: Node, before: Optional[Node] = None
    ) -> Node:
        index = len(parent.children) if before is None else before.index
        return parent.insert(index, node)

    def remove_node(self, node: Node) -> None:
        node.parent.remove(node)

    def move_node(
        self, node: Node, parent: Element, before: Optional[Node] = None
    ) -> Node:
        if before is node:
            return node
        node.parent.remove(node)
        return self.insert_node(parent, node, before)

    def split_text(self, node: Text, offset: int) -> Text:
        return split_text(node, offset)

    def insert_text(self, node: Text, offset: int, text: str) -> Text:
        insert_text(node, offset, text)
        return node

    def remove_text(self, node: Text, offset: int, length: int) -> Text:
        delete_text(node, offset, length)
        return node

    def set_attribute(self, element: Element, name: str, value: str) -> None:
        element.set(name, value)

    def remove_attribute(self, element: Element, name: str) -> None:
        element.remove_attr(name)

    def rename_element(self, element: Element, name: str) -> None:
        element.rename(name)

    def update_value(self, node: Node, value: str) -> None:
        if isinstance(node, PI):
            node.set_data(value)
        elif isinstance(node, Text):
            node.set_value(value)
        else:
            raise TrackingError("Only text and processing instructions have values")


def _start_pi(id_: str, user: str, kind: str, millis: int) -> PI:
    return PI(START, f"{id_}:{kind}:{user}:{millis}")


def _end_pi(id_: str) -> PI:
    return PI(END, id_)


def _point_pi(kind: str, user: str, millis: int, params: list[tuple[str, str]]) -> PI:
    values = ",".join(f"{k}='{v}'" for k, v in params)
    return PI(CHANGE, f"{uuid.uuid4()}:{kind}:{user}:{millis}:[{values}]")


def _storable(name: str, value: str) -> None:
    """Heretto's attribute-change markup can't escape these characters."""
    if any(bad in value for bad in (",", "=", "'", "?>")) or "'" in name:
        raise TrackingError(
            f"The change to @{name} can't be tracked: Heretto's review markup can't "
            "hold a value containing ', = or ?>. Make it with track_changes off, and "
            "explain it in the reason."
        )


class TrackingMutator:
    """The same operations, recorded as tracked changes by ``user``.

    One ID is used for every change in a transaction (so a replacement's
    insertion and deletion, or a move's two halves, resolve together); call
    ``new_transaction`` between independent changes."""

    def __init__(
        self, user: str, clock: Optional[Callable[[], int]] = None, plain=None
    ):
        self.user = user
        self.clock = clock or (lambda: int(time.time() * 1000))
        self.plain = plain or PlainMutator()
        self.id = str(uuid.uuid4())
        self.removed_ids: set[str] = set()
        # Our own changes this transaction added to or joined, so an edit
        # merged into an existing change can say which one it went into.
        self.touched: set[str] = set()

    def new_transaction(self) -> str:
        self.id = str(uuid.uuid4())
        self.touched = set()
        return self.id

    # Helpers

    def _mine(self, user: str) -> bool:
        return user.casefold() == self.user.casefold()

    def _refuse_inside(self, rng: Range, action: str) -> None:
        if not self._mine(rng.user):
            raise TrackingError(
                f"Can't {action} inside {rng.describe()}. Ask them to resolve it, "
                "or accept or reject it first."
            )
        if rng.is_delete:
            raise TrackingError(
                f"Can't {action} inside text that is already deleted ({rng.id}); "
                "reject that deletion first."
            )

    def _touch(self, rng: Range) -> None:
        """Refresh the timestamp on one of our own changes."""
        self.touched.add(rng.id)
        self.plain.update_value(
            rng.start, f"{rng.id}:{rng.kind}:{rng.user}:{self.clock()}"
        )

    def _start_of(self, end: PI) -> Optional[Range]:
        id_ = end.data.strip()
        for node in preceding_nodes(end):
            found = as_range(node)
            if found is not None and found.id == id_:
                return found
        return None

    def _clear_own_points(self, node: Node) -> None:
        for point in points_inside(node):
            if self._mine(point.user):
                self.plain.remove_node(point.pi)

    def _remove_whole(self, rng: Range) -> None:
        """Remove a change and everything it fully contains."""
        end = rng.end
        if end is None:
            self.plain.remove_node(rng.start)
            return
        doomed = []
        node: Optional[Node] = rng.start
        while node is not None and node is not end:
            if _contains(node, end):
                node = node.children[0]
                continue
            doomed.append(node)
            node = _next_skipping_children(node)
        for node in reversed(doomed):
            if node.parent is not None:
                self.plain.remove_node(node)
        self.plain.remove_node(end)
        self.removed_ids.add(rng.id)

    def _wrap(self, node: Node, kind: str) -> str:
        """Mark ``node`` as a change of ``kind``, joining an adjacent change of
        the same type by the same person."""
        self._clear_own_points(node)
        previous, following = node.previous, node.next
        if previous is not None and is_end(previous):
            rng = self._start_of(previous)
            if rng and self._joinable(rng, kind):
                self.plain.move_node(previous, node.parent, node.next)
                before = node.previous
                if isinstance(node, Text) and isinstance(before, Text):
                    self.plain.insert_text(node, 0, before.value)
                    self.plain.remove_node(before)
                self.touched.add(rng.id)
                return rng.id
        elif following is not None and is_start(following):
            rng = as_range(following)
            if rng and self._joinable(rng, kind):
                self.plain.move_node(following, node.parent, node)
                self.touched.add(rng.id)
                return rng.id
        parent = node.parent
        self.plain.insert_node(
            parent, _start_pi(self.id, self.user, kind, self.clock()), node
        )
        self.plain.insert_node(parent, _end_pi(self.id), node.next)
        self.touched.add(self.id)
        return self.id

    def _joinable(self, rng: Range, kind: str) -> bool:
        return rng.kind == kind and self._mine(rng.user) and not rng.split_wrapped

    def _inserted(self, node: Node, kind: str) -> None:
        rng = wrapping_change(node)
        if rng is None:
            self._wrap(node, kind)
        elif rng.is_insert and self._mine(rng.user):
            self._touch(rng)
        else:
            self.plain.remove_node(node)
            self._refuse_inside(rng, "insert")

    # Operations

    def insert_node(
        self, parent: Element, node: Node, before: Optional[Node] = None
    ) -> Node:
        if changes_inside(node) or points_inside(node):
            raise TrackingError("New content can't contain review markup")
        self.plain.insert_node(parent, node, before)
        self._inserted(node, "ct-ins")
        return node

    def _no_attached_points(self, element: Element, action: str) -> None:
        for point in attached_points(element):
            raise TrackingError(
                f"This element has {point.user}'s pending change to "
                f"@{point.params.get('att-name')} ({point.id}); accept or reject it "
                f"before {action} the element"
            )

    def remove_node(self, node: Node) -> None:
        if isinstance(node, Element) and node.parent is not None:
            rng = wrapping_change(node)
            if rng is None or not (rng.is_insert and self._mine(rng.user)):
                self._no_attached_points(node, "deleting")
        if isinstance(node, Text) and not node.value:
            self.plain.remove_node(node)
            return
        rng = wrapping_change(node)
        if rng is not None:
            if rng.start is node:
                self.plain.remove_node(node)
                return
            self._refuse_inside(rng, "delete")
            if rng.kind == "ct-split":
                return
            self.plain.remove_node(node)
            if not wrapped_nodes(rng):
                end = rng.end
                if end is not None:
                    self.plain.remove_node(end)
                self.plain.remove_node(rng.start)
                self.removed_ids.add(rng.id)
            return
        inside = changes_inside(node)
        others = [r for r in inside if not self._mine(r.user)]
        others += [p for p in points_inside(node) if not self._mine(p.user)]
        if others:
            who = others[0]
            raise TrackingError(
                f"Can't delete this element: it holds {who.user}'s tracked change "
                f"({who.id}). Ask them to resolve it, or accept or reject it first."
            )
        for rng in inside:
            if rng.is_delete:
                end = rng.end
                if end is not None:
                    self.plain.remove_node(end)
                self.plain.remove_node(rng.start)
                self.removed_ids.add(rng.id)
            else:
                self._remove_whole(rng)
        if not inside:
            following = node.next
            rng = as_range(following) if following is not None else None
            if rng and rng.kind == "ct-del" and self._mine(rng.user):
                self.plain.move_node(node, following.parent, following.next)
                self.touched.add(rng.id)
                return
        self._wrap(node, "ct-del")

    def move_node(
        self, node: Node, parent: Element, before: Optional[Node] = None
    ) -> Node:
        if isinstance(node, PI):
            raise TrackingError("Review markup can't be moved")
        if changes_inside(node) or points_inside(node):
            raise TrackingError(
                "This element holds tracked changes; accept or reject them before "
                "moving it"
            )
        if any(is_start(n) or is_end(n) for n in iter_tree(node)):
            raise TrackingError(
                "This element holds a comment's markers; a tracked move would lose "
                "them if rejected. Move it with track_changes off."
            )
        if isinstance(node, Element):
            self._no_attached_points(node, "moving")
        if node.parent is parent and (before is node or before is node.next):
            return node
        rng = wrapping_change(node)
        if rng is None:
            old_parent, old_next = node.parent, node.next
            copy = clone(node)
            for pi in [n for n in iter_tree(copy) if is_start(n) or is_end(n)]:
                pi.parent.remove(pi)  # comment anchors stay with the moved original
            self.plain.move_node(node, parent, before)
            self._inserted(node, "ct-move-to")
            self.plain.insert_node(old_parent, copy, old_next)
            self._inserted(copy, "ct-move-from")
            return node
        self._refuse_inside(rng, "move")
        if rng.split_wrapped:
            raise TrackingError(
                "This element comes from an unaccepted split; accept or reject the "
                "split before moving it"
            )
        self.plain.move_node(node, parent, before)
        if not wrapped_nodes(rng):
            end = rng.end
            if end is not None:
                self.plain.remove_node(end)
            self.plain.remove_node(rng.start)
            self.removed_ids.add(rng.id)
        self._inserted(node, "ct-move-to" if rng.kind == "ct-move-to" else "ct-ins")
        return node

    def insert_text(self, node: Text, offset: int, text: str) -> Text:
        rng = wrapping_change(node)
        if rng is not None:
            self._refuse_inside(rng, "insert text")
            self._touch(rng)
            return self.plain.insert_text(node, offset, text)
        new = Text(text)
        if 0 < offset < len(node.value):
            second = self.plain.split_text(node, offset)
            self.plain.insert_node(node.parent, new, second)
        elif offset == 0:
            self.plain.insert_node(node.parent, new, node)
        else:
            self.plain.insert_node(node.parent, new, node.next)
        self._wrap(new, "ct-ins")
        return new

    def remove_text(self, node: Text, offset: int, length: int) -> Text:
        if length < 1:
            return node
        rng = wrapping_change(node)
        if rng is not None and (rng.is_delete or not self._mine(rng.user)):
            self._refuse_inside(rng, "delete text")
        following = node.next
        joined = as_range(following) if following is not None else None
        if (
            offset + length == len(node.value)
            and joined is not None
            and joined.kind == "ct-del"
            and self._mine(joined.user)
        ):
            self.touched.add(joined.id)
            removed = following.next
            if isinstance(removed, Text):
                self.plain.insert_text(removed, 0, node.value[offset:])
                self.plain.remove_text(node, offset, length)
            else:
                tail = self.plain.split_text(node, offset)
                self.plain.move_node(tail, tail.parent, removed)
            return node
        if rng is not None:
            if rng.is_insert:
                self.plain.remove_text(node, offset, length)
                if not wrapped_nodes(rng):
                    self._drop_empty(rng)
            else:
                self._touch(rng)
            return node
        if offset == 0:
            rest = self.plain.split_text(node, length)
            self._wrap(node, "ct-del")
            if not rest.value:
                self.plain.remove_node(rest)
            return node
        middle = self.plain.split_text(node, offset)
        if length < len(middle.value):
            self.plain.split_text(middle, length)
        self._wrap(middle, "ct-del")
        return node

    def _drop_empty(self, rng: Range) -> None:
        """Remove an insertion that no longer holds anything, joining the text
        on either side."""
        end = rng.end
        before, after = rng.start.previous, end.next if end is not None else None
        if end is not None:
            self.plain.remove_node(end)
        self.plain.remove_node(rng.start)
        self.removed_ids.add(rng.id)
        if isinstance(before, Text) and isinstance(after, Text):
            self.plain.insert_text(before, len(before.value), after.value)
            self.plain.remove_node(after)

    def _pending(self, element: Element, name: str) -> Optional[Point]:
        node = element.previous
        while isinstance(node, PI):
            point = as_point(node)
            if (
                point is not None
                and point.params.get("att-name") == name
                and (
                    point.kind in ("ct-att-ins", "ct-att-update")
                    or not self._mine(point.user)
                )
            ):
                return point
            node = node.previous
        return None

    def _attribute_change_allowed(self, element: Element, name: str) -> bool:
        """False when the element is our own new content (changed untracked)."""
        if element.parent is None:
            raise TrackingError(
                "Attribute changes on the root element can't be tracked (Heretto "
                "records them just before the element). Make them with "
                "track_changes off."
            )
        rng = wrapping_change(element)
        if rng is None:
            return True
        self._refuse_inside(rng, "change attributes")
        return False

    def set_attribute(self, element: Element, name: str, value: str) -> None:
        current = element.get(name)
        if current == value:
            return
        if not self._attribute_change_allowed(element, name):
            self.plain.set_attribute(element, name, value)
            return
        pending = self._pending(element, name)
        if pending is not None and not self._mine(pending.user):
            raise TrackingError(
                f"{pending.user} already has a pending change to @{name} "
                f"({pending.id}); it must be resolved first"
            )
        if not current:
            self.plain.insert_node(
                element.parent,
                _point_pi("ct-att-ins", self.user, self.clock(), [("att-name", name)]),
                element,
            )
        else:
            pending = self._pending(element, name)
            if pending is not None and not self._mine(pending.user):
                raise TrackingError(
                    f"{pending.user} already has a pending change to @{name} "
                    f"({pending.id}); it must be resolved first"
                )
            is_update = pending is None or pending.kind == "ct-att-update"
            previous = pending.params.get("prev-value", "") if pending else current
            if pending is not None:
                self.plain.remove_node(pending.pi)
            params = [("att-name", name)]
            if is_update:
                _storable(name, previous)
                params.append(("prev-value", previous))
            kind = "ct-att-update" if is_update else "ct-att-ins"
            self.plain.insert_node(
                element.parent,
                _point_pi(kind, self.user, self.clock(), params),
                element,
            )
        self.plain.set_attribute(element, name, value)

    def remove_attribute(self, element: Element, name: str) -> None:
        current = element.get(name)
        if current is None:
            return
        if not self._attribute_change_allowed(element, name):
            self.plain.remove_attribute(element, name)
            return
        pending = self._pending(element, name)
        if pending is not None and not self._mine(pending.user):
            raise TrackingError(
                f"{pending.user} already has a pending change to @{name} "
                f"({pending.id}); it must be resolved first"
            )
        previous = current
        if pending is not None:
            self.plain.remove_node(pending.pi)
            if pending.kind == "ct-att-ins":
                # Added and removed again: nothing left to review.
                self.plain.remove_attribute(element, name)
                return
            previous = pending.params.get("prev-value", "")
        if current or previous:
            _storable(name, previous)
            self.plain.insert_node(
                element.parent,
                _point_pi(
                    "ct-att-del",
                    self.user,
                    self.clock(),
                    [("att-name", name), ("prev-value", previous)],
                ),
                element,
            )
        self.plain.remove_attribute(element, name)

    def rename_element(self, element: Element, name: str) -> None:
        raise TrackingError(
            "Heretto doesn't track renaming an element. With track_changes on, use "
            "replace_element (the old element is marked deleted and the new one "
            "inserted)."
        )

    def update_value(self, node: Node, value: str) -> None:
        raise TrackingError("This change can't be tracked")


def _contains(node: Node, other: Node) -> bool:
    parent = other.parent
    while parent is not None:
        if parent is node:
            return True
        parent = parent.parent
    return False


def _next_skipping_children(node: Node) -> Optional[Node]:
    while node is not None:
        if node.next is not None:
            return node.next
        node = node.parent
    return None


# Accepting and rejecting


def _clear_empty_inline(element: Optional[Node]) -> None:
    if (
        isinstance(element, Element)
        and element.parent is not None
        and element.name in INLINE
        and all(a.name == "class" for a in element.attrs)
        and not text_content(element)
        and all(isinstance(c, Text) for c in element.children)
    ):
        element.parent.remove(element)


def _collect(start: Node, end: Node) -> list[Node]:
    """Nodes entered walking forward from ``start`` until ``end``, as the
    editor collects a change's content."""
    collected = []
    for node in _walk_from(start):
        collected.append(node)
        if node is end:
            break
    return collected


def _resolve_point(point: Point, accept: bool) -> None:
    pi = point.pi
    if not accept:
        target = pi.next
        while isinstance(target, PI) or (
            isinstance(target, Text) and not target.value.strip()
        ):
            target = target.next
        if not isinstance(target, Element):
            raise TrackingError(
                f"Can't find the element for attribute change {point.id}; resolve "
                "it in Heretto's editor"
            )
        name = point.params.get("att-name")
        if point.kind == "ct-att-ins":
            target.remove_attr(name)
        elif "prev-value" in point.params:
            target.set(name, point.params["prev-value"])
    pi.parent.remove(pi)


def _resolve_range(rng: Range, accept: bool) -> None:
    end = rng.end
    if end is None:
        raise TrackingError(
            f"Change {rng.id} has no end marker; resolve it in the editor"
        )
    keep = rng.is_insert == accept
    if keep:
        rng.start.parent.remove(rng.start)
        end.parent.remove(end)
        return
    if rng.kind == "ct-split":
        _reject_split(rng, end)
        return
    if rng.is_delete:
        if end.parent is not rng.start.parent:
            raise TrackingError(
                f"Deletion {rng.id} spans elements; accept it in Heretto's editor"
            )
        parent = rng.start.parent
        siblings = parent.children
        first, last = rng.start.index, end.index
        for node in list(siblings[first : last + 1]):
            parent.remove(node)
        _clear_empty_inline(parent)
        return
    # Rejecting an insertion: move what follows its end out of any element the
    # insertion created, then remove everything it holds.
    collected = _collect(rng.start, end)
    target = rng.start.parent
    for node in list(_siblings_after(end)):
        target.insert(rng.start.index, node)
    holder = end.parent
    destination = target.parent
    while holder.parent is not None and any(n is holder.parent for n in collected):
        for node in list(_siblings_after(holder)):
            destination.append(node)
        destination = destination.parent
        holder = holder.parent
    for node in reversed(collected):
        if node.parent is not None:
            node.parent.remove(node)


def _siblings_after(node: Node) -> list[Node]:
    return node.parent.children[node.index + 1 :]


def _reject_split(rng: Range, end: PI) -> None:
    first, second = rng.start.parent, end.parent
    if second is first or second.parent is not first.parent:
        raise TrackingError(
            f"Split {rng.id} isn't between sibling elements; reject it in Heretto's "
            "editor"
        )
    if end.index != 0 and any(
        not (isinstance(n, Text) and not n.value.strip())
        for n in second.children[: end.index]
    ):
        raise TrackingError(
            f"Split {rng.id} has content before its end; reject it in the editor"
        )
    position = rng.start.index
    for node in list(_siblings_after(end)):
        first.insert(position, node)
        position += 1
    first.remove(rng.start)
    second.parent.remove(second)


def resolve(root: Element, change_id: str, accept: bool) -> dict:
    """Accept or reject one tracked change (every part sharing the ID)."""
    nodes = list(iter_tree(root))
    points = [p for n in nodes if (p := as_point(n)) is not None and p.id == change_id]
    ranges = [r for n in nodes if (r := as_range(n)) is not None and r.id == change_id]
    if not points and not ranges:
        raise TrackingError(f"No tracked change with id {change_id!r}")
    if all(r.kind == "comment" for r in ranges) and not points:
        raise TrackingError(
            f"{change_id} is a comment, not a tracked change; comments are resolved "
            "in Heretto's Review panel"
        )
    ranges = [r for r in ranges if r.kind != "comment"]
    unknown = [r.kind for r in ranges if r.kind not in TRACKED]
    unknown += [p.kind for p in points if p.kind not in ATTRIBUTE_TYPES]
    if unknown:
        raise TrackingError(
            f"Change {change_id} is of a kind this tool can't resolve ({unknown[0]}); "
            "resolve it in Heretto's editor"
        )
    for point in sorted(points, key=lambda p: -p.millis):
        _resolve_point(point, accept)
    for rng in sorted(ranges, key=lambda r: -r.millis):
        _resolve_range(rng, accept)
    return {
        "suggestion_id": change_id,
        "action": "accepted" if accept else "rejected",
        "changes": len(points) + len(ranges),
    }
