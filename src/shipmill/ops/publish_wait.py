"""How `land` waits for a release's publish before it starts the lane's after_publish workflows, which move
the release's references (D-50): each run it started has passed, and PyPI serves the version"""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.plugin_install import PYPI_PROJECT
from shipmill.domain.release.version import Version
from shipmill.domain.release.workflow_run import Missing, RunState
from shipmill.policy.settings import Settings

PUBLISH_TIMEOUT = 30 * 60.0
"""Seconds land waits for the publish runs and PyPI, together"""
PUBLISH_POLL = 15.0
"""Seconds between two reads of a run or of PyPI"""
_RUN_URL = re.compile(r"/actions/runs/(?P<id>\d+)$")


class RunStates(Protocol):
    def run_state(self, run: int) -> RunState:
        """Where the workflow run with the id stands; Missing for one GitHub doesn't serve"""
        ...


@dataclass(frozen=True, slots=True)
class Waiting:
    """How land waits: PyPI's HTTP status for a URL (a ShipmillError when no answer comes back), a
    monotonic clock, and a sleep, so a test waits without sleeping"""

    pypi: Callable[[str], int]
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    timeout: float = PUBLISH_TIMEOUT
    poll: float = PUBLISH_POLL


@dataclass(frozen=True, slots=True)
class PublishWait:
    """One release's wait: when it gives up, and what a failed wait leaves undone, for its error: the
    after_publish workflows and the commands that start them by hand"""

    waiting: Waiting
    deadline: float  # on Waiting's clock
    workflows: tuple[str, ...]
    fix: str

    @classmethod
    def of(cls, waiting: Waiting, policy: Settings, workflows: tuple[str, ...], version: Version) -> PublishWait:
        runs = "; ".join(f"gh workflow run {w} --ref {policy.branch} -f tag={version.tag}" for w in workflows)
        fix = f"once {version.tag} is published, run {runs}"
        return cls(waiting, waiting.clock() + waiting.timeout, workflows, fix)

    @property
    def over(self) -> bool:
        return self.waiting.clock() >= self.deadline

    def say(self, problem: str) -> ShipmillError:
        names = ", ".join(self.workflows)
        return ShipmillError(
            f"{problem}; {names} not started, so the references stay on the previous release: {self.fix}"
        )

    def run(self, hub: RunStates, workflow: str, url: str | None) -> None:
        """Wait for the run land started to succeed; the run is the one GitHub named when it was
        dispatched, never the newest of its workflow. GitHub answers 404 for a run it named seconds
        before (#1467), so a Missing read is read again, on the same deadline"""
        found = _RUN_URL.search(url or "")
        if found is None:
            raise self.say(f"dispatching {workflow} named no run ({url!r}), so land can't wait for it")
        for_ = f"{self.waiting.timeout:.0f}s"
        while True:
            try:
                state = hub.run_state(int(found["id"]))
            except Missing as exc:
                if self.over:
                    raise self.say(f"GitHub never served {workflow} run {url} within {for_} ({exc})") from exc
            except ShipmillError as exc:
                raise self.say(f"{workflow} run {url} can't be read: {exc}") from exc
            else:
                if state.done:
                    break
                if self.over:
                    raise self.say(f"{workflow} run {url} is still {state.status} after {for_}")
            self.waiting.sleep(self.waiting.poll)
        if state.conclusion != "success":
            raise self.say(f"{workflow} run {url} ended {state.conclusion or 'without a conclusion'}")

    def index(self, project: str, version: Version) -> None:
        """Wait for PyPI to serve the project at the version: 200 for its release JSON"""
        url = PYPI_PROJECT.format(name=project, version=version)
        while True:
            try:
                status = self.waiting.pypi(url)
            except ShipmillError as exc:
                answer = f"no answer ({exc})"
            else:
                if status == 200:
                    return
                answer = f"HTTP {status}"
            if self.over:
                raise self.say(f"PyPI still answers {answer} for {url} after {self.waiting.timeout:.0f}s")
            self.waiting.sleep(self.waiting.poll)
