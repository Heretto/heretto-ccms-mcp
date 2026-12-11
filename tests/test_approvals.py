"""Asking the person before the agent acts (approvals.py): how the question
reaches them, what an answer allows, and the rules that ask."""

import asyncio

import pytest

from heretto_ccms_mcp import approvals
from heretto_ccms_mcp.approvals import (
    ALLOW_FOR_WORK,
    ALLOW_ONCE,
    DENY,
    UNAVAILABLE,
    Approvals,
    FirstOf,
    NoAsker,
    parse_rules,
)
from heretto_ccms_mcp.policy import PolicyDenied, PolicyError, config_from_env

from . import test_workflow
from .test_workflow import ME, NEW_TOPIC, begin

# The real page, before the suite's no_browser fixture replaces it.
REAL_BROWSER_ASK = approvals.BrowserAsker.ask

ccms = test_workflow.ccms
clock = test_workflow.clock
fake = test_workflow.fake
folder = test_workflow.folder
make_manager = test_workflow.make_manager
manager = test_workflow.manager
state = test_workflow.state


class Scripted:
    """Answers as told, and keeps the questions."""

    def __init__(self, *answers, via="app"):
        self.answers = list(answers)
        self.questions = []
        self.via = via

    async def ask(self, question, choices):
        self.questions.append((question, dict(choices)))
        return self.answers.pop(0) if self.answers else None


def answering(manager, *answers):
    asker = Scripted(*answers)
    manager.approvals.asker = lambda: asker
    return asker


# The approvals


async def test_allow_once_asks_again_next_time():
    asker = Scripted(ALLOW_ONCE, ALLOW_ONCE)
    record = []
    a = Approvals(record=record.append, asker=lambda: asker)
    await a.require("k", "Do it?", "the setting")
    await a.require("k", "Do it?", "the setting")  # the same tool call
    assert len(asker.questions) == 1
    a.new_call()
    await a.require("k", "Do it?", "the setting")
    assert len(asker.questions) == 2
    assert [e["answer"] for e in record] == [ALLOW_ONCE, ALLOW_ONCE]
    # The question says where it comes from: never the model.
    assert asker.questions[0][0].startswith("The Heretto CCMS MCP server asks you")


async def test_allow_for_work_lasts_until_reset():
    asker = Scripted(ALLOW_FOR_WORK, ALLOW_ONCE)
    a = Approvals(asker=lambda: asker)
    await a.require("k", "Do it?", "s")
    await a.require("k", "Do it?", "s")
    assert len(asker.questions) == 1
    a.reset()
    await a.require("k", "Do it?", "s")
    assert len(asker.questions) == 2


async def test_a_denial_is_final_for_the_work():
    asker = Scripted(DENY)
    a = Approvals(asker=lambda: asker)
    with pytest.raises(PolicyDenied, match="The person denied this"):
        await a.require("k", "Do it?", "s")
    with pytest.raises(PolicyDenied, match="denied this earlier"):
        await a.require("k", "Do it?", "s")
    assert len(asker.questions) == 1  # never asked twice


@pytest.mark.parametrize(
    "answer, why", [(None, "no answer in 5 minutes"), (UNAVAILABLE, "no way to ask")]
)
async def test_no_answer_is_a_refusal_naming_the_setting(answer, why):
    a = Approvals(asker=lambda: Scripted(answer))
    with pytest.raises(PolicyDenied, match=why) as refused:
        await a.require("k", "Do it?", '"Publish" under "When Claude asks"')
    assert '"Publish" under "When Claude asks"' in str(refused.value)


async def test_the_next_way_is_tried_only_when_one_is_unavailable():
    first, second = Scripted(UNAVAILABLE, via="dialog"), Scripted(ALLOW_ONCE, via="browser")
    chain = FirstOf(first, second)
    assert await chain.ask("Q", approvals.ANSWERS) == ALLOW_ONCE
    assert chain.via == "browser"
    # Unanswered (the person ignored the dialog): no browser page after it.
    first, second = Scripted(None, via="dialog"), Scripted(ALLOW_ONCE, via="browser")
    assert await FirstOf(first, second).ask("Q", approvals.ANSWERS) is None
    assert second.questions == []


async def test_without_a_way_to_ask_a_choice_is_none_and_not_recorded():
    record = []
    a = Approvals(record=record.append, asker=NoAsker)
    assert await a.choose("Which?", {"a": "A"}) is None
    assert record == []


async def test_the_browser_page_escapes_the_question_and_needs_its_key(monkeypatch):
    """The question can quote document text: it's shown as text, and only
    the page's own one-time address answers."""
    import httpx

    pages = []

    def opener(url):
        pages.append(url)
        return True

    asker = approvals.BrowserAsker.__new__(approvals.BrowserAsker)
    asker.opener = opener
    task = asyncio.create_task(
        REAL_BROWSER_ASK(asker, "<script>x</script> Change it?", approvals.ANSWERS)
    )
    for _ in range(500):
        if pages:
            break
        await asyncio.sleep(0.01)
    url = pages[0]
    async with httpx.AsyncClient() as http:
        page = await http.get(url)
        assert "<script>x" not in page.text and "&lt;script&gt;x" in page.text
        assert "default-src 'none'" in page.headers["content-security-policy"]
        wrong = url.rsplit("/", 1)[0] + "/not-the-key"
        assert (await http.post(wrong, data={"answer": ALLOW_ONCE})).status_code == 404
        await http.post(url, data={"answer": DENY})
    assert await task == DENY


@pytest.mark.parametrize(
    "value, expected",
    [
        ("publish:allow, translation:deny", {"publish": "allow", "translation": "deny"}),
        ("", {}),
    ],
)
def test_rules_are_parsed(value, expected):
    assert parse_rules(value, approvals.ACTIONS, "HERETTO_ASK") == expected


@pytest.mark.parametrize("value", ["publish", "publish:maybe", "nosuch:ask"])
def test_bad_rules_are_refused(value):
    with pytest.raises(PolicyError, match="HERETTO_ASK"):
        config_from_env(access="write", ask=value)


# The rules that ask, in the work manager


async def test_strict_defaults_ask_before_risky_actions(make_manager):
    manager = make_manager(actions={})  # the shipped defaults
    actions = manager.settings.actions
    assert actions["resolve_suggestion"] == "ask"
    assert actions["archive_comment"] == "ask"
    assert actions["rewrite_document"] == "ask"
    assert actions["publish"] == "ask"
    assert actions["translation"] == "ask"
    assert actions["cross_branch"] == "ask"
    assert actions["outside_places"] == "deny"
    assert actions["upload_outside"] == "deny"
    assert actions["shared_content"] == "allow"


TOPIC = b"<topic id='t'><title>T</title><body><p>Old text</p></body></topic>"


async def test_rewriting_a_whole_document_asks_first(make_manager, fake, folder):
    manager = make_manager(actions={"rewrite_document": "ask"})
    doc = fake.add_doc(folder, "a.dita", TOPIC)
    await begin(manager)
    asker = answering(manager, ALLOW_ONCE)
    new = "<topic id='t'><title>New</title><body><p>All new</p></body></topic>"
    result = await manager.edit_document(
        doc,
        [{"op": "replace_element", "target": "e1", "xml": new}],
        reason="Rewrite",
        targets=[{"handle": "e1"}],
    )
    assert result["status"] == "committed"
    assert "rewrite the whole" in asker.questions[0][0]
    report = await manager.current_work()
    assert report["approvals"][0]["answer"] == ALLOW_ONCE


async def test_a_denied_rewrite_changes_nothing(make_manager, fake, folder):
    manager = make_manager(actions={"rewrite_document": "ask"})
    doc = fake.add_doc(folder, "a.dita", TOPIC)
    await begin(manager)
    answering(manager, DENY)
    new = "<topic id='t'><title>New</title><body/></topic>"
    with pytest.raises(PolicyDenied, match="denied"):
        await manager.edit_document(
            doc,
            [{"op": "replace_element", "target": "e1", "xml": new}],
            reason="Rewrite",
            targets=[{"handle": "e1"}],
        )
    assert fake.docs[doc].content == TOPIC
    assert doc not in manager.state.locks  # nothing left locked


async def test_an_edit_below_the_root_doesnt_ask(make_manager, fake, folder):
    manager = make_manager(actions={"rewrite_document": "ask"})
    doc = fake.add_doc(folder, "a.dita", TOPIC)
    await begin(manager)
    asker = answering(manager)
    await manager.edit_document(
        doc,
        [{"op": "replace_text", "target": "e4", "find": "Old", "replace_with": "New"}],
        reason="r",
        targets=[{"handle": "e4"}],
    )
    assert asker.questions == []


@pytest.mark.parametrize("rule", ["deny", "ask"])
async def test_translation_jobs_follow_their_rule(make_manager, rule):
    manager = make_manager(actions={"translation": rule})
    await begin(manager)
    asker = answering(manager, DENY)
    with pytest.raises(PolicyDenied):
        await manager.create_localization_job("m", ["fr-FR"], "XLIFF", "n", "r")
    assert len(asker.questions) == (1 if rule == "ask" else 0)


async def test_setting_a_status_the_settings_ask_about(make_manager, fake, folder):
    manager = make_manager(ask_statuses=["in_review"])
    doc = fake.add_doc(folder, "a.dita", TOPIC, owner=ME, status="draft")
    await begin(manager)
    asker = answering(manager, ALLOW_ONCE)
    await manager.update_metadata(doc, {"status": "in_review"}, reason="Ready")
    assert fake.docs[doc].meta["status"] == "in_review"
    assert "set the status" in asker.questions[0][0]


@pytest.mark.parametrize(
    "rule, outcome",
    [("read", "refused"), ("comment", "refused"), ("suggest", "refused"), ("edit", "ok")],
)
async def test_a_status_rule_is_stricter_than_heretto(
    make_manager, fake, folder, rule, outcome
):
    """Draft allows edits in Heretto; the settings can allow less."""
    manager = make_manager(status_rules={"draft": rule})
    doc = fake.add_doc(folder, "a.dita", TOPIC, status="draft")
    await begin(manager)
    edit = {"op": "replace_text", "target": "e4", "find": "Old", "replace_with": "New"}
    if outcome == "refused":
        with pytest.raises(PolicyDenied, match="Your settings allow Claude"):
            await manager.edit_document(doc, [edit], reason="r", targets=[{"handle": "e4"}])
    else:
        await manager.edit_document(doc, [edit], reason="r", targets=[{"handle": "e4"}])


async def test_a_status_rule_can_ask_before_any_change(make_manager, fake, folder):
    manager = make_manager(status_rules={"draft": "ask"})
    doc = fake.add_doc(folder, "a.dita", TOPIC, status="draft")
    await begin(manager)
    asker = answering(manager, ALLOW_FOR_WORK)
    edit = {"op": "replace_text", "target": "e4", "find": "Old", "replace_with": "New"}
    await manager.edit_document(doc, [edit], reason="r", targets=[{"handle": "e4"}])
    edit = {"op": "replace_text", "target": "e4", "find": "New", "replace_with": "Newer"}
    await manager.edit_document(doc, [edit], reason="r", targets=[{"handle": "e4"}])
    assert len(asker.questions) == 1  # allowed for the unit of work


async def test_a_status_rule_naming_a_status_heretto_doesnt_have_stops_work(
    make_manager,
):
    manager = make_manager(status_rules={"approved": "read"})
    with pytest.raises(PolicyDenied, match="Statuses with their own rule include approved"):
        await begin(manager)


async def test_suggestions_only_can_ask_before_a_direct_edit(make_manager, fake, folder):
    manager = make_manager(suggest_only=True, actions={"suggest_only_edits": "ask"})
    doc = fake.add_doc(folder, "a.dita", TOPIC, status="draft")
    await begin(manager)
    asker = answering(manager, ALLOW_ONCE)
    edit = {"op": "replace_text", "target": "e4", "find": "Old", "replace_with": "New"}
    await manager.edit_document(doc, [edit], reason="r", targets=[{"handle": "e4"}])
    assert "Suggestions-only mode is on" in asker.questions[0][0]


async def test_suggestions_only_still_refuses_by_default(make_manager, fake, folder):
    manager = make_manager(suggest_only=True)
    doc = fake.add_doc(folder, "a.dita", TOPIC, status="draft")
    await begin(manager)
    asker = answering(manager)
    edit = {"op": "replace_text", "target": "e4", "find": "Old", "replace_with": "New"}
    with pytest.raises(PolicyDenied, match="Suggestions-only"):
        await manager.edit_document(doc, [edit], reason="r", targets=[{"handle": "e4"}])
    assert asker.questions == []


async def test_a_locked_document_asks_the_person_to_wait_or_skip(
    make_manager, fake, folder
):
    manager = make_manager(locking={"when_locked": "ask"})
    doc = fake.add_doc(folder, "a.dita", TOPIC)
    fake.lock(doc, "exclusive", "jane@acme.com")
    await begin(manager)
    asker = answering(manager, "skip")
    edit = {"op": "replace_text", "target": "e4", "find": "Old", "replace_with": "New"}
    result = await manager.edit_document(
        doc, [edit], reason="r", targets=[{"handle": "e4"}]
    )
    assert result["status"] == "blocked"
    assert set(asker.questions[0][1]) == {"wait", "skip"}


async def test_without_a_way_to_ask_a_lock_goes_back_to_claude(
    make_manager, fake, folder
):
    manager = make_manager(locking={"when_locked": "ask"})
    doc = fake.add_doc(folder, "a.dita", TOPIC)
    fake.lock(doc, "exclusive", "jane@acme.com")
    await begin(manager)
    edit = {"op": "replace_text", "target": "e4", "find": "Old", "replace_with": "New"}
    result = await manager.edit_document(
        doc, [edit], reason="r", targets=[{"handle": "e4"}]
    )
    assert result["status"] == "needs_decision"


# Writes the gate refuses, unless the person approves


@pytest.fixture
def prod(fake, folder):
    return fake.add_folder(parent_path="production/docs/documents")


async def test_a_write_on_another_branch_can_be_approved(make_manager, fake, folder, prod):
    manager = make_manager(actions={"cross_branch": "ask"})
    theirs = fake.add_doc(prod, "a.dita")
    await manager.begin_work(title="Fix", intent="x", branch="dev")
    asker = answering(manager, ALLOW_ONCE)
    await manager.update_content(theirs, b"<topic>new</topic>", reason="Both copies")
    assert fake.docs[theirs].content == b"<topic>new</topic>"
    assert "another branch" in asker.questions[0][0]
    assert (await manager.current_work())["approvals"]


async def test_a_denied_write_on_another_branch_keeps_the_branch_advice(
    make_manager, fake, folder, prod
):
    manager = make_manager(actions={"cross_branch": "ask"})
    theirs = fake.add_doc(prod, "a.dita")
    await manager.begin_work(title="Fix", intent="x", branch="dev")
    answering(manager, DENY)
    with pytest.raises(PolicyDenied, match="This unit of work is on branch.*denied"):
        await manager.update_content(theirs, b"<topic>new</topic>", reason="r")
    assert fake.docs[theirs].content == b"<topic/>"


async def test_writes_outside_the_places_follow_their_rule(make_manager, fake, ccms):
    from heretto_ccms_mcp.policy import build_policy

    from .fake_heretto import ORG

    docs = fake.add_folder(parent_path="dev/docs/documents")
    other = fake.add_folder(parent_path="dev/other/documents")
    outside = fake.add_doc(other, "o.dita")
    config = config_from_env(
        access="write", write_paths="dev/docs/documents", own_statuses="draft"
    )

    async def resolve(uuid):  # pragma: no cover
        raise AssertionError

    ccms.policy = await build_policy(config, ORG, resolve)
    for rule, answer, changed in [("deny", None, False), ("ask", ALLOW_ONCE, True)]:
        manager = make_manager(actions={"outside_places": rule})
        await begin(manager)
        asker = answering(manager, answer)
        if changed:
            await manager.update_content(outside, b"<topic>x</topic>", reason="r")
        else:
            with pytest.raises(PolicyDenied, match="isn't allowed|does not allow"):
                await manager.update_content(outside, b"<topic>x</topic>", reason="r")
            assert asker.questions == []  # deny: nobody is asked
        await manager.finish_work("done")
    assert fake.docs[outside].content == b"<topic>x</topic>"
    assert docs


async def test_the_access_picker_narrowing_is_never_asked_past(
    make_manager, fake, ccms
):
    other = fake.add_folder(parent_path="dev/other/documents")
    outside = fake.add_doc(other, "o.dita")
    from heretto_ccms_mcp.policy import Access, Policy, Scope

    ccms.policy = Policy(
        access=Access.WRITE,
        default_access=Access.READ,
        scopes=(Scope(("dev", "docs"), Access.WRITE),),
    )
    manager = make_manager(actions={"outside_places": "ask"})
    await begin(manager)
    ccms.ask_outside = False  # as while the access picker narrows
    asker = answering(manager, ALLOW_ONCE)
    with pytest.raises(PolicyDenied):
        await manager.update_content(outside, b"<topic>x</topic>", reason="r")
    assert asker.questions == []


async def test_creating_can_ask_first(make_manager, fake, folder, ccms):
    from heretto_ccms_mcp.policy import build_policy

    from .fake_heretto import ORG

    config = config_from_env(access="write", write_branches="dev:edit?create")

    async def resolve(uuid):  # pragma: no cover
        raise AssertionError

    ccms.policy = await build_policy(config, ORG, resolve)
    manager = make_manager()
    await begin(manager)
    asker = answering(manager, ALLOW_ONCE, DENY)
    await manager.create_document(folder, "a.dita", NEW_TOPIC, reason="New")
    with pytest.raises(PolicyDenied, match="denied"):
        await manager.create_document(folder, "b.dita", NEW_TOPIC, reason="New")
    assert "create new content" in asker.questions[0][0]


async def test_edit_ask_first_level(make_manager, fake, folder, ccms):
    """At "Edit, ask first", suggestions need no approval; a direct change to
    someone else's document does."""
    from .test_levels import at_level

    await at_level(ccms, "ask")
    manager = make_manager()
    doc = fake.add_doc(folder, "a.dita", TOPIC, status="draft")  # someone else's
    await begin(manager)
    asker = answering(manager, ALLOW_ONCE)
    edit = {"op": "replace_text", "target": "e4", "find": "Old", "replace_with": "New"}
    await manager.edit_document(
        doc, [edit], reason="r", targets=[{"handle": "e4"}], track_changes=True
    )
    assert asker.questions == []
    edit = {"op": "replace_text", "target": "e4", "find": "text", "replace_with": "words"}
    await manager.edit_document(doc, [edit], reason="r", targets=[{"handle": "e4"}])
    assert len(asker.questions) == 1
    assert "directly" in asker.questions[0][0]


def test_places_read_and_write_the_ask_level_and_create():
    from heretto_ccms_mcp.policy import format_place, parse_place

    assert parse_place("dev:ask") == ("dev", "ask", True)
    assert parse_place("dev:suggest?create") == ("dev", "suggest", "ask")
    for entry in ("dev:ask", "dev:suggest?create", "dev:edit?create", "dev"):
        assert format_place(*parse_place(entry)) == entry


async def test_others_suggestions_ask_before_resolving(make_manager, fake, folder):
    from .test_comments import JANE, THEIRS, suggested_by

    manager = make_manager(actions={"resolve_suggestion": "ask"})
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(JANE))
    await begin(manager)
    asker = answering(manager, DENY)
    with pytest.raises(PolicyDenied, match="denied"):
        await manager.resolve_suggestion(doc, THEIRS, True, "Decided")
    assert JANE in asker.questions[0][0]
    assert fake.docs[doc].content == suggested_by(JANE)


async def test_changing_shared_content_can_ask(make_manager, fake, folder):
    manager = make_manager(actions={"shared_content": "ask"})
    shared = fake.add_doc(folder, "shared.dita", TOPIC)
    lonely = fake.add_doc(folder, "lonely.dita", TOPIC)
    user = fake.add_doc(folder, "guide.ditamap", b"<map/>")
    fake.link(user, shared)
    await begin(manager)
    asker = answering(manager, ALLOW_ONCE)
    edit = {"op": "replace_text", "target": "e4", "find": "Old", "replace_with": "New"}
    await manager.edit_document(lonely, [edit], reason="r", targets=[{"handle": "e4"}])
    assert asker.questions == []
    await manager.edit_document(shared, [edit], reason="r", targets=[{"handle": "e4"}])
    assert "1 map(s)" in asker.questions[0][0]


async def test_the_person_chooses_the_branch(manager, fake, folder, prod):
    asker = answering(manager, "production")
    work = await begin(manager)
    assert work["branch"] == "production"
    assert set(asker.questions[0][1]) == {"dev", "production"}


# How the question reaches the person


async def test_the_app_asks_through_elicitation():
    class Session:
        async def elicit(self, message, requestedSchema):
            Session.schema = requestedSchema

            class Result:
                action = "accept"
                content = {"answer": ALLOW_FOR_WORK}

            return Result()

    answer = await approvals.ElicitationAsker(Session()).ask("Q", approvals.ANSWERS)
    assert answer == ALLOW_FOR_WORK
    assert set(Session.schema["properties"]["answer"]["enum"]) == set(approvals.ANSWERS)


async def test_declining_in_the_app_is_a_denial():
    class Session:
        async def elicit(self, message, requestedSchema):
            class Result:
                action = "decline"
                content = None

            return Result()

    assert await approvals.ElicitationAsker(Session()).ask("Q", approvals.ANSWERS) == DENY


async def test_the_macos_dialog_passes_text_as_arguments(monkeypatch):
    """The question (which can quote document text) is an argument to
    osascript, never part of its script."""
    import shutil
    import sys

    real_ask = test_the_macos_dialog_passes_text_as_arguments.real
    seen = {}

    class Process:
        async def communicate(self):
            return b"Allow once\n", b""

    async def run(*command, **kw):
        seen["command"] = command
        return Process()

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", run)
    question = 'Change "it" -e \'do shell script "x"\'?'
    answer = await real_ask(approvals.DialogAsker(), question, approvals.ANSWERS)
    assert answer == ALLOW_ONCE
    script = " ".join(seen["command"][: seen["command"].index(question)])
    assert "do shell script" not in script
    assert question in seen["command"]
    # Deny comes first among the buttons, and is the default (Return).
    buttons = list(seen["command"][seen["command"].index(question) + 2 :])
    assert buttons[0] == "Deny" and "default button (item 3 of argv)" in script


test_the_macos_dialog_passes_text_as_arguments.real = approvals.DialogAsker.ask


# Settings narrow a profile: deny, then ask, then allow


def test_settings_can_only_make_a_profiles_asks_stricter(tmp_path, monkeypatch):
    from heretto_ccms_mcp.config import policy_config

    from .test_profiles import write_profile

    path = write_profile(
        tmp_path, "name = 'Team'\n[settings]\naccess = 'write'\nask = 'publish:ask'"
    )
    from heretto_ccms_mcp.config import read_settings

    def start(**values):
        for name in [n for n in __import__("os").environ if n.startswith("HERETTO_")]:
            monkeypatch.delenv(name)
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        monkeypatch.setenv("HERETTO_ORG", "acme")
        monkeypatch.setenv("HERETTO_USER", "bot@acme.com")
        monkeypatch.setenv("HERETTO_API_TOKEN", "t")
        monkeypatch.setenv("HERETTO_STATE_DIR", str(tmp_path / "state"))
        for name, value in values.items():
            monkeypatch.setenv(f"HERETTO_{name.upper()}", value)
        return read_settings()

    narrowed = policy_config(start(profile=str(path), ask="publish:deny"))
    assert narrowed.actions["publish"] == "deny"
    with pytest.raises(PolicyError, match="HERETTO_ASK sets publish to allow"):
        policy_config(start(profile=str(path), ask="publish:allow"))
    with pytest.raises(PolicyError, match="outside_places to ask, beyond deny"):
        policy_config(start(profile=str(path), ask="outside_places:ask"))


def test_saved_settings_mid_work_keep_the_stricter_rule():
    from heretto_ccms_mcp.workflow import build_workflow_settings, stricter

    a = build_workflow_settings(config_from_env(access="write", ask="publish:allow"))
    b = build_workflow_settings(
        config_from_env(access="write", ask="publish:deny", status_rules="draft:ask")
    )
    both = stricter(a, b)
    assert both.actions["publish"] == "deny"
    assert both.status_rules == {"draft": "ask"}


# The ways to ask (HERETTO_ASK_WITH)


@pytest.mark.parametrize(
    "value, ways",
    [
        (None, ["app", "dialog", "browser"]),
        ("dialog", ["dialog"]),
        ("app, browser", ["app", "browser"]),
        ("none", []),
    ],
)
def test_the_ways_to_ask(value, ways):
    assert approvals.ask_ways(value) == ways


def test_an_unknown_way_to_ask_is_refused_at_start(monkeypatch):
    from heretto_ccms_mcp.config import Settings

    with pytest.raises(Exception, match="HERETTO_ASK_WITH: unknown smoke"):
        Settings(
            _env_file=None,
            heretto_org="acme",
            heretto_user="a@acme.com",
            heretto_api_token="t",
            heretto_ask_with="smoke",
        )


async def test_with_none_an_ask_is_refused_without_a_dialog(monkeypatch, server, settings):
    """Headless runs (CI, agent tests) set none: nothing pops up."""
    settings.heretto_ask_with = "none"
    asker = server._asker()
    assert asker.via == "none"
    settings.heretto_ask_with = "dialog"
    assert [a.via for a in server._asker().askers] == ["dialog"]


# Found while documenting


async def test_resolving_in_edit_document_asks_too(make_manager, fake, folder):
    """edit_document's resolve_suggestion operation follows the same rule as
    the resolve_suggestion tool."""
    from .test_comments import JANE, THEIRS, suggested_by

    manager = make_manager(actions={"resolve_suggestion": "ask"})
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(JANE))
    await begin(manager)
    asker = answering(manager, DENY)
    with pytest.raises(PolicyDenied, match="denied"):
        await manager.edit_document(
            doc,
            [{"op": "resolve_suggestion", "suggestion_id": THEIRS, "action": "accept"}],
            reason="r",
            targets=[{"handle": "e1"}],
        )
    assert fake.docs[doc].content == suggested_by(JANE)
    assert JANE in asker.questions[0][0]


def test_a_folder_that_asks_before_creating_keeps_asking_on_its_branch():
    from heretto_ccms_mcp.policy import write_targets

    [folder] = write_targets(["dev/docs/drafts:edit?create"], ["dev:edit+create"])
    assert folder["create"] == "ask"


async def test_the_branch_choice_is_recorded(manager, fake, folder, prod):
    answering(manager, "production")
    await begin(manager)
    [entry] = (await manager.current_work())["approvals"]
    assert entry["answer"] == "production" and "Which branch" in entry["question"]


def test_the_picker_can_narrow_to_ask_first():
    from heretto_ccms_mcp.access import parse_picks

    picks = parse_picks(
        {
            "read_everywhere": True,
            "locations": [{"path": "dev", "level": "ask", "create": "ask"}],
        },
        "acme",
    )
    [loc] = picks.locations
    assert (loc.level, loc.create) == ("ask", "ask")


# Security review 2026-12-04 (approvals)


async def test_allow_once_never_covers_another_call_running_at_the_same_time():
    """Each tool call has its own "allow once" answers, also when calls run
    concurrently (the MCP SDK runs each in its own task)."""
    asker = Scripted(ALLOW_ONCE, DENY)
    a = Approvals(asker=lambda: asker)
    started = asyncio.Event()

    async def call(answer_first):
        a.new_call()
        if not answer_first:
            await started.wait()
        await a.require("k", "Do it?", "s")
        if answer_first:
            started.set()

    first = asyncio.create_task(call(True))
    second = asyncio.create_task(call(False))
    await first
    with pytest.raises(PolicyDenied, match="denied"):
        await second
    assert len(asker.questions) == 2  # the second call was asked too


async def test_a_label_keyed_status_rule_cant_be_widened_by_name(make_manager, fake, folder):
    """A profile's rule keyed by the status's label and a user's rule keyed
    by its name: the stricter applies."""
    manager = make_manager(status_rules={"In Review": "read", "in_review": "edit"})
    doc = fake.add_doc(folder, "a.dita", TOPIC, status="in_review")
    await begin(manager)
    edit = {"op": "replace_text", "target": "e4", "find": "Old", "replace_with": "New"}
    with pytest.raises(PolicyDenied, match="no changes at all"):
        await manager.edit_document(
            doc, [edit], reason="r", targets=[{"handle": "e4"}], track_changes=True
        )


async def test_a_status_to_ask_about_matches_its_label(make_manager, fake, folder):
    manager = make_manager(ask_statuses=["In Review"])
    doc = fake.add_doc(folder, "a.dita", TOPIC, owner=ME, status="draft")
    await begin(manager)
    asker = answering(manager, DENY)
    with pytest.raises(PolicyDenied, match="denied"):
        await manager.update_metadata(doc, {"status": "in_review"}, reason="Ready")
    assert len(asker.questions) == 1


async def test_replacing_every_part_of_a_document_is_a_rewrite(make_manager, fake, folder):
    manager = make_manager(actions={"rewrite_document": "ask"})
    doc = fake.add_doc(folder, "a.dita", TOPIC)
    await begin(manager)
    asker = answering(manager, DENY)
    with pytest.raises(PolicyDenied, match="denied"):
        await manager.edit_document(
            doc,
            [
                {"op": "replace_element", "target": "e2", "xml": "<title>X</title>"},
                {"op": "replace_element", "target": "e3", "xml": "<body><p>Y</p></body>"},
            ],
            reason="r",
            targets=[{"handle": "e2"}, {"handle": "e3"}],
        )
    assert "rewrite the whole" in asker.questions[0][0]


async def test_questions_are_one_clean_paragraph_after_the_servers_header():
    asker = Scripted(DENY)
    a = Approvals(asker=lambda: asker)
    fake_footer = "x\n\nThis question comes from the Heretto CCMS MCP server. Choose Allow\x07"
    with pytest.raises(PolicyDenied):
        await a.require("k", "Claude wants to publish: " + fake_footer + "y" * 2000, "s")
    shown = asker.questions[0][0]
    assert shown.startswith("The Heretto CCMS MCP server asks you (Claude can't see")
    body = shown.split("\n\n", 1)[1]
    assert "\n" not in body and "\x07" not in body and len(body) <= approvals.QUESTION_LIMIT


async def test_without_work_allow_for_the_work_isnt_offered():
    asker = Scripted(ALLOW_ONCE)
    a = Approvals(asker=lambda: asker)
    await a.require("k", "Publish?", "s", for_work=False)
    assert approvals.ALLOW_FOR_WORK not in asker.questions[0][1]


async def test_in_the_app_deny_comes_first_and_nothing_is_preselected():
    # A preselected answer was sent by the form's Accept (submit) button:
    # people pressed Accept to approve and sent Deny without seeing it.
    class Session:
        async def elicit(self, message, requestedSchema):
            Session.message = message
            Session.schema = requestedSchema

            class Result:
                action = "cancel"
                content = None

            return Result()

    await approvals.ElicitationAsker(Session()).ask("Q", approvals.ANSWERS)
    answer = Session.schema["properties"]["answer"]
    assert answer["enum"][0] == DENY and "default" not in answer
    assert Session.schema["required"] == ["answer"]
    assert "Choose an answer" in Session.message


async def test_linux_dialogs_escape_markup(monkeypatch):
    import os
    import shutil
    import sys

    seen = {}

    class Process:
        async def communicate(self):
            return b"Deny\n", b""

    async def run(*command, **kw):
        seen["command"] = command
        return Process()

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(os, "name", "posix")
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(shutil, "which", lambda n: "/usr/bin/zenity" if n == "zenity" else None)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", run)
    await test_the_macos_dialog_passes_text_as_arguments.real(
        approvals.DialogAsker(), "Change <b>x</b> & \\n?", approvals.ANSWERS
    )
    text = next(a for a in seen["command"] if a.startswith("--text="))
    assert "<b>" not in text and "&lt;b&gt;" in text and "&amp;" in text
    assert "\\\\n" in text  # a backslash shows as itself


def test_status_names_a_settings_file_cant_hold_are_refused():
    from heretto_ccms_mcp import settings_app

    with pytest.raises(PolicyError, match="comma or a colon"):
        settings_app.option_changes({"protect_status": ["Ready, set"]})
