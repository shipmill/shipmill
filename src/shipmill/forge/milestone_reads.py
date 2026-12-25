"""Spec 022's and 068's milestone rows, which `shipmill milestones` prints and `state watch` reads from
it (#475): the planner's milestone findings for the lanes with milestone = true, read at the branch
releases land on. Moved from `status` (spec 169, slice 20), which reads none of them itself;
`milestones` moves with the releases in 4.4"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.policy.settings import Policy
from shipmill.policy.table import CONFIG_PATH, raw

if TYPE_CHECKING:
    from shipmill.github import GitHub
    from shipmill.planner import MilestoneFinding

MILESTONE_WAITING = "MILESTONE_WAITING"
MILESTONE_OVERTAKEN = "MILESTONE_OVERTAKEN"
MILESTONE_RELEASED = "MILESTONE_RELEASED"
MILESTONE_MISSING = "MILESTONE_MISSING"


@dataclass(frozen=True, slots=True)
class MilestoneRow:
    """A spec 022 or 068 row as `shipmill milestones` prints it: MILESTONE_WAITING, a goal's
    milestone waiting on its specs or its holds (report only, no fix); MILESTONE_OVERTAKEN, an
    open milestone a stable tag took, with its number, the version to rename it to, and the
    rename; MILESTONE_RELEASED, an open milestone its release shipped, with its number and the
    close; or MILESTONE_MISSING, the version the lane cuts next and the create"""

    state: str
    milestone: str
    detail: str
    number: int | None = None
    next: str | None = None
    fix: str | None = None

    def row(self) -> WatchRow:
        """As one of the watch's rows"""
        return WatchRow(self.state, self.milestone, self.detail, False, fix=self.fix)

    def record(self) -> dict[str, object]:
        return {
            "state": self.state,
            "milestone": self.milestone,
            "detail": self.detail,
            "number": self.number,
            "next": self.next,
            "fix": self.fix,
        }

    def text(self) -> str:
        line = f"{self.state} {self.milestone}: {self.detail}"
        return line if self.fix is None else f"{line}\n  fix: {self.fix}"


def milestone_rows(repo: str, findings: Sequence[MilestoneFinding], command: str, app: bool) -> list[MilestoneRow]:
    """S-022-8, S-022-10, S-068-7, S-068-8, S-068-10: the planner's milestone findings as
    rows, the milestone the subject: a waiting goal's reasons or holds; the tag that overtook
    it, the version next, and the rename; the tag that shipped it and the close; or the
    version next and the create. Each fix is a write, so through `shipmill gh` (command is
    cli_command()'s form) as the App when [agents] app_id is set (D-14), and plain gh without
    it (S-037-12), where `shipmill gh` refuses a write; app is whether it is set"""
    from shipmill.planner import MilestoneMissing, MilestoneOvertaken, MilestoneReleased, MilestoneWaiting

    rows = []
    writer = f"{command} gh" if app else "gh"
    for f in findings:
        match f:
            case MilestoneWaiting():
                rows.append(MilestoneRow(MILESTONE_WAITING, f.verdict.milestone, f.verdict.reason))
            case MilestoneOvertaken():
                detail = f"{f.version.tag} exists; the {f.lane} lane cuts {f.next} next"
                number, title = f.milestone.number, str(f.next)
                rename = f"{writer} api -X PATCH repos/{repo}/milestones/{number} -f title={title}"
                rows.append(MilestoneRow(MILESTONE_OVERTAKEN, f.milestone.title, detail, number, title, rename))
            case MilestoneReleased():
                detail = f"{f.version.tag} exists and the milestone has no open issues: close it"
                number = f.milestone.number
                close = f"{writer} api -X PATCH repos/{repo}/milestones/{number} -f state=closed"
                rows.append(MilestoneRow(MILESTONE_RELEASED, f.milestone.title, detail, number, None, close))
            case MilestoneMissing():
                above = f"above {f.newest.tag}" if f.newest is not None else "titled a stable version"
                title = str(f.next)
                detail = (
                    f"no open milestone {above}: the {f.lane} lane cuts {title} next, and an accepted goal plan"
                    " may name it (D-38); creating it is the maintainer's step (D-32)"
                )
                create = f"{writer} api -X POST repos/{repo}/milestones -f title={title}"
                rows.append(MilestoneRow(MILESTONE_MISSING, title, detail, None, title, create))
    return rows


def _raw(root: Path) -> Mapping[str, object]:
    path = root / CONFIG_PATH
    return raw(path.read_text(encoding="utf-8"), str(CONFIG_PATH)) if path.is_file() else {}


def wants_milestones(root: Path) -> bool:
    """A lane of the checkout's config sets milestone = true: only then are milestones read"""
    lanes = _raw(root).get("lanes")
    return isinstance(lanes, dict) and any(
        isinstance(t, Mapping) and t.get("milestone") is True for t in lanes.values()
    )


def read_milestones(
    repo: str, root: Path, head: str, github: GitHub, now: dt.datetime, command: str
) -> tuple[list[MilestoneRow], str | None]:
    """Spec 022's rows for the lanes with milestone = true, from the planner the release runs,
    at head (the branch releases land on, fetched); none and nothing read without such a lane.
    The one source of the rows: `shipmill milestones` prints them, and `state watch` reads that
    (#475). A read that fails (a policy, a changelog, or a goal the plan can't read, or GitHub) is
    the second value: the plan's own error is BOT_PLAN_FAILED's already"""
    if not wants_milestones(root):
        return [], None
    from shipmill.agents import app_id_of
    from shipmill.host.git import Git
    from shipmill.planner import Planner

    try:
        policy = Policy.load(root / CONFIG_PATH)
        findings = Planner(Git(root, policy.bot_name, policy.bot_email), policy, github, now).milestone_findings(head)
    except ShipmillError as error:
        return [], str(error)
    return milestone_rows(repo, findings, command, app_id_of(root) is not None), None
