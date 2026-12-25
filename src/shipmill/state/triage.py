"""What the old readers still take from the triage read (spec 148, S-148-5): the names lifted into `domain`
and `forge`, each imported back, the roles' table and the runners. The command is `shipmill state triage`,
`commands/state_triage.py`, whose docstring defines each state.
"""

import datetime as dt
import importlib
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from types import ModuleType
from typing import Any, NoReturn

from shipmill import gh_call as gh_call_bridge
from shipmill import item_facts, model
from shipmill.domain.items.triage_text import decided_note as decided_note
from shipmill.domain.items.triage_text import decision_notes as decision_notes
from shipmill.domain.items.triage_text import replies as replies
from shipmill.domain.items.triage_text import spec_status_of
from shipmill.errors import ReleaseError
from shipmill.forge import triage_answers, triage_reads
from shipmill.forge.triage_queries import states_query as states_query
from shipmill.forge.triage_reads import read_states as read_states
from shipmill.forge.watch_reads import REST_COMMENT as REST_COMMENT
from shipmill.forge.watch_reads import rest_comments as rest_comments

# #3113: the item codec moved to item_facts; each name re-exported for the triage read's callers
from shipmill.item_facts import ANY_APP as ANY_APP
from shipmill.item_facts import COMMENT as COMMENT
from shipmill.item_facts import MAINTAINER as MAINTAINER
from shipmill.item_facts import PULL_DEPENDS as PULL_DEPENDS
from shipmill.item_facts import TRUSTED as TRUSTED
from shipmill.item_facts import WINDOW_INFO as WINDOW_INFO
from shipmill.item_facts import ThreadRead as ThreadRead
from shipmill.item_facts import app_texts as app_texts
from shipmill.item_facts import by_agent as by_agent
from shipmill.item_facts import comment_id as comment_id
from shipmill.item_facts import complete_thread as complete_thread
from shipmill.item_facts import holding_waits as holding_waits
from shipmill.item_facts import issue_waits as issue_waits
from shipmill.item_facts import item_depends as item_depends
from shipmill.item_facts import login as login
from shipmill.item_facts import own_waits as own_waits
from shipmill.item_facts import pull_depends as pull_depends
from shipmill.item_facts import pull_facts as pull_facts
from shipmill.item_facts import same_login as same_login
from shipmill.item_facts import trusted as trusted

# #3114: the item rules moved to item_rules; each name this read uses, as its readers find it
from shipmill.item_rules import Roles, unique
from shipmill.item_rules import held_by as held_by

Variables = dict[str, str | int]
# Runs one GraphQL query with its variables and returns the parsed JSON response
Runner = Callable[[str, Variables], dict[str, Any]]
# Runs one command, such as `shipmill gh --product ... api graphql`, and returns its result
Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]


ROLE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,44}")
# An organization's login in @org/team keeps the sign-up grammar: the shapes GitHub serves past it
# (#2926) are users' logins, which model.LOGIN reads (#2934)
LOGIN_PATTERN = r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}"
USER = model.PERSON  # a role is filled by people, never an App's bot
TEAM = re.compile(r"@" + LOGIN_PATTERN + r"/[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
KEYWORDS = r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)"
# A PR title's closing keyword outside code spans (#987): the squash commit's subject the title
# becomes, which closes the issue once merged (D-96), as pr_gate.py and shipped.py read it. A body's
# keyword links only by GitHub's closing reference, never its text (spec 160 E5)
TITLE_CLOSER = re.compile(rf"\b{KEYWORDS}:?\s+#(\d+)\b", re.IGNORECASE)
CODE_SPAN = re.compile(r"`+[^`]*`+")


def gh_graphql(query: str, variables: Variables, execute: Execute | None = None) -> dict[str, Any]:
    """The default runner: one ``gh api graphql`` call, run by ``execute`` (default: capture)"""
    try:
        return triage_answers.gh_graphql(query, variables, execute or capture)
    except triage_answers.GhFailed as failed:
        sys.stderr.write(str(failed))
        raise SystemExit(2) from None


def fail(message: str) -> NoReturn:
    sys.stderr.write(f"error: {message}\n")
    raise SystemExit(2)


def timestamp(text: str) -> dt.datetime:
    """A GitHub ISO 8601 time, as item_facts.timestamp reads it; one it refuses fails the read
    (exit 2) with its line"""
    try:
        return item_facts.timestamp(text)
    except ReleaseError as error:
        fail(str(error))


def parse_roles(values: list[str]) -> Roles:
    """The --role NAME=FILLER[,FILLER...] flags, one per role, which must include maintainer;
    ValueError names what is wrong"""
    pairs: list[tuple[str, list[str]]] = []
    for value in values:
        name, sep, fillers = value.partition("=")
        if not sep or not ROLE_NAME.fullmatch(name):
            raise ValueError(
                f"--role wants NAME=FILLER[,FILLER...] with NAME matching {ROLE_NAME.pattern}, got {value!r}"
            )
        pairs.append((name, fillers.split(",") if fillers else []))
    return roles_table(pairs)


def roles_table(given: Iterable[tuple[str, Sequence[str]]]) -> Roles:
    """#3114: the roles from each role's name and its fillers (logins or @org/team), as typed
    values with no --role flag between, checked as parse_roles checks its flags: each name once
    and well formed, each with fillers, each filler a login or a team, maintainer among them;
    ValueError names what is wrong"""
    roles: Roles = {}
    for name, fillers in given:
        if not ROLE_NAME.fullmatch(name):
            raise ValueError(f"a role's NAME must match {ROLE_NAME.pattern}, got {name!r}")
        if name in roles:
            raise ValueError(f"--role {name} is given twice")
        if not fillers:
            raise ValueError(f"--role {name} has no fillers")
        users: list[str] = []
        teams: list[str] = []
        for filler in fillers:
            if USER.fullmatch(filler):
                users.append(filler)
            elif TEAM.fullmatch(filler):
                teams.append(filler)
            else:
                raise ValueError(f"--role {name}: {filler!r} is neither a GitHub login nor @org/team")
        roles[name] = (unique(users), unique(teams))
    if MAINTAINER not in roles:
        raise ValueError(f"--role flags must include {MAINTAINER}=FILLER[,FILLER...]")
    return roles


def title_closes(title: str) -> set[int]:
    """The issue numbers a pull request's title closes, outside code spans: the squash commit's
    subject it becomes, which closes them once merged (D-96, #987). A body's closing keyword is
    read by GitHub's closing reference alone (spec 160 E5), never here"""
    return {int(n) for n in TITLE_CLOSER.findall(CODE_SPAN.sub("", title))}


def retro_module() -> ModuleType:
    """retro.py's logic: the package's shipmill.scripts.retro (S-148-9), loading no file; a
    script loading retro.py's shim shares its names"""
    return importlib.import_module("shipmill.scripts.retro")


def gh_call_module() -> ModuleType:
    """gh_call.py's logic: the module registered as shipmill_gh_call, which is the package's
    shipmill.scripts.gh_call (S-148-4), loading no file"""
    loaded = sys.modules.get("shipmill_gh_call")
    if loaded is not None:
        return loaded
    return gh_call_bridge.module()


gh_call = gh_call_module()


def capture(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    proc: subprocess.CompletedProcess[str] = gh_call.run(cmd)
    return proc


# #2924, S-158-6: the triage read's state rule as one function over an issue's facts and its read's
# context, which the run calls with the context its reads give and model.derive calls, through
# TriageRules, with the context the facts it holds give. Nothing below reads GitHub but the repo
# reads a reader hands in (RuleAnswers: tags, decided spec pull requests, the direction)


class LiveWork:
    """Spec 165: item_rules.WorkReads from GitHub, each spec file and plan read once"""

    def __init__(self, run: Runner = gh_graphql) -> None:
        self.run = run
        self._specs: dict[tuple[str, str], str | None] = {}
        self._plans: dict[tuple[str, int], str | None] = {}

    def spec_status(self, repo: str, path: str) -> str | None:
        """Spec 165: the status line of the spec file at path on repo's default branch; None for
        none or no such file"""
        key = (repo.casefold(), path)
        if key not in self._specs:
            text = read_or_fail(lambda: triage_reads.spec_text(self.run, repo, path))
            self._specs[key] = None if text is None else spec_status_of(text)
        return self._specs[key]

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        """Spec 165: the state intake reads plan repo#number in (github.read_plan_state); None for
        no plan, and for one it can't read, with one stderr line: the issue stays held"""
        key = (repo.casefold(), number)
        if key not in self._plans:
            from shipmill.github import read_plan_state  # noqa: PLC0415 - its imports reach back to this module

            try:
                self._plans[key] = read_plan_state(self.run, repo, number, maintainers)
            except ReleaseError as error:
                sys.stderr.write(f"plan {repo}#{number} can't be read, so its items stay held: {error}\n")
                self._plans[key] = None
        return self._plans[key]


def read_or_fail[Found](read: Callable[[], Found]) -> Found:
    """A repo read forge makes, whose refusal fails this read: `error: <message>`, exit 2"""
    try:
        return read()
    except ReleaseError as error:
        fail(str(error))
