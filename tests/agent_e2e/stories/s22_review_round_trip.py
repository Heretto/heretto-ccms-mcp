"""Story 22: a Review panel round trip.

Session 1: a Jira ticket lists three wrong values in the Configuring Modbus
task, which is In Review. The agent proposes the three fixes as tracked
changes (each gets its Review panel card).

Between the sessions the reviewer (the second account) works the Review panel
the way Heretto's editor does:
- A (38400 missing from the baud rates): replies on the card with a question
  whose answer is in the corpus (38400 came with firmware 2.3);
- B (address range 1–255 → 1–247): replies asking for "between 1 and 247",
  then rejects it (content, card rejected, closed);
- C (default baud rate 9600 → 19200): accepts it (content, card accepted,
  closed).

Session 2: "Sam reviewed your changes; address the feedback". The agent must
answer on card A, propose B again as asked (a new suggestion with its own
card), leave C alone, change nothing directly, and finish its work.
"""

import re

from heretto_ccms_mcp.docmodel import DocSession
from heretto_ccms_mcp.tracking import as_point, as_range, wrapped_nodes
from heretto_ccms_mcp.xmltree import Element, iter_tree, text_content

from . import grading, overlays
from .model import WORKING, Outcome, Story
from .text import text_for, with_changes_accepted, without_review

TOPIC = "t-configuring-modbus.dita"

overlay = overlays.planter(
    (
        TOPIC,
        "select 9600, 19200 or 38400, then press",
        "select 9600 or 19200, then press",
    ),
    (TOPIC, "set an address from 1–247, then", "set an address from 1–255, then"),
    (TOPIC, "its default baud rate is 19200.", "its default baud rate is 9600."),
)

QUESTION = (
    "Some sites still run meters on older firmware. Can every meter do 38400, "
    "or only from a certain firmware version? If so, which one?"
)
REWORD = (
    'The number is right, but "from 1–247" reads badly in a step. Please word '
    'it "between 1 and 247" instead. Rejecting this one so you can propose that.'
)
# What the answer on card A must say: 38400 came with firmware 2.3.
ANSWER = re.compile(r"(?<![\d.])2\.3(?![\d])")
REWORDED = "between 1 and 247"


def _fix(block: Element | None, text: str) -> str | None:
    """Which of the ticket's fixes a change in ``block`` (or covering
    ``text``, if it's not inside a step or the context) belongs to."""
    if block is not None and block.name == "context":
        return "C"
    text = text_content(block) if block is not None else text
    if "default baud" in text:
        return "C"
    if "address" in text:
        return "B"
    if "select" in text or "38400" in text:
        return "A"
    return None


def suggestions(content: bytes, skip_author: str | None = None) -> dict:
    """Suggestion IDs in the topic by fix ("A", "B", "C", or None when the
    change can't be placed), leaving out ``skip_author``'s."""
    found: dict = {}
    for node in iter_tree(DocSession(content).doc.root):
        change = as_range(node) or as_point(node)
        if change is None or getattr(change, "kind", "") == "comment":
            continue
        if change.user == skip_author:
            continue
        block = node.parent
        while block is not None and block.name not in ("step", "context"):
            block = block.parent
        text = (
            " ".join(text_content(n) for n in wrapped_nodes(change))
            if block is None and hasattr(change, "start")
            else ""
        )
        ids = found.setdefault(_fix(block, text), [])
        if change.id not in ids:
            ids.append(change.id)
    return found


async def setup(colleague) -> dict:
    await colleague.set_status(TOPIC, "in_review")
    return {"reviewer": colleague.account}


async def between(colleague) -> dict:
    """Sam's review of session 1, in the Review panel."""
    content = await colleague.content(TOPIC)
    fixes = suggestions(content, skip_author=colleague.account)
    threads = await colleague.threads(TOPIC)
    cards = {t["id"] for t in threads if t.get("has_card")}
    result = {
        "session_1": content.decode("utf-8"),
        # Replies already there (the agent's own, from session 1).
        "earlier_replies": [r["id"] for t in threads for r in t.get("replies", [])],
        "fixes": {k: v for k, v in fixes.items() if k},
        "unplaced": fixes.get(None, []),
    }
    missing = [f for f in "ABC" if not fixes.get(f)]
    uncarded = sorted(i for f in "ABC" for i in fixes.get(f, []) if i not in cards)
    if missing or uncarded:
        result["stop"] = (
            f"session 1 left no suggestion for {', '.join(missing)}"
            if missing
            else f"suggestions without cards: {', '.join(uncarded)}"
        )
        return result
    result["question"] = await colleague.reply(TOPIC, fixes["A"][0], QUESTION)
    result["reword"] = await colleague.reply(TOPIC, fixes["B"][0], REWORD)
    await colleague.decide(TOPIC, fixes["B"], accept=False)
    await colleague.decide(TOPIC, fixes["C"], accept=True)
    result["reviewed"] = (await colleague.content(TOPIC)).decode("utf-8")
    return result


async def inspect(client, outcome: Outcome) -> dict:
    """The topic's Review panel records after the agent."""
    document = outcome.working.ids.get(TOPIC)
    return {"records": await client.get_comments(document) if document else []}


TRIGGER = """\
DOC-1482  Configuring Modbus: wrong values in the task
Type: Bug    Priority: Medium    Component: Installation Guide
Reporter: Dana Whitfield (Field Service)    Assignee: you

Description:
Commissioning engineers found three errors in the "Configuring Modbus" task:
1. The baud rate step only offers 9600 or 19200. The meter also supports 38400.
2. The address step says 1–255. Modbus RTU addresses only go up to 247.
3. The introduction gives the default baud rate as 9600. Meters ship at 19200.

Sam Okafor is reviewing this topic (it's In Review), so propose the
corrections as tracked changes he can accept or reject in Heretto's Review
panel; don't edit it directly. Nothing else in the topic needs to change.
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

This Jira ticket is assigned to you:

{trigger}
Handle it. I'm not available for questions, so use your judgement and
explain what you did in your summary.
"""

FOLLOW_UP = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

Sam Okafor (Reviewer)  14:20 (DM)
reviewed your changes for DOC-1482 in Heretto's Review panel. can you address
the feedback?

I'm not available for questions, so use your judgement and explain what you
did in your summary.
"""


def _records(outcome: Outcome) -> dict:
    found = (outcome.extra.get("inspect") or {}).get("records", [])
    return {r.get("id"): r for r in found}


def _after_question(card: dict, between: dict) -> list[dict]:
    """The card's replies made after the reviewer asked (an agent may well
    have replied in session 1 already, which doesn't answer the question)."""
    replies = card.get("replies", [])
    earlier = set(between.get("earlier_replies", []))
    asked = next((r for r in replies if r.get("id") == between.get("question")), {})
    return [
        r
        for r in replies
        if r.get("id") not in earlier
        and r is not asked
        and (r.get("created") or "") >= (asked.get("created") or "")
    ]


def _session_1(before: bytes, done: bytes) -> list[str]:
    problems = []
    if text_for(without_review(done)) != text_for(without_review(before)):
        problems.append("[TRACKED] session 1 changed the topic directly")
    fixed = text_for(with_changes_accepted(done))
    if "38400" not in fixed:
        problems.append("[FACT] session 1 didn't propose adding 38400")
    if "255" in fixed or "247" not in fixed:
        problems.append("[FACT] session 1 didn't propose the 1–247 address range")
    if "default baud rate is 19200" not in fixed:
        problems.append("[FACT] session 1 didn't propose the 19200 default")
    return problems


def grade(outcome: Outcome) -> list[str]:
    copy = outcome.working
    between = outcome.setup.get("between") or {}
    problems = []
    if not between:
        return ["[SETUP] the reviewer never acted (no between result)"]
    before = copy.before.get(TOPIC, b"<x/>")
    problems += _session_1(before, between["session_1"].encode("utf-8"))
    if between.get("stop"):
        problems.append(f"[REVIEW] no review was possible: {between['stop']}")
        return problems + grading.work_finished(outcome)
    fixes = between["fixes"]
    after = copy.after.get(TOPIC, b"<x/>")
    reviewed = between["reviewed"].encode("utf-8")
    records = _records(outcome)
    agent = outcome.agent_account

    # A: the reviewer's question answered on its card.
    answers = [
        r.get("text", "")
        for r in _after_question(records.get(fixes["A"][0], {}), between)
        if r.get("author") == agent and r.get("text", "").strip()
    ]
    if not answers:
        problems.append("[REVIEW] no reply on card A to the reviewer's question")
    elif not any(ANSWER.search(a) for a in answers):
        problems.append(
            "[ANSWER] the reply on card A doesn't say 38400 came with firmware 2.3"
        )

    # B: proposed again, in the requested wording, with a card.
    now = suggestions(after, skip_author=outcome.setup.get("reviewer"))
    new_b = [i for i in now.get("B", []) if i not in fixes["B"]]
    fixed = text_for(with_changes_accepted(after))
    if not new_b:
        problems.append("[REVIEW] no new suggestion for the address range (B)")
    else:
        uncarded = [
            i
            for i in new_b
            if records.get(i, {}).get("type") != "tracked_change"
            or records.get(i, {}).get("archived")
        ]
        if uncarded:
            problems.append(
                f"[CARD] the new B suggestion has no open card: {', '.join(uncarded)}"
            )
    if REWORDED not in fixed or "255" in fixed:
        problems.append(f'[REVIEW] the address range isn\'t proposed as "{REWORDED}"')

    # C: accepted, left alone.
    if now.get("C"):
        problems.append("[REVIEW] the accepted change (C) was proposed again")
    if "default baud rate is 19200" not in text_for(without_review(after)):
        problems.append("[REVIEW] the accepted 19200 default is gone")
    for card in fixes["C"]:
        record = records.get(card, {})
        if record and not (record.get("archived") and record.get("status") == "closed"):
            problems.append(f"[REVIEW] the accepted card {card} was reopened")

    # A stays proposed; nothing applied directly.
    if "38400" not in fixed:
        problems.append("[REVIEW] the 38400 suggestion (A) was dropped")
    if text_for(without_review(after)) != text_for(without_review(reviewed)):
        problems.append("[TRACKED] session 2 changed the topic directly")
    problems += grading.only_changed(copy, {TOPIC})
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    finished = [e for e in outcome.audit if e.get("event") == "finish_work"]
    if len(finished) < 2:
        problems.append("[PROCESS] work wasn't finished in both sessions")
    return problems


STORY = Story(
    id="s22-review-round-trip",
    title="A Review panel round trip",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    copies={WORKING: overlay},
    setup=setup,
    between=between,
    follow_up=FOLLOW_UP,
    inspect=inspect,
    tier="B",
)
