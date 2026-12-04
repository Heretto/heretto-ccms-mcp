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

from .policy import (
    LEVELS,
    Access,
    Policy,
    PolicyError,
    Scope,
    creates_beyond,
    intersect,
    is_within,
    normalize_path,
)
from .state import _open_private

MAX_LOCATIONS = 50
# A location's level: "read", or what the agent may do to other people's
# content there (comment, suggest, edit). "change" is edit (earlier saves).
PICK_LEVELS = ("read", "comment", "suggest", "ask", "edit")


@dataclass(frozen=True)
class Location:
    path: tuple[str, ...]
    level: str  # one of PICK_LEVELS
    create: object = False  # new content may be created here: True, False or "ask"

    @property
    def access(self) -> Access:
        return Access.READ if self.level == "read" else Access.WRITE


@dataclass(frozen=True)
class Picks:
    """Where the user lets the agent work.

    read_everywhere: read anything the ceiling allows; otherwise only the chosen
    locations. Changes are allowed only in locations chosen with a level above
    read; the level limits what the agent does to other people's content there.
    """

    read_everywhere: bool
    locations: tuple[Location, ...]

    def as_json(self) -> dict:
        return {
            "read_everywhere": self.read_everywhere,
            "locations": [
                {"path": "/".join(loc.path), "level": loc.level, "create": loc.create}
                for loc in self.locations
            ],
        }


def parse_picks(data, org: str) -> Picks:
    """Validate a choice from the picker or the saved file."""
    if not isinstance(data, dict) or not isinstance(data.get("read_everywhere"), bool):
        raise PolicyError("read_everywhere must be true or false")
    raw = data.get("locations")
    if not isinstance(raw, list) or len(raw) > MAX_LOCATIONS:
        raise PolicyError(f"locations must be a list of at most {MAX_LOCATIONS}")
    locations: dict[tuple[str, ...], Location] = {}
    for item in raw:
        level = item.get("level") if isinstance(item, dict) else None
        level = "edit" if level == "change" else level
        create = item.get("create", level in ("edit", "ask")) if level else None
        if level not in PICK_LEVELS or not (isinstance(create, bool) or create == "ask"):
            raise PolicyError(
                "Each location needs a path, a level (read, comment, suggest, ask "
                "or edit) and, optionally, create: true, false or \"ask\""
            )
        if level == "read":
            create = False
        path = normalize_path(str(item.get("path", "")), org)
        earlier = locations.get(path)
        if earlier is None or PICK_LEVELS.index(level) > PICK_LEVELS.index(
            earlier.level
        ):
            locations[path] = Location(path, level, create)
    if not data["read_everywhere"] and not locations:
        raise PolicyError("Choose at least one location, or allow reading everywhere")
    return Picks(
        data["read_everywhere"],
        tuple(sorted(locations.values(), key=lambda loc: loc.path)),
    )


def check_within(ceiling: Policy, picks: Picks) -> None:
    """Refuse a choice naming somewhere the ceiling doesn't allow, so the user
    isn't shown access they don't have."""
    for loc in picks.locations:
        where = "/".join(loc.path)
        if loc.access == Access.WRITE:
            if ceiling.level_at(loc.path) < Access.WRITE:
                raise PolicyError(f"Your settings don't allow changes in {where}")
            most = ceiling.others_level_at(loc.path)
            if LEVELS.index(loc.level) > LEVELS.index(most):
                raise PolicyError(
                    f"Your settings allow at most {most} on other people's "
                    f"content in {where}"
                )
            if creates_beyond(loc.create, ceiling.may_create_at(loc.path)):
                raise PolicyError(
                    f"Your settings don't allow creating content in {where}"
                )
        if not ceiling.can_read_under(loc.path):
            raise PolicyError(f"Your settings don't allow reading {where}")


def _chosen(picks: Picks) -> Policy:
    """The user's choice on its own, as a policy."""
    # A location chosen for reading inside one chosen for changing is
    # read-only: the more specific choice wins.
    scopes = tuple(
        Scope(
            loc.path,
            loc.access,
            level="view" if loc.level == "read" else loc.level,
            create=loc.create,
        )
        for loc in picks.locations
    )
    return Policy(
        access=Access.WRITE,
        default_access=Access.READ if picks.read_everywhere else Access.NONE,
        scopes=scopes,
    )


def narrow(ceiling: Policy, picks: Picks) -> Policy:
    """The ceiling intersected with the user's choice."""
    return intersect(ceiling, _chosen(picks))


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


def places(policy: Policy) -> dict:
    """Where changes are allowed, with the level for other people's content
    and whether new content may be created, for people and the agent."""
    rows = [
        {
            "place": "/".join(s.path),
            "others": policy.others_level_at(s.path),
            "create": policy.may_create_at(s.path),
        }
        for s in sorted(policy.scopes, key=lambda s: s.path)
        if policy.level_at(s.path) >= Access.WRITE
    ]
    elsewhere = None
    if policy.level_at(None) >= Access.WRITE:
        elsewhere = {
            "others": policy.others_level_at(None),
            "create": policy.may_create_at(None),
        }
    return {"places": rows, "elsewhere": elsewhere}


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
