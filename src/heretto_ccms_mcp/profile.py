"""Configuration profiles: a named setup, so an administrator can roll one
setup out to every author and people just pick it.

A profile is a TOML file::

    name = "Acme reviewers"          # required
    description = "..."              # optional
    needs = ["write_paths"]          # optional: settings the user must give
    [settings]                       # server settings, without HERETTO_
    access = "write"
    suggest_only = true
    enable_tools = ["suggest_change", "add_comment"]
    [policy]                         # optional: the policy-file format

``HERETTO_PROFILE`` selects one: a built-in name (profiles/*.toml in this
package), the absolute path of a file, or a name looked up in
``<state dir>/profiles/<name>.toml``.

A profile is a ceiling. The user's own settings (environment, settings file,
the Claude Desktop form) may narrow it, never widen it: anything that would
widen it stops the server with an error naming the setting. Settings that
aren't permissions (the instance, the agent's name, the state folder, the
style guide, what to do about locks) are defaults the user's settings
replace.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from pydantic import ValidationError

from .policy import (
    LEVELS,
    Access,
    Policy,
    PolicyConfig,
    PolicyError,
    config_from_env,
    creates_beyond,
    normalize_path,
    parse_place,
)

BUILT_IN = Path(__file__).parent / "profiles"
PROFILE_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")

# The safety policy's simple settings: a profile's are its ceiling, and the
# user's narrow it (see config.narrowing_config).
POLICY_KEYS = (
    "access",
    "read_paths",
    "read_branches",
    "write_paths",
    "write_branches",
    "deny_operations",
    "when_locked",
    "protect_status",
    "own_statuses",
    "allowed_statuses",
    "ask",
    "status_rules",
    "ask_statuses",
)
# Settings a profile may give, without the HERETTO_ prefix.
SETTINGS_KEYS = (
    "org",
    "base_url",
    "timeout",
    *POLICY_KEYS,
    "suggest_only",
    "agent_id",
    "state_dir",
    "upload_dirs",
    "style_guide",
    "publish_scenarios",
    "enable_tools",
    "disable_tools",
    "ask_with",
)
# Never in a profile: credentials belong to each person, and a profile carries
# its own policy and is itself the selection.
FORBIDDEN_KEYS = {
    "user": "the user is each person's own",
    "agent_account": "the agent account is each person's own",
    "api_token": "the API token is each person's own",
    # Deprecated names still forbidden so old profiles get a clear error.
    "account": "the account is each person's own",
    "accountable_user": "the person accountable is each person's own",
    "policy_file": "put the policy in the profile's [policy] table",
    "profile": "a profile can't select another",
    "env_file": "a profile can't name a settings file",
}
TOP_KEYS = {"name", "description", "needs", "settings", "policy"}


@dataclass(frozen=True)
class Profile:
    name: str
    source: str  # the built-in name or the file's path
    description: str = ""
    # Server settings, by key without HERETTO_ (lists joined with commas).
    settings: dict[str, Any] = field(default_factory=dict)
    policy: Optional[dict] = None
    needs: tuple[str, ...] = ()

    def policy_config(self) -> PolicyConfig:
        """The profile's own policy: its [policy] table, or the simple
        settings, or read-only."""
        if self.policy is not None:
            try:
                config = PolicyConfig.model_validate({"version": 1, **self.policy})
            except ValidationError as e:
                raise PolicyError(f"Profile {self.source}: invalid [policy]: {e}")
        else:
            config = config_from_env(
                **{k: self.settings.get(k) for k in POLICY_KEYS},
            )
        if self.settings.get("suggest_only"):
            config = config.model_copy(update={"suggest_only": True})
        return config

    def sets_own_statuses(self) -> bool:
        """Whether the profile names Claude's own statuses itself."""
        return "own_statuses" in self.settings or "own_statuses" in (self.policy or {})

    def sets_allowed_statuses(self) -> bool:
        """Whether the profile names the statuses Claude may set."""
        allowed = ((self.policy or {}).get("metadata") or {}).get("allowed") or {}
        return "allowed_statuses" in self.settings or any(
            k.casefold() == "status" for k in allowed
        )

    def tools(self, key: str) -> set[str]:
        return _names(self.settings.get(key))


def _names(value: Optional[str]) -> set[str]:
    return {n.strip() for n in (value or "").split(",") if n.strip()}


def _value(source: str, key: str, value: Any) -> Any:
    """A [settings] value as the server's settings hold it."""
    where = f"Profile {source}: settings.{key}"
    if key == "suggest_only":
        if not isinstance(value, bool):
            raise PolicyError(f"{where} must be true or false")
        return value
    if key == "timeout":
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise PolicyError(f"{where} must be a number of seconds")
        return value
    if isinstance(value, list):
        if not value or not all(
            isinstance(v, (str, int)) and not isinstance(v, bool) for v in value
        ):
            raise PolicyError(f"{where} must be a non-empty list of names")
        value = ",".join(str(v) for v in value)
    elif isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        raise PolicyError(f"{where} must be text or a list")
    if not value.replace(",", "").strip():
        raise PolicyError(f"{where} is empty")
    return value


def parse_profile(data: Any, source: str) -> Profile:
    """Validate a profile's content: unknown keys are refused, so a typo can't
    leave a limit unapplied."""
    if not isinstance(data, dict):
        raise PolicyError(f"Profile {source} isn't a TOML table")
    unknown = sorted(set(data) - TOP_KEYS)
    if unknown:
        raise PolicyError(
            f"Profile {source}: unknown key(s) {unknown}; valid: {sorted(TOP_KEYS)}"
        )
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise PolicyError(f"Profile {source} needs a name")
    description = data.get("description", "")
    if not isinstance(description, str):
        raise PolicyError(f"Profile {source}: description must be text")
    raw = data.get("settings", {})
    if not isinstance(raw, dict):
        raise PolicyError(f"Profile {source}: [settings] must be a table")
    settings = {}
    for key, value in raw.items():
        if key in FORBIDDEN_KEYS:
            raise PolicyError(
                f"Profile {source}: settings.{key} isn't allowed in a profile "
                f"({FORBIDDEN_KEYS[key]})"
            )
        if key not in SETTINGS_KEYS:
            raise PolicyError(
                f"Profile {source}: unknown setting {key!r}; valid: "
                f"{', '.join(SETTINGS_KEYS)}"
            )
        settings[key] = _value(source, key, value)
    policy = data.get("policy")
    if policy is not None:
        if not isinstance(policy, dict):
            raise PolicyError(f"Profile {source}: [policy] must be a table")
        simple = sorted(k for k in POLICY_KEYS if k in settings)
        if simple:
            raise PolicyError(
                f"Profile {source}: [policy] can't be combined with "
                f"settings {', '.join(simple)}; put them in [policy]"
            )
    needs = data.get("needs", [])
    if not isinstance(needs, list) or not all(isinstance(n, str) for n in needs):
        raise PolicyError(f"Profile {source}: needs must be a list of setting names")
    for need in needs:
        if need not in SETTINGS_KEYS:
            raise PolicyError(
                f"Profile {source}: needs names unknown setting {need!r}; valid: "
                f"{', '.join(SETTINGS_KEYS)}"
            )
        if need in settings:
            raise PolicyError(
                f"Profile {source}: {need} is both needed and set by the profile"
            )
    profile = Profile(
        name=name.strip(),
        source=source,
        description=description.strip(),
        settings=settings,
        policy=policy,
        needs=tuple(needs),
    )
    profile.policy_config()  # validate it now
    return profile


def read_profile(path: Path, source: Optional[str] = None) -> Profile:
    source = source or str(path)
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise PolicyError(f"Cannot read profile {source}: {e}") from None
    return parse_profile(data, source)


def built_in_names() -> list[str]:
    return sorted(p.stem for p in BUILT_IN.glob("*.toml"))


# The setups' names in the docs, for the built-in profiles.
SETUP_NAMES = {
    "trusted-maintainer": "maintainer",
    "sandbox-author": "sandbox",
    "branch-author": "branch",
}


def find_profile(selection: str, state_dir: str) -> Profile:
    """The profile HERETTO_PROFILE selects: a built-in name, an absolute path
    (or one starting with ~), or a name in <state dir>/profiles/."""
    chosen = selection.strip()
    if not chosen:
        raise PolicyError("HERETTO_PROFILE is set but empty")
    if "/" in chosen or "\\" in chosen or chosen.endswith(".toml"):
        path = Path(chosen).expanduser()
        if not path.is_absolute() or not path.is_file():
            raise PolicyError(
                f"HERETTO_PROFILE must be a profile name or an existing file by "
                f"absolute path: {chosen}"
            )
        return read_profile(path)
    # A name, typed by hand in a form: ignore case and spaces, and accept the
    # setups' names from the docs ("Trusted maintainer") as well.
    chosen = "-".join(chosen.lower().split())
    chosen = SETUP_NAMES.get(chosen, chosen)
    if not PROFILE_NAME.fullmatch(chosen):
        raise PolicyError(
            f"HERETTO_PROFILE {chosen!r} isn't a profile name (lowercase letters, "
            "digits, - and _) or a file path"
        )
    if chosen in built_in_names():
        return read_profile(BUILT_IN / f"{chosen}.toml", source=chosen)
    path = Path(state_dir).expanduser() / "profiles" / f"{chosen}.toml"
    if path.is_file():
        return read_profile(path)
    raise PolicyError(
        f"No profile {chosen!r}: built-in profiles are "
        f"{', '.join(built_in_names())}; others go in {path.parent}"
    )


def check_narrows(ceiling: Policy, settings, org: str) -> None:
    """Refuse HERETTO_*_PATHS and _BRANCHES naming somewhere the profile's
    policy (``ceiling``) doesn't allow: they may only narrow it."""
    profile = settings.profile
    for level, kind in ((Access.WRITE, "write"), (Access.READ, "read")):
        for key in (f"{kind}_paths", f"{kind}_branches"):
            for raw in _names(getattr(settings, f"heretto_{key}")):
                place, others, create = (
                    parse_place(raw) if level == Access.WRITE else (raw, "", False)
                )
                path = normalize_path(place, org)
                if level == Access.WRITE:
                    allowed = ceiling.level_at(path) >= Access.WRITE
                else:
                    allowed = ceiling.can_read_under(path)
                action = "changes" if level == Access.WRITE else "reading"
                if allowed and level == Access.WRITE:
                    most = ceiling.others_level_at(path)
                    if LEVELS.index(others) > LEVELS.index(most):
                        allowed, action = False, f"{others} on other people's content"
                    elif creates_beyond(create, ceiling.may_create_at(path)):
                        allowed, action = False, "creating content"
                if not allowed:
                    raise PolicyError(
                        f"HERETTO_{key.upper()} allows {action} in {place}, but "
                        f"profile {profile.name!r} doesn't: your settings can "
                        "only narrow a profile, never widen it"
                    )
