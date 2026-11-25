"""After Heretto refuses the credentials once, the server stops trying.

Heretto locks an account for 30 minutes after 5 failed sign-ins, even for a
correct token afterwards. An agent calling tools with a stale token would
otherwise lock the writer out of Heretto entirely (found 2026-11-24, when
stale tokens in other sessions locked the test account).
"""

import httpx
import pytest

from heretto_ccms_mcp.client import CredentialsRefused, HerettoCCMSClient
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
