"""What the self-found hold reads of the work an issue is part of (spec 165): its spec file's status and
its plan's state, each read once a run.

Lifted from `state/triage.py` (spec 169, slice 8)"""

from collections.abc import Callable

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.triage_text import spec_status_of
from shipmill.forge.graphql_pages import Runner
from shipmill.forge.triage_reads import spec_text

type PlanState = Callable[[Runner, str, int, frozenset[str]], str | None]
"""The state intake reads a plan in: its runner, repo and number, and the maintainers whose relay counts"""


class LiveWork:
    """Spec 165: item_rules.WorkReads from GitHub, each spec file and plan read once"""

    def __init__(self, run: Runner, plan: PlanState, say: Callable[[str], object]) -> None:
        self.run, self.plan, self.say = run, plan, say
        self._specs: dict[tuple[str, str], str | None] = {}
        self._plans: dict[tuple[str, int], str | None] = {}

    def spec_status(self, repo: str, path: str) -> str | None:
        """Spec 165: the status line of the spec file at path on repo's default branch; None for
        none or no such file"""
        key = (repo.casefold(), path)
        if key not in self._specs:
            text = spec_text(self.run, repo, path)
            self._specs[key] = None if text is None else spec_status_of(text)
        return self._specs[key]

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        """Spec 165: the state intake reads plan repo#number in; None for no plan, and for one it
        can't read, with one line said: the issue stays held"""
        key = (repo.casefold(), number)
        if key not in self._plans:
            try:
                self._plans[key] = self.plan(self.run, repo, number, maintainers)
            except ShipmillError as error:
                self.say(f"plan {repo}#{number} can't be read, so its items stay held: {error}\n")
                self._plans[key] = None
        return self._plans[key]
