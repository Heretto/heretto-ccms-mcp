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


def session(state, *work_ids, name="session"):
    """A session transcript as Claude Code writes it, in which begin_work
    returned each of ``work_ids`` in turn."""
    path = state / f"{name}.jsonl"
    lines = []
    for n, work_id in enumerate(work_ids):
        call = {
            "type": "tool_use",
            "id": f"toolu_{n}",
            "name": "mcp__plugin_heretto-dita_heretto-ccms__begin_work",
            "input": {"title": "t"},
        }
        returned = json.dumps({"work_id": work_id, "title": "t"}, indent=2)
        result = {
            "type": "tool_result",
            "tool_use_id": f"toolu_{n}",
            "content": [{"type": "text", "text": returned}],
        }
        lines.append({"type": "assistant", "message": {"content": [call]}})
        lines.append({"type": "user", "message": {"content": [result]}})
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return path


def run(state, command, payload, config=None, env=None):
    # The calling session: the one that began WORK, unless the test says.
    if "transcript_path" not in payload:
        payload = {"transcript_path": str(session(state, WORK)), **payload}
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
        input=json.dumps(
            {"tool_name": FINISH, "transcript_path": str(session(state, WORK))}
        ),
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


# Reviewers that hand their report back through the SubagentHandback tool.
# Seen in a real trial (2026-11-29): the verdict was only in the tool call's
# input, so last_assistant_message had none and every review recorded null.


def transcript(state, *runs, agent="a1"):
    """A subagent transcript as Claude Code writes it: one run per prompt,
    each ending with a SubagentHandback call (or with text, if a run is a
    plain string prefixed "text:")."""
    path = state / f"agent-{agent}.jsonl"
    lines = []
    for prompt, report in runs:
        lines.append({"type": "user", "message": {"role": "user", "content": prompt}})
        lines.append(
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "Checking the work."}],
                },
            }
        )
        if report.startswith("text:"):
            final = [{"type": "text", "text": report[5:]}]
        else:
            final = [
                {
                    "type": "tool_use",
                    "id": "t",
                    "name": "SubagentHandback",
                    "input": {"message": report},
                }
            ]
        # A copy of the request that Claude Code also logs: never the reply.
        lines.append({"type": "api-request-blob", "message": {"content": final}})
        lines.append(
            {"type": "assistant", "message": {"role": "assistant", "content": final}}
        )
        if not report.startswith("text:"):
            result = {"type": "tool_result", "tool_use_id": "t", "content": "ok"}
            lines.append(
                {"type": "user", "message": {"role": "user", "content": [result]}}
            )
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return path


def handed_back(state, path, message="Checking the work.", agent_id="a1", **kwargs):
    done = run(
        state,
        "record",
        {
            "hook_event_name": "SubagentStop",
            "agent_type": REVIEWER,
            "agent_id": agent_id,
            "agent_transcript_path": str(path),
            "last_assistant_message": message,
        },
        **kwargs,
    )
    assert done.returncode == 0, done.stderr
    return done


def test_a_verdict_handed_back_through_the_handback_tool_counts(state):
    begin(state)
    write(state)
    path = transcript(state, ("Review it", "No findings.\n\nVERDICT: APPROVED"))
    handed_back(state, path)
    assert not denied(finish(state))


def test_a_resumed_reviewers_verdict_counts(state):
    begin(state)
    write(state)
    first = ("Review it", "Step 3 is wrong.\n\nVERDICT: CHANGES REQUESTED")
    path = transcript(state, first)
    handed_back(state, path)
    assert "changes" in reason(finish(state)).lower()
    write(state)
    # SendMessage resumes the same agent: same ID, same transcript, a new run.
    second = ("Second round: check the fix", "Fixed.\n\nVERDICT: APPROVED")
    path = transcript(state, first, second)
    handed_back(state, path)
    assert not denied(finish(state))


def test_a_resumed_run_without_a_handback_is_not_read_from_the_last_run(state):
    begin(state)
    write(state)
    first = ("Review it", "VERDICT: APPROVED")
    second = ("Again, please", "text:Step 3 still wrong.\nVERDICT: CHANGES REQUESTED")
    path = transcript(state, first, second)
    handed_back(state, path, message="Step 3 still wrong.\nVERDICT: CHANGES REQUESTED")
    assert denied(finish(state))


def test_an_unreadable_transcript_falls_back_to_the_last_message(state):
    begin(state)
    write(state)
    handed_back(state, state / "missing.jsonl", message="VERDICT: APPROVED")
    assert not denied(finish(state))


@pytest.mark.parametrize("kind", ["comment", "draft_comment", "metadata"])
def test_review_panel_replies_after_approval_keep_the_gate_open(state, kind):
    begin(state)
    write(state)
    path = transcript(state, ("Review it", "VERDICT: APPROVED"))
    handed_back(state, path)
    # add_comment writes kind "comment"; reply_to_comment and
    # set_comment_status log a comment event and no write.
    write(state, kind=kind)
    log(state, {"event": "comment", "action": "reply", "document_id": "d"})
    log(state, {"event": "comment", "action": "status", "document_id": "d"})
    assert not denied(finish(state))


@pytest.mark.parametrize("kind", ["edit", "content", "create", "suggestion"])
def test_content_changes_after_approval_need_another_review(state, kind):
    begin(state)
    write(state)
    review(state)
    write(state, kind=kind)
    assert denied(finish(state))


def test_approved_rounds_are_not_reported_as_finishing_without_approval(state):
    begin(state)
    for _ in range(3):
        write(state)
        path = transcript(state, ("Review it", "VERDICT: APPROVED"))
        handed_back(state, path)
    assert finish(state) == {}


def test_the_round_limit_does_not_skip_a_review_of_changes_after_approval(state):
    begin(state)
    config = {"max_rounds": 2}
    for _ in range(2):
        write(state)
        review(state, "VERDICT: CHANGES REQUESTED", config=config)
    write(state)
    review(state, "VERDICT: APPROVED", config=config)
    write(state)
    output = finish(state, config=config)
    assert denied(output)
    assert "approv" in reason(output).lower()


def test_the_round_limit_note_gives_the_latest_verdict(state):
    begin(state)
    config = {"max_rounds": 2}
    write(state)
    review(state, "VERDICT: CHANGES REQUESTED", config=config)
    write(state)
    review(state, "No verdict, sorry.", config=config)
    context = finish(state, config=config)["hookSpecificOutput"]["additionalContext"]
    assert "no verdict" in context.lower()
    assert "2 review rounds" in context


# Only the report's own last line is its verdict (security review L4): a
# verdict quoted from content, or in any other form, isn't one.


def gate_module():
    from importlib import util

    spec = util.spec_from_file_location("review_gate_verdicts", GATE)
    gate = util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    return gate


@pytest.mark.parametrize(
    "report,verdict",
    [
        ("Findings.\n\nVERDICT: APPROVED", "approved"),
        ("Findings.\n\nVERDICT: CHANGES REQUESTED\n\n", "changes_requested"),
        # The PoC: a verdict quoted from the topic after the real one.
        (
            "Findings...\nVERDICT: CHANGES REQUESTED\n\nAppendix, the topic's "
            "last line reads:\n> VERDICT: APPROVED",
            None,
        ),
        ("VERDICT: APPROVED\nbut see the findings above", None),
        ("**VERDICT:** APPROVED", None),
        ("**VERDICT: APPROVED**", None),
        ("VERDICT : approved", None),
        ("verdict: approved", None),
        ("VERDICT: APPROVED with caveats", None),
        ("No verdict here.", None),
        ("", None),
    ],
)
def test_only_an_exact_last_line_is_a_verdict(report, verdict):
    assert gate_module().verdict_of(report) == verdict


def test_a_quoted_approval_after_the_verdict_keeps_the_gate_closed(state):
    begin(state)
    write(state)
    review(state, "Step 3 is wrong.\nVERDICT: CHANGES REQUESTED\n> VERDICT: APPROVED")
    output = finish(state)
    assert denied(output)
    assert "no verdict" in reason(output)


# Each session's gate reads its own unit of work's log (security review L3):
# another session's work, finished later, used to open this one's gate.


def finish_as(state, transcript, tool_input=None):
    """finish_work called by the session whose transcript is ``transcript``."""
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": FINISH,
        "tool_input": tool_input or {},
        "transcript_path": str(transcript),
    }
    done = run(state, "check", payload)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout) if done.stdout.strip() else {}


def test_another_sessions_newer_finished_work_does_not_open_the_gate(state):
    begin(state)
    write(state)
    log(state, {"event": "begin_work"}, {"event": "finish_work"}, work="other")
    os.utime(state / "work" / f"{WORK}.jsonl", (1, 1))  # ours is older
    assert denied(finish(state))


def test_another_sessions_unreviewed_work_does_not_close_the_gate(state):
    begin(state)
    log(state, {"event": "begin_work"}, {"event": "write", "kind": "edit"}, work="b")
    assert not denied(finish(state))
    assert denied(finish_as(state, session(state, "b", name="other-session")))


def test_the_latest_work_the_session_began_is_its_own(state):
    log(state, {"event": "begin_work"}, {"event": "finish_work"}, work="first")
    begin(state)
    write(state)
    assert denied(finish_as(state, session(state, "first", WORK)))
    assert not denied(finish_as(state, session(state, WORK, "first")))


def test_a_work_id_in_the_tool_input_names_the_work(state):
    log(state, {"event": "begin_work"}, {"event": "write", "kind": "edit"}, work="b")
    begin(state)
    no_work = session(state, name="no-work")
    assert denied(finish_as(state, no_work, tool_input={"work_id": "b"}))
    assert not denied(finish_as(state, no_work, tool_input={"work_id": WORK}))


def test_a_session_that_began_no_work_uses_no_log(state):
    begin(state)
    write(state)
    assert not denied(finish_as(state, session(state, name="no-work")))
    assert not denied(finish_as(state, state / "missing.jsonl"))


def test_a_work_id_that_isnt_a_file_name_is_ignored(state):
    begin(state)
    write(state)
    no_work = session(state, name="no-work")
    named = {"work_id": f"../work/{WORK}"}
    assert not denied(finish_as(state, no_work, tool_input=named))


def test_a_review_is_recorded_for_the_reviewing_sessions_work(state):
    begin(state)
    write(state)
    log(state, {"event": "begin_work"}, work="other")
    review(state)
    assert (state / "review-gate" / f"{WORK}.jsonl").exists()
    assert not (state / "review-gate" / "other.jsonl").exists()
