"""Backing off when Heretto is struggling or can't be reached.

Every HTTP call goes through one of the clients here. A failed call is repeated
a few times, further apart each time, and only when repeating can't do a write
twice. After several failures in a row all calls stop for a while, so that no
loop anywhere can hammer a server, or a dead connection.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

ATTEMPTS = 4
BASE_SECONDS = 0.5
MAX_WAIT_SECONDS = 30
BUDGET_SECONDS = 60
TRIP_AFTER = 5
COOLDOWN_SECONDS = 5
MAX_COOLDOWN_SECONDS = 60

# The server may be fine: these are what gateways say when it isn't reachable.
UNAVAILABLE = frozenset({502, 503, 504})
RETRY_STATUSES = UNAVAILABLE | {429}
# The server can't have acted on these, so even a write can repeat.
NOT_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
REPEATABLE_METHODS = frozenset({"GET", "HEAD"})
# Set on a request whose method suggests a write, but which only reads.
REPEATABLE = "heretto.repeatable"


class Paused(httpx.TransportError):
    """Calls are stopped for now, after too many failures in a row."""

    def __init__(self, seconds: float, request: httpx.Request):
        super().__init__(f"Paused for {seconds:.0f} seconds", request=request)
        self.seconds = seconds


def retry_after(response: Optional[httpx.Response]) -> Optional[float]:
    """The seconds the server asked us to wait, if it did."""
    value = response.headers.get("retry-after", "") if response is not None else ""
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


def delay(attempt: int, jitter=random.random) -> float:
    """Seconds before try ``attempt`` + 2. Jitter keeps callers from moving in step."""
    return min(BASE_SECONDS * 2**attempt * (0.5 + jitter() / 2), MAX_WAIT_SECONDS)


class Backoff:
    """What one client has seen, and what it should do next. It only decides;
    the clients do the waiting."""

    def __init__(self, clock=time.monotonic, jitter=random.random):
        self.clock = clock
        self.jitter = jitter
        self.failures = 0
        self.cooldown = COOLDOWN_SECONDS
        self.paused_until = 0.0
        self.held_until = 0.0

    def admit(self, request: httpx.Request) -> float:
        """Seconds to wait before sending. Raises Paused while calls are stopped."""
        now = self.clock()
        if now < self.paused_until:
            raise Paused(self.paused_until - now, request)
        if self.failures >= TRIP_AFTER:
            # This call tests the connection. The rest wait for its result.
            self.paused_until = now + self.cooldown
        return max(0.0, self.held_until - now)

    def retry_in(
        self,
        request: httpx.Request,
        attempt: int,
        started: float,
        response: Optional[httpx.Response] = None,
        error: Optional[Exception] = None,
    ) -> Optional[float]:
        """Seconds until the next try, or None to give the caller this result."""
        status = response.status_code if response is not None else None
        if error is not None or status in UNAVAILABLE:
            self.failures += 1
            if self.failures >= TRIP_AFTER:
                logger.warning(f"Heretto isn't responding: pausing {self.cooldown}s")
                self.paused_until = self.clock() + self.cooldown
                self.cooldown = min(self.cooldown * 2, MAX_COOLDOWN_SECONDS)
        else:
            self.failures, self.cooldown = 0, COOLDOWN_SECONDS
            self.paused_until = 0.0
        if error is None and status not in RETRY_STATUSES:
            return None
        hint = retry_after(response)
        now = self.clock()
        if hint is not None:
            self.held_until = max(self.held_until, now + min(hint, MAX_WAIT_SECONDS))
        repeatable = (
            isinstance(error, NOT_SENT)
            or status == 429
            or request.method in REPEATABLE_METHODS
            or request.extensions.get(REPEATABLE, False)
        )
        if not repeatable or self.failures >= TRIP_AFTER or attempt + 1 >= ATTEMPTS:
            return None
        wait = delay(attempt, self.jitter) if hint is None else hint
        if wait > MAX_WAIT_SECONDS or now + wait - started > BUDGET_SECONDS:
            return None
        return wait


class AsyncBackoffClient(httpx.AsyncClient):
    def __init__(self, *args, backoff=None, sleep=asyncio.sleep, **kwargs):
        super().__init__(*args, **kwargs)
        self.backoff = backoff or Backoff()
        self.sleep = sleep

    async def send(self, request, **kwargs):
        started, attempt = self.backoff.clock(), 0
        while True:
            wait = self.backoff.admit(request)
            if wait:
                await self.sleep(wait)
            response = error = None
            try:
                response = await super().send(request, **kwargs)
            except httpx.TransportError as e:
                error = e
            next_try = self.backoff.retry_in(
                request, attempt, started, response, error
            )
            if next_try is None:
                if error:
                    raise error
                return response
            if response is not None:
                await response.aclose()
            await self.sleep(next_try)
            attempt += 1


class BackoffClient(httpx.Client):
    def __init__(self, *args, backoff=None, sleep=time.sleep, **kwargs):
        super().__init__(*args, **kwargs)
        self.backoff = backoff or Backoff()
        self.sleep = sleep

    def send(self, request, **kwargs):
        started, attempt = self.backoff.clock(), 0
        while True:
            wait = self.backoff.admit(request)
            if wait:
                self.sleep(wait)
            response = error = None
            try:
                response = super().send(request, **kwargs)
            except httpx.TransportError as e:
                error = e
            next_try = self.backoff.retry_in(
                request, attempt, started, response, error
            )
            if next_try is None:
                if error:
                    raise error
                return response
            if response is not None:
                response.close()
            self.sleep(next_try)
            attempt += 1
