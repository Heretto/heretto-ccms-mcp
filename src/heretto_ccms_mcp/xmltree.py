"""An editable XML tree that writes untouched parts back exactly as read.

Agents edit documents through small operations on this tree. Every node keeps
the text it was parsed from; only nodes an operation changes are written in
fresh, escaped form, so the rest of the document stays byte-for-byte as it
was. Like a DOM, adjacent text nodes are not merged and processing
instructions occupy positions, which is how Heretto's editor addresses
content too.

Input is checked for well-formedness first; the tokenizer here then only has
to find boundaries. Anything outside the root element (XML declaration,
DOCTYPE, comments) is kept verbatim and can't be edited.
"""

from __future__ import annotations

import re
from typing import Iterator, Optional, Union

from .content import ContentError, check_well_formed


class XmlTreeError(ContentError):
    """The XML can't be represented faithfully for editing."""


MAX_DEPTH = 100


_TOKEN = re.compile(
    r"""(?P<comment><!--.*?-->)
      |(?P<cdata><!\[CDATA\[.*?\]\]>)
      |(?P<pi><\?.*?\?>)
      |(?P<doctype><!DOCTYPE(?:[^\[>"']|"[^"]*"|'[^']*')*(?:\[.*?\]\s*)?>)
      |(?P<end></(?P<end_name>[^\s>]+)\s*>)
      |(?P<start><(?P<name>[^\s/>!?][^\s/>]*)
          (?P<attrs>(?:\s+[^\s=/>]+\s*=\s*(?:"[^"]*"|'[^']*'))*)
          (?P<tail>\s*)(?P<empty>/?)>)
      |(?P<text>[^<]+)""",
    re.S | re.X,
)
_ATTR = re.compile(r"""(\s+)([^\s=/>]+)(\s*=\s*)(?:"([^"]*)"|'([^']*)')""")
_REF = re.compile(r"&(#x[0-9a-fA-F]+|#[0-9]+|[^;\s&]+);")
_PREDEFINED = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}
# Raw text pieces, each decoding to one character (or to "\n" for CR LF).
_RAW_PIECE = re.compile(r"&[^;]+;|\r\n|.", re.S)


def _ref(name: str) -> str:
    if name.startswith("#x"):
        return chr(int(name[2:], 16))
    if name.startswith("#"):
        return chr(int(name[1:]))
    if name in _PREDEFINED:
        return _PREDEFINED[name]
    raise XmlTreeError(
        f"The content uses the entity &{name}; which can't be kept when "
        "editing; it would need to be a numeric reference"
    )


def _decode(raw: str, attribute: bool = False) -> str:
    """The value of raw text or attribute content."""
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    if attribute:
        # Attribute-value normalization: literal whitespace becomes spaces;
        # whitespace written as a character reference is kept.
        raw = raw.replace("\t", " ").replace("\n", " ")
    return _REF.sub(lambda m: _ref(m.group(1)), raw)


def escape_text(value: str) -> str:
    # A raw CR would be read back as a line feed, so it's written as a reference.
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\r", "&#13;")
    )


def escape_attr(value: str) -> str:
    return (
        escape_text(value)
        .replace('"', "&quot;")
        .replace("\t", "&#9;")
        .replace("\n", "&#10;")
        .replace("\r", "&#13;")
    )


class Node:
    parent: Optional["Element"] = None

    @property
    def index(self) -> int:
        """Position among the parent's children (by identity)."""
        if self.parent is None:
            raise XmlTreeError("The node isn't in a document")
        try:
            # Nodes compare by identity, so this finds this very node (in C).
            return self.parent.children.index(self)
        except ValueError:
            raise XmlTreeError("The node isn't among its parent's children") from None

    @property
    def previous(self) -> Optional["Node"]:
        if self.parent is None:
            return None
        i = self.index
        return self.parent.children[i - 1] if i else None

    @property
    def next(self) -> Optional["Node"]:
        if self.parent is None:
            return None
        i = self.index
        siblings = self.parent.children
        return siblings[i + 1] if i + 1 < len(siblings) else None


class Text(Node):
    def __init__(self, value: str, raw: Optional[str] = None):
        self.value = value
        self.raw = raw

    def set_value(self, value: str) -> None:
        self.value = value
        self.raw = None

    def __repr__(self) -> str:
        return f"Text({self.value!r})"


class CData(Node):
    def __init__(self, value: str, raw: str):
        self.value = value
        self.raw = raw

    def __repr__(self) -> str:
        return f"CData({self.value!r})"


class PI(Node):
    def __init__(self, target: str, data: str, raw: Optional[str] = None):
        self.target = target
        self.data = data
        self.raw = raw

    def set_data(self, data: str) -> None:
        self.data = data
        self.raw = None

    def __repr__(self) -> str:
        return f"PI({self.target!r}, {self.data!r})"


class Comment(Node):
    def __init__(self, raw: str):
        self.raw = raw

    def __repr__(self) -> str:
        return f"Comment({self.raw!r})"


class Attr:
    __slots__ = ("name", "value", "raw")

    def __init__(self, name: str, value: str, raw: Optional[str] = None):
        self.name = name
        self.value = value
        self.raw = raw  # leading whitespace, name, = and quoted value


class Element(Node):
    def __init__(
        self,
        name: str,
        attrs: Optional[list[Attr]] = None,
        children: Optional[list[Node]] = None,
    ):
        self.name = name
        self.attrs: list[Attr] = attrs or []
        self.children: list[Node] = []
        self.handle: Optional[str] = None
        self._raw_name: Optional[str] = None  # set when parsed
        self._tail = ""  # whitespace before > or />
        self._self_closing = False
        self._raw_end: Optional[str] = None
        for child in children or []:
            self.append(child)

    def __repr__(self) -> str:
        return f"Element({self.name!r}, {self.handle!r})"

    # Attributes

    def get(self, name: str) -> Optional[str]:
        for attr in self.attrs:
            if attr.name == name:
                return attr.value
        return None

    def set(self, name: str, value: str) -> None:
        for attr in self.attrs:
            if attr.name == name:
                attr.value, attr.raw = value, None
                return
        self.attrs.append(Attr(name, value))

    def remove_attr(self, name: str) -> None:
        self.attrs = [a for a in self.attrs if a.name != name]

    def rename(self, name: str) -> None:
        self.name = name
        self._raw_name = None
        self._raw_end = None

    # Children

    def insert(self, index: int, node: Node) -> Node:
        if node.parent is not None:
            node.parent.remove(node)
        node.parent = self
        self.children.insert(index, node)
        return node

    def append(self, node: Node) -> Node:
        return self.insert(len(self.children), node)

    def remove(self, node: Node) -> Node:
        del self.children[node.index]
        node.parent = None
        return node


class Document:
    def __init__(self, prolog: str, root: Element, epilog: str):
        self.prolog = prolog
        self.root = root
        self.epilog = epilog


AnyNode = Union[Text, CData, PI, Comment, Element]


# Parsing


def _pi(raw: str) -> PI:
    parts = raw[2:-2].split(None, 1)
    return PI(parts[0], parts[1] if len(parts) > 1 else "", raw)


def _element(match: re.Match) -> Element:
    attrs = []
    for a in _ATTR.finditer(match.group("attrs")):
        value = a.group(4) if a.group(4) is not None else a.group(5)
        attrs.append(Attr(a.group(2), _decode(value, attribute=True), a.group(0)))
    element = Element(match.group("name"), attrs)
    element._raw_name = match.group("name")
    element._tail = match.group("tail")
    element._self_closing = bool(match.group("empty"))
    return element


def _nodes(text: str, start: int, end: int, fragment: bool):
    """Parse text[start:end] into nodes. Returns (prolog, roots, epilog) for a
    document, or the list of top-level nodes for a fragment."""
    stack: list[Element] = []
    top: list[Node] = []
    prolog_end = None
    root_end = None
    pos = start
    if not fragment and text.startswith("\ufeff", pos):
        pos += 1  # a byte-order mark stays in the prolog
    while pos < end:
        m = _TOKEN.match(text, pos, end)
        if not m:
            raise XmlTreeError(f"Unexpected markup at character {pos}")
        kind = next(
            k
            for k in ("comment", "cdata", "pi", "doctype", "end", "start", "text")
            if m.group(k) is not None
        )
        raw = m.group(0)
        pos = m.end()
        if kind == "doctype":
            if fragment or stack or prolog_end is not None:
                raise XmlTreeError("A DOCTYPE is only allowed before the root element")
            continue
        if not stack and not fragment:
            if kind == "start":
                if prolog_end is not None:
                    raise XmlTreeError("The document has more than one root element")
                prolog_end = m.start()
            elif kind in ("comment", "pi") or (kind == "text" and not raw.strip()):
                continue
            else:
                raise XmlTreeError("Content outside the root element")
        if kind == "start":
            element = _element(m)
            (stack[-1].append(element) if stack else top.append(element))
            if not element._self_closing:
                stack.append(element)
                if len(stack) > MAX_DEPTH:
                    raise XmlTreeError(
                        f"The document is nested too deeply to edit (more than "
                        f"{MAX_DEPTH} levels)"
                    )
            elif not stack and not fragment:
                root_end = pos
            continue
        if kind == "end":
            if not stack or stack[-1]._raw_name != m.group("end_name"):
                raise XmlTreeError(f"Mismatched end tag {raw}")
            closed = stack.pop()
            closed._raw_end = raw
            if not stack and not fragment:
                root_end = pos
            continue
        if kind == "text":
            node: Node = Text(_decode(raw), raw)
        elif kind == "cdata":
            node = CData(raw[9:-3], raw)
        elif kind == "pi":
            node = _pi(raw)
        else:
            node = Comment(raw)
        (stack[-1].append(node) if stack else top.append(node))
    if stack:
        raise XmlTreeError(f"<{stack[-1].name}> is not closed")
    if fragment:
        return top
    if prolog_end is None or root_end is None:
        raise XmlTreeError("The document has no root element")
    roots = [n for n in top if isinstance(n, Element)]
    return text[start:prolog_end], roots[0], text[root_end:end]


def parse(text: str) -> Document:
    """Parse a whole document; raises ContentError if it isn't well-formed
    or uses something that couldn't be written back faithfully."""
    check_well_formed(text.encode("utf-8"))
    prolog, root, epilog = _nodes(text, 0, len(text), fragment=False)
    return Document(prolog, root, epilog)


def parse_fragment(text: str) -> list[Node]:
    """Parse element content supplied by an agent: text, elements, comments
    and processing instructions, but no DOCTYPE or XML declaration."""
    if "<!DOCTYPE" in text or text.lstrip().startswith("<?xml"):
        raise XmlTreeError("A fragment can't contain a DOCTYPE or XML declaration")
    wrapped = f"<_fragment_>{text}</_fragment_>"
    try:
        check_well_formed(wrapped.encode("utf-8"))
    except ContentError as e:
        raise XmlTreeError(str(e).replace("Content", "The XML fragment", 1)) from None
    nodes = _nodes(
        wrapped, len("<_fragment_>"), len(wrapped) - len("</_fragment_>"), True
    )
    for node in nodes:
        node.parent = None
    return nodes


# Serializing


def _start_tag(element: Element, empty: bool) -> str:
    name = element._raw_name if element._raw_name == element.name else element.name
    parts = [f"<{name}"]
    for attr in element.attrs:
        parts.append(
            attr.raw
            if attr.raw is not None
            else f' {attr.name}="{escape_attr(attr.value)}"'
        )
    parts.append(element._tail)
    parts.append("/>" if empty else ">")
    return "".join(parts)


def _serialize(node: Node, out: list[str]) -> None:
    if isinstance(node, Element):
        if not node.children and node._self_closing:
            out.append(_start_tag(node, empty=True))
            return
        out.append(_start_tag(node, empty=False))
        for child in node.children:
            _serialize(child, out)
        out.append(node._raw_end if node._raw_end is not None else f"</{node.name}>")
    elif isinstance(node, Text):
        raw = node.raw if node.raw is not None else escape_text(node.value)
        # Text written as it was read is only safe next to what came before
        # if it doesn't complete "]]>" or join a CR to an LF.
        if out and raw.startswith(">") and out[-1].endswith("]]"):
            raw = "&gt;" + raw[1:]
        elif out and raw.startswith("\n") and out[-1].endswith("\r"):
            raw = "&#10;" + raw[1:]
        out.append(raw)
    elif isinstance(node, PI):
        if node.raw is not None:
            out.append(node.raw)
        else:
            out.append(
                f"<?{node.target} {node.data}?>" if node.data else f"<?{node.target}?>"
            )
    else:
        out.append(node.raw)


def serialize(node: Union[Document, Node]) -> str:
    out: list[str] = []
    if isinstance(node, Document):
        out.append(node.prolog)
        _serialize(node.root, out)
        out.append(node.epilog)
    else:
        _serialize(node, out)
    return "".join(out)


# Text


def text_content(node: Node) -> str:
    if isinstance(node, (Text, CData)):
        return node.value
    if isinstance(node, Element):
        return "".join(text_content(c) for c in node.children)
    return ""


def _safe(left: str, right: str = "") -> Optional[str]:
    """Raw text joined from two pieces, if it still reads back as written;
    else None (escape the value afresh). A join can create "]]>" or turn a CR
    and an LF into one line break."""
    raw = left + right
    if "]]>" in raw or (left.endswith("\r") and right.startswith("\n")):
        return None
    return raw


def _raw_cut(raw: str, offset: int) -> int:
    """Index in escaped ``raw`` text where character ``offset`` of its value
    starts."""
    count = 0
    for piece in _RAW_PIECE.finditer(raw):
        if count == offset:
            return piece.start()
        count += 1
    return len(raw)


def _check_offset(node: Text, offset: int, length: int = 0) -> None:
    if not (0 <= offset and length >= 0 and offset + length <= len(node.value)):
        raise XmlTreeError("Text offset out of range")


def split_text(node: Text, offset: int) -> Text:
    """Split a text node at a character offset; returns the new second half,
    inserted right after. Each half keeps its original escaped form."""
    _check_offset(node, offset)
    first_raw = second_raw = None
    if node.raw is not None:
        cut = _raw_cut(node.raw, offset)
        first_raw, second_raw = node.raw[:cut], node.raw[cut:]
    second = Text(node.value[offset:], second_raw)
    node.value, node.raw = node.value[:offset], first_raw
    if node.parent is not None:
        node.parent.insert(node.index + 1, second)
    return second


def insert_text(node: Text, offset: int, text: str) -> None:
    """Insert characters into a text node, keeping the rest as written."""
    _check_offset(node, offset)
    if node.raw is not None:
        cut = _raw_cut(node.raw, offset)
        left = _safe(node.raw[:cut], escape_text(text))
        node.raw = None if left is None else _safe(left, node.raw[cut:])
    node.value = node.value[:offset] + text + node.value[offset:]


def delete_text(node: Text, offset: int, length: int) -> None:
    """Remove characters from a text node, keeping the rest as written."""
    _check_offset(node, offset, length)
    if node.raw is not None:
        start = _raw_cut(node.raw, offset)
        end = start + _raw_cut(node.raw[start:], length)
        node.raw = _safe(node.raw[:start], node.raw[end:])
    node.value = node.value[:offset] + node.value[offset + length :]


def clone(node: Node) -> Node:
    """A deep copy, detached, without handles."""
    if isinstance(node, Element):
        copy = Element(node.name, [Attr(a.name, a.value, a.raw) for a in node.attrs])
        copy._raw_name, copy._tail = node._raw_name, node._tail
        copy._self_closing, copy._raw_end = node._self_closing, node._raw_end
        for child in node.children:
            copy.append(clone(child))
        return copy
    if isinstance(node, Text):
        return Text(node.value, node.raw)
    if isinstance(node, CData):
        return CData(node.value, node.raw)
    if isinstance(node, PI):
        return PI(node.target, node.data, node.raw)
    return Comment(node.raw)


def merge_text(element: Element) -> None:
    """Join adjacent text nodes among the element's children and drop empty
    ones, as a parser would see them."""
    merged: list[Node] = []
    for child in element.children:
        if isinstance(child, Text) and merged and isinstance(merged[-1], Text):
            last = merged[-1]
            if last.raw is not None and child.raw is not None:
                last.raw = _safe(last.raw, child.raw)
            else:
                last.raw = None
            last.value += child.value
            child.parent = None
            continue
        merged.append(child)
    for child in merged:
        if isinstance(child, Text) and not child.value:
            child.parent = None
    element.children = [c for c in merged if c.parent is element]


# Navigation


def iter_tree(node: Node) -> Iterator[Node]:
    """The node and everything inside it, in document order."""
    yield node
    if isinstance(node, Element):
        for child in node.children:
            yield from iter_tree(child)


def elements(node: Node) -> Iterator[Element]:
    return (n for n in iter_tree(node) if isinstance(n, Element))


def _last_descendant(node: Node) -> Node:
    while isinstance(node, Element) and node.children:
        node = node.children[-1]
    return node


def _reversed_tree(node: Node) -> Iterator[Node]:
    """A subtree in reverse document order: its content last-first, then itself."""
    if isinstance(node, Element):
        for child in reversed(node.children):
            yield from _reversed_tree(child)
    yield node


def preceding_nodes(node: Node) -> Iterator[Node]:
    """Nodes before this one in reverse document order, including ancestors
    (each ancestor comes after its earlier children's content).

    Each level looks up the node's position once, so a full walk is linear."""
    current = node
    while current.parent is not None:
        parent = current.parent
        for sibling in reversed(parent.children[: current.index]):
            yield from _reversed_tree(sibling)
        yield parent
        current = parent


def following_nodes(node: Node) -> Iterator[Node]:
    """Nodes after this one in document order, excluding its own content and
    its ancestors."""
    current = node
    while current is not None:
        sibling = current.next
        if sibling is not None:
            yield from iter_tree(sibling)
            current = sibling
        else:
            current = current.parent


def element_path(element: Element) -> str:
    """A readable path like /task/taskbody/steps/step[3]."""
    steps = []
    node: Optional[Element] = element
    while node is not None:
        if node.parent is None:
            steps.append(node.name)
        else:
            same = [
                c
                for c in node.parent.children
                if isinstance(c, Element) and c.name == node.name
            ]
            position = next(i for i, c in enumerate(same) if c is node) + 1
            steps.append(node.name if len(same) == 1 else f"{node.name}[{position}]")
        node = node.parent
    return "/" + "/".join(reversed(steps))


# Showing content to agents

HIDDEN_ATTRIBUTES = ("class",)


def _open_tag(node: Element) -> str:
    parts = [f"<{node.name}"]
    if node.handle:
        parts.append(f' mcp:h="{node.handle}"')
    for attr in node.attrs:
        if attr.name not in HIDDEN_ATTRIBUTES:
            parts.append(f' {attr.name}="{escape_attr(attr.value)}"')
    return "".join(parts)


def _collapsed(node: Element) -> str:
    count = sum(1 for _ in elements(node)) - 1
    size = len(text_content(node))
    return (
        f'{_open_tag(node)} mcp:collapsed="{count} elements, '
        f'{size:,} characters of text"/>'
    )


def _render(node: Node, out: list[str], expanded: Optional[set]) -> None:
    if not isinstance(node, Element):
        if isinstance(node, Text):
            out.append(escape_text(node.value))
        elif isinstance(node, PI):
            out.append(
                f"<?{node.target} {node.data}?>" if node.data else f"<?{node.target}?>"
            )
        else:
            out.append(node.raw)
        return
    if not node.children:
        out.append(_open_tag(node) + "/>")
        return
    if expanded is not None and id(node) not in expanded:
        out.append(_collapsed(node))
        return
    out.append(_open_tag(node) + ">")
    for child in node.children:
        _render(child, out, expanded)
    out.append(f"</{node.name}>")


def _opened_length(element: Element) -> int:
    """Length of the element shown open, with its child elements collapsed."""
    length = len(_open_tag(element)) + 1 + len(f"</{element.name}>")
    for child in element.children:
        if isinstance(child, Element):
            length += len(
                _collapsed(child) if child.children else _open_tag(child) + "/>"
            )
        else:
            out: list[str] = []
            _render(child, out, None)
            length += len(out[0])
    return length


def render(node: Node, limit: Optional[int] = None) -> str:
    """The node as XML for an agent to read: each element shows its handle
    (mcp:h) and class attributes, which Heretto adds itself, are left out.

    With ``limit``, an outline that fits is returned instead: elements are
    opened level by level, in document order, while they fit; the rest are
    shown collapsed, with their handle, so they can be read separately."""
    out: list[str] = []
    _render(node, out, None)
    result = "".join(out)
    if limit is None or len(result) <= limit or not isinstance(node, Element):
        return result
    expanded = {id(node)}
    total = _opened_length(node)
    queue = [c for c in node.children if isinstance(c, Element) and c.children]
    while queue:
        element = queue.pop(0)
        grown = total - len(_collapsed(element)) + _opened_length(element)
        if grown <= limit:
            expanded.add(id(element))
            total = grown
            queue.extend(
                c for c in element.children if isinstance(c, Element) and c.children
            )
    out = []
    _render(node, out, expanded)
    return "".join(out)
