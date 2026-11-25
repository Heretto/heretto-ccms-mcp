"""Durable per-account state for crash recovery and provenance.

The journal records commits this agent has opened and locks it has taken, so a
restarted server can finalize the commits (they can only be finalized) and release the
locks. Heretto lock tokens rotate and a same-account re-lock silently succeeds,
so the journal is also the only way to know a lock is ours.

Several server processes may run with one account on a machine (Claude Desktop
starts one for chat and one for Cowork and Code), but only one may write at a
time: an OS file lock is held from the start of a unit of work to its end, so
two sessions never treat each other's locks and commits as their own. Whoever
takes the lock next finishes anything left in the journal. Sharing an account
across machines can't be detected: use one account per agent.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


class StateError(RuntimeError):
    """Agent state can't be used, e.g. another process owns this account."""


BUSY = (
    "Another Claude session on this computer is working with this Heretto "
    "account (for example a chat, Cowork or Code session). Wait until it "
    "finishes or pauses its work, then try again."
)


# Work ids become file names: keep them to one plain path segment.
WORK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")


if os.name == "nt":
    import msvcrt

    def _try_lock(handle) -> bool:
        """Take an exclusive lock on the file without waiting; False if held."""
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(handle) -> None:
        # The lock covers byte 0; msvcrt unlocks from the current position.
        handle.flush()
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(handle) -> bool:
        """Take an exclusive lock on the file without waiting; False if held."""
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def _unlock(handle) -> None:
        fcntl.flock(handle, fcntl.LOCK_UN)


def _open_private(path: Path, flags: int):
    """Open a state file for writing, mode 0600, never through a symlink.

    On Windows the mode isn't applied: privacy there comes from the user
    profile's permissions, and symlinks need privileges to create."""
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags | os.O_CREAT | nofollow, 0o600)
    return os.fdopen(fd, "w")


def _valid_lock(entry: Any) -> bool:
    commits = entry.get("pending_commits", []) if isinstance(entry, dict) else None
    return isinstance(commits, list) and all(isinstance(c, str) for c in commits)


def _valid_work(entry: Any) -> bool:
    return (
        isinstance(entry, dict)
        and isinstance(entry.get("id"), str)
        and bool(WORK_ID.fullmatch(entry["id"]))
    )


def account_key(base_url: str, account: str) -> str:
    """A file-name-safe key for one account on one Heretto instance."""
    raw = f"{base_url.rstrip('/').lower()}|{account.lower()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AgentState:
    def __init__(self, directory: Path, key: str):
        self.directory = Path(directory)
        # Provenance and journal are private to the user running the server.
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.directory, 0o700)
        self.key = key
        self._path = self.directory / f"{key}.json"
        self._instance_lock = None
        self.open_commits: list[str] = []
        self.locks: dict[str, dict] = {}
        self.work: Optional[dict] = None
        # Paused units of work, oldest first, each with its resume note.
        self.suspended: list[dict] = []
        # commit id -> startups at which finalizing it failed
        self.finalize_failures: dict[str, int] = {}
        if self._path.exists():
            self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self._path.read_text())
            open_commits = data.get("open_commits", [])
            locks = data.get("locks", {})
            work = data.get("work")
            suspended = data.get("suspended", [])
            failures = data.get("finalize_failures", {})
            if not (
                isinstance(open_commits, list)
                and all(isinstance(c, str) for c in open_commits)
                and isinstance(locks, dict)
                and all(_valid_lock(entry) for entry in locks.values())
                and (
                    work is None
                    or isinstance(work, dict)
                    and isinstance(work.get("id"), str)
                    and WORK_ID.fullmatch(work["id"])
                )
                and isinstance(suspended, list)
                and all(_valid_work(entry) for entry in suspended)
                and isinstance(failures, dict)
                and all(isinstance(n, int) for n in failures.values())
            ):
                raise ValueError("unexpected structure")
        except (ValueError, AttributeError) as e:
            # Fail closed: the journal may list commits that still need
            # finalizing and locks that still need releasing.
            raise StateError(
                f"Agent journal {self._path} is corrupt ({e}). It may list open "
                "commits and locks to clean up: inspect it, then move it aside to "
                "start."
            ) from None
        self.open_commits, self.locks, self.work = open_commits, locks, work
        self.suspended = suspended
        self.finalize_failures = failures

    @property
    def holds_lock(self) -> bool:
        return self._instance_lock is not None

    def try_acquire(self) -> bool:
        """Claim writing for this account, or return False if another process
        on this machine has it. The journal is read again once claimed."""
        if self._instance_lock is not None:
            return True
        handle = _open_private(self.directory / f"{self.key}.lock", os.O_WRONLY)
        if not _try_lock(handle):
            handle.close()
            return False
        try:
            handle.seek(0)
            handle.truncate()
            handle.write(str(os.getpid()))
            handle.flush()
            # A process that held the lock until now may have changed the
            # journal since this object last read it.
            self.reload()
        except BaseException:
            _unlock(handle)
            handle.close()
            raise
        self._instance_lock = handle
        return True

    def acquire_instance_lock(self) -> None:
        """Claim writing for this account, or raise StateError."""
        if not self.try_acquire():
            raise StateError(BUSY)

    def release_instance_lock(self) -> None:
        handle, self._instance_lock = self._instance_lock, None
        if handle is not None:
            try:
                _unlock(handle)
            finally:
                handle.close()

    def reload(self) -> None:
        """Read the journal again, as another process may have changed it."""
        if self._path.exists():
            self._load()
        else:
            self.open_commits, self.locks, self.work = [], {}, None
            self.suspended, self.finalize_failures = [], {}

    def _save(self) -> None:
        tmp = self._path.with_suffix(".json.tmp")
        tmp.unlink(missing_ok=True)  # never write through a planted file
        with _open_private(tmp, os.O_WRONLY | os.O_EXCL) as f:
            json.dump(
                {
                    "open_commits": self.open_commits,
                    "locks": self.locks,
                    "work": self.work,
                    "suspended": self.suspended,
                    "finalize_failures": self.finalize_failures,
                },
                f,
                indent=2,
            )
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self._path)

    def add_commit(self, commit_id: str) -> None:
        self.open_commits.append(commit_id)
        self._save()

    def remove_commit(self, commit_id: str) -> None:
        if commit_id in self.open_commits or commit_id in self.finalize_failures:
            if commit_id in self.open_commits:
                self.open_commits.remove(commit_id)
            self.finalize_failures.pop(commit_id, None)
            self._save()

    def note_finalize_failure(self, commit_id: str) -> int:
        """Count a failed attempt to finalize a journaled commit; return the total."""
        self.finalize_failures[commit_id] = self.finalize_failures.get(commit_id, 0) + 1
        self._save()
        return self.finalize_failures[commit_id]

    def add_lock(self, document_id: str, info: dict) -> None:
        self.locks[document_id] = info
        self._save()

    def update_lock(self, document_id: str, **fields) -> None:
        if document_id in self.locks:
            self.locks[document_id].update(fields)
            self._save()

    def remove_lock(self, document_id: str) -> None:
        if self.locks.pop(document_id, None) is not None:
            self._save()

    def set_work(self, work: Optional[dict]) -> None:
        self.work = work
        self._save()

    def suspend(self, entry: dict) -> None:
        """Move the active work, as ``entry``, to the suspended list."""
        self.suspended.append(entry)
        self.work = None
        self._save()

    def resume(self, work_id: str, work: dict) -> None:
        """Make suspended work ``work_id`` active again, as ``work``."""
        self.suspended = [w for w in self.suspended if w["id"] != work_id]
        self.work = work
        self._save()

    def audit(self, work_id: str, event: dict[str, Any]) -> None:
        """Append an event to the work's provenance log."""
        if not isinstance(work_id, str) or not WORK_ID.fullmatch(work_id):
            raise StateError(f"Unsafe work id {work_id!r}")
        log_dir = self.directory / "work"
        log_dir.mkdir(mode=0o700, exist_ok=True)
        log = log_dir / f"{work_id}.jsonl"
        with _open_private(log, os.O_WRONLY | os.O_APPEND) as f:
            f.write(json.dumps({"ts": now(), **event}) + "\n")
