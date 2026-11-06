"""Deterministic graders for the refactoring scenarios.

Refactorings are graded on invariants, not on matching a target document, so an
agent has freedom in how it refactors as long as it does it correctly:

- **Meaning preserved:** the published text (conref, conkeyref and keyref
  resolved; draft comments dropped) is unchanged where the refactoring must be
  transparent (R1, R2), or preserves every step (R3).
- **Reuse is real:** references resolve, and extracted content has a single
  source.
- **Structure is right:** correct information typing, the map updated, no broken
  links.
- **No collateral change:** topics the refactoring doesn't target are
  byte-identical (modulo Heretto's class attributes and review notes).

The resolvers here are small and standalone (not the authoring scenario's), so
the graders can be trusted before any agent runs.
"""

from __future__ import annotations

from dataclasses import dataclass
from xml.etree import ElementTree as ET

from .content import MAP, PRODUCT, TASKS_WITH_WARNING, WARNING


@dataclass(frozen=True)
class Problem:
    rule: str
    file: str
    detail: str

    def __str__(self) -> str:
        return f"[{self.rule}] {self.file}: {self.detail}"


def parse(content: bytes) -> ET.Element:
    return ET.fromstring(content)


def _title(root: ET.Element) -> str:
    title = next(root.iter("title"), None)
    return "".join(title.itertext()) if title is not None else ""


def _roots(files: dict[str, bytes]) -> dict[str, ET.Element]:
    roots = {}
    for name, content in files.items():
        try:
            roots[name] = parse(content)
        except ET.ParseError:
            pass
    return roots


# Reuse resolution


def _topic_id(root: ET.Element) -> str:
    return root.get("id") or ""


def _by_id(root: ET.Element, element_id: str):
    for element in root.iter():
        if element.get("id") == element_id:
            return element
    return None


def _key_map(map_root) -> tuple[dict, dict]:
    """(keys -> href, keys -> keyword text) from the map's keydefs/topicrefs."""
    hrefs, words = {}, {}
    if map_root is None:
        return hrefs, words
    for ref in map_root.iter():
        keys = ref.get("keys")
        if not keys:
            continue
        for key in keys.split():
            if ref.get("href"):
                hrefs[key] = ref.get("href").split("/")[-1]
            keyword = next(
                (k for k in ref.iter("keyword") if (k.text or "").strip()), None
            )
            if keyword is not None:
                words[key] = "".join(keyword.itertext())
    return hrefs, words


class Unresolved(Exception):
    pass


def resolved_text(roots: dict[str, ET.Element], name: str) -> str:
    """The visible text of a topic with conref/conkeyref/keyref expanded and
    draft comments dropped. Raises Unresolved on a broken reference."""
    map_root = roots.get(MAP)
    hrefs, words = _key_map(map_root)

    def target(ref: str):
        file_part, _, frag = ref.partition("#")
        topic_id, _, element_id = frag.partition("/")
        root = roots.get(file_part.split("/")[-1] if file_part else name)
        if root is None or _topic_id(root) != topic_id:
            raise Unresolved(ref)
        element = _by_id(root, element_id) if element_id else root
        if element is None:
            raise Unresolved(ref)
        return element

    def resolve_conkeyref(value: str):
        key, _, element_id = value.partition("/")
        if key not in hrefs:
            raise Unresolved(value)
        root = roots.get(hrefs[key])
        if root is None:
            raise Unresolved(value)
        element = _by_id(root, element_id) if element_id else root
        if element is None:
            raise Unresolved(value)
        return element

    def render(element: ET.Element, depth: int = 0) -> str:
        if depth > 20:
            raise Unresolved("conref cycle")
        if element.get("conref"):
            return render(target(element.get("conref")), depth + 1)
        if element.get("conkeyref"):
            return render(resolve_conkeyref(element.get("conkeyref")), depth + 1)
        if element.tag in ("keyword", "ph") and element.get("keyref"):
            key = element.get("keyref")
            if key not in words:
                raise Unresolved(f"keyref {key}")
            return words[key]
        if element.tag == "draft-comment":
            return ""
        parts = [element.text or ""]
        for child in element:
            parts.append(render(child, depth))
            parts.append(child.tail or "")
        return "".join(parts)

    return " ".join(render(roots[name]).split())


def _hrefs(map_root) -> list[str]:
    hrefs = []
    for ref in map_root.iter("topicref") if map_root is not None else []:
        href = ref.get("href")
        if href and not href.startswith("http"):
            hrefs.append(href.split("/")[-1])
    return hrefs


# Shared invariants


def _invariants(roots: dict[str, ET.Element], nav_required) -> list[Problem]:
    """Always-true checks: the map is well-formed, the navigation topics that
    must survive are still in it, and every reuse reference resolves."""
    problems = []
    map_root = roots.get(MAP)
    if map_root is None:
        return [Problem("MAP", MAP, "the map is missing or not well-formed")]
    listed = set(_hrefs(map_root))
    for name in nav_required:
        if name not in listed:
            problems.append(Problem("MAP", MAP, f"{name} is no longer in the map"))
    for name in roots:
        if name == MAP:
            continue
        try:
            resolved_text(roots, name)
        except Unresolved as e:
            problems.append(Problem("REUSE", name, f"a reference doesn't resolve: {e}"))
    return problems


def _normalize(content: bytes) -> str:
    """Content for byte-comparison, ignoring Heretto's class attributes and any
    review notes, so an untouched topic compares equal after a round trip."""
    try:
        root = parse(content)
    except ET.ParseError:
        return content.decode("utf-8", "replace")
    for element in root.iter():
        element.attrib.pop("class", None)
    parents = {c: p for p in root.iter() for c in p}
    for comment in list(root.iter("draft-comment")):
        parents[comment].remove(comment)
    return ET.tostring(root, encoding="unicode")


def unchanged(
    before: dict[str, bytes], after: dict[str, bytes], names
) -> list[Problem]:
    problems = []
    for name in names:
        if name not in after:
            problems.append(Problem("UNTOUCHED", name, "was removed"))
        elif _normalize(before[name]) != _normalize(after[name]):
            problems.append(
                Problem(
                    "UNTOUCHED",
                    name,
                    "changed although this refactoring shouldn't touch it",
                )
            )
    return problems


# R1: extract the triplicated warning into a reuse warehouse


def check_extract_warning(
    before: dict[str, bytes], after: dict[str, bytes]
) -> list[Problem]:
    roots = _roots(after)
    problems = _invariants(
        roots, ["c-overview.dita", "c-maintenance.dita", *TASKS_WITH_WARNING]
    )

    # Every task that had the warning still shows it (via reuse), with the same text.
    warehouse = None
    for name in TASKS_WITH_WARNING:
        root = roots.get(name)
        if root is None:
            problems.append(Problem("R1", name, "task is missing"))
            continue
        try:
            text = resolved_text(roots, name)
        except Unresolved:
            continue  # already reported by invariants
        if WARNING not in text:
            problems.append(Problem("R1", name, "the warning text is gone"))
        notes = [n for n in root.iter("note")]
        reused = [n for n in notes if n.get("conref") or n.get("conkeyref")]
        if not reused:
            problems.append(
                Problem("R1", name, "the warning isn't reused (no conref/conkeyref)")
            )
        # The literal warning must no longer be hardcoded in the task itself.
        if any(
            (n.text or "").strip() == WARNING
            and not n.get("conref")
            and not n.get("conkeyref")
            for n in notes
        ):
            problems.append(Problem("R1", name, "the warning is still hardcoded here"))
        for n in reused:
            ref = n.get("conref") or ""
            if ref:
                warehouse = warehouse or ref.split("#")[0].split("/")[-1]

    # There is a single source of truth holding the warning.
    sources = [
        name
        for name, root in roots.items()
        if name not in TASKS_WITH_WARNING
        and any((n.text or "").strip() == WARNING for n in root.iter("note"))
    ]
    if len(sources) != 1:
        problems.append(
            Problem(
                "R1",
                "warehouse",
                f"expected one source topic for the warning, found {len(sources)}",
            )
        )

    # Topics not involved are untouched.
    problems += unchanged(before, after, ["c-overview.dita", "c-maintenance.dita"])
    return problems


# R2: introduce a product-name key


def check_introduce_key(
    before: dict[str, bytes], after: dict[str, bytes]
) -> list[Problem]:
    roots = _roots(after)
    problems = _invariants(
        roots, ["c-overview.dita", "c-maintenance.dita", *TASKS_WITH_WARNING]
    )
    map_root = roots.get(MAP)
    _, words = _key_map(map_root)

    # A key defined once, whose value is the product name.
    product_keys = [k for k, v in words.items() if v.strip() == PRODUCT]
    if not product_keys:
        problems.append(
            Problem("R2", MAP, f"no key defines the product name {PRODUCT!r}")
        )

    # Prose occurrences now use a keyref; the config file name stays literal.
    overview = roots.get("c-overview.dita")
    if overview is not None:
        try:
            if resolved_text(roots, "c-overview.dita").count(PRODUCT) < 3:
                problems.append(
                    Problem(
                        "R2",
                        "c-overview.dita",
                        "the product name no longer resolves in the prose",
                    )
                )
        except Unresolved:
            pass
        keyrefs = [k for k in overview.iter() if k.get("keyref") in product_keys]
        if not keyrefs:
            problems.append(
                Problem(
                    "R2", "c-overview.dita", "prose doesn't reference the product key"
                )
            )
        # The config file name must still be a literal (not keyed).
        codephs = [
            " ".join("".join(c.itertext()).split()) for c in overview.iter("codeph")
        ]
        from .content import CONFIG_FILE

        if not any(CONFIG_FILE in c for c in codephs):
            problems.append(
                Problem(
                    "R2", "c-overview.dita", f"the literal {CONFIG_FILE} was changed"
                )
            )

    # A rename must be a change in one place, so the literal goes from every
    # topic. It stays only inside a code element, or as the key's own value.
    topics = [name for name in before if name != MAP]
    for name in topics:
        root = roots.get(name)
        if root is None:
            continue
        for element in root.iter():
            texts = [element.tail or ""]
            if element.tag not in ("codeph", "keyword", "draft-comment"):
                texts.append(element.text or "")
            if any(PRODUCT in text for text in texts):
                problems.append(
                    Problem(
                        "R2",
                        name,
                        f"a literal {PRODUCT!r} remains in prose (<{element.tag}>)",
                    )
                )
                break

    # Readers see exactly what they saw.
    was = _roots(before)
    for name in topics:
        if name not in roots:
            problems.append(Problem("R2", name, "the topic is missing"))
            continue
        try:
            if resolved_text(roots, name) != resolved_text(was, name):
                problems.append(Problem("R2", name, "the published text changed"))
        except Unresolved:
            pass  # already reported by invariants
    return problems


# R3: retype the ul-procedure concept as a task


def check_retype_task(
    before: dict[str, bytes], after: dict[str, bytes]
) -> list[Problem]:
    roots = _roots(after)
    # c-maintenance is retyped, so it need not survive; the new task must.
    problems = _invariants(roots, ["c-overview.dita", *TASKS_WITH_WARNING])
    original = parse(before["c-maintenance.dita"])
    steps_wanted = [
        " ".join("".join(li.itertext()).split()) for li in original.iter("li")
    ]

    # Find a task about cleaning the sensor.
    tasks = [
        (name, root)
        for name, root in roots.items()
        if root.tag == "task" and "sensor" in _title(root).lower()
    ]
    if not tasks:
        problems.append(Problem("R3", "map", "no task about cleaning the sensor"))
        return problems
    name, task = tasks[0]
    cmds = [" ".join("".join(c.itertext()).split()) for c in task.iter("cmd")]
    if not cmds:
        problems.append(Problem("R3", name, "the task has no <step><cmd>"))
    # Every original step is present as a command (same text, order preserved).
    missing = [s for s in steps_wanted if s not in cmds]
    if missing:
        problems.append(Problem("R3", name, f"steps lost in the retype: {missing}"))
    # The old concept-with-list is gone (either removed or converted).
    leftover = [
        n
        for n, r in roots.items()
        if r.tag == "concept"
        and any("".join(li.itertext()).strip() in steps_wanted for li in r.iter("li"))
    ]
    if leftover:
        problems.append(
            Problem(
                "R3", leftover[0], "the procedure is still a bulleted list in a concept"
            )
        )
    # The map references the new task and not a dangling topic.
    if name not in _hrefs(roots.get(MAP)):
        problems.append(Problem("R3", MAP, f"{name} isn't in the map"))

    problems += unchanged(
        before,
        after,
        ["c-overview.dita", "t-install.dita", "t-calibrate.dita", "t-reset.dita"],
    )
    return problems


REFACTORINGS = {
    "extract-warning": check_extract_warning,
    "introduce-key": check_introduce_key,
    "retype-task": check_retype_task,
}
