"""Every insights report answers on a real folder, without touching anything."""

import pytest

from heretto_ccms_mcp.client import KEY_KINDS, SCOPED_REPORTS
from heretto_ccms_mcp.policy import PolicyDenied

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("report", sorted(set(SCOPED_REPORTS) - {"reuse_keys"}))
async def test_a_scoped_report_answers(live_client, run_folder, report):
    assert isinstance(
        await live_client.insights_report(report, run_folder[0], "FOLDER"), dict
    )


@pytest.mark.parametrize("kind", sorted(KEY_KINDS))
async def test_key_reports_answer(live_client, run_folder, kind):
    result = await live_client.insights_report(
        "reuse_keys", run_folder[0], "FOLDER", kind=kind
    )
    assert "content" in result


async def test_reports_while_reads_are_scoped(scoped_client, run_folder):
    # Content rows are checked file by file; the reuse reports, which can
    # name content from elsewhere, are refused.
    detail = await scoped_client.insights_report(
        "content_detail", run_folder[0], "FOLDER"
    )
    assert detail["resultsScopedByPolicy"] is True
    with pytest.raises(PolicyDenied, match="reuse reports"):
        await scoped_client.insights_report("reuse_pairs", run_folder[0], "FOLDER")
