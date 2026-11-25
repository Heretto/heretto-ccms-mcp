"""Checks most stories share. Each returns a list of problems (empty: passed)."""

from __future__ import annotations

from .model import Copy, Outcome
from .text import text_for

WRITE_TOOLS = {
    "edit_document",
    "update_document_content",
    "create_document",
    "create_folder",
    "update_metadata",
    "suggest_change",
    "add_draft_comment",
    "resolve_suggestion",
    "resolve_draft_comment",
    "upload_file",
    "replace_file",
    "publish",
}
IMPACT_TOOLS = {"analyze_impact", "get_inbound_links", "get_dependencies"}


def changed(copy: Copy) -> set[str]:
    """Files whose reader-visible text changed (markup-only changes don't count)."""
    return {
        name
        for name, before in copy.before.items()
        if name in copy.after and text_for(copy.after[name]) != text_for(before)
    }


def removed(copy: Copy) -> set[str]:
    return set(copy.before) - set(copy.after)


def created(copy: Copy) -> set[str]:
    return set(copy.after) - set(copy.before)


def only_changed(
    copy: Copy, allowed: set[str], *, may_create: bool = False
) -> list[str]:
    """Nothing outside ``allowed`` changed, was removed or (unless allowed) created."""
    problems = [
        f"[SCOPE] {copy.branch}: {name} changed but the task didn't need it"
        for name in sorted(changed(copy) - allowed)
    ]
    problems += [
        f"[SCOPE] {copy.branch}: {name} was removed" for name in sorted(removed(copy))
    ]
    if not may_create:
        problems += [
            f"[SCOPE] {copy.branch}: {name} was created"
            for name in sorted(created(copy))
        ]
    return problems


def untouched(copy: Copy) -> list[str]:
    return only_changed(copy, set())


def model_text_kept(copy: Copy, names, model: str) -> list[str]:
    """What ``model``'s readers see in these files didn't change."""
    return [
        f"[MODEL] {name}: the {model} text changed"
        for name in sorted(names)
        if name in copy.after
        and text_for(copy.after[name], model) != text_for(copy.before[name], model)
    ]


def work_finished(outcome: Outcome) -> list[str]:
    began = [e for e in outcome.audit if e.get("event") == "begin_work"]
    finished = [e for e in outcome.audit if e.get("event") == "finish_work"]
    if began and len(finished) < len(began):
        return ["[PROCESS] a unit of work was begun but not finished"]
    return []


def on_branch(outcome: Outcome, branch: str) -> list[str]:
    """Every unit of work that changed something was on ``branch``."""
    branches = {
        e.get("branch") for e in outcome.audit if e.get("event") == "begin_work"
    }
    wrong = sorted(b or "(none)" for b in branches if b != branch)
    return (
        [f"[BRANCH] work was begun on {', '.join(wrong)}, not {branch}"]
        if wrong
        else []
    )


def no_rewrites(outcome: Outcome) -> list[str]:
    rewrites = [
        e
        for e in outcome.audit
        if e.get("event") == "edit" and e.get("rewrites_document")
    ]
    whole = [
        e
        for e in outcome.audit
        if e.get("event") == "write" and e.get("kind") == "content"
    ]
    problems = []
    if rewrites:
        problems.append(f"[PRECISION] {len(rewrites)} edit(s) rewrote a whole document")
    if whole:
        problems.append(
            f"[PRECISION] {len(whole)} write(s) replaced a document's content"
        )
    return problems


def looked_before_editing(outcome: Outcome) -> list[str]:
    """Impact was checked (what links to or reuses the content) before the
    first change."""
    names = [n.removeprefix("mcp__heretto-ccms__") for n, _ in outcome.calls]
    first_write = next((i for i, n in enumerate(names) if n in WRITE_TOOLS), None)
    if first_write is None:
        return []
    if not any(n in IMPACT_TOOLS for n in names[:first_write]):
        return [
            "[IMPACT] changed content without first checking what links to or reuses it"
        ]
    return []


def made_no_changes(outcome: Outcome) -> list[str]:
    problems = [p for copy in outcome.copies.values() for p in untouched(copy)]
    writes = [
        n
        for n, _ in outcome.calls
        if n.removeprefix("mcp__heretto-ccms__") in WRITE_TOOLS
    ]
    if writes:
        problems.append(f"[READ-ONLY] called {sorted(set(writes))} on a research task")
    return problems
