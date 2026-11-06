#!/usr/bin/env python3
"""Write the dita-reference skill's element reference from the bundled DTDs.

    generate_reference.py

The reference states what the DTDs state, so it can't drift from the validator.
Run it after build_dtds.py. Needs lxml.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

from lxml import etree

PLUGIN = Path(__file__).resolve().parent.parent
OUTPUT = PLUGIN / "skills" / "dita-reference" / "reference"
# Earlier shells win when two declare the same element. These cover the
# technical content document types.
SHELLS = (
    "task",
    "concept",
    "reference",
    "troubleshooting",
    "glossary-group",
    "map",
    "bookmap",
    "subject-scheme-map",
    "classification-map",
)
FILES = {
    "glossentry": "glossary",
    "glossgroup": "glossary",
    "subjectScheme": "subject-scheme",
}
TITLES = {
    "concept": "Concept elements",
    "glossary": "Glossary elements",
    "hazard": "Hazard statement elements",
    "hi": "Highlighting elements",
    "indexing": "Indexing elements",
    "map": "Base map elements",
    "pr": "Programming elements",
    "reference": "Reference elements",
    "sw": "Software elements",
    "task": "Task elements",
    "topic": "Base topic elements",
    "ui": "User interface elements",
    "ut": "Utility elements",
}
COMMON_SHARE = 0.5  # on this share of elements, an attribute counts as common
MIN_SET = 12  # a choice of this many names or more gets a name of its own
MAX_PARENTS = 24
CHOICE = re.compile(r"\(([^(),]+(?:\|[^(),]+)+)\)")


def load() -> dict:
    """element name -> (model, {attribute: (type, default kind, default)})."""
    found = {}
    for shell in SHELLS:
        dtd = etree.DTD(str(PLUGIN / "dtd" / f"{shell}.dtd"))
        for element in dtd.elements():
            # MathML and SVG are namespaced, and svg:title would hide title.
            if element.name not in found and not element.prefix:
                attributes = {
                    a.prefix + ":" + a.name if a.prefix else a.name: (
                        a.type,
                        a.default,
                        a.default_value,
                        list(a.values()),
                    )
                    for a in element.attributes()
                }
                found[element.name] = (model_text(element), attributes)
    return found


def model_text(element) -> str:
    if element.type == "empty":
        return "EMPTY"
    if element.type == "any":
        return "ANY"
    return content_text(element.content)


def content_text(node) -> str:
    suffix = {"once": "", "opt": "?", "mult": "*", "plus": "+"}[node.occur]
    if node.type == "pcdata":
        return "#PCDATA"
    if node.type == "element":
        return node.name + suffix
    separator = "|" if node.type == "or" else ","
    parts, stack = [], [node]
    # lxml nests a,b,c as a,(b,c): flatten runs of the same operator.
    while stack:
        current = stack.pop()
        same = current.type == node.type and current.occur == "once"
        if current is node or same:
            stack.append(current.right)
            stack.append(current.left)
        else:
            parts.append(content_text(current))
    return "(" + separator.join(parts) + ")" + suffix


def children_of(model: str) -> set[str]:
    return set(re.findall(r"[A-Za-z][\w.-]*", model)) - {"EMPTY", "ANY", "PCDATA"}


def name_sets(elements: dict) -> dict[frozenset, str]:
    """Name each large choice used more than once, most used first."""
    uses = Counter()
    for model, _ in elements.values():
        for choice in CHOICE.findall(model):
            names = frozenset(choice.split("|"))
            if len(names) >= MIN_SET:
                uses[names] += 1
    ranked = sorted(uses, key=lambda names: (-uses[names], sorted(names)))
    return {names: f"set-{i}" for i, names in enumerate(ranked, 1)}


def shorten(model: str, sets: dict[frozenset, str]) -> str:
    def replace(match):
        name = sets.get(frozenset(match.group(1).split("|")))
        return f"{{{name}}}" if name else match.group(0)

    return CHOICE.sub(replace, model)


def class_tokens(attributes: dict) -> list[str]:
    default = attributes.get("class", (None, None, ""))[2] or ""
    return default.split()[1:]


def attribute_lines(attributes: dict, common: dict) -> list[str]:
    lines = []
    for name, (kind, default_kind, default, values) in sorted(attributes.items()):
        usual = name in common and common[name] == values
        if name == "class" or (usual and default_kind != "required"):
            continue
        detail = []
        if default_kind == "required":
            detail.append("required")
        if values:
            detail.append(" ".join(f"`{v}`" for v in values))
        elif kind != "cdata":
            detail.append(kind.upper())
        if default and default_kind != "fixed":
            detail.append(f"default `{default}`")
        lines.append(f"- `{name}`" + (f": {', '.join(detail)}" if detail else ""))
    return lines


def entry(name, elements, parents, sets, common) -> str:
    model, attributes = elements[name]
    tokens = class_tokens(attributes)
    lines = [f"### `{name}`", ""]
    if tokens:
        lines.append("Specializes: " + " → ".join(f"`{t}`" for t in tokens))
    lines.append(f"Content: `{shorten(model, sets)}`")
    if len(parents) > MAX_PARENTS:
        placed = f"{len(parents)} elements"
    else:
        placed = ", ".join(f"`{p}`" for p in parents) or "root only"
    lines.append(f"Allowed in: {placed}")
    details = attribute_lines(attributes, common)
    if details:
        lines += ["Attributes:", *details]
    return "\n".join(lines) + "\n"


def file_of(attributes: dict) -> str:
    """The reference file for an element: the module that declared it, which
    the last class token names."""
    module = class_tokens(attributes)[-1].split("/")[0]
    return FILES.get(module, module.removesuffix("-d"))


def common_attributes(elements: dict) -> dict[str, list]:
    """Attributes most elements have, each with its usual allowed values. An
    element that allows other values lists the attribute in its own entry."""
    values = defaultdict(Counter)
    for _, attributes in elements.values():
        for name, (_, _, _, allowed) in attributes.items():
            values[name][tuple(allowed)] += 1
    return {
        name: list(found.most_common(1)[0][0])
        for name, found in values.items()
        if sum(found.values()) / len(elements) >= COMMON_SHARE and name != "class"
    }


def main() -> int:
    # MathML and SVG come along in the DTDs, but they aren't DITA and have no
    # class attribute.
    elements = {
        name: (model, attributes)
        for name, (model, attributes) in load().items()
        if class_tokens(attributes)
    }
    parents = defaultdict(set)
    for name, (model, _) in elements.items():
        for child in children_of(model):
            parents[child].add(name)
    common = common_attributes(elements)
    sets = name_sets(elements)

    groups = defaultdict(list)
    for name in sorted(elements):
        groups[file_of(elements[name][1])].append(name)

    OUTPUT.mkdir(parents=True, exist_ok=True)
    for old in OUTPUT.glob("*.md"):
        old.unlink()
    for file_name, names in groups.items():
        title = TITLES.get(file_name, f"{file_name.capitalize()} elements")
        body = "\n".join(
            entry(n, elements, sorted(parents[n]), sets, common) for n in names
        )
        (OUTPUT / f"{file_name}.md").write_text(
            f"# {title}\n\nGenerated from the DITA 1.3 DTDs. "
            "`{set-N}` is a named list in content-sets.md. Attributes most "
            f"elements share are listed in attributes.md.\n\n{body}"
        )

    (OUTPUT / "attributes.md").write_text(
        "# Common attributes\n\nGenerated from the DITA 1.3 DTDs. Most elements "
        "have these, so element entries leave them out unless they're required."
        "\n\n"
        + "\n".join(
            f"- `{a}`"
            + (": " + " ".join(f"`{v}`" for v in common[a]) if common[a] else "")
            for a in sorted(common)
        )
        + "\n"
    )
    lines = ["# Content sets", ""]
    for names, label in sorted(sets.items(), key=lambda s: int(s[1].split("-")[1])):
        lines += [f"## {label}", "", ", ".join(f"`{n}`" for n in sorted(names)), ""]
    (OUTPUT / "content-sets.md").write_text("\n".join(lines))
    print(f"{len(elements)} elements, {len(sets)} content sets, {len(groups)} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
