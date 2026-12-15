"""Security claims the docs make that a mutation scan (2026-12-14) found
untested: loopback-only pages, uploads from outside the upload folders,
publishing job and output limits, the documented limits, reports, and when
review cards are shown live."""

# ruff: noqa: F811  (pytest fixtures shared by import)

import asyncio
import inspect
import os
import socket

import httpx
import pytest

from heretto_ccms_mcp import approvals, editing, settings_app
from heretto_ccms_mcp import client as client_module
from heretto_ccms_mcp import server as server_module
from heretto_ccms_mcp.client import CredentialsRefused, HerettoCCMSClient
from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.policy import Access, Policy, PolicyDenied

from .test_comments import doc  # noqa: F401
from .test_editing import run
from .test_publish import (  # noqa: F401
    JOB,
    JOB_URL,
    MAP,
    OTHER_JOB,
    V2,
    call,
    failed_job_with_log,
    history,
    publishing,
    publishing_turned_on,
    zipped,
)
from .test_reports import FOLDER, turbo  # noqa: F401
from .test_workflow import (  # noqa: F401
    begin,
    ccms,
    clock,
    fake,
    folder,
    make_manager,
    manager,
    state,
)

# The real page, before the suite's no_browser fixture replaces it.
REAL_BROWSER_ASK = approvals.BrowserAsker.ask


# 1. Loopback-only pages


class _Recording(socket.socket):
    """A socket that notes the address it ends up bound to."""

    bound: list = []

    def bind(self, address):
        super().bind(address)
        _Recording.bound.append(self.getsockname()[0])


class _SocketModule:
    """The socket module, with sockets that record where they bind."""

    socket = _Recording

    def __getattr__(self, name):
        return getattr(socket, name)


@pytest.fixture
def bound_addresses(monkeypatch):
    _Recording.bound = []
    monkeypatch.setattr(approvals, "socket", _SocketModule())
    monkeypatch.setattr(settings_app, "socket", _SocketModule())
    return _Recording.bound


async def _browser_page(question="Change it?"):
    """Ask through the real one-time page; returns (task, page url)."""
    pages = []
    asker = approvals.BrowserAsker.__new__(approvals.BrowserAsker)
    asker.opener = lambda url: pages.append(url) or True
    task = asyncio.create_task(REAL_BROWSER_ASK(asker, question, approvals.ANSWERS))
    for _ in range(500):
        if pages:
            break
        await asyncio.sleep(0.01)
    assert pages, "the page never opened"
    return task, pages[0]


async def test_the_approval_page_binds_to_loopback_only(bound_addresses):
    task, url = await _browser_page()
    async with httpx.AsyncClient() as http:
        await http.post(url, data={"answer": approvals.DENY})
    await task
    assert url.startswith("http://127.0.0.1:")
    assert bound_addresses == ["127.0.0.1"]


async def test_the_settings_page_binds_to_loopback_only(bound_addresses, tmp_path):
    app = await settings_app.start(env_file=tmp_path / ".env")
    try:
        assert app.url.startswith("http://127.0.0.1:")
        assert bound_addresses == ["127.0.0.1"]
    finally:
        await app.stop()


async def test_the_approval_page_refuses_an_answer_it_didnt_offer():
    task, url = await _browser_page()
    async with httpx.AsyncClient() as http:
        refused = await http.post(url, data={"answer": "make-it-so"})
        assert refused.status_code == 409
        assert not task.done()
        missing = await http.post(url, data={})
        assert missing.status_code == 409 and not task.done()
        await http.post(url, data={"answer": approvals.DENY})
    assert await task == approvals.DENY


async def test_the_approval_page_takes_one_answer():
    task, url = await _browser_page()
    async with httpx.AsyncClient() as http:
        assert (
            await http.post(url, data={"answer": approvals.DENY})
        ).status_code == 200
        again = await http.post(url, data={"answer": approvals.ALLOW_ONCE})
        assert again.status_code == 409
    assert await task == approvals.DENY


async def test_the_approval_page_is_not_cached():
    task, url = await _browser_page()
    async with httpx.AsyncClient() as http:
        page = await http.get(url)
        assert page.headers["cache-control"] == "no-store"
        await http.post(url, data={"answer": approvals.DENY})
    await task


def test_the_settings_page_stops_after_15_minutes_without_use():
    assert settings_app.IDLE_SECONDS == 15 * 60
    default = inspect.signature(settings_app.start).parameters["idle_seconds"].default
    assert default == settings_app.IDLE_SECONDS


def test_only_signed_in_requests_count_as_use(tmp_path):
    from .test_settings_app import make, signed_in

    client, _, _ = make(tmp_path)
    session = client.app.state.session
    signed_in(client)
    session.last_used = 0
    client.get("/")  # the page itself
    wrong = client.get("/api/state", headers={"X-Heretto-Session": "guess"})
    assert wrong.status_code == 401
    assert session.last_used == 0
    assert client.get("/api/state").is_success  # signed in
    assert session.last_used > 0


# 2. Uploads from outside the upload folders


class _Asker:
    """A work manager that asks about uploads and notes the questions."""

    def __init__(self, before_answer=None, rule="ask"):
        self.settings = type("S", (), {"actions": {"upload_outside": rule}})()
        self.questions = []
        self.before_answer = before_answer

    async def ask(self, action, target, text):
        self.questions.append((action, target))
        if self.before_answer:
            self.before_answer()


@pytest.fixture
def uploading(server, settings, tmp_path, monkeypatch):
    inside = tmp_path / "images"
    inside.mkdir()
    settings.heretto_upload_dirs = str(inside)
    outside = tmp_path / "elsewhere"
    outside.mkdir()

    def with_manager(asker):
        monkeypatch.setattr(server.here, "manager", asker)
        return asker

    return outside, with_manager


async def test_an_upload_from_outside_is_asked_about_then_read(uploading):
    outside, with_manager = uploading
    (outside / "logo.png").write_bytes(b"PNGDATA")
    asker = with_manager(_Asker())
    name, data = await server_module._read_upload(str(outside / "logo.png"))
    assert (name, data) == ("logo.png", b"PNGDATA")
    assert [q[0] for q in asker.questions] == ["upload_outside"]


async def test_a_hidden_path_outside_is_refused_without_asking(uploading):
    outside, with_manager = uploading
    (outside / ".ssh").mkdir()
    (outside / ".ssh" / "id_rsa").write_bytes(b"PRIVATE KEY")
    asker = with_manager(_Asker())
    with pytest.raises(ContentError, match="Hidden files and folders"):
        await server_module._read_upload(str(outside / ".ssh" / "id_rsa"))
    assert asker.questions == []


async def test_a_path_swapped_for_a_link_after_the_question_is_refused(uploading):
    outside, with_manager = uploading
    approved = outside / "logo.png"
    approved.write_bytes(b"APPROVED")
    other = outside / "other.png"
    other.write_bytes(b"NOT WHAT WAS APPROVED")

    def swap():
        approved.unlink()
        os.symlink(other, approved)

    asker = with_manager(_Asker(before_answer=swap))
    with pytest.raises(ContentError, match="changed while you were asked"):
        await server_module._read_upload(str(approved))
    assert len(asker.questions) == 1


# 3. Publishing


async def test_a_log_is_read_only_for_a_job_in_the_maps_history(publishing, api):
    failed_job_with_log(api)
    api.add("GET", f"{V2}/files/{MAP}/publishes", json=history(OTHER_JOB))
    with pytest.raises(PolicyDenied, match="isn't a publishing job of map"):
        await server_module.here.client.get_publish_log(MAP, JOB)
    assert not [r for r in api.requests if JOB in r.url.path]


async def test_the_log_of_a_job_in_the_history_is_read(publishing, api):
    failed_job_with_log(api)
    log = await server_module.here.client.get_publish_log(MAP, JOB)
    assert "DOTJ021E" in log


def test_build_machine_paths_in_error_lines_are_cut_to_file_names():
    errors = server_module._log_errors(
        "DITAOT-WORKER-ERROR: Error: [DOTJ021E] No output for "
        "'file:/home/dita-ot/x1/source/0/c-bad.dita' here\n"
        "[ERROR] Anttask - Error rendering: /home/dita-ot/x1/ot-temp/topic.fo\n"
    )
    assert errors == [
        "Error: [DOTJ021E] No output for 'c-bad.dita' here",
        "[ERROR] Anttask - Error rendering: topic.fo",
    ]
    assert "/home" not in "".join(errors)


async def test_output_over_the_size_cap_is_not_unpacked(
    publishing, api, tmp_path, monkeypatch
):
    monkeypatch.setattr(server_module, "MAX_OUTPUT_BYTES", 100)
    api.add(
        "GET",
        f"{JOB_URL}/assets-all",
        content=zipped({"a.bin": b"x" * 60, "b.bin": b"x" * 60}),
    )
    result = await call("download_publish_output", {"map_id": MAP, "job_id": JOB})
    assert "too large to unpack" in result["error"]
    assert not (tmp_path / "state" / "publish" / JOB).exists()


def test_the_publishing_limits_are_the_documented_ones():
    # docs/SECURITY.md and docs/REFERENCE.md: 5,000 files and 500 MB of output,
    # at most 20 MB of a log, a job among the map's last 500.
    assert server_module.MAX_OUTPUT_FILES == 5000
    assert server_module.MAX_OUTPUT_BYTES == 500 * 1024 * 1024
    assert client_module.MAX_LOG_BYTES == 20 * 1024 * 1024
    assert client_module.MAX_HISTORY_PAGES * client_module.HISTORY_PAGE_SIZE == 500


# 4. Documented limits


def _swaps(count):
    """Operations that all apply to the title of the task in test_editing."""
    names = ["Calibrating", "Calibrated"]
    return [
        {
            "op": "replace_text",
            "target": "e2",
            "find": names[n % 2],
            "replace_with": names[(n + 1) % 2],
        }
        for n in range(count)
    ]


def test_an_edit_takes_at_most_50_operations():
    assert editing.MAX_OPERATIONS == 50  # docs/REFERENCE.md, docs/SECURITY.md
    run(_swaps(50), "e2")
    with pytest.raises(ContentError, match="At most 50 operations"):
        run(_swaps(51), "e2")


def test_replace_all_makes_at_most_1000_replacements():
    assert editing.MAX_REPLACEMENTS == 1000  # docs/REFERENCE.md, docs/SECURITY.md

    def replace_all(count):
        body = "".join("<p>a</p>" for _ in range(count))
        return run(
            [
                {
                    "op": "replace_text",
                    "target": "e1",
                    "find": "a",
                    "replace_with": "b",
                    "all": True,
                }
            ],
            "e1",
            doc=f"<topic>{body}</topic>".encode(),
        )

    replace_all(1000)
    with pytest.raises(ContentError, match="at most 1000"):
        replace_all(1001)


def test_no_answer_in_5_minutes_is_a_refusal():
    assert approvals.ANSWER_TIMEOUT == 5 * 60  # docs/SECURITY.md, REFERENCE.md


# 5. Reports never cover the whole repository


@pytest.fixture
async def report_client(settings, turbo):
    http = httpx.AsyncClient(transport=httpx.MockTransport(turbo))
    reports = HerettoCCMSClient(
        settings, http_client=http, policy=Policy(Access.WRITE, Access.WRITE)
    )
    yield reports
    await reports.aclose()


@pytest.mark.parametrize("scope", ["REPOSITORY", "repository"])
async def test_a_report_cannot_cover_the_whole_repository(report_client, turbo, scope):
    assert "REPOSITORY" not in client_module.QUALITY_SCOPES
    with pytest.raises(ValueError, match="scope must be one of"):
        await report_client.quality_report(FOLDER, scope)
    assert turbo.requests == []


# 6. Review cards are shown live only after a committed write


def status_writes(fake):
    return [r for r in fake.writes() if r.url.path.endswith("/status")]


async def test_cards_are_not_shown_live_for_a_staged_write(manager, fake, doc):
    await begin(manager)
    await manager.begin_change("Suggest and comment")
    suggested = await manager.suggest_change(
        doc, "three seconds", "five seconds", "Fix"
    )
    assert suggested["status"] == "staged"
    assert status_writes(fake) == []
    commented = await manager.add_comment(doc, "Press", "Which?", "Question")
    assert commented["status"] == "staged"
    assert status_writes(fake) == []


async def test_cards_are_shown_live_after_a_committed_write(manager, fake, doc):
    await begin(manager)
    commented = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    assert commented["status"] == "committed"
    assert len(status_writes(fake)) == 1
    suggested = await manager.suggest_change(doc, "Press", "Push", "Fix")
    assert suggested["status"] == "committed"
    assert len(status_writes(fake)) == 2


async def test_a_refused_sign_in_while_showing_cards_stops_the_work(
    manager, monkeypatch
):
    async def refused(*args, **kwargs):
        raise CredentialsRefused("refused")

    monkeypatch.setattr(manager.client, "set_comment_status", refused)
    with pytest.raises(CredentialsRefused):
        await manager._show_cards("doc", ["c1"])


async def test_any_other_failure_showing_cards_is_only_logged(manager, monkeypatch):
    calls = []

    async def broken(document_id, card_id, status):
        calls.append(card_id)
        raise RuntimeError("editor not listening")

    monkeypatch.setattr(manager.client, "set_comment_status", broken)
    await manager._show_cards("doc", ["c1", "c2"])
    assert calls == ["c1", "c2"]
