"""#3818, step 1: the rows status and factory read beyond #3870's carry what their detail says as fields, so
the readers take the fields and never the detail: a BOT_FAILED row's failed run, a PROMOTION_DUE row's
proposal, an ISSUES row's unsplit spec, a PLUGIN_SHADOWING row's finding without its fix, and the issues of
SPEC_DUE and FEEDBACK_DUE. Each producer builds the detail from the same values, so what prints is unchanged"""

import datetime as dt
from pathlib import Path

import pytest

from shipmill.domain.gate.status_report import WorkKind
from shipmill.domain.gate.watch_facts import Issue, Run
from shipmill.domain.gate.watch_issues import unsplit_row
from shipmill.domain.gate.watch_operate import proposal_rows
from shipmill.domain.gate.watch_plugin import shadowing_row
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_tiers import bot_rows
from shipmill.domain.release import release_marks
from shipmill.ops.status_report import report

from . import releases
from .status_said import lines, steps
from .test_status_picture import REPO, URL, facts
from .test_watch_feedback import NOW as FEEDBACK_NOW
from .test_watch_feedback import ago, by_state, line
from .test_watch_feedback import lines as intake_lines
from .watch_out import feedback_rows

NOW = dt.datetime(2026, 10, 7, 12, 0, tzinfo=dt.UTC)


def test_3818_a_bot_failed_row_carries_its_run_and_status_shows_it() -> None:
    url = f"{URL}/actions/runs/12"
    (row,) = bot_rows([Run("completed", "failure", NOW, url)], None, NOW, dt.timedelta(minutes=20), "stable", REPO)
    assert (row.state, row.detail, row.run) == ("BOT_FAILED", f"failure: {url}", url)
    assert f"    problem: the release run failed: stable failure: {url}" in lines(facts(row))


def test_3818_a_promotion_row_names_its_proposal_and_status_links_it() -> None:
    body = releases.deploy_proposal("production", "v1.2.0")
    issue = Issue(8, "Ready to deploy", body, NOW, "app/github-actions", ("shipmill-proposal",), ())
    (row,) = proposal_rows([issue], "operate.yml", False, REPO, release_marks.proposal, None)
    assert row.detail.startswith("#8 v1.2.0: ") and row.named == (8,)
    ((action, about, step),) = steps(report(facts(row)))
    assert (action, about, step) == ("approve_promotion", f"{REPO}#8", row.fix)
    assert f"    approve promotion: {URL}/issues/8" in lines(facts(row))
    # operate idle: no proposal, so the row names none and status shows its detail
    idle = made("PROMOTION_DUE", "production", "operate would promote v1.2.0, but it never ran", "run it")
    said = "a promotion waits for approval: production operate would promote v1.2.0, but it never ran"
    assert steps(report(facts(idle))) == [("approve_promotion", said, "run it")]


def test_3818_an_unsplit_spec_row_carries_its_spec_and_status_lists_it() -> None:
    path = "docs/specs/001-unsplit.md"
    row = unsplit_row(REPO, "S-001", "Spec 1", path)
    assert (row.detail.split(" ")[:2], row.spec) == (["SPEC_UNSPLIT", "S-001"], "S-001")
    (work,) = report(facts(row)).next.items
    assert (work.kind, work.title) == (WorkKind.PLAN, "split spec S-001 into build issues")


def test_3818_a_shadowing_row_carries_its_finding_and_status_shows_it_without_the_fix() -> None:
    keyed = [("project", Path("/a")), ("local", Path("/b"))]
    versions = {keyed[0]: "0.9.0", keyed[1]: "0.73.1"}
    row = shadowing_row(keyed, versions, True, lambda _: True, lambda: ("uvx", "shipmill==0.82.0"))
    assert row is not None and row.detail == f"{row.finding}; {row.fix}"
    assert row.finding.startswith("2 project- or local-scope installs of shipmill@shipmill (0.9.0 to 0.73.1")
    said = f"project installs of the plugin hide the user's own: {row.finding}"
    assert steps(report(facts(row))) == [("do", said, row.fix)]


def test_3818_the_intake_rows_name_their_issues_in_the_order_their_detail_lists_them() -> None:
    text = intake_lines(
        line(9, "ACCEPTED", "opportunity"),
        line(5, "ACCEPTED", "opportunity"),
        line(3, handed=ago(25)),
        line(7, handed=ago(48)),
    )
    rows = by_state(feedback_rows(text, "o/r", FEEDBACK_NOW))
    assert (rows["SPEC_DUE"].detail, rows["SPEC_DUE"].named) == ("ACCEPTED #5 #9", (5, 9))
    assert (rows["FEEDBACK_DUE"].detail, rows["FEEDBACK_DUE"].named) == ("NEW_FEEDBACK #7 #3", (7, 3))


def test_3818_the_new_fields_join_no_comparison_and_only_their_state_has_them() -> None:
    assert made("BOT_FAILED", REPO, "failure: u", "rerun", run="u") == WatchRow(
        "BOT_FAILED", REPO, "failure: u", True, fix="rerun"
    )
    for given in ({"run": "u"}, {"spec": "S-1"}, {"finding": "f"}):
        with pytest.raises(ValueError, match="as what its detail says"):
            made("HOLD", "#3", "freeze", "lift it", **given)  # type: ignore[arg-type]
