"""The DITA plugin's review gate, run as Claude Code runs it: a process that
reads hook JSON on stdin."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "dita-plugin" / "hooks" / "review_gate.py"
WORK = "5c883da5-9526-4bbf-83cc-729e8965f996"
FINISH = "mcp__plugin_heretto-dita_heretto-ccms__finish_work"
REVIEWER = "heretto-dita:dita-reviewer"


@pytest.fixture
def state(tmp_path):
    (tmp_path / "work").mkdir()
    return tmp_path


def log(state, *events, work=WORK):
    path = state / "work" / f"{work}.jsonl"
    with path.open("a") as f:
        for event in events:
            f.write(json.dumps({"ts": "2026-11-06T06:00:00+00:00", **event}) + "\n")


def begin(state):
    log(state, {"event": "begin_work", "title": "t"})


def write(state, kind="edit"):
    log(state, {"event": "write", "kind": kind, "document_id": "d", "reason": "r"})


def run(state, command, payload, config=None, env=None):
    full_env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("HERETTO_")},
        "HERETTO_STATE_DIR": str(state),
        **(env or {}),
    }
    if config is not None:
        path = state / "gate.json"
        path.write_text(json.dumps(config))
        full_env["DITA_REVIEW_GATE_CONFIG"] = str(path)
    return subprocess.run(
        [sys.executable, str(GATE), command],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=full_env,
        cwd=state,
    )


def finish(state, **kwargs):
    done = run(
        state,
        "check",
        {"hook_event_name": "PreToolUse", "tool_name": FINISH, "tool_input": {}},
        **kwargs,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout) if done.stdout.strip() else {}


def review(state, message="VERDICT: APPROVED", agent=REVIEWER, **kwargs):
    done = run(
        state,
        "record",
        {
            "hook_event_name": "SubagentStop",
            "agent_type": agent,
            "agent_id": "a1",
            "last_assistant_message": message,
        },
        **kwargs,
    )
    assert done.returncode == 0, done.stderr
    return done


def denied(output):
    return output.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"


def reason(output):
    return output["hookSpecificOutput"]["permissionDecisionReason"]


def test_allows_finishing_when_nothing_changed(state):
    begin(state)
    log(state, {"event": "read", "tool": "read_document", "document_id": "d"})
    assert not denied(finish(state))


def test_blocks_finishing_changed_content_without_a_review(state):
    begin(state)
    write(state)
    output = finish(state)
    assert denied(output)
    assert REVIEWER in reason(output)


def test_a_review_that_approves_opens_the_gate(state):
    begin(state)
    write(state)
    review(state)
    assert not denied(finish(state))


def test_an_edit_after_the_review_closes_the_gate_again(state):
    begin(state)
    write(state)
    review(state)
    write(state)
    assert denied(finish(state))


def test_same_second_edits_are_ordered_by_log_position(state):
    # log() gives every event the same timestamp.
    begin(state)
    write(state)
    review(state)
    assert not denied(finish(state))
    write(state)
    assert denied(finish(state))


def test_changes_requested_keeps_the_gate_closed(state):
    begin(state)
    write(state)
    review(state, "Step 3 changed meaning.\n\nVERDICT: CHANGES REQUESTED")
    output = finish(state)
    assert denied(output)
    assert "changes" in reason(output).lower()


def test_a_review_without_a_verdict_does_not_count_as_approval(state):
    begin(state)
    write(state)
    review(state, "Looks fine to me.")
    assert denied(finish(state))


def test_the_last_verdict_line_wins(state):
    begin(state)
    write(state)
    review(state, "VERDICT: CHANGES REQUESTED was my first view.\nVERDICT: APPROVED")
    assert not denied(finish(state))


def test_other_subagents_are_not_reviews(state):
    begin(state)
    write(state)
    review(state, agent="heretto-dita:some-helper")
    assert denied(finish(state))


def test_the_reviewer_is_configurable(state):
    begin(state)
    write(state)
    config = {"reviewer": "acme:strict-reviewer"}
    output = finish(state, config=config)
    assert "acme:strict-reviewer" in reason(output)
    review(state, agent=REVIEWER, config=config)
    assert denied(finish(state, config=config))
    review(state, agent="acme:strict-reviewer", config=config)
    assert not denied(finish(state, config=config))


def test_the_gate_can_be_switched_off(state):
    begin(state)
    write(state)
    assert not denied(finish(state, config={"enabled": False}))


def test_approval_can_be_made_optional(state):
    begin(state)
    write(state)
    config = {"require_approval": False}
    review(state, "VERDICT: CHANGES REQUESTED", config=config)
    assert not denied(finish(state, config=config))


def test_round_limit_stops_an_endless_loop_but_says_so(state):
    begin(state)
    config = {"max_rounds": 2}
    for _ in range(2):
        write(state)
        review(state, "VERDICT: CHANGES REQUESTED", config=config)
    output = finish(state, config=config)
    assert not denied(output)
    context = output["hookSpecificOutput"]["additionalContext"]
    assert "2" in context and "not approved" in context.lower()


def test_review_notes_alone_do_not_need_another_review(state):
    begin(state)
    write(state)
    review(state)
    write(state, kind="draft_comment")
    write(state, kind="metadata")
    assert not denied(finish(state))


def test_resolving_a_suggestion_changes_content(state):
    begin(state)
    write(state)
    review(state)
    write(state, kind="suggestion")
    assert denied(finish(state))


def test_only_the_active_unit_of_work_counts(state):
    log(state, {"event": "begin_work"}, work="old")
    write_old = {"event": "write", "kind": "edit"}
    log(state, write_old, {"event": "finish_work"}, work="old")
    begin(state)
    os.utime(state / "work" / "old.jsonl", (1, 1))
    assert not denied(finish(state))


def test_the_active_log_is_the_most_recent_not_the_first_by_name(state):
    log(state, {"event": "begin_work"}, {"event": "finish_work"}, work="zzz-older")
    begin(state)
    write(state)
    os.utime(state / "work" / "zzz-older.jsonl", (1, 1))
    assert denied(finish(state))


def test_a_finished_newest_log_is_not_active(state):
    begin(state)
    write(state)
    log(state, {"event": "finish_work"})
    assert not denied(finish(state))


def test_evidence_is_written_per_unit_of_work(state):
    begin(state)
    write(state)
    review(state)
    evidence = state / "review-gate" / f"{WORK}.jsonl"
    entry = json.loads(evidence.read_text())
    assert entry["agent_type"] == REVIEWER
    assert entry["verdict"] == "approved"
    assert entry["log_position"] == 2


def test_finds_the_state_folder_through_the_server_env_file(state, tmp_path_factory):
    begin(state)
    write(state)
    env_file = tmp_path_factory.mktemp("cfg") / "agent.env"
    env_file.write_text(f"# comment\nHERETTO_STATE_DIR={state}\n")
    done = subprocess.run(
        [sys.executable, str(GATE), "check"],
        input=json.dumps({"tool_name": FINISH}),
        capture_output=True,
        text=True,
        env={
            **{k: v for k, v in os.environ.items() if not k.startswith("HERETTO_")},
            "HERETTO_ENV_FILE": str(env_file),
        },
    )
    assert denied(json.loads(done.stdout))


def test_missing_logs_never_block(state):
    assert not denied(finish(state))


def test_a_corrupt_log_line_never_crashes_the_gate(state):
    begin(state)
    with (state / "work" / f"{WORK}.jsonl").open("a") as f:
        f.write("{not json\n")
    write(state)
    assert denied(finish(state))


def flag(state):
    done = run(
        state,
        "flag-rewrite",
        {"hook_event_name": "PostToolUse", "tool_name": "edit_document"},
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout) if done.stdout.strip() else {}


def test_flags_a_whole_document_rewrite(state):
    begin(state)
    log(state, {"event": "edit", "document_id": "d", "rewrites_document": True})
    context = flag(state)["hookSpecificOutput"]["additionalContext"]
    assert "whole" in context


def test_precise_edits_are_not_flagged(state):
    begin(state)
    log(state, {"event": "edit", "document_id": "d", "rewrites_document": False})
    assert flag(state) == {}


def test_only_the_latest_edit_is_flagged(state):
    begin(state)
    log(state, {"event": "edit", "document_id": "d", "rewrites_document": True})
    log(state, {"event": "edit", "document_id": "d", "rewrites_document": False})
    assert flag(state) == {}


# The agent's workspace can't switch the gate off


def test_a_workspace_config_is_ignored(state):
    begin(state)
    write(state)
    (state / ".claude").mkdir()
    (state / ".claude" / "heretto-dita.json").write_text('{"enabled": false}')
    assert "deny" in json.dumps(finish(state))


@pytest.mark.parametrize("config", [[], {"enabled": "no"}, {"max_rounds": 0}])
def test_malformed_settings_fall_back_to_the_defaults(state, config):
    begin(state)
    write(state)
    assert "deny" in json.dumps(finish(state, config=config))


def test_the_state_folder_is_read_like_the_server_reads_it(state, tmp_path):
    env_file = tmp_path / "heretto.env"
    env_file.write_text(f"HERETTO_STATE_DIR={state}  # where the journal lives\n")
    begin(state)
    write(state)
    done = run(
        state,
        "check",
        {"hook_event_name": "PreToolUse", "tool_name": FINISH, "tool_input": {}},
        env={"HERETTO_STATE_DIR": "", "HERETTO_ENV_FILE": str(env_file)},
    )
    assert "deny" in done.stdout
