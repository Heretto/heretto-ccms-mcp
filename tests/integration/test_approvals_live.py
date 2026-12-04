"""Asking the person before an action, against the live tenant: a denied
request changes nothing, an approved one goes through and is reported."""

import pytest

from heretto_ccms_mcp.approvals import ALLOW_ONCE, DENY
from heretto_ccms_mcp.policy import PolicyDenied

from .harness import dita_topic

pytestmark = pytest.mark.integration


class Scripted:
    via = "app"

    def __init__(self, answer):
        self.answer = answer
        self.questions = []

    async def ask(self, question, choices):
        self.questions.append(question)
        return self.answer


async def rewrite(manager, doc_id):
    return await manager.edit_document(
        doc_id,
        [
            {
                "op": "replace_element",
                "target": "e1",
                "xml": '<topic id="t"><title>Rewritten</title><body><p>New</p></body></topic>',
            }
        ],
        reason="Rewrite the whole topic",
        targets=[{"handle": "e1"}],
    )


@pytest.mark.parametrize("answer", [DENY, ALLOW_ONCE])
async def test_a_whole_rewrite_asks_the_person(
    make_work_manager, sandbox, live_client, answer
):
    manager = make_work_manager("asks", actions={"rewrite_document": "ask"})
    doc_id = await sandbox.create_topic("t.dita", "Original")
    before = await live_client.get_document_content(doc_id)
    asker = Scripted(answer)
    manager.approvals.asker = lambda: asker
    await manager.begin_work(title="Asks", intent="Rewrite one topic")
    try:
        if answer == DENY:
            with pytest.raises(PolicyDenied, match="denied"):
                await rewrite(manager, doc_id)
            assert await live_client.get_document_content(doc_id) == before
        else:
            result = await rewrite(manager, doc_id)
            assert result["status"] == "committed"
            assert b"Rewritten" in await live_client.get_document_content(doc_id)
        report = await manager.current_work()
        assert report["approvals"][0]["answer"] == answer
        assert "rewrite the whole" in asker.questions[0]
    finally:
        await manager.finish_work("done")
    assert not manager.state.locks


assert dita_topic  # the harness's topic builder is what create_topic uses
