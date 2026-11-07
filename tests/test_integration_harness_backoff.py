"""The live suites stop when the connection does."""

import httpx

from tests.integration.harness import ConnectionWatch, lost_connection


def test_a_connection_failure_is_recognised_through_what_it_caused():
    try:
        try:
            raise httpx.ConnectError("no")
        except httpx.ConnectError as error:
            raise RuntimeError("Could not start") from error
    except RuntimeError as wrapped:
        assert lost_connection(wrapped)


def test_browser_and_agent_wordings_count():
    assert lost_connection(Exception("Page.goto: net::ERR_TIMED_OUT at https://x"))
    assert lost_connection(RuntimeError("Could not reach Heretto (ConnectError)"))


def test_an_ordinary_failure_doesnt_count():
    assert not lost_connection(AssertionError("wrong title"))
    assert not lost_connection(None)


def test_the_run_stops_after_three_in_a_row():
    watch = ConnectionWatch()
    lost = httpx.ConnectError("no")
    assert not watch.saw(False, lost)
    assert not watch.saw(False, lost)
    assert watch.saw(False, lost)


def test_a_pass_or_a_real_failure_doesnt_add_to_the_count():
    watch = ConnectionWatch()
    lost = httpx.ConnectError("no")
    watch.saw(False, lost)
    watch.saw(False, AssertionError("wrong title"))
    watch.saw(True, None)
    assert not watch.saw(False, lost)
