"""The status checks a merge to a branch requires, and the jobs that report each on a pull request (spec 080):
the contexts the rulesets and classic protection require, read through a `RulesReader`, which only
reads (S-080-16), each matched to the jobs of the pull-request workflows"""

import functools
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.branch_rules import RulesReader
from shipmill.domain.release.command_kind import (
    PROVING,
    Command,
    Coverage,
    Kind,
    Reading,
    Scripts,
    classify,
    coverage,
    parts,
)
from shipmill.domain.release.workflow_file import (
    Job,
    Step,
    calls,
    events,
    has_matrix,
    is_workflow,
    jobs,
    reported_name,
    steps,
)

type Load = Callable[[str | None], Scripts | None]
"""The `scripts` of the package.json in a step's working directory; None where there is no such file"""


def _action(uses: str) -> str:
    """An action's name, without its `@ref`"""
    return uses.split("@", 1)[0]


POSIX_SHELLS = ("bash", "sh")


def _gates(step: Step) -> bool:
    """Whether a failing part fails the step and its job: not under a `continue-on-error` that
    may be true, nor in a shell other than bash or sh (pwsh's step fails on its last command's
    exit alone, and python's script holds no shell commands)"""
    shell = step.shell.split(maxsplit=1)[0] if step.shell and step.shell.strip() else None
    return not step.continue_on_error and (shell is None or shell in POSIX_SHELLS)


def read_steps(found: Iterable[Step], scripts: Load) -> Reading:
    """The commands of the steps' `run:` scripts, each `package.json` read by scripts, and the
    actions of their `uses:`; a step whose failure fails no job gives each part `unknown`"""
    commands: list[Command] = []
    actions: list[str] = []
    for step in found:
        if step.uses is not None:
            actions.append(_action(step.uses))
        if step.run is None:
            continue
        load = functools.cache(functools.partial(scripts, step.working_directory))
        gates = _gates(step)
        for part in parts(step.run):
            commands += classify(part, load) if gates else [Command(part, Kind.UNKNOWN)]
    return Reading(tuple(commands), tuple(actions))


def read(text: str, job: Job, scripts: Load) -> Reading:
    """A workflow job's reading, its `package.json` files read by scripts"""
    return read_steps(steps(text, job), scripts)


# --- The required checks (S-080-1) -------------------------------------------------------------

CLASSIC = "classic protection"
STATUS_CHECKS = "required_status_checks"  # the ruleset rule, and classic protection's key


@dataclass(frozen=True, slots=True)
class Required:
    """A context a merge to the branch waits for, with every source that requires it: a
    ruleset as `ruleset "<name>"`, and `classic protection`"""

    context: str
    sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Contexts:
    """The required contexts that were read, and what couldn't be read, each said in a phrase"""

    required: tuple[Required, ...]
    unread: tuple[str, ...]


def _contexts(found: object) -> list[str] | None:
    """The contexts of a `required_status_checks` list of objects with a `context`; None when it
    isn't one"""
    if not isinstance(found, list) or not all(isinstance(c, Mapping) for c in found):
        return None
    contexts = [c.get("context") for c in found]
    return [str(c) for c in contexts] if all(isinstance(c, str) for c in contexts) else None


def required_contexts(reader: RulesReader | None, repo: str | None, branch: str) -> Contexts:
    """The contexts every active ruleset's `required_status_checks` rule and classic protection
    require on the branch, each listed once with its sources; reader None: gh isn't installed,
    repo None: the origin isn't a GitHub repository. A read that fails, or an answer that isn't
    the shape GitHub documents, is unread and the rest is still read"""
    if reader is None:
        return Contexts((), ("can't read the required checks: gh isn't installed",))
    if repo is None:
        return Contexts((), ("can't read the required checks: this checkout's origin isn't a GitHub repository",))
    sources: dict[str, list[str]] = {}
    unread: list[str] = []

    def add(context: str, source: str) -> None:
        listed = sources.setdefault(context, [])
        if source not in listed:
            listed.append(source)

    try:
        rules: Sequence[Mapping[str, Any]] = reader.branch_rules(repo, branch)
    except ShipmillError as exc:
        unread.append(f"can't read {branch}'s rulesets: {exc}")
        rules = []
    names: dict[int, str] = {}
    for rule in rules:
        if rule.get("type") != STATUS_CHECKS:
            continue
        label = _ruleset(reader, repo, rule.get("ruleset_id"), names, unread)
        parameters = rule.get("parameters")
        contexts = _contexts(parameters.get(STATUS_CHECKS) if isinstance(parameters, Mapping) else None)
        if contexts is None:
            unread.append(f"can't read the checks {label} requires: GitHub's answer lists none")
            continue
        for context in contexts:
            add(context, label)
    try:
        classic = reader.protection(repo, branch)
    except ShipmillError as exc:
        unread.append(f"can't read {branch}'s classic protection: {exc}")
        classic = None
    status = classic.body.get(STATUS_CHECKS) if classic is not None and classic.body is not None else None
    if isinstance(status, Mapping):
        listed = status.get("contexts", [])
        checks = _contexts(status.get("checks", []))
        if not isinstance(listed, list) or not all(isinstance(c, str) for c in listed) or checks is None:
            unread.append(f"can't read the checks {CLASSIC} requires: GitHub's answer isn't a list of them")
        else:
            for context in [*listed, *checks]:
                add(context, CLASSIC)
    return Contexts(tuple(Required(c, tuple(s)) for c, s in sources.items()), tuple(unread))


def _ruleset(reader: RulesReader, repo: str, ruleset_id: object, names: dict[int, str], unread: list[str]) -> str:
    """A ruleset as a source, `ruleset "<name>"`, its name read once per run; `ruleset <id>`
    when the name can't be read, which is unread"""
    if not isinstance(ruleset_id, int):
        unread.append("can't tell which ruleset requires a check: GitHub's answer names no ruleset id")
        return "a ruleset"
    if ruleset_id not in names:
        try:
            name = reader.ruleset(repo, ruleset_id).get("name")
        except ShipmillError as exc:
            unread.append(f"can't read the name of ruleset {ruleset_id}: {exc}")
            name = None
        names[ruleset_id] = f'ruleset "{name}"' if isinstance(name, str) else f"ruleset {ruleset_id}"
    return names[ruleset_id]


# --- The jobs behind each (S-080-2) ------------------------------------------------------------

PULL_REQUEST_EVENTS = frozenset({"pull_request", "pull_request_target", "merge_group"})
LOCAL_CALL = "./"
UNMATCHED = "no job in .github/workflows reports it by a name its text tells"


@dataclass(frozen=True, slots=True)
class Reporter:
    """A job that reports a check on a pull request: the workflow file whose steps it runs, the
    check's name (`<caller> / <called job>` for a job of a local reusable workflow), whether a
    matrix adds ` (<values>)` to it, and its reading"""

    workflow: str
    job: str
    matrix: bool
    reading: Reading

    def reports(self, context: str) -> bool:
        if self.matrix:
            return context.startswith(f"{self.job} (") and context.endswith(")")
        return context == self.job

    def __str__(self) -> str:
        return f"{self.workflow} job {self.job}"


def _read(text: str, job: Job, scripts: Load, path: str) -> Reading:
    """A job's reading; a failure names the workflow file it came from"""
    try:
        return read(text, job, scripts)
    except ShipmillError as exc:
        raise ShipmillError(f"{path} job {job.id}: {exc}") from None


def reporters(workflows: Mapping[str, str], scripts: Load) -> tuple[Reporter, ...]:
    """The jobs of the workflow files, each text by its path, whose workflow runs on a pull request, a
    job of a local reusable workflow one level down for each that calls one; a job whose name holds an
    expression, or one that calls a remote workflow, reports nothing a text tells"""
    return tuple(reporter for path in workflows for reporter in _workflow(workflows, path, scripts))


def _workflow(workflows: Mapping[str, str], path: str, scripts: Load) -> Iterator[Reporter]:
    text = workflows[path]
    if not events(text) & PULL_REQUEST_EVENTS:
        return
    for job in jobs(text):
        name = reported_name(text, job)
        called = calls(text, job)
        if name is None:
            continue
        if called is None:
            reading = _read(text, job, scripts, path)
            yield Reporter(PurePosixPath(path).name, name, has_matrix(text, job), reading)
            continue
        target = PurePosixPath(called.removeprefix(LOCAL_CALL))
        inner = workflows.get(target.as_posix()) if called.startswith(LOCAL_CALL) else None
        if inner is None or not is_workflow(target.as_posix()):
            continue
        for called_job in jobs(inner):
            called_name = reported_name(inner, called_job)
            if called_name is None or calls(inner, called_job) is not None:
                continue  # followed one level only
            reading = _read(inner, called_job, scripts, target.as_posix())
            yield Reporter(target.name, f"{name} / {called_name}", has_matrix(inner, called_job), reading)


SHOWN = 5  # commands named per kind, and unknown ones, on a check's line
SHOWN_KINDS = (*PROVING, Kind.BUILD)


@dataclass(frozen=True, slots=True)
class GatingCheck:
    """A required context and the jobs that report it, none when no job matches"""

    required: Required
    jobs: tuple[Reporter, ...]

    @property
    def coverage(self) -> Coverage:
        return coverage(c for job in self.jobs for c in job.reading.commands)

    def label(self) -> str:
        return f"`{self.required.context}`"

    def line(self) -> str:
        head = f"{self.label()} ({', '.join(self.required.sources)})"
        if not self.jobs:
            return f"{head}: {Kind.UNKNOWN}: {UNMATCHED}"
        commands = [c for job in self.jobs for c in job.reading.commands]
        sections = [
            f"{kind} ({_named([c.text for c in commands if c.kind is kind])})"
            for kind in SHOWN_KINDS
            if any(c.kind is kind for c in commands)
        ]
        said = [", ".join(sections)] if sections else []
        unknown = [c.text for c in commands if c.kind is Kind.UNKNOWN]
        if unknown:
            said.append(f"{Kind.UNKNOWN}: {_named(unknown)}")
        actions = list(dict.fromkeys(a for job in self.jobs for a in job.reading.actions))
        if actions:
            said.append(f"actions not read: {', '.join(actions)}")
        jobs_said = ", ".join(str(job) for job in self.jobs)
        return f"{head}: {jobs_said}: {'; '.join(said) if said else 'runs no command'}"

    def record(self) -> dict[str, object]:
        found = self.coverage
        return {
            "context": self.required.context,
            "sources": list(self.required.sources),
            "jobs": [_job_record(job) for job in self.jobs],
            "kinds": [str(kind) for kind in found.kinds],
            "reads": str(found),
            "note": None if self.jobs else UNMATCHED,
        }


def _job_record(job: Reporter) -> dict[str, object]:
    return {
        "workflow": job.workflow,
        "job": job.job,
        "matrix": job.matrix,
        "commands": [{"text": c.text, "kind": str(c.kind)} for c in job.reading.commands],
        "actions": list(job.reading.actions),
    }


def _named(texts: Sequence[str]) -> str:
    """At most SHOWN of the texts, each once, then `and N more`"""
    unique = list(dict.fromkeys(texts))
    shown = unique[:SHOWN]
    if len(unique) > SHOWN:
        shown.append(f"and {len(unique) - SHOWN} more")
    return ", ".join(shown)
