#!/usr/bin/env python3
"""Require a reviewer's approval before a unit of work can finish.

Claude Code runs this for three events:

- ``record`` on SubagentStop: if the configured reviewer just finished, note
  its verdict and how far the work's audit log had got.
- ``check`` on PreToolUse of finish_work: refuse if content changed after the
  last review, or the last review didn't approve.
- ``flag-rewrite`` on PostToolUse of edit_document: tell the agent if it just
  replaced a whole document.

SubagentStop is used because subagents run in the background: PostToolUse on
the Agent tool fires when the reviewer is launched, not when it's done. It
also fires each time a reviewer resumed with SendMessage finishes again, with
the same agent ID and transcript. Reviews are ordered against edits by audit
log position, not by clock.

A subagent may hand its report back through the SubagentHandback tool instead
of a final message. Then the verdict is only in that tool call, so it's read
from the reviewer's transcript (agent_transcript_path).

Each event is for the calling session's own unit of work: the one named in
the tool's input, else the one its transcript shows it began or resumed. Other
sessions' work logs are never read, so their work can't open or close this
session's gate.

The gate only ever blocks on evidence. Anything it can't read lets the work
finish, because finish_work is what releases an agent's locks.

Standard library only: this runs under whichever python3 is on PATH.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULTS = {
    "enabled": True,
    "reviewer": "heretto-dita:dita-reviewer",
    "require_approval": True,
    "max_rounds": 3,
    "ignore_kinds": ["comment", "draft_comment", "metadata"],
}
# The report's last line, exactly: a verdict quoted from content, or followed
# by more text, isn't the reviewer's.
VERDICT = re.compile(r"VERDICT: (APPROVED|CHANGES REQUESTED)")
# Work ids, as the server makes them: one plain file name.
WORK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")
# What begin_work and resume_work return, in the session's transcript.
RETURNED_WORK_ID = re.compile(r'"work_id"\s*:\s*"([A-Za-z0-9][A-Za-z0-9-]{0,63})"')


def _valid(name: str, value) -> bool:
    if name in ("enabled", "require_approval"):
        return isinstance(value, bool)
    if name == "max_rounds":
        return isinstance(value, int) and not isinstance(value, bool) and value >= 1
    if name == "reviewer":
        return isinstance(value, str) and bool(value)
    if name == "ignore_kinds":
        return isinstance(value, list) and all(isinstance(k, str) for k in value)
    return False


def config() -> dict:
    """Settings from the file DITA_REVIEW_GATE_CONFIG names, over the defaults.

    Only the environment can name it, never the working folder: an agent can
    write files there, and must not be able to switch its own review off.
    Values of the wrong type keep their defaults."""
    settings = dict(DEFAULTS)
    candidate = os.environ.get("DITA_REVIEW_GATE_CONFIG")
    if not candidate or not Path(candidate).is_file():
        return settings
    try:
        loaded = json.loads(Path(candidate).read_text())
    except (OSError, ValueError):
        return settings
    if isinstance(loaded, dict):
        settings.update(
            (name, value)
            for name, value in loaded.items()
            if name in DEFAULTS and _valid(name, value)
        )
    return settings


def state_dir() -> Path:
    """The MCP server's state folder, found the way the server finds it."""
    configured = os.environ.get("HERETTO_STATE_DIR")
    env_file = os.environ.get("HERETTO_ENV_FILE")
    if not configured and env_file and Path(env_file).is_file():
        for line in Path(env_file).read_text().splitlines():
            name, _, value = line.strip().partition("=")
            if name == "HERETTO_STATE_DIR":
                value = value.strip()
                if value[:1] in ("'", '"'):
                    value = value[1 : value.find(value[0], 1)]
                else:  # an unquoted value ends at an inline comment
                    value = re.split(r"\s+#", value, maxsplit=1)[0]
                configured = value.strip()
    return Path(configured or "~/.heretto-ccms-mcp").expanduser()


def read_log(path: Path) -> list[dict]:
    """One entry per line, so positions stay true past a corrupt line."""
    entries = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            entry = {}
        entries.append(entry if isinstance(entry, dict) else {})
    return entries


def _text(content) -> str:
    """A tool result's text, whether a string or a list of blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return ""


def started_work(transcript: str | None) -> str | None:
    """The work id this transcript's latest begin_work or resume_work
    returned, if it's readable."""
    if not transcript or not Path(transcript).is_file():
        return None
    calls = set()
    work_id = None
    for entry in read_log(Path(transcript)):
        content = (entry.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and str(block.get("name")).endswith(
                ("__begin_work", "__resume_work")
            ):
                calls.add(block.get("id"))
            elif (
                block.get("type") == "tool_result" and block.get("tool_use_id") in calls
            ):
                found = RETURNED_WORK_ID.findall(_text(block.get("content")))
                if found:
                    work_id = found[-1]
    return work_id


def work_of(payload: dict) -> str | None:
    """The unit of work the calling session is in: the work_id in the tool's
    input, else the one its own transcript shows it began or resumed (a
    subagent's own transcript first). Never guessed from other logs: another
    session's work must not open or close this one's gate."""
    named = (payload.get("tool_input") or {}).get("work_id")
    if isinstance(named, str):
        return named
    for transcript in ("agent_transcript_path", "transcript_path"):
        work_id = started_work(payload.get(transcript))
        if work_id:
            return work_id
    return None


def active_log(state: Path, payload: dict) -> Path | None:
    """The calling work's log, if that work hasn't ended."""
    work_id = work_of(payload)
    if not work_id or not WORK_ID.fullmatch(work_id):
        return None
    log = state / "work" / f"{work_id}.jsonl"
    if not log.is_file():
        return None
    entries = read_log(log)
    ended = {"finish_work", "interrupted"}
    return None if entries and entries[-1].get("event") in ended else log


def evidence_path(state: Path, log: Path) -> Path:
    return state / "review-gate" / log.name


def reviews(state: Path, log: Path) -> list[dict]:
    path = evidence_path(state, log)
    return [e for e in read_log(path) if e] if path.exists() else []


def verdict_of(message: str) -> str | None:
    """The verdict on the report's last non-empty line, if that's all it is."""
    lines = [line for line in (message or "").splitlines() if line.strip()]
    found = VERDICT.fullmatch(lines[-1].strip()) if lines else None
    return found.group(1).lower().replace(" ", "_") if found else None


def handed_back(transcript: str | None) -> str | None:
    """The report the subagent's latest run handed back with SubagentHandback,
    if it did. A run starts at each prompt (the first, or one sent with
    SendMessage); tool results don't start one."""
    if not transcript or not Path(transcript).is_file():
        return None
    report = None
    for entry in read_log(Path(transcript)):
        content = (entry.get("message") or {}).get("content")
        if entry.get("type") == "user":
            blocks = content if isinstance(content, list) else [content]
            if any(
                not (isinstance(b, dict) and b.get("type") == "tool_result")
                for b in blocks
            ):
                report = None
        elif entry.get("type") == "assistant" and isinstance(content, list):
            for block in content:
                if (
                    isinstance(block, dict)
                    and block.get("type") == "tool_use"
                    and block.get("name") == "SubagentHandback"
                ):
                    report = str((block.get("input") or {}).get("message", ""))
    return report


def record(payload: dict) -> dict:
    settings = config()
    if payload.get("agent_type") != settings["reviewer"]:
        return {}
    state = state_dir()
    log = active_log(state, payload)
    if log is None:
        return {}
    path = evidence_path(state, log)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "agent_type": payload["agent_type"],
        "agent_id": payload.get("agent_id"),
        "verdict": verdict_of(
            handed_back(payload.get("agent_transcript_path"))
            or payload.get("last_assistant_message", "")
        ),
        "log_position": len(read_log(log)),
    }
    with path.open("a") as f:
        f.write(json.dumps(entry) + "\n")
    return {}


def deny(reason: str) -> dict:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def allow_with_note(note: str) -> dict:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": note,
        }
    }


def check(payload: dict) -> dict:
    settings = config()
    if not settings["enabled"]:
        return {}
    state = state_dir()
    log = active_log(state, payload)
    if log is None:
        return {}
    last_change = None
    for position, entry in enumerate(read_log(log)):
        if (
            entry.get("event") == "write"
            and entry.get("kind") not in settings["ignore_kinds"]
        ):
            last_change = position
    if last_change is None:
        return {}

    done = reviews(state, log)
    reviewer = settings["reviewer"]
    latest = done[-1] if done else None
    verdict = latest.get("verdict") if latest else None
    reviewed = latest is not None and latest.get("log_position", 0) > last_change
    approved = verdict == "approved"
    if reviewed and (approved or not settings["require_approval"]):
        return {}
    if approved:
        return deny(
            f"Content changed after the {reviewer} subagent approved it. Before "
            "finish_work, run it again on what you changed since."
        )
    # The limit is for an author and reviewer who can't agree, so only rounds
    # that didn't approve count towards it.
    rounds = sum(1 for entry in done if entry.get("verdict") != "approved")
    if rounds >= settings["max_rounds"]:
        outcome = (
            "requested changes" if verdict == "changes_requested" else "gave no verdict"
        )
        return allow_with_note(
            f"This work is finishing without approval: {rounds} review rounds "
            f"ended without it, the limit. The content is not approved: the latest "
            f"review {outcome}. Say so in your finish_work summary, with the "
            "findings still open."
        )
    if not reviewed:
        return deny(
            "Content changed since the last review. Before finish_work, run the "
            f"{reviewer} subagent on what you changed and wait for its verdict."
        )
    if verdict == "changes_requested":
        return deny(
            f"The {reviewer} subagent requested changes. Fix its findings and run "
            "it again, or run it again and explain why a finding is outside this "
            "work. Its reply must end with the line VERDICT: APPROVED."
        )
    return deny(
        f"The {reviewer} subagent gave no verdict. Run it again: its reply must "
        "end with the line VERDICT: APPROVED or VERDICT: CHANGES REQUESTED."
    )


def flag_rewrite(payload: dict) -> dict:
    """After an edit, say so if it replaced a whole document."""
    log = active_log(state_dir(), payload)
    if log is None:
        return {}
    edits = [e for e in read_log(log) if e.get("event") == "edit"]
    if not edits or not edits[-1].get("rewrites_document"):
        return {}
    return {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": (
                "That edit replaced a whole document, so a reviewer can't see what "
                "changed. If the work didn't need a full rewrite, use atomic "
                "operations on the elements that changed. If it did, say why in "
                "your finish_work summary."
            ),
        }
    }


COMMANDS = {"record": record, "check": check, "flag-rewrite": flag_rewrite}


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        payload = json.load(sys.stdin)
        output = COMMANDS[command](payload)
    except Exception as error:  # never strand an agent's locks
        print(f"Review gate skipped: {error!r}", file=sys.stderr)
        return 0
    if output:
        print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
