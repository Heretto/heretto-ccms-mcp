"""Classifying Heretto lock responses."""

import pytest

from heretto_ccms_mcp.locks import LockKind, classify


def test_no_lock():
    assert classify(None).kind == LockKind.NONE
    assert classify({"_tag": "lock"}).kind == LockKind.NONE


def test_exclusive_lock():
    lock = classify(
        {"locking-user": "jane@acme.com", "token": "acme-checked-out-lock#8b3d49cc"}
    )
    assert lock.kind == LockKind.EXCLUSIVE
    assert lock.holder == "jane@acme.com"


@pytest.mark.parametrize(
    "lock",
    [
        {"locking-user": "SYSTEM", "token": "acme-collaborative-lock#ed2c"},
        {"locking-user": "SYSTEM", "token": "acme-collaborative-lock#1"},
        {"locking-user": "SYSTEM", "token": "something-else#1"},
    ],
)
def test_collaborative_lock(lock):
    assert classify(lock).kind == LockKind.COLLABORATIVE


def test_unrecognised_token_is_unknown_not_unlocked():
    lock = classify({"locking-user": "bob@acme.com", "token": "new-kind-of-lock#1"})
    assert lock.kind == LockKind.UNKNOWN
    assert lock.holder == "bob@acme.com"


def test_lock_without_token_is_unknown():
    assert classify({"locking-user": "bob@acme.com"}).kind == LockKind.UNKNOWN
