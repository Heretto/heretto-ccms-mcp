"""Check base corpus files against AUTHORING.md.

    python -m tests.e2e_corpus.check            # every file in base/
    python -m tests.e2e_corpus.check FILE ...   # some files

Prints one line per problem and exits non-zero if there are any. Checks what
can be checked without Heretto's DTDs; Heretto validates on upload.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from heretto_ccms_mcp.content import ContentError, check_doctype, check_well_formed

from . import facts, inventory

BASE = Path(__file__).parent / "base"

DOCTYPES = {
    "concept": "-//OASIS//DTD DITA Concept//EN",
    "task": "-//OASIS//DTD DITA Task//EN",
    "reference": "-//OASIS//DTD DITA Reference//EN",
    "glossentry": "-//OASIS//DTD DITA Glossary Entry//EN",
    "troubleshooting": "-//OASIS//DTD DITA Troubleshooting//EN",
    "topic": "-//OASIS//DTD DITA Topic//EN",
}
IMAGE_KEYS = {"img-front-panel", "img-terminals", "img-flow-arrow"}
GLOSSARY_KEYS = {key for key, _, _ in inventory.GLOSSARY}
TEXT_KEYS = set(facts.KEYS)
BANNED = re.compile(r"\b(please|simply|just|easy|easily|obviously)\b", re.I)
LITERAL_NAMES = re.compile(r"FlowMeter|Corvane|FM-?200|FM-?300", re.I)


def expected() -> dict:
    """file -> (type, title, model) for every file the base should have."""
    files = {t.file: (t.type, t.title, t.model) for t in inventory.TOPICS}
    for key, term, _ in inventory.GLOSSARY:
        files[f"g-{key}.dita"] = ("glossentry", term, "both")
    return files


def _text(element) -> str:
    return "".join(element.itertext()) if element is not None else ""


def check_file(path: Path) -> list[str]:
    name = path.name
    spec = expected().get(name)
    if spec is None:
        return [f"{name}: not in the inventory"]
    kind, title, model = spec
    raw = path.read_bytes()
    problems = []
    try:
        check_well_formed(raw)
        check_doctype(raw, name)
    except ContentError as e:
        return [f"{name}: {e}"]
    if not raw.startswith(b'<?xml version="1.0" encoding="UTF-8"?>'):
        problems.append(f"{name}: doesn't start with the XML declaration")
    public = re.search(rb'<!DOCTYPE\s+(\w+)\s+PUBLIC\s+"([^"]+)"', raw)
    if not public or public.group(2).decode() != DOCTYPES[kind]:
        problems.append(f"{name}: DOCTYPE isn't {DOCTYPES[kind]}")
    root = ET.fromstring(raw)
    if root.tag != kind:
        problems.append(f"{name}: root is <{root.tag}>, expected <{kind}>")
    if root.get("id") != name.removesuffix(".dita"):
        problems.append(f"{name}: root id {root.get('id')!r} isn't the file name")
    found_title = _text(root.find("glossterm" if kind == "glossentry" else "title"))
    if " ".join(found_title.split()) != title:
        problems.append(f"{name}: title {found_title!r}, expected {title!r}")
    if (
        kind != "glossentry"
        and not name.startswith("w-")
        and root.find("shortdesc") is None
    ):
        problems.append(f"{name}: no shortdesc")

    for element in root.iter():
        keyref = element.get("keyref")
        if keyref:
            if element.tag == "term" and keyref not in GLOSSARY_KEYS:
                problems.append(f"{name}: unknown glossary key {keyref!r}")
            elif element.tag == "image" and keyref not in IMAGE_KEYS:
                problems.append(f"{name}: unknown image key {keyref!r}")
            elif element.tag not in ("term", "image") and keyref not in TEXT_KEYS:
                problems.append(f"{name}: unknown key {keyref!r} on <{element.tag}>")
        conkeyref = element.get("conkeyref")
        if conkeyref:
            scope, _, target = conkeyref.partition("/")
            known = {
                "warnings": inventory.WARNINGS,
                "common-steps": inventory.COMMON_STEPS,
            }
            if scope not in known or target not in known[scope]:
                problems.append(f"{name}: unknown conkeyref {conkeyref!r}")
        product = element.get("product")
        if product is not None:
            if product not in facts.MODELS:
                problems.append(f"{name}: product={product!r} isn't fm200 or fm300")
            elif model != "both":
                problems.append(
                    f"{name}: a {model}-only topic marks content product={product!r}"
                )
        if element.tag == "xref" and element.get("href"):
            problems.append(
                f"{name}: inline cross-reference to {element.get('href')!r}"
            )
        if element.tag == "remedy":
            allowed = {
                "title",
                "responsibleParty",
                "steps",
                "steps-unordered",
                "steps-informal",
            }
            stray = sorted({c.tag for c in element} - allowed)
            if stray:
                problems.append(
                    f"{name}: <remedy> can't contain {stray}; wrap text in <steps-informal>"
                )
        if (
            element.tag == "note"
            and not element.get("conkeyref")
            and not name.startswith("w-")
        ):
            problems.append(
                f"{name}: a note written inline; reuse it from w-warnings.dita"
            )

    text = raw.decode("utf-8")
    if LITERAL_NAMES.search(re.sub(r"<[^>]+>", " ", text)):
        problems.append(
            f"{name}: writes a product or company name literally; use a key"
        )
    banned = BANNED.findall(re.sub(r"<[^>]+>", " ", text))
    if banned:
        problems.append(
            f"{name}: banned words {sorted(set(w.lower() for w in banned))}"
        )
    if re.search(r"&(?!#\d+;|#x[0-9a-fA-F]+;|amp;|lt;|gt;|quot;|apos;)\w+;", text):
        problems.append(f"{name}: named entity; use a numeric reference")

    topic = inventory.by_file().get(name)
    if topic:
        used = {e.get("conkeyref") for e in root.iter() if e.get("conkeyref")}
        wanted = set(topic.reuse)
        missing = wanted - used
        if missing:
            problems.append(f"{name}: must reuse {sorted(missing)}")
        extra = {u for u in used if u.startswith("warnings/")} - wanted
        if extra:
            problems.append(
                f"{name}: reuses warnings the inventory doesn't list: {sorted(extra)}"
            )
    return problems


def missing_files() -> list[str]:
    present = {p.name for p in BASE.glob("*.dita")}
    return [f"{name}: missing" for name in sorted(set(expected()) - present)]


def main(argv: list[str]) -> int:
    paths = [Path(a) for a in argv] or sorted(BASE.glob("*.dita"))
    problems = [p for path in paths for p in check_file(path)]
    if not argv:
        problems += missing_files()
    for problem in problems:
        print(problem)
    print(f"{len(paths)} files checked, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
