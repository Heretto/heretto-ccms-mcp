"""Access the user chose in the access picker.

The administrator's settings set the most the agent may ever do (the ceiling).
The picker narrows that, never widens it: the effective policy is the ceiling
intersected with the user's choice, so a choice that names more than the
ceiling allows has no effect beyond it.

The choice is kept in the state folder, one file per account, and applied at
startup. A file that can't be read stops the server rather than being ignored,
since ignoring it would quietly restore wider access.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .policy import Access, Policy, PolicyError, Scope, is_within, normalize_path
from .state import _open_private

MAX_LOCATIONS = 50
LEVELS = {"read": Access.READ, "change": Access.WRITE}


@dataclass(frozen=True)
class Picks:
    """Where the user lets the agent work.

    read_everywhere: read anything the ceiling allows; otherwise only the chosen
    locations. Changes are allowed only in locations chosen with "change".
    """

    read_everywhere: bool
    locations: tuple[tuple[tuple[str, ...], Access], ...]

    def as_json(self) -> dict:
        return {
            "read_everywhere": self.read_everywhere,
            "locations": [
                {"path": "/".join(path), "level": _level_name(level)}
                for path, level in self.locations
            ],
        }


def _level_name(level: Access) -> str:
    return next(name for name, value in LEVELS.items() if value == level)


def parse_picks(data, org: str) -> Picks:
    """Validate a choice from the picker or the saved file."""
    if not isinstance(data, dict) or not isinstance(data.get("read_everywhere"), bool):
        raise PolicyError("read_everywhere must be true or false")
    raw = data.get("locations")
    if not isinstance(raw, list) or len(raw) > MAX_LOCATIONS:
        raise PolicyError(f"locations must be a list of at most {MAX_LOCATIONS}")
    locations: dict[tuple[str, ...], Access] = {}
    for item in raw:
        if not isinstance(item, dict) or item.get("level") not in LEVELS:
            raise PolicyError(
                'Each location needs a path and a level, "read" or "change"'
            )
        path = normalize_path(str(item.get("path", "")), org)
        locations[path] = max(locations.get(path, Access.NONE), LEVELS[item["level"]])
    if not data["read_everywhere"] and not locations:
        raise PolicyError("Choose at least one location, or allow reading everywhere")
    return Picks(data["read_everywhere"], tuple(sorted(locations.items())))


def check_within(ceiling: Policy, picks: Picks) -> None:
    """Refuse a choice naming somewhere the ceiling doesn't allow, so the user
    isn't shown access they don't have."""
    for path, level in picks.locations:
        where = "/".join(path)
        if level == Access.WRITE and ceiling.level_at(path) < Access.WRITE:
            raise PolicyError(f"Your settings don't allow changes in {where}")
        if not ceiling.can_read_under(path):
            raise PolicyError(f"Your settings don't allow reading {where}")


def _chosen(picks: Picks) -> Policy:
    """The user's choice on its own, as a policy."""
    # A location chosen for reading inside one chosen for changing is
    # read-only: the more specific choice wins.
    scopes = tuple(Scope(path, level) for path, level in picks.locations)
    return Policy(
        access=Access.WRITE,
        default_access=Access.READ if picks.read_everywhere else Access.NONE,
        scopes=scopes,
    )


def narrow(ceiling: Policy, picks: Picks) -> Policy:
    """The ceiling intersected with the user's choice.

    Both policies give each path the level of its most specific scope, so the
    intersection is exact with a scope at every path either one names.
    """
    chosen = _chosen(picks)
    paths = {s.path for s in ceiling.scopes} | {s.path for s in chosen.scopes}
    denies = {s.path: s.deny for s in ceiling.scopes}
    scopes = tuple(
        Scope(
            path,
            min(ceiling.level_at(path), chosen.level_at(path)),
            denies.get(path, frozenset()),
        )
        for path in sorted(paths)
    )
    return Policy(
        access=ceiling.access,
        default_access=min(ceiling.level_at(None), chosen.level_at(None)),
        allow=ceiling.allow,
        deny=ceiling.deny,
        scopes=scopes,
    )


def describe(policy: Policy) -> dict:
    """Where a policy allows reading and changing, for people."""

    paths = sorted({s.path for s in policy.scopes})

    def enclosing(path) -> Access:
        """The level just outside ``path``: its nearest enclosing scope's."""
        outer = [q for q in paths if q != path and is_within(path, q)]
        return policy.level_at(max(outer, key=len) if outer else None)

    def side(level: Access) -> dict:
        # Every place where the answer changes from the one around it, so
        # nested carve-outs show both ways.
        only, excepted = [], []
        for path in paths:
            inside = policy.level_at(path) >= level
            if inside != (enclosing(path) >= level):
                (only if inside else excepted).append("/".join(path))
        everywhere = policy.level_at(None) >= level
        return {"everywhere": everywhere, "only": only, "except": excepted}

    return {"read": side(Access.READ), "change": side(Access.WRITE)}


def picks_file(state_dir: Path, key: str) -> Path:
    return Path(state_dir).expanduser() / f"{key}.access.json"


def load_picks(path: Path, org: str) -> Optional[Picks]:
    if not path.exists():
        return None
    try:
        return parse_picks(json.loads(path.read_text()), org)
    except (OSError, ValueError) as e:
        raise PolicyError(
            f"The saved access choice in {path} can't be read ({e}). Delete the "
            "file to go back to what your settings allow, then choose again."
        ) from None


def save_picks(path: Path, picks: Optional[Picks]) -> None:
    """Save the choice; None removes it."""
    if picks is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)  # never write through a planted file
    with _open_private(tmp, os.O_WRONLY | os.O_EXCL) as f:
        json.dump({"version": 1, **picks.as_json()}, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
