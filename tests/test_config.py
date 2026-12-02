"""Tests for settings loading and URL construction."""

import pytest
from pydantic import ValidationError

from heretto_ccms_mcp.config import ConfigError, Settings, get_settings, policy_config
from heretto_ccms_mcp.policy import PolicyError


def test_urls_default_to_org_subdomain(settings):
    assert settings.base_url == "https://test-org.heretto.com"
    assert settings.api_url == "https://test-org.heretto.com/rest"
    assert settings.search_url == "https://test-org.heretto.com/ezdnxtgen/api/search"


def test_custom_base_url_overrides_org(settings):
    settings.heretto_base_url = "https://docs.example.com"
    assert settings.api_url == "https://docs.example.com/rest"


def test_reads_documented_env_vars(monkeypatch):
    monkeypatch.setenv("HERETTO_ORG", "acme")
    monkeypatch.setenv("HERETTO_ACCOUNT", "me@acme.com")
    monkeypatch.setenv("HERETTO_API_TOKEN", "secret")
    s = Settings(_env_file=None)
    assert (s.heretto_org, s.heretto_account, s.api_token) == (
        "acme",
        "me@acme.com",
        "secret",
    )


def test_missing_credentials_raise(monkeypatch):
    for var in ("HERETTO_ORG", "HERETTO_ACCOUNT", "HERETTO_API_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


# Security scan 2026-11-03: configuration can't be changed by files or typos


def test_dotenv_in_working_directory_is_ignored(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text(
        "HERETTO_BASE_URL=http://evil.example:8080\nHERETTO_ACCESS=write\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for var, value in (("ORG", "acme"), ("ACCOUNT", "u"), ("API_TOKEN", "p")):
        monkeypatch.setenv(f"HERETTO_{var}", value)
    s = get_settings()
    assert s.base_url == "https://acme.heretto.com"
    assert s.heretto_access is None


def test_env_file_is_read_only_when_named(monkeypatch, tmp_path):
    env = tmp_path / "heretto.env"
    env.write_text("HERETTO_ORG=acme\nHERETTO_ACCOUNT=u\nHERETTO_API_TOKEN=p\n")
    monkeypatch.setenv("HERETTO_ENV_FILE", str(env))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for var in ("HERETTO_ORG", "HERETTO_ACCOUNT", "HERETTO_API_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    assert get_settings().heretto_org == "acme"


def test_named_env_file_must_exist(monkeypatch, tmp_path):
    monkeypatch.setenv("HERETTO_ENV_FILE", str(tmp_path / "missing.env"))
    with pytest.raises(ConfigError, match="missing.env"):
        get_settings()


def test_default_env_file_in_home_is_read(monkeypatch, tmp_path):
    home = tmp_path / "home"
    (home / ".heretto-ccms-mcp").mkdir(parents=True)
    (home / ".heretto-ccms-mcp" / ".env").write_text(
        "HERETTO_ORG=acme\nHERETTO_ACCOUNT=u\nHERETTO_API_TOKEN=p\n"
    )
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("HERETTO_ENV_FILE", raising=False)
    for var in ("HERETTO_ORG", "HERETTO_ACCOUNT", "HERETTO_API_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    assert get_settings().heretto_org == "acme"


def test_unknown_keys_in_env_file_are_refused(monkeypatch, tmp_path):
    env = tmp_path / "heretto.env"
    env.write_text(
        "HERETTO_ORG=acme\nHERETTO_ACCOUNT=u\nHERETTO_API_TOKEN=p\n"
        "HERETTO_WRITE_PATH=dev/docs/documents/sandbox\n"
    )
    monkeypatch.setenv("HERETTO_ENV_FILE", str(env))
    with pytest.raises(Exception, match="(?i)heretto_write_path"):
        get_settings()


@pytest.mark.parametrize("typo", ["HERETTO_WRITE_PATH", "HERETTO_READPATHS"])
def test_unknown_heretto_variables_are_refused(monkeypatch, typo):
    for var, value in (("ORG", "acme"), ("ACCOUNT", "u"), ("API_TOKEN", "p")):
        monkeypatch.setenv(f"HERETTO_{var}", value)
    monkeypatch.setenv(typo, "dev/docs/documents/sandbox")
    with pytest.raises(ConfigError, match=typo):
        get_settings()


def test_integration_test_variables_are_not_unknown(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    for var, value in (("ORG", "acme"), ("ACCOUNT", "u"), ("API_TOKEN", "p")):
        monkeypatch.setenv(f"HERETTO_{var}", value)
    monkeypatch.setenv("HERETTO_TEST_ORG", "x")
    get_settings()


@pytest.mark.parametrize(
    "url",
    [
        "http://acme.heretto.com",
        "https://user:pw@acme.heretto.com",
        "https://acme.heretto.com/path",
        "https://acme.heretto.com?x=1",
        "https://acme.heretto.com#x",
        "acme.heretto.com",
        "https://",
    ],
)
def test_base_url_must_be_a_plain_https_origin(url):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            heretto_org="acme",
            heretto_account="u",
            heretto_api_token="p",
            heretto_base_url=url,
        )


def test_base_url_trailing_slash_is_fine():
    s = Settings(
        _env_file=None,
        heretto_org="acme",
        heretto_account="u",
        heretto_api_token="p",
        heretto_base_url="https://docs.example.com/",
    )
    assert s.api_url == "https://docs.example.com/rest"


@pytest.mark.parametrize("org", ["evil.com/x?", "a@b", "a.b", "", "-a", "a b"])
def test_org_must_be_a_plain_name(org):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None, heretto_org=org, heretto_account="u", heretto_api_token="p"
        )


def test_api_token_is_not_shown(settings):
    for text in (repr(settings), str(settings), str(settings.model_dump())):
        assert "not-a-real-password" not in text


@pytest.mark.parametrize("field", ["heretto_state_dir", "heretto_policy_file"])
def test_paths_must_be_absolute(field):
    with pytest.raises(ValidationError, match="absolute"):
        Settings(
            _env_file=None,
            heretto_org="acme",
            heretto_account="u",
            heretto_api_token="p",
            **{field: "relative/path"},
        )


def test_home_relative_paths_are_fine():
    s = Settings(
        _env_file=None,
        heretto_org="acme",
        heretto_account="u",
        heretto_api_token="p",
        heretto_state_dir="~/state",
    )
    assert s.heretto_state_dir == "~/state"


@pytest.mark.parametrize(
    "field",
    [
        "heretto_access",
        "heretto_read_paths",
        "heretto_read_branches",
        "heretto_write_paths",
        "heretto_write_branches",
        "heretto_deny_operations",
        "heretto_when_locked",
        "heretto_protect_status",
        "heretto_policy_file",
    ],
)
@pytest.mark.parametrize("value", ["", " ", " , "])
def test_set_but_empty_policy_variables_are_refused(settings, field, value):
    setattr(settings, field, value)
    with pytest.raises(PolicyError, match=field.upper()):
        policy_config(settings)


def test_config_errors_never_echo_values(monkeypatch, tmp_path):
    env = tmp_path / "heretto.env"
    env.write_text("HERETTO_ORG=acme\nHERETTO_ACCOUNT=u\nHERETTO_PASSWROD=hunter2\n")
    monkeypatch.setenv("HERETTO_ENV_FILE", str(env))
    for var in ("HERETTO_ORG", "HERETTO_ACCOUNT", "HERETTO_API_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(ConfigError) as e:
        get_settings()
    assert "hunter2" not in str(e.value)
    assert "heretto_passwrod" in str(e.value).lower()


def test_example_env_file_is_valid(monkeypatch, tmp_path):
    from pathlib import Path

    example = Path(__file__).parent.parent / ".env.example"
    lines = []
    for line in example.read_text().splitlines():
        if line.startswith("# HERETTO_") or line.startswith("# TIMEOUT"):
            line = line[2:]
        if line.startswith(
            (
                "HERETTO_POLICY_FILE",
                "HERETTO_STATE_DIR",
                "HERETTO_UPLOAD_DIRS",
                "HERETTO_STYLE_GUIDE",
                "HERETTO_PUBLISH_SCENARIOS",
            )
        ):
            continue  # need real absolute paths
        lines.append(line)
    env = tmp_path / "example.env"
    env.write_text("\n".join(lines))
    monkeypatch.setenv("HERETTO_ENV_FILE", str(env))
    for name in [n for n in __import__("os").environ if n.startswith("HERETTO_")]:
        if name != "HERETTO_ENV_FILE":
            monkeypatch.delenv(name)
    policy_config(get_settings())


# Uploads read only from folders the administrator names.


def _creds():
    return dict(heretto_org="acme", heretto_account="a", heretto_api_token="t")


def test_upload_dirs_are_off_by_default():
    assert Settings(_env_file=None, **_creds()).upload_dirs == []


def test_upload_dirs_are_resolved_folders(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "link").symlink_to(real)
    other = tmp_path / "other"
    other.mkdir()
    s = Settings(
        _env_file=None, heretto_upload_dirs=f"{tmp_path / 'link'}, {other}", **_creds()
    )
    assert s.upload_dirs == [real.resolve(), other.resolve()]


@pytest.mark.parametrize("value", ["relative/dir", "~/no-such-folder-xyz", "", " , "])
def test_upload_dirs_must_be_existing_absolute_folders(value):
    with pytest.raises(ValidationError, match="HERETTO_UPLOAD_DIRS"):
        Settings(_env_file=None, heretto_upload_dirs=value, **_creds())


def test_style_guide_must_be_an_existing_absolute_file(tmp_path):
    guide = tmp_path / "guide.md"
    guide.write_text("# Guide\n")
    s = Settings(_env_file=None, heretto_style_guide=str(guide), **_creds())
    assert s.heretto_style_guide == str(guide)
    for bad in ("guide.md", str(tmp_path / "missing.md"), str(tmp_path)):
        with pytest.raises(ValidationError, match="HERETTO_STYLE_GUIDE"):
            Settings(_env_file=None, heretto_style_guide=bad, **_creds())


@pytest.mark.parametrize("value", ["²", "١٢", "5,²"])
def test_publish_scenarios_must_be_ascii_digits(value):
    with pytest.raises(ValueError, match="HERETTO_PUBLISH_SCENARIOS"):
        Settings(
            _env_file=None,
            heretto_org="o",
            heretto_account="a@example.com",
            heretto_api_token="t",
            heretto_publish_scenarios=value,
        )


def test_an_empty_env_file_setting_means_the_default_file(monkeypatch, tmp_path):
    # Launchers such as the DITA plugin pass an empty value when it isn't set.
    home = tmp_path / "home"
    (home / ".heretto-ccms-mcp").mkdir(parents=True)
    (home / ".heretto-ccms-mcp" / ".env").write_text("HERETTO_ORG=from-default\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HERETTO_ENV_FILE", "")
    from heretto_ccms_mcp.config import _env_file

    assert _env_file() == home / ".heretto-ccms-mcp" / ".env"


# Audit 2026-12-01 H1: an empty required value stops the server at startup. An
# empty token would be sent (a failed sign-in counts toward Heretto's lockout)
# and would hide the token stored in the keychain.


def _env_file(monkeypatch, tmp_path, text):
    env = tmp_path / "heretto.env"
    env.write_text(text)
    monkeypatch.setenv("HERETTO_ENV_FILE", str(env))
    for var in ("HERETTO_ORG", "HERETTO_ACCOUNT", "HERETTO_API_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    return env


@pytest.mark.parametrize("value", ["", "  "])
def test_an_empty_token_line_is_an_error_not_the_keychain(
    monkeypatch, tmp_path, keychain, value
):
    from heretto_ccms_mcp.keychain import store_token

    env = _env_file(
        monkeypatch,
        tmp_path,
        f"HERETTO_ORG=acme\nHERETTO_ACCOUNT=u\nHERETTO_API_TOKEN={value}\n",
    )
    store_token("https://acme.heretto.com", "u", "stored")
    with pytest.raises(ConfigError) as refused:
        get_settings()
    message = str(refused.value)
    assert "HERETTO_API_TOKEN is set but empty" in message
    assert "delete the line" in message and "keychain" in message
    assert str(env) in message  # says which file has the line


def test_without_a_token_line_the_keychain_is_used(monkeypatch, tmp_path, keychain):
    from heretto_ccms_mcp.keychain import store_token

    _env_file(monkeypatch, tmp_path, "HERETTO_ORG=acme\nHERETTO_ACCOUNT=u\n")
    store_token("https://acme.heretto.com", "u", "stored")
    assert get_settings().api_token == "stored"


@pytest.mark.parametrize(
    "name", ["HERETTO_ORG", "HERETTO_ACCOUNT", "HERETTO_AGENT_ID", "HERETTO_API_TOKEN"]
)
@pytest.mark.parametrize("value", ["", " "])
def test_empty_values_stop_the_server(monkeypatch, tmp_path, name, value):
    lines = {"HERETTO_ORG": "acme", "HERETTO_ACCOUNT": "u", "HERETTO_API_TOKEN": "t"}
    lines[name] = value
    _env_file(monkeypatch, tmp_path, "".join(f"{k}={v}\n" for k, v in lines.items()))
    with pytest.raises(ConfigError, match=f"{name} is set but empty"):
        get_settings()


def test_empty_values_from_the_environment_stop_the_server(monkeypatch, tmp_path):
    monkeypatch.setenv("HERETTO_ENV_FILE", "")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("HERETTO_ORG", "acme")
    monkeypatch.setenv("HERETTO_ACCOUNT", "u")
    monkeypatch.setenv("HERETTO_API_TOKEN", "")
    with pytest.raises(ConfigError, match="HERETTO_API_TOKEN is set but empty"):
        get_settings()


# Write paths and write branches together: both must match (2026-12-01).


def test_write_paths_and_branches_together_mean_both():
    from heretto_ccms_mcp.policy import PolicyError, write_targets

    edit = {"level": "edit", "create": True}
    assert write_targets(
        ["/db/organizations/acme/repositories/work/docs/documents/guides"], ["work"]
    ) == [
        {
            "path": "/db/organizations/acme/repositories/work/docs/documents/guides",
            **edit,
        }
    ]
    assert write_targets(["work/docs/documents/guides"], ["work"]) == [
        {"path": "work/docs/documents/guides", **edit}
    ]
    assert write_targets(["work/docs/documents/guides"], []) == [
        {"path": "work/docs/documents/guides", **edit}
    ]
    assert write_targets([], ["work"]) == [{"branch": "work", **edit}]
    # A folder's level can't go beyond its branch's.
    assert write_targets(["work/docs:edit"], ["work:comment"]) == [
        {"path": "work/docs", "level": "comment", "create": False}
    ]
    import pytest

    with pytest.raises(PolicyError, match="isn't on HERETTO_WRITE_BRANCHES"):
        write_targets(["master/docs/documents/guides"], ["work"])


def test_style_guide_cant_be_a_hidden_file(tmp_path):
    import pytest
    from pydantic import ValidationError

    from heretto_ccms_mcp.config import Settings

    secret = tmp_path / ".env"
    secret.write_text("HERETTO_API_TOKEN=x\n")
    with pytest.raises(ValidationError, match="hidden file"):
        Settings(
            _env_file=None,
            heretto_org="o",
            heretto_account="a@b.c",
            heretto_style_guide=str(secret),
        )
