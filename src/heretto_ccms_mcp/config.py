"""Configuration for Heretto CCMS MCP Server."""

import os
import re
import warnings
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from pydantic import PrivateAttr, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .policy import (
    Access,
    PolicyConfig,
    PolicyError,
    config_from_env,
    config_from_file,
    write_targets,
)
from .profile import POLICY_KEYS, Profile, find_profile

# Only an env file the user names, or the one in their own state folder, is
# read: a .env in whatever directory the server starts in could otherwise
# change the instance URL or the policy.
ENV_FILE_VARIABLE = "HERETTO_ENV_FILE"
DEFAULT_ENV_FILE = "~/.heretto-ccms-mcp/.env"

_ORG = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")


class ConfigError(ValueError):
    """The server's configuration is unsafe or incomplete."""


class Settings(BaseSettings):
    """Settings for Heretto CCMS MCP Server."""

    # Heretto Organization Details
    heretto_org: str
    # The person: always required. This is you — the human accountable for
    # the agent's work, and the account that authenticates unless a dedicated
    # agent account is set.
    heretto_user: Optional[str] = None
    # A dedicated Heretto account for the agent (optional). When set, the
    # agent authenticates as this account instead of the person's; it's
    # recorded separately in every commit, and locks are isolated.
    heretto_agent_account: Optional[str] = None
    # Deprecated aliases kept for backward compatibility.
    heretto_account: Optional[str] = None
    # Unset: read from the system keychain (see keychain.py).
    heretto_api_token: Optional[SecretStr] = None

    # Optional settings
    heretto_base_url: Optional[str] = None
    timeout: int = 30

    # Safety policy (see policy.py). Either a policy file or the simple
    # variables, never both. With neither, the server is read-only.
    heretto_policy_file: Optional[str] = None
    heretto_access: Optional[str] = None
    heretto_read_paths: Optional[str] = None
    heretto_read_branches: Optional[str] = None
    heretto_write_paths: Optional[str] = None
    heretto_write_branches: Optional[str] = None
    heretto_deny_operations: Optional[str] = None
    heretto_when_locked: Optional[str] = None
    heretto_protect_status: Optional[str] = None
    # Statuses in which a document the agent's account owns is the agent's own
    # (edited directly whatever the place's level). Default: the first status
    # in Heretto's workflow that allows edits.
    heretto_own_statuses: Optional[str] = None
    # The statuses the agent may set. Default: any of the organization's.
    heretto_allowed_statuses: Optional[str] = None
    # allow, ask or deny per action (approvals.ACTIONS): action:rule,...
    heretto_ask: Optional[str] = None
    # What the agent may do in each status, stricter than Heretto's rule:
    # status:edit|ask|suggest|comment|read,...
    heretto_status_rules: Optional[str] = None
    # Statuses the agent may set only after the person approves.
    heretto_ask_statuses: Optional[str] = None
    # The ways the MCP server may ask the person, in order: app (MCP
    # elicitation), dialog (a native dialog), browser (a local page), or
    # none (an ask is then refused). Default: app,dialog,browser.
    heretto_ask_with: Optional[str] = None
    # Suggestions only: every change is a tracked change or a comment for a
    # person to accept. Combines with a policy file (either turns it on).
    heretto_suggest_only: Optional[bool] = None

    # Agent identity and local state (journal, audit log), needed for writes
    heretto_agent_id: Optional[str] = None
    # Deprecated: now HERETTO_USER.
    heretto_accountable_user: Optional[str] = None
    heretto_state_dir: str = "~/.heretto-ccms-mcp"

    # Folders upload_file and replace_file may read from. Unset: no uploads.
    heretto_upload_dirs: Optional[str] = None

    # Markdown style guide served by get_style_rules. Unset: no style tool.
    heretto_style_guide: Optional[str] = None

    # Publishing scenario IDs agents may run. Unset: no publishing. Some
    # scenarios deploy content, so they're allowed one by one.
    heretto_publish_scenarios: Optional[str] = None

    # Tool switches, by tool name. Disabled tools are hidden and refused; beta
    # tools stay off unless enabled. Neither can grant what the policy denies.
    heretto_enable_tools: Optional[str] = None
    heretto_disable_tools: Optional[str] = None

    # A named setup (profile.py): a built-in name, a file, or a name in
    # <state dir>/profiles/. The settings above may only narrow it.
    heretto_profile: Optional[str] = None
    # The selected profile, once applied (apply_profile).
    _profile: Optional[Profile] = PrivateAttr(default=None)

    model_config = SettingsConfigDict(
        env_file=None,
        env_file_encoding="utf-8",
        case_sensitive=False,
        # Unknown keys in an env file are refused, so a typo such as
        # HERETTO_WRITE_PATH can't leave a restriction unapplied.
        extra="forbid",
    )

    @field_validator("heretto_org")
    @classmethod
    def _plain_org(cls, value: str) -> str:
        if not _ORG.fullmatch(value):
            raise ValueError("HERETTO_ORG must be a plain organization name")
        return value

    @field_validator(
        "heretto_user",
        "heretto_agent_account",
        "heretto_account",
        "heretto_agent_id",
        "heretto_accountable_user",
        mode="before",
    )
    @classmethod
    def _not_blank(cls, value, info):
        if isinstance(value, str) and not value.strip():
            raise ValueError(f"{info.field_name.upper()} is set but empty")
        return value

    @field_validator("heretto_accountable_user", "heretto_user")
    @classmethod
    def _one_plain_line(cls, value: Optional[str], info) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if len(value) > 200 or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError(
                f"{info.field_name.upper()} must be your Heretto username, on one line"
            )
        return value

    @model_validator(mode="after")
    def _resolve_deprecated_names(self):
        """Migrate HERETTO_ACCOUNT → HERETTO_AGENT_ACCOUNT, and
        HERETTO_ACCOUNTABLE_USER → HERETTO_USER."""
        if self.heretto_account is not None:
            if self.heretto_agent_account is not None:
                raise ValueError(
                    "Set HERETTO_AGENT_ACCOUNT or HERETTO_ACCOUNT, not both. "
                    "HERETTO_ACCOUNT has been renamed to HERETTO_AGENT_ACCOUNT."
                )
            self.heretto_agent_account = self.heretto_account
            self.heretto_account = None
            warnings.warn(
                "HERETTO_ACCOUNT has been renamed to HERETTO_AGENT_ACCOUNT. "
                "Update your settings to use the new name.",
                DeprecationWarning,
                stacklevel=2,
            )
        if self.heretto_accountable_user is not None:
            if self.heretto_user is not None:
                raise ValueError(
                    "Set HERETTO_USER or HERETTO_ACCOUNTABLE_USER, not both. "
                    "HERETTO_ACCOUNTABLE_USER has been renamed to HERETTO_USER."
                )
            self.heretto_user = self.heretto_accountable_user
            self.heretto_accountable_user = None
            warnings.warn(
                "HERETTO_ACCOUNTABLE_USER has been renamed to HERETTO_USER. "
                "Update your settings to use the new name.",
                DeprecationWarning,
                stacklevel=2,
            )
        if not self.heretto_user:
            raise ValueError(
                "HERETTO_USER is required: your own Heretto username. "
                "If upgrading, rename HERETTO_ACCOUNTABLE_USER to HERETTO_USER."
            )
        return self

    @field_validator("heretto_ask_with")
    @classmethod
    def _ask_ways(cls, value: Optional[str]) -> Optional[str]:
        from .approvals import ask_ways

        if value is not None:
            ask_ways(value)  # raises ValueError, with the valid names
        return value

    @field_validator("heretto_api_token", mode="before")
    @classmethod
    def _token_not_blank(cls, value):
        # An empty token would be sent and refused (a failed sign-in counts
        # toward Heretto's lockout), and it would hide the keychain's token.
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if isinstance(raw, str) and not raw.strip():
            raise ValueError(
                "HERETTO_API_TOKEN is set but empty: put the token after the =, "
                "or delete the line to use the token stored in the system keychain"
            )
        return value

    @field_validator("heretto_org", mode="before")
    @classmethod
    def _org_not_blank(cls, value):
        if isinstance(value, str) and not value.strip():
            raise ValueError("HERETTO_ORG is set but empty")
        return value

    @field_validator("heretto_base_url")
    @classmethod
    def _https_origin(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        parts = urlsplit(value)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.path not in ("", "/")
            or parts.query
            or parts.fragment
        ):
            raise ValueError(
                "HERETTO_BASE_URL must be an https:// address with nothing after "
                "the host, e.g. https://acme.heretto.com"
            )
        return value.rstrip("/")

    @field_validator("heretto_publish_scenarios")
    @classmethod
    def _scenario_ids(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        items = [item.strip() for item in value.split(",") if item.strip()]
        if not items or not all(item.isascii() and item.isdigit() for item in items):
            raise ValueError(
                "HERETTO_PUBLISH_SCENARIOS must list publishing scenario IDs "
                "(numbers), comma-separated"
            )
        return value

    @property
    def publish_scenarios(self) -> list[int]:
        if not self.heretto_publish_scenarios:
            return []
        return [int(i) for i in self.heretto_publish_scenarios.split(",") if i.strip()]

    @field_validator("heretto_style_guide")
    @classmethod
    def _guide_file(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        path = Path(value).expanduser()
        if not path.is_absolute() or not path.is_file():
            raise ValueError(
                f"HERETTO_STYLE_GUIDE must name an existing file by absolute path: {value}"
            )
        if path.resolve().name.startswith("."):
            # The agent reads the style guide (get_style_rules): never a
            # hidden file such as a settings file with a token in it.
            raise ValueError(f"HERETTO_STYLE_GUIDE can't be a hidden file: {value}")
        return value

    @field_validator("heretto_state_dir", "heretto_policy_file")
    @classmethod
    def _absolute(cls, value: Optional[str], info) -> Optional[str]:
        if value is not None and not Path(value).expanduser().is_absolute():
            raise ValueError(
                f"{info.field_name.upper()} must be an absolute path (or start with ~)"
            )
        return value

    @field_validator("heretto_upload_dirs")
    @classmethod
    def _upload_folders(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        items = [item.strip() for item in value.split(",") if item.strip()]
        if not items:
            raise ValueError("HERETTO_UPLOAD_DIRS is set but empty")
        for item in items:
            path = Path(item).expanduser()
            if not path.is_absolute() or not path.is_dir():
                raise ValueError(
                    f"HERETTO_UPLOAD_DIRS must list existing folders by absolute "
                    f"path: {item}"
                )
        return value

    @property
    def upload_dirs(self) -> list[Path]:
        """The upload folders, resolved so symlinks can't lead outside them."""
        if not self.heretto_upload_dirs:
            return []
        return [
            Path(item.strip()).expanduser().resolve()
            for item in self.heretto_upload_dirs.split(",")
            if item.strip()
        ]

    @property
    def profile(self) -> Optional[Profile]:
        return self._profile

    @property
    def auth_account(self) -> str:
        """The account that authenticates HTTP calls: the dedicated agent
        account if one is set, otherwise the person's own account."""
        return self.heretto_agent_account or self.heretto_user

    @property
    def is_own_account(self) -> bool:
        """True when the agent authenticates as the person's own account
        (no dedicated agent account)."""
        return self.heretto_agent_account is None

    @property
    def api_token(self) -> str:
        return self.heretto_api_token.get_secret_value()

    @property
    def base_url(self) -> str:
        """Get the base URL for the Heretto API."""
        if self.heretto_base_url:
            return self.heretto_base_url
        return f"https://{self.heretto_org}.heretto.com"

    @property
    def api_url(self) -> str:
        """Get the API URL for REST endpoints."""
        return f"{self.base_url}/rest"

    @property
    def publish_url(self) -> str:
        """The publishing API (v2)."""
        return f"{self.base_url}/ezdnxtgen/api/v2"

    @property
    def l10n_url(self) -> str:
        """The localization jobs API (v2)."""
        return f"{self.base_url}/ezdnxtgen/api/v2/localization-jobs"

    @property
    def search_url(self) -> str:
        """Get the search API URL."""
        return f"{self.base_url}/ezdnxtgen/api/search"


def _known_variables() -> set[str]:
    return {name.upper() for name in Settings.model_fields} | {ENV_FILE_VARIABLE}


def _env_file() -> Optional[Path]:
    named = os.environ.get(ENV_FILE_VARIABLE)
    # Empty is what a launcher passes for an unset variable (the DITA plugin
    # does): use the default file, which is the user's, not the workspace's.
    if named is not None and named.strip():
        path = Path(named).expanduser()
        if not path.is_absolute() or not path.is_file():
            raise ConfigError(
                f"{ENV_FILE_VARIABLE} must name an existing file by absolute path: "
                f"{named}"
            )
        return path
    default = Path(DEFAULT_ENV_FILE).expanduser()
    return default if default.is_file() else None


def settings_file() -> Optional[Path]:
    """The settings file this server reads, if there is one."""
    return _env_file()


def settings_source() -> str:
    """Where the settings came from, for telling the agent (no values)."""
    path = _env_file()
    return str(path) if path else "environment variables only"


def get_settings() -> Settings:
    """Load settings from the environment and, if present, the user's env file,
    with the API token from the system keychain if they don't set it."""
    settings = read_settings()
    if settings.heretto_api_token is None:
        from .keychain import load_token

        token = load_token(settings.base_url, settings.auth_account)
        if not token:
            raise ConfigError(
                "No API token: set HERETTO_API_TOKEN, or store the token in the "
                "system keychain by running: heretto-ccms-mcp store-token"
            )
        settings.heretto_api_token = SecretStr(token)
    return settings


def read_settings() -> Settings:
    """Settings as given, without looking in the keychain.

    Unknown ``HERETTO_*`` variables are refused (``HERETTO_TEST_*`` belong to the
    integration tests).
    """
    unknown = sorted(
        name
        for name in os.environ
        if name.upper().startswith("HERETTO_")
        and not name.upper().startswith("HERETTO_TEST_")
        and name.upper() not in _known_variables()
    )
    if unknown:
        raise ConfigError(f"Unknown variable(s): {', '.join(unknown)}")
    try:
        settings = Settings(_env_file=_env_file())
        if settings.heretto_profile is not None:
            settings = apply_profile(settings)
        return settings
    except ValidationError as e:
        # pydantic's own message repeats each input, which may be a secret.
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'settings'}: {err['msg']}"
            for err in e.errors()
        )
        raise ConfigError(
            f"Invalid settings (from {settings_source()}): {problems}"
        ) from None


def _field(key: str) -> str:
    return key if key == "timeout" else f"heretto_{key}"


def _names(value: Optional[str]) -> set[str]:
    return {n.strip() for n in (value or "").split(",") if n.strip()}


def apply_profile(settings: Settings) -> Settings:
    """The settings with the selected profile applied.

    The profile is a ceiling: the user's settings may narrow it, and anything
    that would widen it is refused here (or, for paths, in
    narrowing_config's caller, once folders are resolved). Settings that
    aren't permissions take the profile's value unless the user gives one.
    """
    profile = find_profile(settings.heretto_profile, settings.heretto_state_dir)
    given = settings.model_fields_set
    values = {name: getattr(settings, name) for name in given}

    def refuse(setting: str, why: str):
        raise PolicyError(
            f"Profile {profile.name!r}: {setting} {why}; your settings can only "
            "narrow a profile, never widen it"
        )

    if settings.heretto_policy_file is not None:
        raise PolicyError(
            "HERETTO_POLICY_FILE can't be combined with HERETTO_PROFILE: a profile "
            "carries its own policy (its [policy] table)"
        )
    ceiling = profile.policy_config()
    if settings.heretto_access is not None:
        if Access.parse(settings.heretto_access) > Access.parse(ceiling.access):
            refuse(
                f"HERETTO_ACCESS={settings.heretto_access.strip()}",
                f"would go beyond the profile's access ({ceiling.access})",
            )
    if settings.heretto_suggest_only is False and ceiling.suggest_only:
        refuse("HERETTO_SUGGEST_ONLY=false", "would turn off suggestions-only mode")
    for key, value in profile.settings.items():
        name = _field(key)
        if key in POLICY_KEYS or key == "suggest_only":
            continue  # the policy's: see policy_config and narrowing_config
        if key == "disable_tools":
            values[name] = ",".join(sorted(_names(value) | _names(values.get(name))))
        elif name not in given:
            values[name] = value
        elif key in ("enable_tools", "publish_scenarios"):
            extra = sorted(_names(values[name]) - _names(value))
            if extra:
                refuse(f"HERETTO_{key.upper()}", f"adds {', '.join(extra)}")
        elif key == "upload_dirs":
            allowed = [Path(d).expanduser().resolve() for d in _names(value)]
            for item in _names(values[name]):
                path = Path(item).expanduser().resolve()
                if not any(path == d or d in path.parents for d in allowed):
                    refuse("HERETTO_UPLOAD_DIRS", f"adds {item}")
    if "enable_tools" not in profile.settings and settings.heretto_enable_tools:
        refuse(
            "HERETTO_ENABLE_TOOLS",
            f"turns on {settings.heretto_enable_tools.strip()}, which the profile "
            "doesn't",
        )
    for need in profile.needs:
        if need in POLICY_KEYS and desktop_access == "read":
            continue  # read only: nothing to limit
        if _field(need) not in given:
            raise PolicyError(
                f"Profile {profile.name!r} needs HERETTO_{need.upper()}"
                + (
                    ": the folders Claude may change"
                    if need == "write_paths"
                    else (
                        ": the branch Claude may change"
                        if need == "write_branches"
                        else ""
                    )
                )
            )
    merged = Settings.model_validate(values)
    merged._profile = profile
    return merged


_SIMPLE_POLICY = (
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


# Set only by the Claude Desktop extension's launcher (desktop.py): its "Allow
# changes" switch, "write" (on) or "read" (off). The form wins over the user's
# settings file: off is read-only whatever the file says; on allows changes as
# the file's policy (if it names one) or its simple variables allow, with
# HERETTO_ACCESS taken as write.
desktop_access: Optional[str] = None


def _narrow_asks(config: PolicyConfig, simple: dict, profile: str) -> PolicyConfig:
    """The user's allow/ask/deny rules and status rules over a profile's: each
    may only be as strict or stricter (deny, then ask, then allow; read, then
    comment, suggest, ask, edit). Statuses to ask about add up."""
    from .approvals import ACTIONS, DEFAULT_ACTIONS, RULES, parse_rules
    from .policy import STATUS_RULES, _status_rules

    def refuse(what: str):
        raise PolicyError(
            f"Profile {profile!r}: {what}; your settings can only narrow a "
            "profile, never widen it"
        )

    update: dict = {}
    try:
        mine = parse_rules(simple["ask"], ACTIONS, "HERETTO_ASK")
        status_mine = _status_rules(simple["status_rules"])
    except ValueError as e:
        raise PolicyError(str(e)) from None
    if mine:
        ceiling = {**DEFAULT_ACTIONS, **config.actions}
        for name, rule in mine.items():
            if RULES.index(rule) > RULES.index(ceiling[name]):
                refuse(f"HERETTO_ASK sets {name} to {rule}, beyond {ceiling[name]}")
        update["actions"] = {**config.actions, **mine}
    if status_mine:
        ceiling = {k.casefold(): v for k, v in config.status_rules.items()}
        for status, rule in status_mine.items():
            limit = ceiling.get(status.casefold(), "edit")
            if STATUS_RULES.index(rule) > STATUS_RULES.index(limit):
                refuse(
                    f"HERETTO_STATUS_RULES sets {status} to {rule}, beyond {limit}"
                )
        update["status_rules"] = {**config.status_rules, **status_mine}
    if simple["ask_statuses"]:
        update["ask_statuses"] = sorted(
            set(config.ask_statuses) | _names(simple["ask_statuses"])
        )
    return config.model_copy(update=update) if update else config


def policy_config(settings: Settings) -> PolicyConfig:
    """The safety policy configuration from a profile, a policy file or
    HERETTO_* variables. Under a profile, the user's simple variables narrow
    it (see narrowing_config); here they add protection and lock handling."""
    simple = {key: getattr(settings, f"heretto_{key}") for key in _SIMPLE_POLICY}
    # Set but empty usually means a launcher substituted an unset variable;
    # treating it as "no limit" would fail open.
    for key, value in {**simple, "policy_file": settings.heretto_policy_file}.items():
        if value is not None and not value.replace(",", "").strip():
            raise PolicyError(f"HERETTO_{key.upper()} is set but empty")
    if settings.profile is not None:
        config = settings.profile.policy_config()
        if simple["protect_status"]:
            protect = dict(config.protect)
            protect["status"] = sorted(
                set(protect.get("status", [])) | _names(simple["protect_status"])
            )
            config = config.model_copy(update={"protect": protect})
        if simple["own_statuses"]:
            mine = {v.casefold() for v in _names(simple["own_statuses"])}
            extra = sorted(mine - {v.casefold() for v in config.own_statuses})
            # Only a profile that names its own statuses limits them: there's
            # no default to narrow.
            if extra and settings.profile.sets_own_statuses():
                raise PolicyError(
                    f"Profile {settings.profile.name!r}: HERETTO_OWN_STATUSES adds "
                    f"{', '.join(extra)}; your settings can only narrow a profile, "
                    "never widen it"
                )
            config = config.model_copy(
                update={"own_statuses": sorted(_names(simple["own_statuses"]))}
            )
        if simple["allowed_statuses"]:
            wanted = _names(simple["allowed_statuses"])
            allowed = dict(config.metadata.allowed)
            field = next((k for k in allowed if k.casefold() == "status"), "status")
            if settings.profile.sets_allowed_statuses() and "*" not in allowed.get(
                field, []
            ):
                limit = {v.casefold() for v in allowed.get(field, [])}
                extra = sorted(v for v in wanted if v.casefold() not in limit)
                if extra:
                    raise PolicyError(
                        f"Profile {settings.profile.name!r}: HERETTO_ALLOWED_STATUSES "
                        f"adds {', '.join(extra)}; your settings can only narrow a "
                        "profile, never widen it"
                    )
            allowed[field] = sorted(wanted)
            metadata = config.metadata.model_copy(update={"allowed": allowed})
            config = config.model_copy(update={"metadata": metadata})
        config = _narrow_asks(config, simple, settings.profile.name)
        if simple["when_locked"]:
            locking = config.locking.model_copy(
                update={"when_locked": simple["when_locked"].strip()}
            )
            # Validated as the simple variable is.
            config_from_env(when_locked=simple["when_locked"])
            config = config.model_copy(update={"locking": locking})
    else:
        if desktop_access == "write" and not settings.heretto_policy_file:
            simple["access"] = "write"
        if settings.heretto_policy_file:
            used = sorted(f"HERETTO_{k.upper()}" for k, v in simple.items() if v)
            if used:
                raise PolicyError(
                    f"HERETTO_POLICY_FILE cannot be combined with {', '.join(used)}"
                )
            config = config_from_file(
                str(Path(settings.heretto_policy_file).expanduser())
            )
        else:
            config = config_from_env(**simple)
    if desktop_access == "read" and config.access == "write":
        config = config.model_copy(update={"access": "read"})
    if settings.heretto_suggest_only:
        config = config.model_copy(update={"suggest_only": True})
    return config


def narrowing_config(settings: Settings) -> Optional[PolicyConfig]:
    """Under a profile, the policy the user's own access settings give, which
    narrows the profile's (None if they give none). They limit only what they
    name: without HERETTO_ACCESS, access isn't lowered; read limits alone limit
    changes to the same places (whatever the profile allows there)."""
    if settings.profile is None:
        return None
    given = {
        key: getattr(settings, f"heretto_{key}")
        for key in (
            "access",
            "read_paths",
            "read_branches",
            "write_paths",
            "write_branches",
            "deny_operations",
        )
    }
    if not any(given.values()):
        return None
    reads = [{"path": p} for p in _names(given["read_paths"])] + [
        {"branch": b} for b in _names(given["read_branches"])
    ]
    writes = write_targets(
        _names(given["write_paths"]), _names(given["write_branches"])
    )
    if reads:
        default = "none"
    elif writes:
        default = "read"
    else:
        default = "write"
    read_level = "read" if writes else "write"
    try:
        return PolicyConfig(
            version=1,
            access=(given["access"] or "write").strip().lower(),
            default_access=default,
            operations={"deny": sorted(_names(given["deny_operations"]))},
            scope=[{**t, "access": read_level} for t in reads]
            + [{**t, "access": "write"} for t in writes],
        )
    except ValidationError as e:
        raise PolicyError(f"Invalid HERETTO_* policy settings: {e}") from None
