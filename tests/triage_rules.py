"""The triage rules and reads of `domain` and `forge` as the tests call them: the clock when a test names
no time, plain version tags as the stable ones, the facts each reading is made from (as `state triage`
makes it, `commands/state_triage.py`), and answers a test gives in place of a repo's reads"""

import datetime as dt
import json
import re
import subprocess
import sys
from collections.abc import Callable, Container, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shipmill.domain.items import closed_rules, item_rules, triage_context
from shipmill.domain.items.item_text import Ref
from shipmill.forge import triage_ahead, triage_facts, triage_reads
from shipmill.forge.graphql_pages import Runner
from shipmill.forge.plan_reads import read_plan_state
from shipmill.forge.repo_reads import GitHubRepoReads
from shipmill.forge.work_reads import LiveWork

Repo = tuple[str, str]
Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]
STABLE = re.compile(r"^v?\d+\.\d+\.\d+$")
NOW = dt.timedelta(0)  # the max_age of a read made now


def stable_tag(name: str) -> bool:
    return STABLE.match(name) is not None


def classify_open(
    issue: dict[str, Any] | None, marker: str, *args: Any, now: dt.datetime | None = None, **given: Any
) -> tuple[str, str]:
    """`item_rules.classify_open`, at the clock's time when ``now`` names none, with the `marker` the tests
    pass and the rule no longer takes (#3430)"""
    return item_rules.classify_open(issue, *args, now=now or dt.datetime.now(dt.UTC), **given)


def fetch(repo: str, closed: int, *, run: Runner, **given: Any) -> dict[str, Any]:
    """`triage_reads.fetch`, its notes on stderr as `shipmill state triage` prints them"""
    return triage_reads.fetch(repo, closed, stable_tag, run, say=sys.stderr.write, **given)


def latest_stable(tags: list[dict[str, Any]]) -> tuple[dt.datetime, str] | None:
    return triage_context.latest_stable(tags, stable_tag)


def direction_ids(read: Callable[[], str]) -> item_rules.DirectionIds:
    """The direction's ids from the text ``read`` gives, `shipmill product show --json`'s"""
    return item_rules.DirectionIds(lambda: item_rules.direction_record(json.loads(read())))


def ahead(execute: Execute, workers: int = triage_ahead.AHEAD_WORKERS) -> triage_ahead.Ahead:
    return triage_ahead.Ahead(execute, ThreadPoolExecutor(max_workers=workers))


def items_of(issues: Sequence[dict[str, Any]], repo: Repo, bot_login: str | None = None) -> triage_facts.ReadItems:
    """The source of the open issues' facts, one whose facts are refused unread"""
    facts = {int(issue["number"]): triage_facts.readable_facts(issue, repo, bot_login) for issue in issues}
    return triage_facts.ReadItems(issues, facts, repo, dt.datetime.now(dt.UTC))


def cycles(
    issues: list[dict[str, Any]], repo: Repo, skipped: set[int] | None = None, bot_login: str | None = None
) -> dict[int, list[Ref]]:
    source = items_of(issues, repo, bot_login)
    return triage_context.cycles_facts(issues, repo, "Triage:", skipped or set(), source, bot_login)


def unread_items(issues: Sequence[dict[str, Any]], repo: Repo) -> triage_facts.ReadItems:
    """A source that reads no issue's facts, as where the model refuses them (such as a fixture that names no
    author): the rules then read each issue's text, which tests/test_s158_triage_context.py holds to the facts"""
    unread = dict.fromkeys(int(issue["number"]) for issue in issues)
    return triage_facts.ReadItems(issues, unread, repo, dt.datetime.now(dt.UTC))


def projects_of(
    issues: list[dict[str, Any]], repo: Repo, bot_login: str | None = None
) -> dict[int, item_rules.Project]:
    return triage_context.projects_of(issues, repo, bot_login, unread_items(issues, repo))


def held_projects(issues: list[dict[str, Any]], repo: Repo) -> dict[int, str]:
    return item_rules.held_rule(projects_of(issues, repo))


def started_projects(
    issues: list[dict[str, Any]], repo: Repo, bot_login: str | None = None, states: Mapping[Ref, str] | None = None
) -> dict[int, item_rules.Started]:
    return item_rules.started_rule(projects_of(issues, repo, bot_login), repo, states)


def closed_rows(
    data: dict[str, Any],
    repo: Repo,
    bot_login: str | None,
    maintainers: Container[str] = frozenset(),
    trusted_only: bool = False,
) -> list[dict[str, Any]]:
    """The recently closed issues' rows, each read with its facts where the model takes them"""
    facts = [triage_facts.readable_closed(issue, repo, bot_login) for issue in data["closed"]["nodes"]]
    label, incident = "release-blocker", closed_rules.INCIDENT_LABEL
    return closed_rules.closed_rows(data, len(facts), label, incident, bot_login, maintainers, facts, trusted_only)


def declined_rows(
    repo: str, bot_login: str | None, direction: item_rules.DirectionIds, run: Runner, trusted_only: bool = False
) -> list[dict[str, Any]]:
    return closed_rules.declined_rows(triage_reads.declined(run, repo), bot_login, direction, trusted_only)


def veto_holds(
    repo: str,
    issues: list[dict[str, Any]],
    bot_login: str | None,
    now: dt.datetime,
    run: Runner,
    maintainers: Container[str] = frozenset(),
) -> dict[int, list[item_rules.Veto]]:
    """Spec 067: each open build issue its spec's approval at notify holds, from the decided pull
    requests, read only when an open issue is a build issue"""
    owner, _, name = repo.partition("/")
    builds = triage_context.builds_facts(issues, (owner, name), unread_items(issues, (owner, name)))
    if not any(builds.values()):
        return {}
    decided = GitHubRepoReads(run).decided(repo, now, max_age=NOW)
    return item_rules.decided_holds([dict(pull) for pull in decided], builds, bot_login, now, maintainers)


def rules(
    top: Path,
    retry: dt.timedelta,
    run: Runner,
    execute: Execute,
    setup: item_rules.Setup | None = None,
    land: str | None = None,
) -> item_rules.TriageRules:
    """The rules `items show` derives with, over live reads through ``run`` and ``execute``"""
    work = LiveWork(run, read_plan_state, sys.stderr.write)
    steered = (top / "docs" / "product.md").is_file()
    answers = item_rules.RuleReads(GitHubRepoReads(run, execute), work, stable_tag, steered, NOW)
    return item_rules.TriageRules(setup or item_rules.Setup(), answers, retry, land)


@dataclass(frozen=True)
class Answers:
    """`item_rules.RuleAnswers` over what a test gives, with no read"""

    tag: tuple[dt.datetime, str] | None = None
    reader: item_rules.RevisitReads | None = None
    pulls: Sequence[dict[str, Any]] = ()
    ids: item_rules.DirectionIds | None = None
    specs: Mapping[str, str] = field(default_factory=dict)  # spec 165: a spec file's status, by path
    plans: Mapping[int, str] = field(default_factory=dict)  # spec 165: a plan's intake state, by number

    def spec_status(self, repo: str, path: str) -> str | None:
        return self.specs.get(path)

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        return self.plans.get(number)

    def stable(self, repo: str) -> tuple[dt.datetime, str] | None:
        return self.tag

    def revisits(self, repo: str) -> item_rules.RevisitReads | None:
        return self.reader

    def decided(self, repo: str, now: dt.datetime) -> Sequence[dict[str, Any]]:
        return self.pulls

    def direction(self, repo: str) -> item_rules.DirectionIds | None:
        return self.ids
