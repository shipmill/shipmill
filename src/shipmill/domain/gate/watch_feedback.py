"""Spec 169 slice 19 (S-169-30): the watch's rows of product feedback (spec 074): the accepted
opportunities the spec gate hasn't taken and the requests triage handed over a day ago. Each takes
`state intake`'s rows; none shows an issue's text (D-16). Lifted from `state/watch.py`.
"""

import dataclasses
import datetime as dt
from dataclasses import dataclass

from shipmill.domain.gate.watch_facts import parse_time
from shipmill.domain.gate.watch_plans import PLAN_OPEN, IntakeShown, opener_trusted
from shipmill.domain.gate.watch_row import FEEDBACK_DUE, WatchRow, made
from shipmill.domain.gate.watch_tiers import skill_fix

FEEDBACK_AFTER = dt.timedelta(hours=24)  # the wait after triage's hand-off before an intake pass is due
SPEC_DUE = "SPEC_DUE"
NEW_FEEDBACK = "NEW_FEEDBACK"
ACCEPTED = "ACCEPTED"


@dataclass(frozen=True)
class Feedback:
    """What the feedback rows add to the report (spec 074)"""

    rows: list[WatchRow]  # SPEC_DUE and FEEDBACK_DUE, at most one of each per repo
    untrusted: frozenset[int]  # with trusted_only, the outsiders' requests and opportunities


def feedback_rows(
    shown: IntakeShown, repo: str, now: dt.datetime, bot_login: str | None = None, trusted_only: bool = False
) -> Feedback:
    """SPEC_DUE names every ACCEPTED opportunity, oldest (lowest number) first, for triage's spec gate.
    FEEDBACK_DUE names every NEW_FEEDBACK issue triage handed over at least FEEDBACK_AFTER before now,
    oldest hand-off first, for one intake pass; one handed over later, one triage never handed over
    (handed null), and a discussion are in no row. Under [autonomy] intake = "observe" FEEDBACK_DUE is
    report-only. With trusted_only, a request or opportunity whose opener isn't trusted (opener_trusted) is
    in neither row and in untrusted (D-16)"""
    accepted: list[int] = []
    due: list[tuple[dt.datetime, int]] = []
    untrusted: set[int] = set()
    for row in shown.rows:
        if row.state not in (NEW_FEEDBACK, ACCEPTED) or row.kind == "discussion":
            continue  # triage never hands a discussion over: in no row
        if trusted_only and not opener_trusted(row, bot_login):
            untrusted.add(row.number)
        elif row.state == ACCEPTED:
            accepted.append(row.number)
        elif row.handed is not None and now - parse_time(row.handed) >= FEEDBACK_AFTER:
            due.append((parse_time(row.handed), row.number))
    rows = []
    if accepted:  # #3818: each row names its issues, the detail lists them
        opportunities = tuple(sorted(accepted))
        listed = " ".join(f"#{n}" for n in opportunities)
        fix = skill_fix("github-issue-triage", repo)
        rows.append(made(SPEC_DUE, repo, f"{ACCEPTED} {listed}", fix, named=opportunities))
    if due:
        requests = tuple(n for _, n in sorted(due))
        listed = " ".join(f"#{n}" for n in requests)
        fix = skill_fix("product-intake", repo)
        rows.append(
            made(FEEDBACK_DUE, repo, f"{NEW_FEEDBACK} {listed}", fix, report_only=shown.observe, named=requests)
        )
    return Feedback(rows, frozenset(untrusted))


def with_named(row: WatchRow) -> WatchRow:
    """#3843: a swept row with the issues it names: sweep.json keeps a row's detail and none of its fields
    (#3818). The detail is the state's word and the issues, as `feedback_rows` writes it, or a PLAN_OPEN row's
    plans alone, as `plans_waiting` does"""
    if row.state not in (SPEC_DUE, FEEDBACK_DUE, PLAN_OPEN) or row.named:
        return row
    words = row.detail.split(" ")[0 if row.state == PLAN_OPEN else 1 :]
    return dataclasses.replace(row, named=tuple(int(n.removeprefix("#")) for n in words))
