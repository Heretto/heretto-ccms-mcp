"""After Heretto refuses the credentials once, the server stops trying.

Heretto locks an account for 30 minutes after 5 failed sign-ins, even for a
correct token afterwards. An agent calling tools with a stale token would
otherwise lock the writer out of Heretto entirely (found 2026-11-24, when
stale tokens in other sessions locked the test account).
"""

import asyncio
import os
import stat
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from heretto_ccms_mcp import refusals, state
from heretto_ccms_mcp.client import IN_FLIGHT, CredentialsRefused, HerettoCCMSClient
from heretto_ccms_mcp.policy import Access, Policy


def client_answering(settings, status):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(status, text="<branches/>")

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return (
        HerettoCCMSClient(
            settings, http_client=http, policy=Policy(Access.READ, Access.READ)
        ),
        calls,
    )


async def test_one_refusal_stops_every_later_request(settings):
    client, calls = client_answering(settings, 401)
    with pytest.raises(CredentialsRefused, match="5 failed sign-ins"):
        await client.get_branches()
    assert len(calls) == 1
    with pytest.raises(CredentialsRefused):
        await client.get_branches()
    with pytest.raises(CredentialsRefused):
        await client.get_document_info("a1b2c3d4-e5f6-7890-abcd-ef1234567890")
    with pytest.raises(CredentialsRefused):
        await client.check_version()
    assert len(calls) == 1  # nothing more reached Heretto


async def test_the_message_says_how_to_recover(settings):
    client, _ = client_answering(settings, 401)
    with pytest.raises(CredentialsRefused) as e:
        await client.get_branches()
    message = str(e.value)
    assert "token" in message and "restart" in message.lower()
    assert settings.api_token not in message


async def test_other_errors_dont_stop_the_client(settings):
    client, calls = client_answering(settings, 404)
    for _ in range(2):
        with pytest.raises(httpx.HTTPStatusError):
            await client.get_branches()
    assert len(calls) == 2


def slow_client(settings, statuses):
    """A client whose Heretto answers slowly, with ``statuses`` in turn (the
    last repeats)."""
    calls = []

    async def handler(request):
        calls.append(request.url.path)
        status = statuses[min(len(calls), len(statuses)) - 1]
        await asyncio.sleep(0.05)  # network latency
        return httpx.Response(status, text="<branches/>")

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = HerettoCCMSClient(
        settings, http_client=http, policy=Policy(Access.READ, Access.READ)
    )
    return client, calls


async def test_parallel_calls_with_a_stale_token_send_it_once(settings):
    """Security review M1: tool calls run concurrently, and each one used to
    send the refused token before the first refusal came back (6 calls, 6
    refusals: the account locked)."""
    client, calls = slow_client(settings, [401])
    results = await asyncio.gather(
        *[client.get_branches() for _ in range(6)], return_exceptions=True
    )
    assert all(isinstance(r, CredentialsRefused) for r in results)
    assert len(calls) == 1


async def test_a_token_revoked_mid_session_costs_at_most_two_refusals(settings):
    client, calls = slow_client(settings, [200, 401])
    await client.get_branches()
    results = await asyncio.gather(
        *[client.get_branches() for _ in range(6)], return_exceptions=True
    )
    assert all(isinstance(r, CredentialsRefused) for r in results)
    assert len(calls) - 1 <= IN_FLIGHT == 2


async def test_calls_run_in_parallel_once_signed_in(settings):
    client, calls = slow_client(settings, [200])
    await client.get_branches()
    started = asyncio.get_running_loop().time()
    await asyncio.gather(*[client.get_branches() for _ in range(4)])
    # Two at a time: about two round trips, not four.
    assert asyncio.get_running_loop().time() - started < 0.18
    assert len(calls) == 5


async def test_another_process_signing_in_is_waited_for(settings):
    """Across processes, the sign-in lock covers checking the remembered
    refusals, the first request and recording a refusal: a second process
    starting with the same stale token sends nothing."""
    client, calls = slow_client(settings, [401])
    lock_path = refusals._path(settings.heretto_state_dir).with_name(
        refusals.SIGN_IN_LOCK
    )
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    other = open(lock_path, "a+")
    assert state._try_lock(other)  # the other process is signing in
    try:
        call = asyncio.create_task(client.get_branches())
        await asyncio.sleep(0.2)
        assert not call.done() and calls == []
        # Heretto refused the other process, which remembers it and lets go.
        refusals.record(settings.heretto_state_dir, client._sign_in())
    finally:
        state._unlock(other)
        other.close()
    with pytest.raises(CredentialsRefused, match="less than 40 minutes ago"):
        await call
    assert calls == []


def test_concurrent_records_keep_every_refusal(settings):
    """Security review L2: writers shared one temporary file name and
    replaced each other's updates."""
    entries = [f"entry-{n}" for n in range(16)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(
            pool.map(lambda e: refusals.record(settings.heretto_state_dir, e), entries)
        )
    for entry in entries:
        assert refusals.refused(settings.heretto_state_dir, entry)
    path = refusals._path(settings.heretto_state_dir)
    assert [p.name for p in path.parent.glob("*.tmp")] == []
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
