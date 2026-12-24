"""One repo's read, a step at a time: a step that fails, or prints what fleet can't read, is that repo's
REPO_ERROR, and the other repos are still read (S-001-5, S-069-10, #3446)"""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.item_rules import RulesFailed

REPO_ERROR = "REPO_ERROR"

CLONE = "gh repo clone"
WATCH = "watch_state.py"
METRICS = "metrics.py"
TRIAGE = "triage_state.py"
INTAKE = "intake_state.py"
ROLES = "shipmill roles --flags"
GRAPHQL = "gh api graphql"
INCIDENTS = "incident label"


class Outcome(StrEnum):
    """What the fleet's reads came to, which is the exit code: nothing owed 0, something owed 1, a read that
    failed 2, whatever the others found"""

    CLEAR = "clear"
    ACTION = "action"
    FAILED = "failed"

    @classmethod
    def of(cls, failed: bool, action: bool) -> Outcome:
        return cls.FAILED if failed else cls.ACTION if action else cls.CLEAR


class StepFailed(ShipmillError):
    """The step of one repo's read that failed, and the first line of why"""

    def __init__(self, step: str, why: str) -> None:
        lines = [line.strip() for line in why.splitlines() if line.strip()]
        super().__init__(lines[0] if lines else step)
        self.step = step


@dataclass(frozen=True, slots=True)
class RepoError:
    """The repo whose read failed, the step that did, and the error's first line"""

    repo: str
    step: str
    error: str

    @classmethod
    def of(cls, repo: str, failed: StepFailed) -> RepoError:
        return cls(repo, failed.step, str(failed))


@contextmanager
def step(name: str) -> Iterator[None]:
    """What the block refuses is the failure of this step, unless it names its own"""
    try:
        yield
    except StepFailed:
        raise
    except (ShipmillError, RulesFailed) as exc:
        raise StepFailed(name, str(exc)) from exc


def decoded(text: str, what: str, name: str) -> Any:
    """The JSON a step printed; what is the step and its repo, as the failure names them"""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise StepFailed(name, f"error: {what} printed {text[:200]!r}, not JSON") from None


@dataclass(frozen=True, slots=True)
class Ended:
    """How a step's run ended: its exit, what it printed, and why it failed, empty when it gave no reason"""

    step: str
    code: int
    out: str
    why: str = ""

    def printed(self, codes: tuple[int, ...] = (0,)) -> str:
        """What it printed, once it ended with one of codes; any other exit is the step's failure"""
        if self.code not in codes:
            raise StepFailed(self.step, self.why or f"{self.step} exited {self.code}")
        return self.out

    def answer(self, *keys: str) -> dict[str, Any]:
        """The object a moved command printed (O-1), with keys in it and a state on each row. Exit 1 is a
        report with something to do and an unexpected failure alike, so output of any other shape is refused
        and never read as a repo with nothing open (Q-1)"""
        try:
            found = json.loads(self.out)
        except json.JSONDecodeError:
            found = None
        if (
            self.code in (0, 1)
            and isinstance(found, dict)
            and found.get("ok") is True
            and set(found) >= set(keys)
            and stated(found["rows"])
            and (found.get("plans") is None or stated(found["plans"]))  # null where --plans wasn't given
        ):
            return found
        prefix = "error: " if self.step == WATCH else ""
        if self.why:
            raise StepFailed(self.step, prefix + self.why)
        if self.code not in (0, 1):
            raise StepFailed(self.step, f"{self.step} exited {self.code}")
        shown = (
            f"it printed {self.out[:200]!r}, not its result" if prefix and self.out.strip() else "it printed no result"
        )
        raise StepFailed(self.step, prefix + shown)


def stated(rows: object) -> bool:
    """Whether these are a state read's rows, each an object with its state"""
    return isinstance(rows, list) and all(isinstance(row, dict) and isinstance(row.get("state"), str) for row in rows)
