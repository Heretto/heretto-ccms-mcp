"""Sign-ins Heretto refused, remembered across processes.

Heretto locks an account for 30 minutes after 5 refused sign-ins, also for the
correct token afterwards. Every process that talks to Heretto with an account
(the server, a reload, the settings page, `configure`) checks here first, and
sends nothing with an address, account and token that Heretto refused in the
last REMEMBER seconds. The file holds only hashes and times, privately in the
state folder.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import tempfile
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

from .state import _try_lock, _unlock

logger = logging.getLogger(__name__)

FILE_NAME = "refused-sign-ins.json"
# Longer than Heretto's 30-minute lock: one try per window can't lock it.
REMEMBER = 40 * 60
# Held around "check, send the first request, record a refusal", so processes
# starting together with one stale token send it once between them.
SIGN_IN_LOCK = "sign-in.lock"
# Held around reading and replacing the file, so no refusal is lost.
FILE_LOCK = "refused-sign-ins.lock"
# How long to wait for another process's first request before sending anyway.
SIGN_IN_WAIT = 120


def key(base_url: str, account: str, token: str) -> str:
    text = f"{base_url.rstrip('/')}|{account.strip().casefold()}|{token}"
    return hashlib.sha256(text.encode()).hexdigest()


def _path(state_dir) -> Path:
    return Path(state_dir).expanduser() / FILE_NAME


def _open_lock(path: Path):
    """The lock file, private; None if it can't be opened (locking is best
    effort: a request is never refused for want of it)."""
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | nofollow, 0o600)
        return os.fdopen(fd, "r+")
    except OSError as e:
        logger.warning(f"Can't open {path} ({e}); going on without it")
        return None


def _try(handle) -> bool | None:
    """True if the lock was taken, False if another process holds it, None
    if this file system can't lock."""
    try:
        return _try_lock(handle)
    except OSError as e:
        logger.warning(f"Can't lock {handle.name} ({e}); going on without it")
        return None


def _release(handle, taken) -> None:
    if handle is None:
        return
    if taken:
        try:
            _unlock(handle)
        except OSError:
            pass
    handle.close()


@contextmanager
def _file_locked(state_dir):
    """Hold the refusals file's lock (briefly: it covers no network)."""
    handle = _open_lock(_path(state_dir).with_name(FILE_LOCK))
    deadline = time.monotonic() + 10
    taken = False
    while handle is not None:
        taken = _try(handle)
        if taken is not False or time.monotonic() > deadline:
            break
        time.sleep(0.01)
    try:
        yield
    finally:
        _release(handle, taken)


@asynccontextmanager
async def sign_in_locked(state_dir):
    """Hold the sign-in lock shared by every process using this state folder.

    Waits without blocking the event loop. Best effort: if the lock can't be
    taken, or another process holds it longer than SIGN_IN_WAIT seconds,
    this goes on without it."""
    handle = _open_lock(_path(state_dir).with_name(SIGN_IN_LOCK))
    deadline = time.monotonic() + SIGN_IN_WAIT
    taken = False
    while handle is not None:
        taken = _try(handle)
        if taken is not False:
            break
        if time.monotonic() > deadline:
            logger.warning("Another process held the sign-in lock too long")
            break
        await asyncio.sleep(0.05)
    try:
        yield
    finally:
        _release(handle, taken)


def _load(path: Path, now: float) -> dict[str, float]:
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        logger.warning(f"Can't read {path} ({e}); starting it again")
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        k: float(t)
        for k, t in data.items()
        if isinstance(k, str) and isinstance(t, (int, float)) and now - t < REMEMBER
    }


def refused(state_dir, entry: str, now: float | None = None) -> bool:
    """Whether Heretto refused this sign-in recently."""
    now = time.time() if now is None else now
    return entry in _load(_path(state_dir), now)


def record(state_dir, entry: str, now: float | None = None) -> None:
    """Remember a refused sign-in. Never raises: a refusal is reported anyway."""
    now = time.time() if now is None else now
    path = _path(state_dir)
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with _file_locked(state_dir):
            entries = _load(path, now)
            entries[entry] = now
            # A temporary file of its own (mkstemp makes it 0600), so two
            # writers never share one.
            fd, tmp = tempfile.mkstemp(
                prefix=f".{FILE_NAME}.", suffix=".tmp", dir=path.parent
            )
            try:
                with os.fdopen(fd, "w") as f:
                    json.dump(entries, f)
                os.replace(tmp, path)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise
    except OSError as e:
        logger.warning(f"Can't record the refused sign-in in {path}: {e}")
