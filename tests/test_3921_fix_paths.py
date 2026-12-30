"""#3921: a watch row's fix names the pinned CLI, never a path into the checkout or install that wrote it, so the
report status keeps (store/kept_report.py) reads the same from any checkout, after that one is gone"""

import datetime as dt
from pathlib import Path

from shipmill.commands import state_watch
from shipmill.commands.script_chains_show import Chain, Outcome
from shipmill.commands.script_trends import Trends
from shipmill.domain import ShipmillError
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.grammar import RepoName
from shipmill.domain.items.chain import ChainScope
from shipmill.domain.measures.drift import Drift, Series, Tier
from shipmill.policy.trends import TrendsConfig

from . import chains_out, watch_out
from .test_upstream_state import CONFIG, HOME, answering
from .test_watch_trends import configured

CLI = watch_out.fix_cli()


def walked(scope: ChainScope) -> Chain:
    """A walk with a loop through another repo and a head idle 10 days"""
    rows = (
        chains_out.row("o/r#3", cycle=["o/r#3", "x/b#2", "o/r#3"]),
        chains_out.row("o/r#1", held=2, idle_days=10, waiting_for="agent"),
    )
    return Chain("script chains show", Outcome.ACTION, rows, ())


def failed(scope: ChainScope) -> Chain:
    raise ShipmillError("gh: boom")


def drifting(repo: RepoName, config: TrendsConfig, end: dt.datetime) -> Trends:
    found = Drift(Series.CI_PASS_RATE, Tier.REPORT, "", 0.5, 0.95, 0.05, 9.0, False, 8, (), ())
    return Trends("script trends", "o/r", end, 7, 8, 1.0, 2.0, (found,))


def no_path(row: WatchRow) -> None:
    assert row.fix is not None
    words = row.fix.split()
    assert not [w for w in words if w.startswith("/") or str(state_watch.SKILLS) in w], row.fix
    assert ".py" not in row.fix and "uv run" not in row.fix, row.fix


def test_3921_the_chain_rows_fix_with_the_pinned_cli() -> None:
    rows = state_watch.chain_read("o/r", ["o/r#1", "o/r#3"], None, walked, stalled=True).rows
    assert {r.state: r.fix for r in rows} == {
        "CHAIN_CYCLE": f"answer which link is wrong and remove it: {CLI} script chains show o/r#3",
        "CHAIN_STALLED": f"see its chain: {CLI} script chains show o/r#1",
    }
    (unread,) = state_watch.chain_read("o/r", ["o/r#1"], None, failed).rows
    assert unread.fix == f"see why: {CLI} script chains show --trusted-only o/r#1"
    for row in [*rows, unread]:
        no_path(row)


def test_3921_the_upstream_row_fixes_with_the_pinned_cli(tmp_path: Path) -> None:
    w = watch_out.configured(CONFIG, tmp_path, repo=HOME)
    (unread,) = state_watch.upstream_rows(w, answering(ShipmillError("gh: boom"))[0])
    assert unread.fix == f"see why, in its checkout: {CLI} state upstream {HOME}"
    no_path(unread)


def test_3921_the_drift_row_fixes_with_the_pinned_cli(tmp_path: Path) -> None:
    (drift,) = watch_out.trends_rows("o/r", configured(tmp_path), dt.datetime.now(dt.UTC), drifting)
    assert drift.fix == f"{CLI} script trends o/r --repo-dir ."
    no_path(drift)
