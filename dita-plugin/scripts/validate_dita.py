#!/usr/bin/env python3
"""Validate DITA topics and maps against the bundled DITA 1.3 DTDs.

    validate_dita.py FILE...     check files; exit 1 if any is invalid
    validate_dita.py --hook      PreToolUse hook for create_document

Heretto only reports an invalid document after it's written. This finds the
same problems first. Documents that don't use a standard DITA doctype, such as
a company's specialization, are skipped: these DTDs can't judge them.

Needs lxml. Without it, files are skipped and the hook lets writes through.
Nothing is fetched: documents are checked only against the bundled DTDs, which
build_dtds.py flattens because libxml2 can't load the OASIS modules directly.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

try:
    from lxml import etree
except ImportError:
    etree = None

DTD_ROOT = Path(__file__).resolve().parent.parent / "dtd"
DITA_SUFFIXES = (".dita", ".ditamap")
DOCTYPE = re.compile(r'<!DOCTYPE\s+\S+\s+PUBLIC\s+["\']([^"\']+)["\']')
INTERNAL_SUBSET = re.compile(r"<!DOCTYPE[^>\[]*\[")
MAX_REPORTED = 10


def dtd_for(content: str):
    """The bundled DTD for a document's doctype, or None if it has no match."""
    declared = DOCTYPE.search(content)
    index = json.loads((DTD_ROOT / "index.json").read_text())
    name = index.get(declared.group(1)) if declared else None
    return etree.DTD(str(DTD_ROOT / name)) if name else None


def undefined_entities(root) -> list[str]:
    return [
        f"line {node.sourceline}: Entity '{node.name}' not defined. Write special "
        "characters as numeric references"
        for node in root.iter(etree.Entity)
    ]


def check(content: bytes) -> tuple[str, list[str]]:
    """("valid" | "invalid" | "skipped", messages)."""
    if etree is None:
        return "skipped", ["lxml is not installed"]
    text = content.decode("utf-8", errors="replace")
    if INTERNAL_SUBSET.search(text):
        return "invalid", ["DOCTYPE has an internal subset, which DITA doesn't need"]
    # The doctype isn't loaded: entities stay as nodes and the DTD is applied
    # afterwards, so nothing here is expanded or fetched.
    parser = etree.XMLParser(load_dtd=False, no_network=True, resolve_entities=False)
    try:
        root = etree.fromstring(content, parser)
    except etree.XMLSyntaxError as error:
        return "invalid", [f"line {e.line}: {e.message}" for e in error.error_log]
    dtd = dtd_for(text)
    if dtd is None:
        return "skipped", ["no standard DITA doctype"]
    problems = undefined_entities(root)
    if not dtd.validate(root):
        problems += [f"line {e.line}: {e.message}" for e in dtd.error_log]
    return ("invalid", problems[:MAX_REPORTED]) if problems else ("valid", [])


def run_files(paths: list[str]) -> int:
    failed = False
    for path in paths:
        status, messages = check(Path(path).read_bytes())
        print(f"{path}: {status}")
        for message in messages:
            print(f"  {message}")
        failed = failed or status == "invalid"
    return 1 if failed else 0


def run_hook() -> int:
    try:
        tool_input = json.load(sys.stdin).get("tool_input") or {}
        name, content = tool_input.get("name", ""), tool_input.get("content", "")
        if not name.endswith(DITA_SUFFIXES):
            return 0
        status, messages = check(content.encode("utf-8"))
    except Exception as error:  # a broken check must not block the write
        print(f"DITA validation skipped: {error!r}", file=sys.stderr)
        return 0
    if status == "invalid":
        reason = (
            f"{name} isn't valid DITA, so it wasn't written. Fix these and try "
            "again:\n" + "\n".join(messages)
        )
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": reason,
                    }
                }
            )
        )
    return 0


def main(arguments: list[str]) -> int:
    if arguments == ["--hook"]:
        return run_hook()
    if not arguments or arguments[0].startswith("-"):
        print(__doc__)
        return 2
    return run_files(arguments)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
