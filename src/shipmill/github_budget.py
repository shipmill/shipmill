"""Spec 114: one budget per GitHub limit on a host, run by `python -m shipmill.github_budget run
--bucket B --priority P -- GH ARGS`, the command the session's gh helper and a tick's `gh` shim
write.

Spec 166 (F-1 to F-5, O-9, build 9) lifted the budget into `forge.budget`: its record folder is
`BudgetRecord` there (`Ledger` here) and a call it holds back `BudgetHold` (`Refusal` here). This
module imports each name back, so its importers keep working until each moves, and keeps what
reads the host's state folder, which forge is given (F-5): `ledger_dir` and the entry point."""

import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from shipmill.claude_pause import pauses_dir
from shipmill.forge import budget
from shipmill.forge.budget import AMBIGUOUS_WAITS as AMBIGUOUS_WAITS
from shipmill.forge.budget import BUDGET_ENV as BUDGET_ENV
from shipmill.forge.budget import GH_SPENT as GH_SPENT
from shipmill.forge.budget import HOST as HOST
from shipmill.forge.budget import LIMIT_TRIES as LIMIT_TRIES
from shipmill.forge.budget import ORDER as ORDER
from shipmill.forge.budget import PAST_RESET_SPREAD as PAST_RESET_SPREAD
from shipmill.forge.budget import PRIMARY as PRIMARY
from shipmill.forge.budget import PRIORITY_ENV as PRIORITY_ENV
from shipmill.forge.budget import RATE_LIMIT as RATE_LIMIT
from shipmill.forge.budget import RATE_LIMITED as RATE_LIMITED
from shipmill.forge.budget import RATE_QUERY as RATE_QUERY
from shipmill.forge.budget import READ_SPREAD as READ_SPREAD
from shipmill.forge.budget import REFUSED_EXIT as REFUSED_EXIT
from shipmill.forge.budget import REPORT_SECONDARY_WAITS as REPORT_SECONDARY_WAITS
from shipmill.forge.budget import RESERVES as RESERVES
from shipmill.forge.budget import RESOURCES as RESOURCES
from shipmill.forge.budget import SECONDARY as SECONDARY
from shipmill.forge.budget import SECONDARY_WAITS as SECONDARY_WAITS
from shipmill.forge.budget import SESSION_WAIT as SESSION_WAIT
from shipmill.forge.budget import SHIMS as SHIMS
from shipmill.forge.budget import STALE as STALE
from shipmill.forge.budget import TIMED_OUT as TIMED_OUT
from shipmill.forge.budget import TURN_POLL as TURN_POLL
from shipmill.forge.budget import TURN_WAIT as TURN_WAIT
from shipmill.forge.budget import WAIT_MAX as WAIT_MAX
from shipmill.forge.budget import WRITE_GAP as WRITE_GAP
from shipmill.forge.budget import WRITE_SPREAD as WRITE_SPREAD
from shipmill.forge.budget import Bucket as Bucket
from shipmill.forge.budget import Budget as Budget
from shipmill.forge.budget import BudgetHold as BudgetHold
from shipmill.forge.budget import BudgetRecord as BudgetRecord
from shipmill.forge.budget import Clock as Clock
from shipmill.forge.budget import Failure as Failure
from shipmill.forge.budget import GhRun as GhRun
from shipmill.forge.budget import GraphqlProbe as GraphqlProbe
from shipmill.forge.budget import Outcome as Outcome
from shipmill.forge.budget import Priority as Priority
from shipmill.forge.budget import Probe as Probe
from shipmill.forge.budget import Ran as Ran
from shipmill.forge.budget import Record as Record
from shipmill.forge.budget import Waits as Waits
from shipmill.forge.budget import admit as admit
from shipmill.forge.budget import call as call
from shipmill.forge.budget import call_ran as call_ran
from shipmill.forge.budget import failure_of as failure_of
from shipmill.forge.budget import gh_probe as gh_probe
from shipmill.forge.budget import graphql_probe as graphql_probe
from shipmill.forge.budget import includes as includes
from shipmill.forge.budget import priority_of as priority_of
from shipmill.forge.budget import rate_budget as rate_budget
from shipmill.forge.budget import reading_of as reading_of
from shipmill.forge.budget import reads_stdin as reads_stdin
from shipmill.forge.budget import run_by_policy as run_by_policy
from shipmill.forge.budget import run_relayed as run_relayed
from shipmill.forge.budget import shim_text as shim_text
from shipmill.forge.budget import spawn as spawn
from shipmill.forge.budget import spends as spends
from shipmill.forge.budget import unsure_line as unsure_line
from shipmill.forge.budget import write_shim as write_shim

Ledger = BudgetRecord  # the old tree's name for the per-bucket record folder (F-3)
Refusal = BudgetHold  # and for a call the budget holds back (O-9)


def ledger_dir(environ: Mapping[str, str], home: Path) -> Path:
    """`$XDG_STATE_HOME/shipmill/host/github`, beside spec 095's host pauses"""
    return pauses_dir(environ, home).parent / "host" / "github"


def main(
    argv: Sequence[str] | None = None,
    environ: Mapping[str, str] | None = None,
    *,
    pause: Callable[[float], None] = time.sleep,
    terminal: Callable[[], bool] | None = None,
) -> int:
    """`python -m shipmill.github_budget run --bucket B --priority P -- GH ARGS`: `forge.budget`'s
    main, on the host's budget folder (`ledger_dir`)"""
    return budget.main(argv, environ, pause=pause, terminal=terminal, folder=lambda env: ledger_dir(env, Path.home()))


if __name__ == "__main__":
    sys.exit(main())
