"""`shipmill autonomy` (spec 040): how far shipmill goes by itself at each stage, from the config
committed at `--ref`, and the hold that lowers it, read from the open shipmill-hold issues. A hold
that can't be read is refused, since a level under an unknown hold is unknown"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.forge.repo_gh import RepoGh
from shipmill.policy.autonomy import EnvironmentName, Hold, StageLevel
from shipmill.store import checkout

NAME = "autonomy"
HELP = "each stage's autonomy level, configured and under an open shipmill-hold issue (spec 040)"


class Issues(Protocol):
    def open_issues(self, label: str) -> list[str]:
        """`#N title` of each open issue with the label"""


@dataclass(frozen=True, slots=True)
class Autonomy(ops.Result):
    """The open shipmill-hold issues as `#N title`, every stage's level, and the config's refused keys
    (S-052-11)"""

    hold: tuple[str, ...]
    stages: tuple[StageLevel, ...]
    refused: tuple[Mapping[str, str], ...]


def read(settings: policy.Settings, issues: Issues) -> Autonomy:
    hold = Hold.read(issues)
    stages = settings.autonomy.levels(hold, [EnvironmentName(name) for name in settings.environments])
    return Autonomy(NAME, hold.issues, stages, tuple(key.record() for key in settings.refused))


def run(argv: Sequence[str], issues: Callable[[Path], Issues] = RepoGh) -> Autonomy:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("--ref", default="origin/HEAD", help="the ref whose config is read (default: origin/HEAD)")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    return read(checkout.settings_at(root, args.ref), issues(root))
