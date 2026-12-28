"""What a plan decides, as records: who started the run and how, a hotfix's pull requests, a release it
proposes, the decision with the outputs `prepare.yml` reads, and what it finds of the milestones.
`reconcile.release_plan` works them out"""

import datetime as dt
import json
import re
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.hub_items import OpenMilestone
from shipmill.domain.release.lane import Lane, Mode
from shipmill.domain.release.milestone_goal import GoalVerdict, ParkedMilestone
from shipmill.domain.release.version import Version

BREAKING = "a breaking change waits for the maintainer's decision"  # a breaking stable candidate's cause
# a GitHub login, or a bot's `<name>[bot]`: up to 39 letters, digits, hyphens, and underscores
# (an Enterprise Managed User's `<handle>_<shortcode>`), not led by a hyphen
_LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,38}(?:\[bot\])?")


class Event(StrEnum):
    PUSH = "push"
    SCHEDULE = "schedule"
    MANUAL = "workflow_dispatch"


def moment(text: str) -> dt.datetime:
    """--now's time"""
    now = dt.datetime.fromisoformat(text)
    if now.tzinfo is None:
        raise ShipmillError(f"--now needs a UTC offset, such as 2026-10-05T07:10:00+00:00; got {text!r}")
    return now


def pull_numbers(text: str) -> tuple[int, ...]:
    """The numbers of --hotfix-prs and --prs"""
    try:
        return tuple(int(p.lstrip("#")) for p in text.replace(",", " ").split())
    except ValueError:
        raise ShipmillError(f"pull request numbers are integers, such as 12,15; got {text!r}") from None


@dataclass(frozen=True, slots=True)
class Actor:
    """Who started the run ($GITHUB_TRIGGERING_ACTOR): a person, or a bot such as the App
    an agent writes as, whose login ends in `[bot]` (spec 029)"""

    login: str

    def __post_init__(self) -> None:
        if not _LOGIN.fullmatch(self.login):
            raise ShipmillError(f"--actor is a GitHub login, such as octocat or shipmill[bot]; got {self.login!r}")

    @property
    def is_bot(self) -> bool:
        return self.login.endswith("[bot]")

    def __str__(self) -> str:
        return self.login


@dataclass(frozen=True, slots=True)
class Hotfix:
    prs: tuple[int, ...]
    from_tag: str | None = None


@dataclass(frozen=True, slots=True)
class Proposal:
    """A due release shipmill doesn't make by itself, and why: a person starts the lane"""

    lane: Lane
    version: Version
    base: str
    cause: str  # "release autonomy is propose", "held by shipmill-hold #N", or BREAKING

    def as_dict(self) -> dict[str, str]:
        return {"lane": self.lane.value, "version": str(self.version), "base": self.base, "cause": self.cause}

    @classmethod
    def from_dict(cls, raw: object) -> Proposal:
        if not isinstance(raw, dict) or set(raw) != {"lane", "version", "base", "cause"}:
            raise ShipmillError(f"a proposal has lane, version, base, and cause; got {raw!r}")
        if not all(isinstance(v, str) and v for v in raw.values()):
            raise ShipmillError(f"a proposal's fields are non-empty strings; got {raw!r}")
        if raw["lane"] not in set(Lane):
            raise ShipmillError(f"a proposal's lane is one of {[ln.value for ln in Lane]}; got {raw['lane']!r}")
        return cls(Lane(raw["lane"]), Version.parse(raw["version"]), raw["base"], raw["cause"])


@dataclass(frozen=True, slots=True)
class Decision:
    mode: Mode
    action: str  # "release", "propose", or "skip"
    reason: str
    lane: Lane | None = None
    version: Version | None = None
    base: str = ""
    merges: tuple[str, ...] = ()  # a hotfix's merge commits, in PR order
    prs: tuple[int, ...] = ()
    proposals: tuple[Proposal, ...] = ()  # with action "propose", or a breaking stable one beside a release

    def outputs(self) -> dict[str, str]:
        return {
            "mode": self.mode.value,
            "action": self.action,
            "reason": self.reason,
            "lane": self.lane.value if self.lane else "",
            "version": str(self.version) if self.version else "",
            "base": self.base,
            "merges": " ".join(self.merges),
            "prs": " ".join(str(p) for p in self.prs),
            "proposals": json.dumps([p.as_dict() for p in self.proposals]) if self.proposals else "",
        }


@dataclass(frozen=True, slots=True)
class MilestoneWaiting:
    """A lane's milestone with no open issues whose goal isn't done (spec 022), or whose open
    issues are each a hold (spec 068): what holds it"""

    lane: Lane
    verdict: GoalVerdict | ParkedMilestone


@dataclass(frozen=True, slots=True)
class MilestoneOvertaken:
    """An open milestone whose version a stable tag already took, and the version the lane
    would cut next, which the milestone is renamed to (spec 022)"""

    lane: Lane
    milestone: OpenMilestone
    version: Version  # the milestone's own, tagged already
    next: Version


@dataclass(frozen=True, slots=True)
class MilestoneReleased:
    """An open milestone titled a stable version whose tag exists, with no open issues: its
    release shipped it and GitHub left it open, so it is closed (spec 068)"""

    lane: Lane
    milestone: OpenMilestone
    version: Version


@dataclass(frozen=True, slots=True)
class MilestoneMissing:
    """No open milestone is titled a stable version above the newest stable tag, so the lane
    has none to wait on; the version it cuts next, whose milestone the maintainer may create
    (spec 068, D-32)"""

    lane: Lane
    newest: Version | None  # the newest stable tag's version, None before the first
    next: Version


type MilestoneFinding = MilestoneWaiting | MilestoneOvertaken | MilestoneReleased | MilestoneMissing
