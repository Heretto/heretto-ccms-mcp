"""Sign-ins Heretto refused, remembered across processes.

Heretto locks an account for 30 minutes after 5 refused sign-ins, also for the
correct token afterwards. Every process that talks to Heretto with an account
(the server, a reload, the settings page, `configure`) checks here first, and
sends nothing with an address, account and token that Heretto refused in the
last REMEMBER seconds. The file holds only hashes and times, privately in the
state folder.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path

from .state import _open_private

logger = logging.getLogger(__name__)

FILE_NAME = "refused-sign-ins.json"
# Longer than Heretto's 30-minute lock: one try per window can't lock it.
REMEMBER = 40 * 60


def key(base_url: str, account: str, token: str) -> str:
    text = f"{base_url.rstrip('/')}|{account.strip().casefold()}|{token}"
    return hashlib.sha256(text.encode()).hexdigest()


def _path(state_dir) -> Path:
    return Path(state_dir).expanduser() / FILE_NAME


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
        entries = _load(path, now)
        entries[entry] = now
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        with _open_private(tmp, os.O_WRONLY | os.O_EXCL) as f:
            json.dump(entries, f)
        os.replace(tmp, path)
    except OSError as e:
        logger.warning(f"Can't record the refused sign-in in {path}: {e}")
