"""The server's state is per person: a hosted server runs requests for
several people at once, each with their own settings, client and work."""

import asyncio
import contextvars

import pytest

from heretto_ccms_mcp import server


def as_person(person, fn, *args):
    """Run fn with `person` as the current one, the way a hosted server
    would for a request."""
    ctx = contextvars.copy_context()

    def run():
        server._person.set(person)
        return fn(*args)

    return ctx.run(run)


def test_locally_there_is_one_person_and_here_is_it():
    assert server._person.get() is server._local
    assert server.here.client is server._local.client


def test_each_person_sees_only_their_own_state():
    ana, ben = server.Person(), server.Person()
    as_person(ana, setattr, server.here, "client", "ana's client")
    as_person(ben, setattr, server.here, "client", "ben's client")

    assert as_person(ana, getattr, server.here, "client") == "ana's client"
    assert as_person(ben, getattr, server.here, "client") == "ben's client"
    assert server._local.client not in ("ana's client", "ben's client")


async def test_concurrent_requests_keep_their_person():
    ana, ben = server.Person(), server.Person()
    ana.client, ben.client = "ana", "ben"
    seen = {}

    async def request(person, name):
        server._person.set(person)  # tasks copy the context: this one only
        await asyncio.sleep(0)  # let the other request run in between
        seen[name] = server.here.client

    await asyncio.gather(request(ana, "ana"), request(ben, "ben"))
    assert seen == {"ana": "ana", "ben": "ben"}
    assert server._person.get() is server._local


def test_here_refuses_names_a_person_doesnt_have():
    with pytest.raises(AttributeError):
        server.here.clinet = "typo"
