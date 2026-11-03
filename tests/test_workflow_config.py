"""Workflow settings: locking behaviour, work types, metadata rules."""

import pytest

from heretto_ccms_mcp.policy import PolicyConfig, PolicyError, config_from_env
from heretto_ccms_mcp.workflow import (
    DEFAULT_ALLOWED_METADATA,
    LockSettings,
    build_workflow_settings,
)


def settings_for(**config):
    return build_workflow_settings(PolicyConfig(version=1, **config))


def test_defaults():
    s = settings_for()
    assert s.locking == LockSettings(
        hold="change", when_locked="skip", when_collaborative="skip", wait_timeout=600
    )
    assert s.allowed_metadata == {
        k: frozenset(v) for k, v in DEFAULT_ALLOWED_METADATA.items()
    }
    assert s.protected == {}
    assert s.lock_settings(None) == s.locking


def test_locking_and_work_types():
    s = settings_for(
        locking={"when_locked": "ask", "wait_timeout": 30},
        work_types={
            "bulk-metadata": {
                "description": "Batch metadata fixes",
                "locking": {"when_locked": "wait", "hold": "work"},
            }
        },
    )
    assert s.locking.when_locked == "ask"
    bulk = s.lock_settings("bulk-metadata")
    assert (bulk.when_locked, bulk.hold, bulk.wait_timeout) == ("wait", "work", 30)
    assert s.work_types == {"bulk-metadata": "Batch metadata fixes"}


def test_unknown_work_type_is_an_error():
    with pytest.raises(PolicyError, match="Unknown work type 'nope'"):
        settings_for().lock_settings("nope")


def test_metadata_allowed_overrides_and_wildcard():
    s = settings_for(
        metadata={"allowed": {"status": ["wip", "done"], "audience": ["admin"]}}
    )
    assert s.allowed_metadata["status"] == frozenset({"wip", "done"})
    assert s.allowed_metadata["audience"] == frozenset({"admin"})

    s = settings_for(metadata={"allowed": {"status": ["*"]}})
    assert "status" not in s.allowed_metadata


def test_protect():
    s = settings_for(protect={"status": ["approved", "published"]})
    assert s.protected == {"status": frozenset({"approved", "published"})}


@pytest.mark.parametrize(
    "config",
    [
        {"locking": {"when_locked": "break"}},
        {"locking": {"hold": "forever"}},
        {"locking": {"wait_timeout": 0}},
        {"locking": {"surprise": 1}},
        {"work_types": {"x": {"locking": {"when_locked": "steal"}}}},
        {"metadata": {"allowed": {"status": []}}},
    ],
)
def test_invalid_settings(config):
    with pytest.raises(Exception):
        build_workflow_settings(PolicyConfig(version=1, **config))


def test_env_settings():
    config = config_from_env(
        access="write", when_locked="wait", protect_status="approved,published"
    )
    s = build_workflow_settings(config)
    assert s.locking.when_locked == "wait"
    assert s.protected == {"status": frozenset({"approved", "published"})}


def test_shipped_example_workflow_settings():
    from heretto_ccms_mcp.policy import config_from_file

    s = build_workflow_settings(config_from_file("examples/policy.toml"))
    assert s.lock_settings("bulk-metadata").when_locked == "wait"
    assert s.protected == {"status": frozenset({"approved", "published"})}
