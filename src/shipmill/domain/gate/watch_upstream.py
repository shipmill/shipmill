"""Spec 169 slice 19 (S-169-30): the watch's rows of a product's upstream reports (spec 038), from `state
upstream`'s rows. Each names its reports as owner/repo#N, never a report's text or note (D-16)"""

from collections.abc import Sequence

from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_tiers import skill_fix
from shipmill.domain.items.upstream_reports import ACTION, ReportRow, ReportState


def upstream_unreadable_row(repo: str, error: str, shipmill: str) -> WatchRow:
    """UPSTREAM_UNREADABLE: the read failed (a gh error, a `shipmill gh --product` refusal, a config it
    refuses), so the reports weren't read; the rest of the watch stands, as for CHAIN_UNREADABLE. The detail
    is the error's first line; the fix reruns `state upstream` in the repo's checkout to see it, from the repo
    and shipmill, how a person runs the CLI, alone: no path into one checkout or install (#3921)"""
    lines = [line.strip() for line in error.splitlines() if line.strip()]
    first = next((line for line in lines if line.startswith("error:")), lines[0] if lines else "no error output")
    fix = f"see why, in its checkout: {shipmill} state upstream {repo}"
    return made("UPSTREAM_UNREADABLE", repo, first, fix)


def upstream_report_rows(repo: str, reports: Sequence[ReportRow], shipmill: str) -> list[WatchRow]:
    """UPSTREAM_DUE (the reports the coordinator routes, takes the answer of, closes, or runs or follows
    up the ## Check of, spec 042), UPSTREAM_ASKED (a question the maintainer owes), UPSTREAM_CHILD_UNREADABLE
    (a child outside the product a person takes off or gets back, D-243), and UPSTREAM_UNTRUSTED (reports by
    an author the coordinator doesn't trust, D-16). shipmill is how a person runs the CLI"""
    listed: dict[ReportState, list[str]] = {}
    for report in reports:
        listed.setdefault(report.state, []).append(report.ref)
    due = "; ".join(f"{s} {' '.join(listed[s])}" for s in ACTION if s in listed)
    rows = []
    if due:
        rows.append(made("UPSTREAM_DUE", repo, due, skill_fix("github-issue-triage", repo)))
    if asked := " ".join(listed.get(ReportState.ASKED, ())):
        rows.append(made("UPSTREAM_ASKED", repo, asked, f"answer the needs-decision question on {asked}"))
    if stuck := " ".join(listed.get(ReportState.CHILD_UNREADABLE, ())):
        see = f"see each one's child with `{shipmill} state upstream {repo}`"
        fix = f"{see}, then `{shipmill} unlink` it in the report's repo"
        rows.append(made("UPSTREAM_CHILD_UNREADABLE", repo, stuck, fix))
    if untrusted := " ".join(listed.get(ReportState.UNTRUSTED, ())):
        review = f"review them in an interactive session: {skill_fix('github-issue-triage', repo)}"
        rows.append(made("UPSTREAM_UNTRUSTED", repo, untrusted, review))
    return rows
