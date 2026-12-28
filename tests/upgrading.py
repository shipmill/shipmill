"""`shipmill upgrade` run on a checkout with stand-ins for GitHub, what it prints on stdout: its text, or
with `--json` the list or the object a test reads. A refusal is raised"""

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

from shipmill.commands import upgrade
from shipmill.domain.items.change import Change
from shipmill.domain.items.label_registry import UPGRADE
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.ops.upgrade_issue import UpgradeIssues
from shipmill.present.render import json_of
from shipmill.views import View

from .conftest import FakeGitHub
from .moved_commands import ran


class InJob:
    """A stand-in's issues as a job writes them, no item cache behind them"""

    wrote: Sequence[Change] = ()

    def __init__(self, github: UpgradeIssues) -> None:
        self.labelled_issues = github.labelled_issues
        self.create_issue = github.create_issue
        self.update_issue = github.update_issue
        self.close_issue = github.close_issue
        self.remove_label = github.remove_label


def with_git(root: Path) -> None:
    if not (root / ".git").exists():
        subprocess.run(["git", "init", "-q", str(root)], check=True)


def upgraded(root: Path, *argv: str, github: FakeGitHub | None = None) -> int:
    with_git(root)
    hub = github or FakeGitHub()

    def issues(top: Path) -> Sequence[LabelledIssue]:
        return hub.labelled_issues(UPGRADE)

    asked = [word for word in argv if word != "--json"]
    done = upgrade.run(["--repo", str(root), *asked], issues, lambda top: InJob(hub))
    if "--json" not in argv:
        view = View.of(done)
        assert view.exception is not None
        print("\n".join(view.exception(done, ())))
        return 0
    found = json_of(done)
    match done:
        case upgrade.Upgrades():
            print(json.dumps(found["upgrades"]))
        case upgrade.UpgradesProposed():
            print(json.dumps(found["proposed"]))
        case _:
            print(json.dumps(found))
    return 0


def refusal(root: Path, *argv: str) -> str:
    """Why `upgrade` stopped with exit 2: a line on stderr, on a terminal or off one"""
    with_git(root)
    done = ran("--repo", str(root), "upgrade", *argv)
    assert (done.code, done.out) == (2, ""), done
    return done.err
