"""Heretto lock types.

The API exposes the lock type only through the token prefix:
``…-checked-out-lock#<uuid>`` for an exclusive checkout (the editor goes
read-only for everyone else) and ``…-collaborative-lock#<uuid>`` for a live
editing session (holder ``SYSTEM``). Tokens rotate, so they can't identify who
took a lock. Anything unrecognised is treated as someone else's lock.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class LockKind(str, Enum):
    NONE = "none"
    EXCLUSIVE = "exclusive"
    COLLABORATIVE = "collaborative"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Lock:
    kind: LockKind
    holder: Optional[str] = None


def classify(lock: Optional[dict]) -> Lock:
    """Classify a lock as returned by ``HerettoCCMSClient.get_lock``."""
    if not lock or not lock.get("locking-user"):
        return Lock(LockKind.NONE)
    holder = lock["locking-user"]
    token = lock.get("token") or ""
    if holder == "SYSTEM" or "-collaborative-lock#" in token:
        return Lock(LockKind.COLLABORATIVE, holder)
    if "-checked-out-lock#" in token:
        return Lock(LockKind.EXCLUSIVE, holder)
    return Lock(LockKind.UNKNOWN, holder)
