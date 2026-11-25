"""Configuration for Heretto CCMS MCP Server."""

import os
import re
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from pydantic import SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .policy import PolicyConfig, PolicyError, config_from_env, config_from_file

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
    heretto_account: str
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

    # Agent identity and local state (journal, audit log), needed for writes
    heretto_agent_id: Optional[str] = None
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

        token = load_token(settings.base_url, settings.heretto_account)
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
        return Settings(_env_file=_env_file())
    except ValidationError as e:
        # pydantic's own message repeats each input, which may be a secret.
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'settings'}: {err['msg']}"
            for err in e.errors()
        )
        raise ConfigError(f"Invalid settings: {problems}") from None


_SIMPLE_POLICY = (
    "access",
    "read_paths",
    "read_branches",
    "write_paths",
    "write_branches",
    "deny_operations",
    "when_locked",
    "protect_status",
)


def policy_config(settings: Settings) -> PolicyConfig:
    """The safety policy configuration from a policy file or HERETTO_* variables."""
    simple = {key: getattr(settings, f"heretto_{key}") for key in _SIMPLE_POLICY}
    # Set but empty usually means a launcher substituted an unset variable;
    # treating it as "no limit" would fail open.
    for key, value in {**simple, "policy_file": settings.heretto_policy_file}.items():
        if value is not None and not value.replace(",", "").strip():
            raise PolicyError(f"HERETTO_{key.upper()} is set but empty")
    if settings.heretto_policy_file:
        used = sorted(f"HERETTO_{k.upper()}" for k, v in simple.items() if v)
        if used:
            raise PolicyError(
                f"HERETTO_POLICY_FILE cannot be combined with {', '.join(used)}"
            )
        return config_from_file(str(Path(settings.heretto_policy_file).expanduser()))
    return config_from_env(**simple)
