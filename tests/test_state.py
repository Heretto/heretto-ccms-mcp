"""Durable per-account agent state: journal, audit log, single-instance guard."""

import json
import multiprocessing
import os

import pytest

from heretto_ccms_mcp.state import AgentState, StateError, account_key


def test_account_key_is_stable_and_distinct():
    a = account_key("https://x.heretto.com", "agent-a@x.com")
    assert a == account_key("https://x.heretto.com/", "agent-a@x.com")
    assert a != account_key("https://x.heretto.com", "agent-b@x.com")
    assert "agent-a" not in a  # no raw identity in file names


def test_journal_round_trip(tmp_path):
    state = AgentState(tmp_path, "k")
    state.add_commit("c-1")
    state.add_lock("doc-1", {"path": "dev/a.dita", "work_id": "w"})
    state.set_work({"id": "w", "title": "T"})

    reloaded = AgentState(tmp_path, "k")
    assert reloaded.open_commits == ["c-1"]
    assert reloaded.locks == {"doc-1": {"path": "dev/a.dita", "work_id": "w"}}
    assert reloaded.work == {"id": "w", "title": "T"}

    reloaded.remove_commit("c-1")
    reloaded.remove_lock("doc-1")
    reloaded.set_work(None)
    again = AgentState(tmp_path, "k")
    assert (again.open_commits, again.locks, again.work) == ([], {}, None)


def test_journal_is_written_atomically(tmp_path):
    state = AgentState(tmp_path, "k")
    state.add_commit("c-1")
    assert not list(tmp_path.glob("*.tmp"))
    assert json.loads((tmp_path / "k.json").read_text())["open_commits"] == ["c-1"]


def test_audit_log_appends_json_lines(tmp_path):
    state = AgentState(tmp_path, "k")
    state.audit("work-1", {"event": "begin"})
    state.audit("work-1", {"event": "write", "document_id": "d"})
    lines = (tmp_path / "work" / "work-1.jsonl").read_text().splitlines()
    events = [json.loads(line) for line in lines]
    assert [e["event"] for e in events] == ["begin", "write"]
    assert all("ts" in e for e in events)


def _hold_instance_lock(directory, ready, release):
    state = AgentState(directory, "shared")
    state.acquire_instance_lock()
    ready.set()
    release.wait(10)


def test_second_process_with_same_account_is_refused(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    ready, release = ctx.Event(), ctx.Event()
    other = ctx.Process(target=_hold_instance_lock, args=(tmp_path, ready, release))
    other.start()
    try:
        assert ready.wait(10)
        with pytest.raises(StateError, match="Another Claude session"):
            AgentState(tmp_path, "shared").acquire_instance_lock()
        # A different account on the same machine is fine.
        AgentState(tmp_path, "other").acquire_instance_lock()
    finally:
        release.set()
        other.join(10)
    # Once the first process exits, the account is free again.
    AgentState(tmp_path, "shared").acquire_instance_lock()


def test_corrupt_journal_stops_with_a_clear_error(tmp_path):
    (tmp_path / "k.json").write_text("{not json")
    with pytest.raises(StateError, match="corrupt"):
        AgentState(tmp_path, "k")


def test_journal_with_wrong_shape_is_corrupt(tmp_path):
    (tmp_path / "k.json").write_text('{"open_commits": "c-1"}')
    with pytest.raises(StateError, match="corrupt"):
        AgentState(tmp_path, "k")


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes, links and FIFOs")
def test_state_is_private_to_the_user(tmp_path):
    directory = tmp_path / "state"
    state = AgentState(directory, "k")
    state.add_commit("c-1")
    state.audit("w", {"event": "x"})
    assert directory.stat().st_mode & 0o077 == 0
    assert (directory / "k.json").stat().st_mode & 0o077 == 0
    assert (directory / "work" / "w.jsonl").stat().st_mode & 0o077 == 0


# Security scan 2026-11-03


@pytest.mark.parametrize(
    "journal",
    [
        {"locks": {"d": "oops"}},
        {"locks": {"d": {"pending_commits": "c-1"}}},
        {"locks": {"d": {"pending_commits": [1]}}},
        {"work": {"id": "../escape"}},
        {"work": {"id": 5}},
        {"finalize_failures": {"c-1": "x"}},
    ],
)
def test_malformed_journal_entries_are_corrupt(tmp_path, journal):
    (tmp_path / "k.json").write_text(json.dumps(journal))
    with pytest.raises(StateError, match="corrupt"):
        AgentState(tmp_path, "k")


def test_audit_refuses_unsafe_work_ids(tmp_path):
    state = AgentState(tmp_path, "k")
    for work_id in ("../escaped", "a/b", "", "x" * 200):
        with pytest.raises(StateError):
            state.audit(work_id, {"event": "x"})
    assert not (tmp_path / "escaped.jsonl").exists()


@pytest.mark.parametrize("name", ["k.json.tmp", "k.lock", "work/w.jsonl"])
def test_state_files_never_follow_symlinks(tmp_path, name):
    victim = tmp_path / "victim.txt"
    victim.write_text("precious")
    state_dir = tmp_path / "state"
    (state_dir / "work").mkdir(parents=True)
    (state_dir / name).symlink_to(victim)
    state = AgentState(state_dir, "k")
    try:
        state.add_commit("c-1")
        state.acquire_instance_lock()
        state.audit("w", {"event": "x"})
    except (StateError, OSError):
        pass
    assert victim.read_text() == "precious"


def test_finalize_failures_are_counted_and_cleared(tmp_path):
    state = AgentState(tmp_path, "k")
    state.add_commit("c-1")
    assert state.note_finalize_failure("c-1") == 1
    assert AgentState(tmp_path, "k").note_finalize_failure("c-1") == 2
    reloaded = AgentState(tmp_path, "k")
    reloaded.remove_commit("c-1")
    assert AgentState(tmp_path, "k").finalize_failures == {}


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes, links and FIFOs")
def test_existing_state_directory_is_made_private(tmp_path):
    directory = tmp_path / "state"
    directory.mkdir(mode=0o755)
    AgentState(directory, "k")
    assert directory.stat().st_mode & 0o077 == 0


# Two sessions with one account (Claude Desktop runs one for chat and one for
# Cowork and Code): writing is claimed per unit of work, not per process.


def test_the_account_is_claimed_and_released(tmp_path):
    chat, cowork = AgentState(tmp_path, "k"), AgentState(tmp_path, "k")
    assert chat.try_acquire() and chat.holds_lock
    assert chat.try_acquire()  # claiming again is harmless
    assert not cowork.try_acquire() and not cowork.holds_lock
    chat.release_instance_lock()
    assert not chat.holds_lock
    assert cowork.try_acquire()
    cowork.release_instance_lock()
    chat.release_instance_lock()  # releasing twice is harmless


def test_claiming_reads_the_journal_again(tmp_path):
    chat, cowork = AgentState(tmp_path, "k"), AgentState(tmp_path, "k")
    chat.try_acquire()
    chat.add_commit("c-1")
    chat.release_instance_lock()
    assert cowork.open_commits == []  # read before chat wrote
    cowork.try_acquire()
    assert cowork.open_commits == ["c-1"]


def test_a_corrupt_journal_found_when_claiming_leaves_the_account_free(tmp_path):
    chat, cowork = AgentState(tmp_path, "k"), AgentState(tmp_path, "k")
    (tmp_path / "k.json").write_text("{not json")
    with pytest.raises(StateError, match="corrupt"):
        chat.try_acquire()
    assert not chat.holds_lock
    (tmp_path / "k.json").unlink()
    assert cowork.try_acquire()
