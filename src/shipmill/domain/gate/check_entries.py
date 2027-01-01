"""One commit's checks as the merge gate and `script base-red` read them: a run of a check or a commit
status (`CheckEntry`, which `forge.check_reads` makes), the newest run of each, which are red or rerunning
after a failure, which one a `repairs=` URL names (D-75), and which failure is a release's rather than the
head's (`released`). Both read a base by these rules, so they never disagree on it"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from shipmill.domain.gate.merge_verdict import NOT_RED, Check
from shipmill.domain.grammar import CHECK_RUN_URL, WORKFLOW_RUN_URL

_NEVER = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class CheckEntry:
    """A run of a check, or a commit status, whose name is its context and whose conclusion its state.
    group tells two checks of one name apart: a run's workflow, or its check suite, which a rerun of
    its jobs stays in, until `by_workflow` names the suite's workflow"""

    name: str
    conclusion: str
    status: str = "COMPLETED"
    group: str = ""
    started: datetime | None = None
    urls: tuple[str, ...] = ()
    commit_status: bool = False
    id: int | None = None
    """An Actions job's, as its URL names it"""
    app: int | None = None
    rerunning: bool = False
    """Not done, and its previous attempt on the commit failed (#1310)"""

    @property
    def check(self) -> Check:
        if self.commit_status:
            waiting = self.conclusion == "PENDING"
            return Check(self.name, not waiting, self.conclusion, "pending" if waiting else "")
        done = self.status == "COMPLETED"
        return Check(self.name, done, self.conclusion, "" if done else self._waits())

    def _waits(self) -> str:
        """What a run not completed does: running since its start, else its status lowercased"""
        if self.status != "IN_PROGRESS":
            return self.status.lower() or "pending"
        if self.started is None:
            return "running"
        return f"running since {self.started.astimezone(UTC).strftime('%H:%M UTC')}"

    @property
    def key(self) -> tuple[bool, str, str]:
        """Which check it is a run of"""
        return self.commit_status, self.group, self.name

    @property
    def done(self) -> bool:
        return self.check.done

    @property
    def red(self) -> bool:
        """It completed and failed"""
        return self.done and self.conclusion not in NOT_RED

    @property
    def workflow_run(self) -> int | None:
        """The workflow run an Actions job belongs to, from its URLs"""
        found = next((m for url in self.urls if (m := WORKFLOW_RUN_URL.fullmatch(url))), None)
        return None if found is None else int(found["run"])

    @property
    def run_url(self) -> str:
        """An Actions job's workflow run's URL, else its own first one"""
        for url in self.urls:
            if found := WORKFLOW_RUN_URL.fullmatch(url):
                return found["page"]
        return self.urls[0] if self.urls else ""

    def repaired_by(self, named: Iterable[str]) -> bool:
        """Whether a `repairs=` URL names it: its workflow run's URL, its job's, its check run's, or, for
        a commit status, its exact target URL"""
        urls = {url for url in self.urls if url}
        runs = {int(m["run"]) for m in map(WORKFLOW_RUN_URL.fullmatch, urls) if m is not None}
        for url in named:
            run, check_run = WORKFLOW_RUN_URL.fullmatch(url), CHECK_RUN_URL.fullmatch(url)
            if url in urls:
                return True
            if run is not None and (int(run["job"]) == self.id if run["job"] else int(run["run"]) in runs):
                return True
            if check_run is not None and int(check_run[1]) == self.id:
                return True
        return False


def shares_a_name(entries: Iterable[CheckEntry]) -> bool:
    """Whether a check run of one name is in more than one group, the one case `by_workflow` changes"""
    groups: dict[str, str] = {}
    return any(groups.setdefault(e.name, e.group) != e.group for e in entries if not e.commit_status)


def by_workflow(entries: Iterable[CheckEntry], workflows: Mapping[str, tuple[str, str]]) -> list[CheckEntry]:
    """Each Actions job grouped by its workflow's path, its `@ref` dropped, and the event that started its
    run, not by the check suite workflows maps to that (path, event) (#3958): each workflow_dispatch run has a
    suite of its own, so a newer run of the job on the commit replaces an older one. The event stays in the
    group, as a dispatched release run may test another line's tree (#3957) and must never replace a
    push-started run's failure on the head. A rerun's attempts share the run, so they still group; a commit
    status, and a check run of a suite no workflow run holds (another app's), keep their group"""
    return [
        replace(e, group=_workflow_group(*workflows[e.group])) if not e.commit_status and e.group in workflows else e
        for e in entries
    ]


def _workflow_group(path: str, event: str) -> str:
    return f"workflow {path.split('@', 1)[0]} on {event}"


def newest_entries(entries: Iterable[CheckEntry]) -> list[CheckEntry]:
    """One entry per check: a commit checked twice (a pull request closed and reopened) lists both runs,
    and only the newest counts (#962). The later start wins; without both starts the later entry does,
    except that a run not started and not done is never replaced by a started one, so a run in flight is
    never hidden behind an older pass wherever GitHub lists it. Across two workflow runs of a job, one that
    ended with no result (cancelled, skipped) never replaces one that did, so a newer run's real result
    replaces an older failure but a job it cancelled or skipped leaves the failure standing"""
    newest: dict[tuple[bool, str, str], CheckEntry] = {}
    for entry in entries:
        kept = newest.get(entry.key)
        if kept is None or _replaces(entry, kept):
            newest[entry.key] = entry
    return list(newest.values())


def _no_result(entry: CheckEntry) -> bool:
    """It completed neither passed nor failed: cancelled, skipped, neutral or stale"""
    return entry.done and entry.conclusion != "SUCCESS" and not entry.red


def _replaces(entry: CheckEntry, kept: CheckEntry) -> bool:
    runs = entry.workflow_run, kept.workflow_run
    if None not in runs and runs[0] != runs[1] and _no_result(entry) != _no_result(kept):
        return _no_result(kept)
    if entry.started is None:
        return True
    return kept.done if kept.started is None else entry.started >= kept.started


def newest_checks(entries: Iterable[CheckEntry]) -> tuple[Check, ...]:
    return tuple(entry.check for entry in newest_entries(entries))


def head_entries(entries: Sequence[CheckEntry]) -> list[CheckEntry]:
    """The newest run of each check of a head, given every attempt, each marked when it reruns a failure"""
    return [replace(entry, rerunning=_reruns(entry, entries)) for entry in newest_entries(entries)]


def _reruns(entry: CheckEntry, entries: Iterable[CheckEntry]) -> bool:
    """Whether a check not done is a rerun of a failure (#1310): its newest earlier attempt that completed
    is red. A commit status lists its newest state alone, so it is never one"""
    if entry.done:
        return False
    earlier = [e for e in entries if e is not entry and e.key == entry.key and e.done]
    return bool(earlier) and max(earlier, key=lambda e: e.started or _NEVER).red


@dataclass(frozen=True, slots=True)
class BaseChecks:
    """What the base's head holds against a pull request (D-75), a line each: its failed checks no run the
    pull request repairs names, those one does, and the checks rerunning after a failure (#1310)"""

    red: tuple[str, ...] = ()
    repairs: tuple[str, ...] = ()
    pending: tuple[str, ...] = ()


def base_checks(branch: str, sha: str, entries: Sequence[CheckEntry], named: Sequence[str]) -> BaseChecks:
    """The base head's checks against the runs the pull request repairs (`pull_text.repairs_of`)"""
    at = f"{branch}@{sha[:7]}"
    failed = [(f"{e.name} failed on {at}", e.repaired_by(named)) for e in entries if e.red]
    return BaseChecks(
        tuple(line for line, repaired in failed if not repaired),
        tuple(line for line, repaired in failed if repaired),
        tuple(f"{e.name} rerunning on {at}" for e in entries if e.rerunning),
    )


def dispatched_release(event: object, path: object, workflows: frozenset[str]) -> bool:
    """Whether a workflow run is one of the workflows a lane or an environment names, started by
    workflow_dispatch (#1485, #2198): it tests or deploys a tag, though GitHub records it on the branch's
    head. The same workflow on a push, a pull request or a schedule tests the head"""
    if event != "workflow_dispatch" or not isinstance(path, str):
        return False
    return path.split("@", 1)[0] in {f".github/workflows/{name}" for name in workflows}


RELEASE_CALLER = ".github/workflows/release.yml"
"""The release workflow the init command writes, which calls shipmill's prepare and land workflows"""
RELEASE_JOBS = ("prepare / ", "land / ")
"""How GitHub names a job of those called workflows: the caller's job, ` / `, then the called job"""


def release_job(name: str) -> bool:
    """Whether a check's name is one of shipmill's own prepare or land jobs, so its run is worth reading"""
    return name.startswith(RELEASE_JOBS)


def released(name: str, event: object, path: object, workflows: frozenset[str]) -> bool:
    """Whether a failed job is a release's failure, not the head's: any job of a run `dispatched_release`
    names, any job of a workflow_dispatch run of the release workflow (#3957), or one of shipmill's own
    prepare and land jobs in a run of the release workflow, whatever event started it (#3600). A failed land
    is reported as a release failure, as a re-run of it can't repair the head. A dispatched release run may
    test another line's tree (a hotfix) though GitHub records it on the head, whose own push CI tests its
    code, so its ci job is the release's too, as #1504 left a failed dispatched publish run out; a release
    run a push started tests the head's code under the release commit, and its ci job stays"""
    if dispatched_release(event, path, workflows):
        return True
    if not isinstance(path, str) or path.split("@", 1)[0] != RELEASE_CALLER:
        return False
    return event == "workflow_dispatch" or release_job(name)
