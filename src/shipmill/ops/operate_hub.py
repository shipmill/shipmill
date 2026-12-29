"""What `shipmill operate` asks of GitHub and of its checkout, as protocols: `forge.operate_gh` and `host.git`
implement them"""

from collections.abc import Mapping, Sequence
from typing import Protocol

from shipmill.domain.release.deployment import Deployment, DeploymentState, DeploymentStatus, StartedRun
from shipmill.domain.release.incident_issue import IncidentIssue
from shipmill.domain.release.rollback_mark import RollbackMark
from shipmill.domain.release.tag import Tag
from shipmill.ops.release_proposal import ProposalHub


class Starts(Protocol):
    """What starts a deploy or a rollback: the App's token when operate.yml minted one, so a deploy guard can
    admit it (#2276, D-141), else the workflow's"""

    def dispatch(self, workflow: str, ref: str, tag: str | None, inputs: Mapping[str, str] | None = None) -> str | None:
        """Start the workflow on the ref, with the inputs, and the tag as one when there is one; the run's
        URL when GitHub tells it"""
        ...

    def move_branch(self, branch: str, sha: str) -> None:
        """Point the branch at the commit by force, creating it when it isn't there"""
        ...


class OperateHub(ProposalHub, Starts, Protocol):
    """What a pass reads and writes with the workflow's own token"""

    def open_issues(self, label: str) -> list[str]:
        """`#N title` of each open issue with the label"""
        ...

    def labelled_issues(self, label: str) -> Sequence[IncidentIssue]:
        """The issues with the label, open and closed, newest first"""
        ...

    def comment_issue(self, number: int, body: str) -> None: ...

    def pull_body(self, number: int) -> str:
        """The pull request's body; '' for a number that names an issue"""
        ...

    def deployments(self, environment: str) -> list[Deployment]:
        """The environment's deployments, newest first"""
        ...

    def deployment_statuses(self, deployment: int) -> list[DeploymentStatus]:
        """The deployment's statuses, oldest first"""
        ...

    def rollback_marks(self, environment: str) -> list[RollbackMark]:
        """The marks of rollbacks started with no incident, on the environment's newest deployments, newest
        first, in one read whatever runs there now (#3814)"""
        ...

    def create_deployment_status(self, deployment: int, state: DeploymentState, description: str) -> None: ...

    def workflow_runs(self, workflow: str, ref: str) -> list[StartedRun]:
        """The workflow's runs on the branch or tag, newest first"""
        ...


class ReleaseGit(Protocol):
    """The checkout, which holds the release tags"""

    def tags(self) -> list[Tag]: ...

    def merged_pulls(self, since: str, rev: str) -> list[int]:
        """The pull requests merged between the two, newest first"""
        ...
