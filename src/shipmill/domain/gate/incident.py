"""What holds an otherwise READY pull request beside its own checks: an open incident on an environment's
latest deploy, which only a revert or a hotfix lands through (#1481)"""

from dataclasses import dataclass
from datetime import datetime

from shipmill.domain.grammar import HOTFIX_BASE, NAMED_COMMIT, RELEASE_BASE, REVERTS, whole_tag
from shipmill.domain.items.plan_section import unfenced
from shipmill.domain.items.pull_text import repairs_of

REVERT_TITLE = 'Revert "'  # GitHub's own revert pull request's title
INCIDENT_HOLDS = "#{number} is open on {environment}'s latest deploy, {deploy}: only a revert or a hotfix lands"


def is_revert(body: str) -> bool:
    """Whether the body has a `Reverts #N` line outside a fence (spec 058) and repairs a run: the revert
    `shipmill revert open` opens (spec 079)"""
    return bool(repairs_of(body)) and any(REVERTS.match(line) for line in unfenced(body))


def lands_through(title: str, branch: str, own_revert: bool, hotfix_lane: bool) -> bool:
    """Whether a pull request into branch lands while an incident is open: the App's revert, one titled as
    GitHub's own revert titles it, or a hotfix (into hotfix/*, or release/X.Y with [lanes.hotfix])"""
    if own_revert or title.startswith(REVERT_TITLE):
        return True
    return HOTFIX_BASE.fullmatch(branch) is not None or (hotfix_lane and RELEASE_BASE.fullmatch(branch) is not None)


@dataclass(frozen=True, slots=True)
class Deploy:
    """An environment's newest deployment, as GitHub lists it"""

    environment: str
    tag: str  # its ref, refs/tags/ left off
    sha: str
    started: datetime


@dataclass(frozen=True, slots=True)
class OpenIncident:
    """An open issue with the incident label"""

    number: int
    text: str  # its title and body
    opened: datetime

    def on(self, deploy: Deploy) -> bool:
        """Whether it is open on that deploy: opened after it started, or naming its tag or its commit (a
        short sha of 7 or more) as a whole word. An operate incident names the bad tag and the rollback's in
        its hidden line, so one a rollback left open still names it"""
        if self.opened >= deploy.started:
            return True
        if deploy.tag and whole_tag(deploy.tag).search(self.text):
            return True
        return any(deploy.sha.startswith(sha) for sha in NAMED_COMMIT.findall(self.text))

    def line(self, deploy: Deploy) -> str:
        shown = deploy.tag or deploy.sha[:7]
        return INCIDENT_HOLDS.format(number=self.number, environment=deploy.environment, deploy=shown)
