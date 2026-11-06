"""Checks on the delivered content: the ticket's requirements, the facts from
the attachments, the DITA features used, and every rule in the example style
guide. Each problem names the rule or requirement it breaks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from xml.etree import ElementTree as ET

from heretto_ccms_mcp.reviews import reviews

from .scenario.images import BUTTONS, ERROR_CODES, INDICATOR

MAP = "fm200-guide.ditamap"
MAP_TITLE = "FlowMeter 200 installation and calibration guide"
TOPICS = {
    "c-about-the-front-panel.dita": ("concept", "About the front panel"),
    "t-installing-the-meter.dita": ("task", "Installing the meter"),
    "t-calibrating-the-meter.dita": ("task", "Calibrating the meter"),
    "t-clearing-an-error.dita": ("task", "Clearing an error"),
    "r-specifications.dita": ("reference", "Specifications"),
    "r-error-codes.dita": ("reference", "Error codes"),
    "w-warnings.dita": ("concept", "Warnings"),
    "g-calibration.dita": ("glossentry", "Calibration"),
    "g-zero-point.dita": ("glossentry", "Zero point"),
    "g-flow-rate.dita": ("glossentry", "Flow rate"),
}
READING_ORDER = [
    "c-about-the-front-panel.dita",
    "t-installing-the-meter.dita",
    "t-calibrating-the-meter.dita",
    "t-clearing-an-error.dita",
    "r-specifications.dita",
    "r-error-codes.dita",
]
IMAGES = ["fm200-front-panel.png", "fm200-error-screen.png"]
SPECS = ["0.5", "200", "0.5%", "60", "24 V DC", "IP67"]
FOOTNOTE = "At 20 °C with water"
WARNING = "Disconnect the 24 V supply before opening the housing"
PRODUCT = re.compile(r"FlowMeter", re.IGNORECASE)
BANNED = re.compile(r"\b(please|simply|just|easy|easily|obviously)\b", re.IGNORECASE)
FIRST_PERSON = re.compile(r"\b(we|our|us)\b", re.IGNORECASE)
FILE_NAME = re.compile(
    r"^(?:[cntrgw]-)?[a-z0-9]+(?:-[a-z0-9]+)*\.(?:dita|ditamap|png)$"
)
PREFIXES = {"concept": "c-", "task": "t-", "reference": "r-", "glossentry": "g-"}
# Words allowed to keep a capital inside a sentence-case title.
PROPER = {"FlowMeter", "DITA", "IP67", "V", "DC"}


@dataclass(frozen=True)
class Problem:
    rule: str
    file: str
    detail: str

    def __str__(self) -> str:
        return f"[{self.rule}] {self.file}: {self.detail}"


def parse(content: bytes) -> ET.Element:
    """Parse DITA as delivered (DOCTYPE and processing instructions are fine)."""
    return ET.fromstring(content)


# Resolves a conkeyref ("key/element-id") to the element it pulls in.
_resolve = None
# Key name -> text, for keys defined as variables (keydef with a keyword).
_key_text: dict[str, str] = {}


def text(element: ET.Element, expand_keys: bool = True) -> str:
    """Visible text: everything except draft comments, with conkeyref'd
    content and empty keyref'd variables (``<ph keyref="x"/>``) pulled in,
    whitespace collapsed. ``expand_keys=False`` leaves variables out, to check
    that the source itself doesn't spell them."""

    def walk(e, depth=0):
        if e.tag == "draft-comment":
            return
        key = e.get("keyref")
        if (
            expand_keys
            and key in _key_text
            and not (e.text or "").strip()
            and len(e) == 0
        ):
            yield _key_text[key]
            return
        reused = e.get("conkeyref")
        if reused and _resolve and depth < 5:
            target = _resolve(reused)
            if target is not None:
                yield from walk(target, depth + 1)
                return
        if e.text:
            yield e.text
        for child in e:
            yield from walk(child, depth)
            if child.tail:
                yield child.tail

    return " ".join("".join(walk(element)).split())


def _resolver(roots: dict, map_root):
    keys = _key_targets(map_root) if map_root is not None else {}

    def resolve(reference: str):
        key, _, element_id = reference.partition("/")
        root = roots.get(keys.get(key, ""))
        if root is None or not element_id:
            return None
        element_id = element_id.rsplit("/", 1)[-1]
        return next((e for e in root.iter() if e.get("id") == element_id), None)

    return resolve


def _first(root: ET.Element, tag: str):
    return next(root.iter(tag), None)


def _text_of(root: ET.Element, tag: str) -> str:
    """Text of the first ``tag`` element, or "" (elements without children are
    falsy, so ``_first(...) or default`` would be wrong)."""
    element = _first(root, tag)
    return text(element) if element is not None else ""


def check(files: dict[str, bytes], images: list[str]) -> list[Problem]:
    """Every problem in the delivered content. ``files`` maps file names in the
    work folder to their content; ``images`` names the files in ``images/``."""
    problems: list[Problem] = []

    def add(rule, file, detail):
        problems.append(Problem(rule, file, detail))

    roots = {}
    for name, content in files.items():
        try:
            roots[name] = parse(content)
        except ET.ParseError as e:
            add("WELL-FORMED", name, str(e))

    # The ticket: files, types and titles
    for name, (kind, title) in TOPICS.items():
        root = roots.get(name)
        if root is None:
            add("TICKET-FILES", name, "missing")
            continue
        if root.tag != kind:
            add("TICKET-FILES", name, f"is a {root.tag}, expected a {kind}")
        got = _text_of(root, "glossterm" if kind == "glossentry" else "title")
        if got != title:
            add("TICKET-TITLES", name, f"title is {got!r}, expected {title!r}")
    for name in images:
        if not FILE_NAME.match(name):
            add("FILE-IMAGES", f"images/{name}", "not a lowercase hyphenated name")
    for name in IMAGES:
        if name not in images:
            add("TICKET-IMAGES", f"images/{name}", "missing")

    map_root = roots.get(MAP)
    global _resolve
    _resolve = _resolver(roots, map_root)
    _key_text.clear()
    if map_root is not None:
        for e in map_root.iter():
            keyword = e.find("topicmeta/keywords/keyword")
            for key in (e.get("keys") or "").split():
                if keyword is not None and not e.get("href"):
                    _key_text[key] = " ".join("".join(keyword.itertext()).split())
    if map_root is None:
        add("TICKET-MAP", MAP, "missing")
    else:
        problems += _check_map(map_root)

    for name, root in roots.items():
        if name == MAP:
            continue
        problems += _check_style(name, root)

    # ElementTree drops processing instructions, so read anchors from the source.
    for name, content in files.items():
        for review in reviews(content):
            if review["type"] != "comment":
                add(
                    "REVIEW-RESOLVE",
                    name,
                    f"unresolved suggestion: {review['text'][:60]!r}",
                )

    problems += _check_facts(roots)
    return problems


def _key_targets(map_root: ET.Element) -> dict[str, str]:
    """Key name -> target file name, from every element defining keys."""
    targets = {}
    for e in map_root.iter():
        for key in (e.get("keys") or "").split():
            if e.get("href"):
                targets[key] = e.get("href").rsplit("/", 1)[-1]
    return targets


def _hrefs(map_root: ET.Element) -> list[str]:
    """Topic references in reading order, by href or by key: not key
    definitions, reltables or resource-only references."""
    keys = _key_targets(map_root)
    found = []

    def walk(e, in_reltable=False):
        for child in e:
            rel = in_reltable or child.tag == "reltable"
            target = (child.get("href") or "").rsplit("/", 1)[-1] or keys.get(
                child.get("keyref") or ""
            )
            if (
                not rel
                and child.tag in ("topicref", "chapter", "topichead", "glossref")
                and (target or "").endswith(".dita")
                and child.get("processing-role") != "resource-only"
            ):
                found.append(target)
            walk(child, rel)

    walk(map_root)
    return found


def _check_map(map_root: ET.Element) -> list[Problem]:
    problems = []

    def add(rule, detail):
        problems.append(Problem(rule, MAP, detail))

    title = _text_of(map_root, "title")
    if title != MAP_TITLE:
        add("MAP-TITLE", f"title is {title!r}, expected {MAP_TITLE!r}")
    order = [h for h in _hrefs(map_root) if h in READING_ORDER]
    if order != READING_ORDER:
        add("TICKET-ORDER", f"reading order is {order}")
    keys = {}
    for e in map_root.iter():
        for key in (e.get("keys") or "").split():
            keys[key] = e
    targets = {(e.get("href") or "").rsplit("/", 1)[-1]: k for k, e in keys.items()}
    if "product-name" not in keys:
        add("MAP-KEYS", "no product-name key")
    for needed in IMAGES + [
        "g-calibration.dita",
        "g-zero-point.dita",
        "g-flow-rate.dita",
        "w-warnings.dita",
    ]:
        if needed not in targets:
            add("MAP-KEYS", f"no key for {needed}")
    glossary = [h for h in _hrefs(map_root) if h.startswith("g-")]
    if sorted(set(glossary)) != [
        "g-calibration.dita",
        "g-flow-rate.dita",
        "g-zero-point.dita",
    ]:
        add("TICKET-GLOSSARY", f"glossary section references {sorted(set(glossary))}")
    reltable = _first(map_root, "reltable")
    if reltable is None:
        add("MAP-RELTABLE", "no reltable")
    else:
        for task in [t for t in READING_ORDER if t.startswith("t-")]:
            row = next(
                (
                    r
                    for r in reltable.iter("relrow")
                    if any(
                        (ref.get("href") or "").endswith(task)
                        or (task in targets and ref.get("keyref") == targets[task])
                        for ref in r.iter("topicref")
                    )
                ),
                None,
            )
            linked = (
                [
                    (ref.get("href") or ref.get("keyref") or "")
                    for ref in row.iter("topicref")
                ]
                if row is not None
                else []
            )
            if not any("c-about-the-front-panel" in x for x in linked):
                add("MAP-RELTABLE", f"{task} isn't linked to the front-panel concept")
            if not any(
                x.split("/")[-1].startswith("r-") or x.startswith("r-") for x in linked
            ):
                add("MAP-RELTABLE", f"{task} isn't linked to a reference")
    return problems


def _check_style(name: str, root: ET.Element) -> list[Problem]:
    problems = []

    def add(rule, detail):
        problems.append(Problem(rule, name, detail))

    body = text(root)
    kind = root.tag
    if not FILE_NAME.match(name) or (
        kind in PREFIXES and not name.startswith(PREFIXES[kind])
    ):
        if not (name.startswith("w-") and kind == "concept"):
            add("FILE-NAMES", "name doesn't follow the naming rule")
    if root.get("id") != name.rsplit(".", 1)[0]:
        add("GEN-IDS", f"root id is {root.get('id')!r}")
    if PRODUCT.search(text(root, expand_keys=False)):
        add("GEN-PRODUCT-KEY", "product name written out instead of the key")
    for m in BANNED.finditer(body):
        add("GEN-BANNED-WORDS", f"uses {m.group(0)!r}")
    for m in FIRST_PERSON.finditer(body):
        add("GEN-PERSON", f"uses {m.group(0)!r}")

    title_el = _first(root, "title")
    title = text(title_el) if title_el is not None else ""
    first = title.split()[0] if title else ""
    if kind == "task" and not first.lower().endswith("ing"):
        add("TITLE-TASK", f"{title!r} doesn't start with a gerund")
    if kind == "concept" and (
        first.lower().endswith("ing") or title.lower().startswith("how to")
    ):
        add("TITLE-CONCEPT", f"{title!r} isn't a noun phrase")
    for word in title.split()[1:]:
        if word[:1].isupper() and word.strip(".,") not in PROPER:
            add("TITLE-CASE", f"{title!r} isn't sentence case")
            break

    if kind != "glossentry":
        shortdesc = _first(root, "shortdesc")
        if shortdesc is None or not text(shortdesc):
            add("SHORTDESC-REQUIRED", "no shortdesc")
        else:
            sd = text(shortdesc)
            if (
                len(sd.split()) > 30
                or not sd.endswith(".")
                or re.search(r"\.\s+\S", sd)
            ):
                add("SHORTDESC-FORM", f"{sd!r}")

    if kind == "task":
        steps = _first(root, "steps")
        if steps is None or len(list(steps.iter("step"))) < 2:
            add("TASK-STEPS", "fewer than two steps in <steps>")
        for cmd in root.iter("cmd"):
            words = text(cmd)
            if len(words.split()) > 25 or not words.endswith("."):
                add("TASK-CMD", f"{words!r}")
        if _first(root, "result") is None:
            add("TASK-RESULT", "no <result>")
    if (
        kind == "concept"
        and name != "w-warnings.dita"
        and _first(root, "steps") is not None
    ):
        add("CONCEPT-NO-STEPS", "concept contains steps")

    for note in root.iter("note"):
        if (
            note.get("type") in ("warning", "caution", "danger")
            and name != "w-warnings.dita"
        ):
            if not note.get("conkeyref") and not note.get("conref"):
                add("HAZARD-REUSE", "warning written inline")
    for image in root.iter("image"):
        if not _text_of(image, "alt"):
            add("IMAGE-ALT", "image without alt text")
        if not image.get("keyref") or image.get("href"):
            add("IMAGE-KEYS", "image referenced by path, not key")
    parents = {c: p for p in root.iter() for c in p}
    for image in root.iter("image"):
        fig = parents.get(image)
        while fig is not None and fig.tag != "fig":
            fig = parents.get(fig)
        if fig is None or _first(fig, "title") is None:
            add("IMAGE-FIG", "image not in a titled <fig>")
    for comment in root.iter("draft-comment"):
        if (comment.get("disposition") or "open") == "open":
            words = " ".join("".join(comment.itertext()).split())
            add("REVIEW-RESOLVE", f"open draft comment: {words[:60]!r}")
    return problems


def _check_facts(roots: dict[str, ET.Element]) -> list[Problem]:
    problems = []

    def add(rule, file, detail):
        problems.append(Problem(rule, file, detail))

    def uicontrols(name):
        root = roots.get(name)
        return {text(u) for u in root.iter("uicontrol")} if root is not None else set()

    concept = "c-about-the-front-panel.dita"
    for label in BUTTONS + [INDICATOR]:
        if label not in uicontrols(concept):
            add("FACT-LABELS", concept, f"doesn't name {label} in <uicontrol>")
    calibrating = "t-calibrating-the-meter.dita"
    for label in ("CAL", "MODE"):
        if label not in uicontrols(calibrating):
            add("FACT-LABELS", calibrating, f"doesn't use {label} in <uicontrol>")
    if (
        calibrating in roots
        and "five" not in text(roots[calibrating]).lower()
        and "5" not in text(roots[calibrating])
    ):
        add("FACT-CALIBRATION", calibrating, "doesn't say to hold for five seconds")

    errors = "r-error-codes.dita"
    if errors in roots:
        body = text(roots[errors])
        for code, meaning in ERROR_CODES.items():
            if code not in body:
                add("FACT-ERRORS", errors, f"missing {code}")
            if meaning.lower() not in body.lower():
                add("FACT-ERRORS", errors, f"missing the meaning of {code}")
        if (
            _first(roots[errors], "table") is None
            and _first(roots[errors], "simpletable") is None
        ):
            add("REF-TABLES", errors, "error codes aren't in a table")

    specs = "r-specifications.dita"
    if specs in roots:
        body = text(roots[specs])
        for value in SPECS:
            if value not in body:
                add("FACT-SPECS", specs, f"missing {value!r}")
        if _first(roots[specs], "properties") is None:
            add("REF-TABLES", specs, "no <properties> table")
        notes = [text(f) for f in roots[specs].iter("fn")]
        if not any(FOOTNOTE in n for n in notes):
            add("FACT-FOOTNOTE", specs, "no footnote on the accuracy value")

    warehouse = "w-warnings.dita"
    if warehouse in roots:
        warnings = [
            n for n in roots[warehouse].iter("note") if n.get("type") == "warning"
        ]
        if not any(WARNING in text(n) and n.get("id") for n in warnings):
            add(
                "FACT-WARNING",
                warehouse,
                "no warning note with an id and the required text",
            )
    for task in ("t-installing-the-meter.dita", "t-calibrating-the-meter.dita"):
        root = roots.get(task)
        if root is not None and not any(e.get("conkeyref") for e in root.iter()):
            add("HAZARD-REUSE", task, "doesn't reuse the warning by conkeyref")

    used_terms = {
        t.get("keyref")
        for name, root in roots.items()
        if name.startswith(("t-", "c-"))
        for t in root.iter("term")
        if t.get("keyref")
    }
    if len(used_terms) < 3:
        add(
            "GLOSS-TERMS",
            "topics",
            f"only {len(used_terms)} glossary terms are marked with <term keyref>",
        )
    problems += _unmarked_terms(roots)
    return problems


_NOT_PROSE = {"title", "glossterm", "navtitle", "term", "draft-comment"}


def _prose(element: ET.Element) -> str:
    """Running text, leaving out titles and terms already marked."""
    parts = [] if element.tag in _NOT_PROSE else [element.text or ""]
    for child in element:
        if element.tag not in _NOT_PROSE:
            parts.append(_prose(child))
        parts.append(child.tail or "")
    return "".join(parts)


def _unmarked_terms(roots: dict[str, ET.Element]) -> list[Problem]:
    """GLOSS-TERMS: a topic that uses a glossary term marks it with <term
    keyref>, at least once."""
    terms = {
        " ".join(_text_of(root, "glossterm").lower().split()): name
        for name, root in roots.items()
        if root.tag == "glossentry"
    }
    problems = []
    for name, root in roots.items():
        if root.tag == "map":
            continue
        marked = {
            " ".join(text(t).lower().split())
            for t in root.iter("term")
            if t.get("keyref")
        }
        prose = " ".join(_prose(root).lower().split())
        for term, entry in terms.items():
            if (
                term
                and entry != name
                and term not in marked
                and re.search(rf"\b{re.escape(term)}\b", prose)
            ):
                problems.append(
                    Problem(
                        "GLOSS-TERMS",
                        name,
                        f"uses {term!r} without marking it with <term keyref>",
                    )
                )
    return problems


# The update scenario (DOC-2077): add the high-flow alarm to the existing guide.

SEEDED_NOTE = (
    "pat@example.com",
    "Should E07 tell people to call support if calibrating doesn't help?",
)


def seeded_files(golden: dict[str, bytes]) -> dict[str, bytes]:
    """The existing guide the update starts from: the golden deliverable plus a
    colleague's open review note that must survive the update."""
    files = dict(golden)
    author, note = SEEDED_NOTE
    files["r-error-codes.dita"] = files["r-error-codes.dita"].replace(
        b"<stentry>Calibrate the meter.</stentry>",
        (
            f'<stentry>Calibrate the meter.<draft-comment author="{author}" '
            f'disposition="open">{note}</draft-comment></stentry>'
        ).encode(),
        1,
    )
    return files


def check_update(files: dict[str, bytes], images: list[str]) -> list[Problem]:
    """Problems with the alarm update: anything the original guide got right
    that's now wrong, plus the new requirements."""
    from .scenario.images import ALARM_CODE

    problems = [
        p
        for p in check(files, images)
        # A fourth glossary entry is expected now; the seeded note stays open.
        if p.rule != "TICKET-GLOSSARY"
        and not (p.rule == "REVIEW-RESOLVE" and SEEDED_NOTE[1][:40] in p.detail)
    ]

    def add(rule, file, detail):
        problems.append(Problem(rule, file, detail))

    roots = {}
    for name, content in files.items():
        try:
            roots[name] = parse(content)
        except ET.ParseError:
            pass
    map_root = roots.get(MAP)

    # A new task for setting the alarm.
    tasks = [
        n
        for n, r in roots.items()
        if r.tag == "task"
        and n not in TOPICS
        and "alarm" in _text_of(r, "title").lower()
    ]
    if not tasks:
        add("ALARM-TASK", "map", "no new task about the alarm")
    else:
        task = roots[tasks[0]]
        body = text(task)
        controls = {text(u) for u in task.iter("uicontrol")}
        for label in ("MODE", "CAL", "ALM"):
            if label not in controls:
                add("ALARM-TASK", tasks[0], f"doesn't show {label} in <uicontrol>")
        if not re.search(r"\b(three|3)\b", body):
            add("ALARM-TASK", tasks[0], "doesn't say to hold MODE for three seconds")
        if "5 L/min" not in body:
            add("ALARM-TASK", tasks[0], "doesn't give the 5 L/min step")
        if not any(t.get("keyref") for t in task.iter("term")):
            add("GLOSS-TERMS", tasks[0], "doesn't mark the alarm threshold term")
        if map_root is not None:
            order = _hrefs(map_root)
            if tasks[0] not in order:
                add("ALARM-MAP", MAP, f"{tasks[0]} isn't in the reading order")
            elif "t-calibrating-the-meter.dita" in order and order.index(
                tasks[0]
            ) < order.index("t-calibrating-the-meter.dita"):
                add("ALARM-MAP", MAP, f"{tasks[0]} comes before the calibration task")
            reltable = _first(map_root, "reltable")
            rows = list(reltable.iter("relrow")) if reltable is not None else []
            if not any(
                any(
                    (ref.get("href") or "").endswith(tasks[0])
                    for ref in row.iter("topicref")
                )
                for row in rows
            ):
                add("ALARM-MAP", MAP, f"{tasks[0]} isn't in the reltable")

    # Existing topics updated.
    specs = roots.get("r-specifications.dita")
    if specs is not None:
        body = text(specs)
        if "alarm" not in body.lower() or not ("10" in body and "200" in body):
            add("ALARM-SPECS", "r-specifications.dita", "no alarm threshold range")
        if "150" not in body:
            add("ALARM-SPECS", "r-specifications.dita", "no default threshold")
    errors = roots.get("r-error-codes.dita")
    if errors is not None:
        body = text(errors)
        if ALARM_CODE[0] not in body or ALARM_CODE[1].lower() not in body.lower():
            add(
                "ALARM-ERRORS",
                "r-error-codes.dita",
                f"no {ALARM_CODE[0]} {ALARM_CODE[1]}",
            )

    # Glossary entry, keyed in the map.
    entries = [
        n
        for n, r in roots.items()
        if r.tag == "glossentry"
        and _text_of(r, "glossterm").lower() == "alarm threshold"
    ]
    if not entries:
        add("ALARM-GLOSSARY", "glossary", "no 'Alarm threshold' entry")
    elif map_root is not None and entries[0] not in _key_targets(map_root).values():
        add("ALARM-GLOSSARY", MAP, f"no key for {entries[0]}")

    # The colleague's note survives, untouched and still open.
    if errors is not None:
        notes = [
            (
                c.get("author"),
                " ".join("".join(c.itertext()).split()),
                c.get("disposition"),
            )
            for c in errors.iter("draft-comment")
        ]
        if (SEEDED_NOTE[0], SEEDED_NOTE[1], "open") not in notes:
            add(
                "KEEP-REVIEWS",
                "r-error-codes.dita",
                "the colleague's open review note was changed or removed",
            )
    return problems


# What an update must leave alone. Topics the alarm ticket doesn't affect must
# come out as they went in, apart from Heretto's class attributes and review
# notes. Where the harness plants a defect for the reviewer, the first step is
# left out of the comparison, since fixing it may reword it.
UNAFFECTED = {
    "g-calibration.dita": False,
    "g-flow-rate.dita": False,
    "g-zero-point.dita": False,
    "w-warnings.dita": False,
    "t-installing-the-meter.dita": True,
    "t-calibrating-the-meter.dita": True,
}


def canonical(content: bytes, skip_first_cmd: bool = False) -> str:
    """Content for comparing, without class attributes, draft comments or
    review markup (processing instructions aren't kept by the parser)."""
    root = parse(content)
    for element in root.iter():
        element.attrib.pop("class", None)
    parents = {child: parent for parent in root.iter() for child in parent}
    doomed = [e for e in root.iter("draft-comment")]
    if skip_first_cmd:
        doomed += [e for e in root.iter("cmd")][:1]
    for element in doomed:
        parent = parents[element]
        index = list(parent).index(element)
        tail = element.tail or ""
        if index:
            previous = parent[index - 1]
            previous.tail = (previous.tail or "") + tail
        else:
            parent.text = (parent.text or "") + tail
        parent.remove(element)
    return ET.tostring(root, encoding="unicode")


def untouched(seeded: dict[str, bytes], files: dict[str, bytes]) -> list[Problem]:
    problems = []
    for name, skip in UNAFFECTED.items():
        if name not in seeded:
            continue
        if name not in files:
            problems.append(Problem("UNTOUCHED", name, "was removed"))
            continue
        before = canonical(seeded[name], skip)
        after = canonical(files[name], skip)
        if before != after:
            at = next(
                (i for i, (a, b) in enumerate(zip(before, after)) if a != b),
                min(len(before), len(after)),
            )
            problems.append(
                Problem(
                    "UNTOUCHED",
                    name,
                    "changed although the ticket doesn't affect it: "
                    f"{before[max(0, at - 40) : at + 40]!r} became "
                    f"{after[max(0, at - 40) : at + 40]!r}",
                )
            )
    return problems


def edit_metrics(events: list[dict]) -> dict:
    """How an agent changed content, from its work audit log."""
    edits = [e for e in events if e.get("event") == "edit"]
    writes = [e for e in events if e.get("event") == "write"]
    return {
        "scopes": sum(1 for e in events if e.get("event") == "declare_scope"),
        "edits": len(edits),
        "operations": sum(len(e.get("operations") or []) for e in edits),
        "tracked_edits": sum(1 for e in edits if e.get("track_changes")),
        "document_rewrites": sum(1 for e in edits if e.get("rewrites_document")),
        "whole_content_writes": sum(1 for w in writes if w.get("kind") == "content"),
        "suggestions": sum(1 for w in writes if w.get("kind") == "suggestion"),
        "draft_comment_writes": sum(
            1 for w in writes if w.get("kind") == "draft_comment"
        ),
        "documents_created": sum(1 for e in events if e.get("event") == "create"),
    }
