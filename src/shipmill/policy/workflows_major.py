"""The upgrade `workflows-major` (S-175-12): the workflows that call shipmill's move from the major version
they pin to the running one's. It edits workflow files and never the config, so it is no `Upgrade`. A
major version below the running one's is all it looks at: a repository that pins `@v1` is up to date
for every 1.x, and no 0.x offers it"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from shipmill.domain.release.version import Version
from shipmill.domain.release.workflow_pin import Pin, pins
from shipmill.policy.upgrade import UpgradeId

WORKFLOWS_MAJOR = UpgradeId("workflows-major")

type Workflows = Callable[[], Mapping[str, str]]
"""The repository's workflow files, each text by its path, read when asked"""


@dataclass(frozen=True, slots=True)
class WorkflowsMajor:
    """The upgrade for one repository: the major version its workflows move to, and the pins below it"""

    major: int
    below: tuple[Pin, ...]

    @classmethod
    def of(cls, running: Version, workflows: Workflows) -> WorkflowsMajor | None:
        """What the running shipmill offers; None for one whose major version nothing can pin below: 0.x,
        and a pre-release of X.0.0, whose tag `vX` isn't there yet. The files are read only past that"""
        first = running.minor == running.patch == 0 and (running.pre is not None or running.dev is not None)
        major = running.major - 1 if first else running.major
        if major < 1:
            return None
        return cls(major, tuple(pin for pin in pins(workflows()) if pin.major < major))

    @property
    def id(self) -> UpgradeId:
        return WORKFLOWS_MAJOR

    @property
    def version(self) -> Version:
        """The release that began the major version, which its issue's pair records"""
        return Version(self.major, 0, 0)

    @property
    def pending(self) -> bool:
        return bool(self.below)

    @property
    def paths(self) -> tuple[str, ...]:
        """The files whose `uses:` lines it changes"""
        return tuple(dict.fromkeys(pin.path for pin in self.below))

    @property
    def changes(self) -> str:
        return (
            f"the workflows that call shipmill's pin @v{self.major} instead of an older major version, and a local"
            " copy of the land job is written anew; nothing else changes"
        )

    @property
    def why(self) -> str:
        return (
            "an older major version's workflows stay at its last release, so the repository releases with a shipmill"
            " that gets no more fixes"
        )

    @property
    def off(self) -> str:
        return "put the older major version back in each `uses:` line"

    def record(self) -> dict[str, object]:
        """The upgrade as JSON, under the keys of `Upgrade.record`: it has no config line"""
        return {
            "id": str(self.id),
            "version": str(self.version),
            "table": None,
            "into": None,
            "line": "",
            "lines": [],
            "removes": None,
            "drops": None,
            "removed_lines": [],
            "files": list(self.paths),
            "changes": self.changes,
            "why": self.why,
            "off": self.off,
        }
