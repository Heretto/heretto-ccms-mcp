"""Backing off: repeat only what's safe, and stop when nothing is getting through."""

import httpx
import pytest

from heretto_ccms_mcp import backoff as bo
from heretto_ccms_mcp import server
from heretto_ccms_mcp.backoff import (
    REPEATABLE,
    AsyncBackoffClient,
    Backoff,
    BackoffClient,
    Paused,
)
from heretto_ccms_mcp.client import HerettoCCMSClient

URL = "https://example.test/x"


class Scene:
    """A fake server and clock: each call takes the next outcome."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0
        self.now = 100.0
        self.waits = []
        self.backoff = Backoff(clock=lambda: self.now, jitter=lambda: 1.0)

    def handler(self, request):
        self.calls += 1
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, type):
            raise outcome("no", request=request)
        return (
            outcome if isinstance(outcome, httpx.Response) else httpx.Response(outcome)
        )

    async def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds

    def client(self):
        return AsyncBackoffClient(
            transport=httpx.MockTransport(self.handler),
            backoff=self.backoff,
            sleep=self.sleep,
        )


async def test_a_read_survives_a_short_connection_loss():
    scene = Scene(httpx.ConnectError, httpx.ConnectError, 200)
    async with scene.client() as http:
        assert (await http.get(URL)).status_code == 200
    assert scene.calls == 3
    assert scene.waits == [0.5, 1.0]


async def test_a_read_gives_up_after_its_attempts_with_the_real_error():
    scene = Scene(httpx.ConnectError)
    async with scene.client() as http:
        with pytest.raises(httpx.ConnectError):
            await http.get(URL)
    assert scene.calls == bo.ATTEMPTS
    assert scene.waits == [0.5, 1.0, 2.0]


@pytest.mark.parametrize("status", [502, 503, 504, 429])
async def test_a_read_repeats_when_the_server_is_struggling(status):
    scene = Scene(status, 200)
    async with scene.client() as http:
        assert (await http.get(URL)).status_code == 200
    assert scene.calls == 2


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 423, 500])
async def test_answers_that_wont_change_arent_repeated(status):
    scene = Scene(status)
    async with scene.client() as http:
        assert (await http.get(URL)).status_code == status
    assert scene.calls == 1


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ConnectTimeout])
async def test_a_write_repeats_when_it_never_left(error):
    scene = Scene(error, 201)
    async with scene.client() as http:
        assert (await http.post(URL, content=b"x")).status_code == 201
    assert scene.calls == 2


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.ReadError])
async def test_a_write_that_may_have_landed_is_never_repeated(error):
    scene = Scene(error, 201)
    async with scene.client() as http:
        with pytest.raises(error):
            await http.post(URL, content=b"x")
    assert scene.calls == 1


@pytest.mark.parametrize("status", [502, 503, 504])
async def test_a_write_the_gateway_failed_is_never_repeated(status):
    scene = Scene(status, 201)
    async with scene.client() as http:
        assert (await http.put(URL, content=b"x")).status_code == status
    assert scene.calls == 1


async def test_a_refused_write_waits_and_repeats():
    scene = Scene(httpx.Response(429, headers={"Retry-After": "7"}), 201)
    async with scene.client() as http:
        assert (await http.post(URL, content=b"x")).status_code == 201
    assert scene.waits == [7.0]


async def test_a_search_marked_repeatable_repeats_though_its_a_post():
    scene = Scene(httpx.ReadTimeout, 200)
    async with scene.client() as http:
        response = await http.post(URL, extensions={REPEATABLE: True})
    assert response.status_code == 200


async def test_retry_after_holds_every_other_call_too():
    scene = Scene(httpx.Response(429, headers={"Retry-After": "7"}), 200)
    async with scene.client() as http:
        scene.backoff.held_until = scene.now + 3
        await http.get(URL)
    assert scene.waits[0] == 3


async def test_a_wait_longer_than_the_limit_is_left_to_the_caller():
    scene = Scene(httpx.Response(429, headers={"Retry-After": "3600"}))
    async with scene.client() as http:
        assert (await http.get(URL)).status_code == 429
    assert scene.calls == 1
    assert scene.backoff.held_until == scene.now + bo.MAX_WAIT_SECONDS


async def test_an_unreadable_retry_after_falls_back_to_our_own_wait():
    scene = Scene(httpx.Response(503, headers={"Retry-After": "soon"}), 200)
    async with scene.client() as http:
        await http.get(URL)
    assert scene.waits == [0.5]


async def test_the_overall_budget_ends_the_tries():
    scene = Scene(httpx.Response(503, headers={"Retry-After": "30"}))
    async with scene.client() as http:
        assert (await http.get(URL)).status_code == 503
    assert sum(scene.waits) <= bo.BUDGET_SECONDS


async def test_a_lost_connection_pauses_all_calls_at_once():
    scene = Scene(httpx.ConnectError)
    async with scene.client() as http:
        for _ in range(2):
            with pytest.raises(httpx.ConnectError):
                await http.get(URL)
        assert scene.calls == bo.TRIP_AFTER
        for _ in range(1000):
            with pytest.raises(Paused):
                await http.get(URL)
    assert scene.calls == bo.TRIP_AFTER  # the 1,000 calls sent nothing


async def test_one_call_tests_the_connection_after_the_pause_and_it_recovers():
    scene = Scene(httpx.ConnectError)
    async with scene.client() as http:
        for _ in range(2):
            with pytest.raises(httpx.ConnectError):
                await http.get(URL)
        scene.now += bo.COOLDOWN_SECONDS
        scene.outcomes = [200]
        assert (await http.get(URL)).status_code == 200
        assert (await http.get(URL)).status_code == 200
    assert scene.calls == bo.TRIP_AFTER + 2
    assert scene.backoff.failures == 0
    assert scene.backoff.cooldown == bo.COOLDOWN_SECONDS


async def test_only_one_call_at_a_time_tests_the_connection():
    scene = Scene(httpx.ConnectError)
    async with scene.client() as http:
        for _ in range(2):
            with pytest.raises(httpx.ConnectError):
                await http.get(URL)
        scene.now += bo.COOLDOWN_SECONDS
        request = http.build_request("GET", URL)
        scene.backoff.admit(request)
        with pytest.raises(Paused):
            scene.backoff.admit(request)


async def test_each_failed_test_of_the_connection_waits_longer():
    scene = Scene(httpx.ConnectError)
    gaps = []
    async with scene.client() as http:
        for _ in range(2):
            with pytest.raises(httpx.ConnectError):
                await http.get(URL)
        for _ in range(6):
            gaps.append(scene.backoff.paused_until - scene.now)
            scene.now = scene.backoff.paused_until
            with pytest.raises(httpx.ConnectError):
                await http.get(URL)
    assert gaps == [5, 10, 20, 40, 60, 60]


async def test_a_server_that_keeps_failing_pauses_calls_too():
    scene = Scene(503)
    async with scene.client() as http:
        await http.get(URL)
        assert (await http.get(URL)).status_code == 503
        with pytest.raises(Paused):
            await http.get(URL)


async def test_an_outage_sends_few_calls_however_hard_a_loop_tries():
    """About 88,000 failed attempts in 12 minutes is what this is here to stop."""
    scene = Scene(httpx.ConnectError)
    async with scene.client() as http:
        end = scene.now + 12 * 60
        while scene.now < end:
            try:
                await http.get(URL)
            except httpx.TransportError:
                pass
            scene.now += 0.1
    assert scene.calls < 25


def test_the_blocking_client_backs_off_the_same_way():
    scene = Scene(httpx.ConnectError, 200)
    with BackoffClient(
        transport=httpx.MockTransport(scene.handler),
        backoff=scene.backoff,
        sleep=scene.waits.append,
    ) as http:
        assert http.get(URL).status_code == 200
    assert scene.waits == [0.5]


def test_the_blocking_client_stops_too():
    scene = Scene(httpx.ConnectError)
    with BackoffClient(
        transport=httpx.MockTransport(scene.handler),
        backoff=scene.backoff,
        sleep=scene.waits.append,
    ) as http:
        for _ in range(3):
            with pytest.raises(httpx.TransportError):
                http.get(URL)
    assert scene.calls == bo.TRIP_AFTER


async def test_the_client_marks_reads_repeatable_and_writes_not(settings, policy):
    seen = {}

    def handler(request):
        seen[request.method] = request.extensions[bo.REPEATABLE]
        return httpx.Response(200, text="<search/>")

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = HerettoCCMSClient(settings, http_client=http, policy=policy)
    read = policy.check("get_document_content", None)
    write = policy.check("update_document_content", None)
    await client._request(read, "GET", settings.api_url)
    await client._request(write, "PUT", settings.api_url, data=b"x")
    await http.aclose()
    assert seen == {"GET": True, "PUT": False}


async def test_the_real_client_backs_off_by_default(settings):
    client = HerettoCCMSClient(settings)
    assert isinstance(client._http, AsyncBackoffClient)
    await client.aclose()


def test_the_agent_is_told_to_wait():
    request = httpx.Request("GET", URL)
    message = str(server._for_agent(Paused(20, request)))
    assert "paused for about 20 seconds" in message
    assert "example.test" not in message
