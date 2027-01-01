"""`shipmill factory` (spec 044, spec 169 slice 22, S-169-33): this host's machinery for the repo, one
line per check: the gate's launchd job and log, its live sessions, the GitHub App, the shipmill installs,
the local checkout, the worktrees, and the gate's last prune (spec 045). Each check runs on its own: one
that fails to run prints `ERROR: <its first line>` and the checks after it still run (D-55). Read-only.
`--only <check>` runs that check alone, reading only what it needs (#2592).

The checks are the ones `status` reads for its `machinery`, plus the worktrees'. The settings are the
working tree's, read once through `policy.load`; a config that can't be read is the error of the checks
that need it, and the others run. It imports nothing of the gate"""

import dataclasses
import datetime as dt
import enum
import functools
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import cli_command, ops, policy
from shipmill.commands import arguments
from shipmill.commands.state_watch import Asked as WatchAsked
from shipmill.commands.status import Config
from shipmill.commands.status import Host as StatusHost
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.checkout import Main
from shipmill.domain.gate.gate_records import PruneRecord
from shipmill.domain.gate.launch import StartTime
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.gate.worktrees import Judged, TreeVerdict, judge, tree_session
from shipmill.forge import gh_call
from shipmill.forge.landing_branch import landing_branch
from shipmill.forge.worktree_pulls import WorktreePulls
from shipmill.host.claude import inspect
from shipmill.host.gate_checkout import read_main
from shipmill.host.git import Git
from shipmill.host.origin_head import state_folder
from shipmill.host.processes import start_time
from shipmill.host.repo_checkout import repo_of, top_of
from shipmill.host.session_tree import tree_kept
from shipmill.host.worktrees import ClaudeSessions, GitTreeReads
from shipmill.ops import status_facts
from shipmill.ops.host_checks import (
    Check,
    Detail,
    GateState,
    checkout_check,
    failed_check,
    gate_check,
    github_app_check,
    guarded,
    prune_check,
    row_fix,
    sessions_check,
    shipmill_check,
    with_again,
)
from shipmill.policy.agents import MAINTAINER, Filler, Login
from shipmill.policy.gate_job import CHECK_FAILURES, Gate, first_line
from shipmill.policy.table import CONFIG_PATH
from shipmill.store.gate_job import gate_of, with_tick
from shipmill.store.gate_records import PRUNE, load_prune
from shipmill.store.kept_facts import kept_items, load_kept
from shipmill.store.launchd_jobs import read_job
from shipmill.store.launches import RECORD, load_launches, running_launches

NAME = "factory"
HELP = "this host's machinery for the repo, one line per check (spec 044)"

STALE = dt.timedelta(days=7)  # a kept shipmill worktree older than this is a problem
# the reasons `shipmill worktrees` keeps a worktree that isn't a shipmill worktree at all
NOT_SHIPMILL = frozenset({"main checkout", "current checkout", "not a shipmill worktree"})
UNLANDED = "commit(s) not landed"  # the end of its reason for commits not landed, after their count
UNCOMMITTED = "uncommitted changes"
# #3966: the gate check's states that read a launchd job, whose checkout --json names
JOB_STATES = frozenset({GateState.ON, GateState.OFF, GateState.FAILING, GateState.STALLED})


class CheckName(enum.StrEnum):
    """The factory's checks, in the order it prints them (S-044-6); `--only` takes one (#2592)"""

    GATE = "gate"
    SESSIONS = "sessions"
    GITHUB_APP = "github app"
    SHIPMILL = "shipmill"
    CHECKOUT = "checkout"
    WORKTREES = "worktrees"
    PRUNE = "prune"

    @property
    def reads_app(self) -> bool:
        """Whether the check needs the App check, which asks GitHub"""
        return self is CheckName.GITHUB_APP


# -- what the checks read ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Worktrees:
    """`shipmill worktrees`'s judging, the main checkout its paths are relative to, and the
    branch releases land on"""

    judged: Sequence[Judged]
    main: Path
    branch: str


@dataclass(frozen=True, slots=True)
class Reads:
    """What the checks read, each on its own, made only by a check that needs it: the gate's job and
    App check, the gate's own CLI, a section of the watch's host rows, the checkout's branch against
    GitHub's after a fetch, the worktrees, and the gate's prune.json"""

    gate: Callable[[], Gate]
    gate_cli: Callable[[], GateCli | None]
    rows: Callable[[str], Sequence[WatchRow]]
    main: Callable[[], Main]
    worktrees: Callable[[], Worktrees]
    prune: Callable[[], PruneRecord | None]
    job: Callable[[], Mapping[str, object] | None] = lambda: None  # #3966: the gate's launchd job, its plist


type Judge = Callable[[Git, dt.datetime], Sequence[Judged]]
"""The worktrees command's judging of a checkout's worktrees, as of now"""


def judged(git: Git, now: dt.datetime) -> Sequence[Judged]:
    return judge(GitTreeReads(git), WorktreePulls(git.root), ClaudeSessions(git.root), now)


@dataclass(frozen=True)
class Host(StatusHost):
    """What factory reads besides the checkout: status's reads of this host, the worktrees' judging, and
    the gate's launchd job by repo and home folder (#3966), each a parameter a test passes (D-208)"""

    judge: Judge = judged
    job: Callable[[str, Path], Mapping[str, object] | None] = read_job


def config_of(top: Path) -> Config:
    """The working tree's config, read once through `policy.load`"""
    path = top / CONFIG_PATH
    if not path.is_file():
        return Config(None, None)
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ShipmillError(f"{path} is not UTF-8 text: {exc}") from None
    return Config(text, policy.load(text, str(path)))


def maintainers_of(config: Config, host: Host) -> tuple[Filler, ...]:
    """#4028: who the maintainer is by the config, else by the gate's SHIPMILL_MAINTAINER. None where only the host's gh
    login would say (S-036-4), which this check doesn't ask: a parked pull request then waits on the login it names"""
    listed = None if config.agents is None else config.agents.roles.get(MAINTAINER)
    if listed is not None and listed.fillers:
        return listed.fillers
    return (Login(host.maintainer),) if host.maintainer else ()


def host_section(repo: str, top: Path, section: str, now: dt.datetime, host: Host) -> tuple[WatchRow, ...]:
    """One host section of `state watch`, reading nothing of the pipeline (S-044-5); the shipmill
    section counts every keyed install on the host in PLUGIN_SHADOWING, as status's read of it
    counts the repo's alone (#764)"""
    asked = WatchAsked(repo, host=section, host_wide=section == "shipmill")
    return host.watch(asked, top, now, None).rows


def reads_of(
    repo: str, top: Path, git: Git, config: Callable[[], Config], now: dt.datetime, host: Host, only: CheckName | None
) -> Reads:
    """The reads of the checkout at top's repo. The App check, which asks GitHub, is given to the gate's
    read only for the github app check (#2592)"""
    state = state_folder(top)

    def gate() -> Gate:
        found = config()
        app = host.apps(repo, state, host.home)[0] if only is None or only.reads_app else None
        read = gate_of(
            repo,
            found.agents,
            found.mode_set,
            host.home,
            host.platform,
            host.run,
            app,
            host.uid,
            functools.partial(inspect, uid=host.uid),
        )
        read = with_tick(read, state)
        if state is None or not read.hands:
            return read
        kept = load_kept(state, repo, host.mounts)  # #4028: what the gate's items are, as kept here, no call to GitHub
        shown = status_facts.together(repo, kept) if kept.answers else None
        placed = None
        if shown is not None:
            placed = status_facts.items_of(shown.rows, shown.issues, shown.pulls, lambda: maintainers_of(found, host))
        return with_again(read, kept_items(state, repo, read.hands, kept.open, host.mounts), now, placed)

    def main() -> Main:
        branch = landing_branch(repo, config().settings)
        git.run("fetch", "-q", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
        return read_main(git, branch)

    def worktrees() -> Worktrees:
        found = host.judge(git, now)
        return Worktrees(found, found[0].worktree.path.resolve(), git.landing_branch())

    return Reads(
        gate=gate,
        gate_cli=lambda: host.gate_cli(repo, state, host.home),
        rows=lambda section: host_section(repo, top, section, now, host),
        main=main,
        worktrees=worktrees,
        prune=lambda: None if state is None else load_prune(state / PRUNE),
        job=lambda: host.job(repo, host.home),
    )


# -- the checks -------------------------------------------------------------------------------


def sessions_kept(found: Worktrees, now: dt.datetime, started: StartTime = start_time) -> tuple[Detail, ...]:
    """S-116-12: each worktree of a gate session (`.claude/worktrees/gate-<id>`) whose session
    no longer runs and which the gate's rule keeps, `kept: gate session <id8>: <why>`, as the
    gate's prune step would judge it, without its fetch: origin/<branch> as the checkout holds
    it. Reads nothing when no such worktree is listed"""
    trees = [j.worktree.path for j in found.judged if j.verdict is TreeVerdict.KEPT and tree_session(j.worktree.path)]
    state = state_folder(found.main) if trees else None
    if state is None:
        return ()
    git = Git(found.main)
    running = running_launches(load_launches(state / RECORD), started, now)
    every = [j.worktree.path for j in found.judged]
    details: list[Detail] = []
    for path in trees:
        session = tree_session(path)
        if session is None or session in running:
            continue
        try:
            why = tree_kept(git, path, [p for p in every if p != path], lambda: found.branch)
        except ShipmillError as exc:
            why = f"can't be checked: {first_line(exc)}"
        if why is not None:
            details.append(Detail("", f"kept: gate session {session[:8]}: {why}"))
    return tuple(details)


def worktrees_check(found: Worktrees, command: str, sessions: Sequence[Detail] = ()) -> Check:
    """S-044-12: one line counting the removable and kept worktrees and, of the kept shipmill
    ones, those with commits not landed, with uncommitted changes, and created over 7 days
    ago, which are the problem; one fix points at `shipmill worktrees`, which lists each
    (#1674: a line and a fix per stale worktree buried the other checks). sessions, a line per
    gate session's worktree the gate keeps (S-116-12), follow it"""
    judged = found.judged
    removable = sum(1 for j in judged if j.verdict is TreeVerdict.REMOVABLE)
    kept = sum(1 for j in judged if j.verdict is TreeVerdict.KEPT)
    value = f"{removable} removable, {kept} kept"
    ours = [j for j in judged if j.verdict is TreeVerdict.KEPT and j.reason not in NOT_SHIPMILL]
    if not ours:
        return Check("worktrees", True, value, details=tuple(sessions))
    # the reasons `shipmill worktrees` gives, by their text
    unlanded = sum(1 for j in ours if j.reason is not None and j.reason.endswith(UNLANDED))
    dirty = sum(1 for j in ours if j.reason == UNCOMMITTED)
    stale = sum(1 for j in ours if j.age_hours is not None and dt.timedelta(hours=j.age_hours) > STALE)
    value += (
        f"; {len(ours)} kept shipmill: {unlanded} with commits not landed,"
        f" {dirty} with uncommitted changes, {stale} over 7 days old"
    )
    fixes = (f"see each kept worktree and why it is kept: {command} worktrees",) if stale else ()
    return Check("worktrees", not stale, value, fixes=fixes, details=tuple(sessions))


def checks(
    repo: str,
    reads: Reads,
    cli: str,
    checkout: Path,
    now: dt.datetime,
    command: str,
    only: CheckName | None = None,
) -> list[Check]:
    """S-044-6: every check in its order, each on its own (S-044-8), or the one only names,
    which reads nothing the others need (#2592); the gate and the App checks share the gate's
    read, so its failure is both checks' error"""

    @functools.cache
    def read_gate() -> tuple[Gate | None, str]:
        try:
            return reads.gate(), ""
        except CHECK_FAILURES as exc:
            return None, first_line(exc)

    def with_gate(check: str, build: Callable[[Gate], Check]) -> Check:
        gate, error = read_gate()
        if gate is None:
            return failed_check(check, error, command)
        return guarded(check, command, lambda: build(gate))

    def shipmill() -> Check:
        rows = reads.rows("shipmill")
        try:
            gate_cli, cli_error = reads.gate_cli(), None
        except CHECK_FAILURES as exc:
            gate_cli, cli_error = None, first_line(exc)
        found = shipmill_check(rows, cli, gate_cli, cli_error, repo, command)
        # S-039-4, #764: the host-wide PLUGIN_SHADOWING row, which a repo's report narrows to
        # its own folders, is shown here once, a problem with plugin-clean's fix (#3818: its finding)
        keyed = tuple(
            Detail("plugin keyed", r.finding, row_fix(repo, r)) for r in rows if r.state == "PLUGIN_SHADOWING"
        )
        if not keyed:
            return found
        return dataclasses.replace(found, ok=False, details=(*found.details, *keyed))

    def worktrees() -> Check:
        found = reads.worktrees()
        return worktrees_check(found, command, sessions_kept(found, now))

    builds: dict[CheckName, Callable[[], Check]] = {
        CheckName.GATE: lambda: with_gate(CheckName.GATE.value, lambda g: gate_check(g, repo, now, command)),
        CheckName.SESSIONS: lambda: guarded(
            CheckName.SESSIONS.value, command, lambda: sessions_check(reads.rows("sessions"), read_gate()[0], now)
        ),
        CheckName.GITHUB_APP: lambda: with_gate(
            CheckName.GITHUB_APP.value, lambda g: github_app_check(g, repo, command)
        ),
        CheckName.SHIPMILL: lambda: guarded(CheckName.SHIPMILL.value, command, shipmill),
        CheckName.CHECKOUT: lambda: guarded(
            CheckName.CHECKOUT.value, command, lambda: checkout_check(reads.main(), checkout)
        ),
        CheckName.WORKTREES: lambda: guarded(CheckName.WORKTREES.value, command, worktrees),
        CheckName.PRUNE: lambda: guarded(CheckName.PRUNE.value, command, lambda: prune_check(reads.prune(), command)),
    }
    return [builds[name]() for name in (list(CheckName) if only is None else [only])]


# -- the command ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Factory(ops.Result):
    """This host's machinery for the repo (spec 044): whether every check passed, which sets the exit
    code (S-169-33, S-044-9), each check in the printed order (S-044-10), the text's lines, and the
    config's refused keys (S-052-11), none for a config that can't be read"""

    repo: str
    passed: bool
    checks: tuple[Mapping[str, object], ...]
    lines: tuple[str, ...]
    refused: tuple[Mapping[str, str], ...]


@dataclass(frozen=True)
class Asked:
    """What one factory run is asked: the repo, owner/name, else the checkout's GitHub origin, and the
    one check it runs, None for every one"""

    repo: str | None = None
    only: CheckName | None = None


def refused_keys(config: Callable[[], Config]) -> tuple[Mapping[str, str], ...]:
    """S-052-11: a config that can't be read lists none here: it is the error of the checks that need it"""
    try:
        settings = config().settings
    except CHECK_FAILURES:
        return ()
    return () if settings is None else tuple(key.record() for key in settings.refused)


def job_checkout(job: Mapping[str, object] | None) -> str | None:
    """#3966: the folder the gate's launchd job runs in, as `shipmill launchd` writes it: the `--repo` its
    ProgramArguments pass the gate, which is the checkout the gate reads, else its WorkingDirectory, a
    relative --repo taken from that folder; None without a job or a folder it names"""
    if job is None:
        return None
    folder = job.get("WorkingDirectory")
    cwd = folder if isinstance(folder, str) and folder else None
    args = job.get("ProgramArguments")
    words = [a for a in args if isinstance(a, str)] if isinstance(args, list) else []
    if "--repo" in words[:-1]:
        named = Path(words[words.index("--repo") + 1])
        return str(named if named.is_absolute() or cwd is None else Path(cwd) / named)
    return cwd


def gate_checkout(found: Sequence[Check], reads: Reads) -> str | None:
    """#3966: the gate check's checkout, read from its job for the states that have a job (on, off,
    failing and stalled); None for missing, off a Mac, a check with no state, and a job that can't be read
    again, whose first read already gave the check its state"""
    states = {check.state for check in found if check.check == CheckName.GATE.value}
    if not states & JOB_STATES:
        return None
    try:
        return job_checkout(reads.job())
    except CHECK_FAILURES:
        return None


def answered(
    repo: str, found: Sequence[Check], refused: tuple[Mapping[str, str], ...], checkout: str | None = None
) -> Factory:
    """The checks as the command's answer; the gate check's entry carries checkout (#3966), every other
    entry is the check's record as it is"""

    def record(check: Check) -> dict[str, object]:
        entry = check.record()
        if check.check == CheckName.GATE.value:
            entry["checkout"] = checkout
        return entry

    return Factory(
        NAME,
        repo,
        all(check.ok for check in found),
        tuple(record(check) for check in found),
        tuple(line for check in found for line in check.lines()),
        refused,
    )


def read(asked: Asked, root: Path, host: Host | None = None) -> Factory:
    """The checks of the checkout at root's repo, each on its own. The config is read once, before the
    checks that need it, and its error is each one's"""
    host = host or Host()
    top, git = top_of(root, host.git_env, NAME)
    repo = repo_of(top, git, asked.repo, NAME)
    now = host.now()
    config = functools.cache(lambda: config_of(top))
    with gh_call.executing(host.gh):
        reads = reads_of(repo, top, git, config, now, host, asked.only)
        found = checks(repo, reads, host.cli(), top, now, cli_command(), asked.only)
    return answered(repo, found, refused_keys(config), gate_checkout(found, reads))


def run(argv: Sequence[str], host: Host | None = None) -> Factory:
    parser = arguments(
        NAME, f"Print {HELP}. Exit 0 when every check passes, 1 when one finds a problem or fails to run."
    )
    parser.add_argument(
        "slug", nargs="?", metavar="owner/name", help="the GitHub repo (default: origin's); --repo is its checkout"
    )
    parser.add_argument(
        "--only",
        choices=[name.value for name in CheckName],
        metavar="CHECK",
        help=(
            "run this check alone, reading only what it needs: gate reads the launchd job and what this host keeps in"
            " the gate's state folder (tick.json, handed.json, its last reads of the items), nothing of GitHub (#2592);"
            " one of %(choices)s"
        ),
    )
    args = parser.parse_args(argv)
    only = None if args.only is None else CheckName(args.only)
    return read(Asked(args.slug, only), args.repo, host)
