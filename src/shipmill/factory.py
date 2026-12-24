"""Spec 044: `shipmill factory`, this host's machinery for the repo, one line per check: the
gate's launchd job and log, its live sessions, the GitHub App, the shipmill installs, the
local checkout, the worktrees, and the gate's last prune (spec 045). Each check runs on its
own: one that fails to run prints `ERROR: <its first line>` and the checks after it still
run (D-55). Read-only. `--only <check>` runs that check alone, reading only what it needs
(#2592)"""

import dataclasses
import datetime as dt
import enum
import functools
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.agents import AgentsConfig
from shipmill.app import Identity
from shipmill.claude_token import HOST, TokenFs
from shipmill.commands.status import (
    CHECK_FAILURES,
    Check,
    Detail,
    Gate,
    Main,
    Row,
    checkout_check,
    failed_check,
    first_line,
    gate_check,
    gate_of,
    github_app_check,
    guarded,
    prune_check,
    read_branch,
    row_fix,
    sessions_check,
    shipmill_check,
)
from shipmill.config import CONFIG_PATH, config_path, policy_branch, read
from shipmill.errors import ReleaseError
from shipmill.gate import (
    RECORD,
    PruneRecord,
    StartTime,
    StateRunner,
    load_launches,
    running_launches,
    skills_dir,
    start_time,
    state_dir,
    state_failed,
    tree_kept,
    tree_session,
)
from shipmill.gitrepo import Git
from shipmill.plugin import GateCli
from shipmill.refused import Refusal, records
from shipmill.script_commands import child_failure, watched
from shipmill.store.gates import app_login
from shipmill.worktrees import Judged, Verdict

STALE = dt.timedelta(days=7)  # a kept shipmill worktree older than this is a problem
# the reasons `shipmill worktrees` keeps a worktree that isn't a shipmill worktree at all
NOT_SHIPMILL = frozenset({"main checkout", "current checkout", "not a shipmill worktree"})
UNLANDED = "commit(s) not landed"  # the end of its reason for commits not landed, after their count
UNCOMMITTED = "uncommitted changes"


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


@dataclass(frozen=True, slots=True)
class Worktrees:
    """`shipmill worktrees`'s judging, the main checkout its paths are relative to, and the
    branch releases land on"""

    judged: Sequence[Judged]
    main: Path
    branch: str


@dataclass(frozen=True, slots=True)
class Host:
    """What the checks read, each on its own, as tests pass fakes: the gate's job and App
    check, the gate's own CLI, a section of watch_state.py's host rows, the checkout's branch
    against GitHub's after a fetch, the worktrees, and the gate's prune.json"""

    gate: Callable[[], Gate]
    gate_cli: Callable[[], GateCli | None]
    rows: Callable[[str], Sequence[Row]]
    main: Callable[[], Main]
    worktrees: Callable[[], Worktrees]
    prune: Callable[[], PruneRecord | None]


def host_command(repo: str, workspace: Path, section: str, *, wide: bool) -> list[str]:
    """watch_state.py's rows of one host section, reading nothing of the pipeline (S-044-5).
    wide: factory's read, whose shipmill section counts every keyed install on the host in
    PLUGIN_SHADOWING; status reads the repo's (#764)"""
    script = skills_dir() / "github-ship-watch" / "scripts" / "watch_state.py"
    flags = ["--host-wide"] if wide and section == "shipmill" else []
    return [sys.executable, str(script), repo, "--repo-dir", str(workspace), *flags, "--host", section, "--json"]


@dataclass(frozen=True, slots=True)
class Section:
    """A host section's rows, and watch_state.py's exit code for them: 1 when one is an
    action row, else 0"""

    rows: list[Row]
    code: int


def read_section(repo: str, workspace: Path, section: str, run: StateRunner, *, wide: bool) -> Section:
    ran = run(host_command(repo, workspace, section, wide=wide))
    proc = watched(ran)
    if state_failed(proc):
        said = child_failure(proc).splitlines()
        error = said[-1] if said else "no error printed"
        raise ReleaseError(f"watch_state.py --host {section} failed (exit {ran.returncode}): {error}")
    return Section(parse_rows(proc.stdout), proc.returncode)


def read_rows(repo: str, workspace: Path, section: str, run: StateRunner, *, wide: bool) -> list[Row]:
    return read_section(repo, workspace, section, run, wide=wide).rows


def parse_rows(text: str) -> list[Row]:
    """`state watch --host`'s rows as `script_commands.watched` gives them, a JSON line each; a row
    whose fix is no string is refused. Factory's own reader until it moves (spec 169, slice 22):
    status reads the watch's rows in its process"""
    rows = []
    for line in text.splitlines():
        if line.strip():
            raw = json.loads(line)
            fix = raw.get("fix")  # spec 011's field; a watch_state.py before it prints none
            if fix is not None and not isinstance(fix, str):
                raise ReleaseError(f"watch_state.py printed a fix that isn't a string: {line}")
            agent = bool(raw["agent"])
            rows.append(Row(str(raw["state"]), str(raw["subject"]), str(raw["detail"]), agent, fix=fix or None))
    return rows


def landing_branch(repo: str, root: Path, run: StateRunner, pause: Callable[[float], None] | None = None) -> str:
    """The branch releases land on, as factory's checkout check reads it: the checkout config's
    `branch`, else GitHub's default branch, read only then (#694)"""
    branch = policy_branch(root)
    return branch if branch is not None else read_branch(repo, run, pause)


def _raw(root: Path) -> Mapping[str, object]:
    return read(config_path(root)) if (root / CONFIG_PATH).is_file() else {}


def read_gate(
    repo: str,
    root: Path,
    home: Path,
    platform: str,
    run: StateRunner,
    app: Callable[[int, Path], Identity] | None,
    uid: int,
    fs: TokenFs = HOST,
) -> Gate:
    """The gate of the checkout's own config, read as the old reader reads it, for factory until it
    moves (spec 169, slice 22): status reads its settings at origin/HEAD (#3237)"""
    raw = _raw(root)
    agents = AgentsConfig.load(root) if "agents" in raw else None
    table = raw.get("agents")
    mode_set = isinstance(table, dict) and "mode" in table
    return gate_of(repo, agents, mode_set, home, platform, run, app, uid, fs)


def read_login(
    repo: str, root: Path, home: Path, platform: str, login: Callable[[int, Path], str | None]
) -> str | None:
    """#311: the App bot's login by the checkout config's app_id, as `store.gates.app_login` reads it"""
    agents = AgentsConfig.load(root) if "agents" in _raw(root) else None
    return app_login(repo, None if agents is None else agents.app_id, home, platform, login)


def sessions_kept(found: Worktrees, now: dt.datetime, started: StartTime = start_time) -> tuple[Detail, ...]:
    """S-116-12: each worktree of a gate session (`.claude/worktrees/gate-<id>`) whose session
    no longer runs and which the gate's rule keeps, `kept: gate session <id8>: <why>`, as the
    gate's prune step would judge it, without its fetch: origin/<branch> as the checkout holds
    it. Reads nothing when no such worktree is listed"""
    trees = [j.worktree.path for j in found.judged if j.verdict is Verdict.KEPT and tree_session(j.worktree.path)]
    if not trees:
        return ()
    git = Git(found.main)
    running = running_launches(load_launches(state_dir(git) / RECORD), started, now)
    every = [j.worktree.path for j in found.judged]
    details: list[Detail] = []
    for path in trees:
        session = tree_session(path)
        if session is None or session in running:
            continue
        try:
            why = tree_kept(git, path, [p for p in every if p != path], lambda: found.branch)
        except ReleaseError as exc:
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
    removable = sum(1 for j in judged if j.verdict is Verdict.REMOVABLE)
    kept = sum(1 for j in judged if j.verdict is Verdict.KEPT)
    value = f"{removable} removable, {kept} kept"
    ours = [j for j in judged if j.verdict is Verdict.KEPT and j.reason not in NOT_SHIPMILL]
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
    host: Host,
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
            return host.gate(), ""
        except CHECK_FAILURES as exc:
            return None, first_line(exc)

    def with_gate(check: str, build: Callable[[Gate], Check]) -> Check:
        gate, error = read_gate()
        if gate is None:
            return failed_check(check, error, command)
        return guarded(check, command, lambda: build(gate))

    def shipmill() -> Check:
        rows = host.rows("shipmill")
        try:
            gate_cli, cli_error = host.gate_cli(), None
        except CHECK_FAILURES as exc:
            gate_cli, cli_error = None, first_line(exc)
        found = shipmill_check(rows, cli, gate_cli, cli_error, repo, command)
        # S-039-4, #764: the host-wide PLUGIN_SHADOWING row, which a repo's report narrows to
        # its own folders, is shown here once, a problem with plugin-clean's fix
        keyed = tuple(
            Detail("plugin keyed", r.detail.partition("; ")[0], row_fix(repo, r))
            for r in rows
            if r.state == "PLUGIN_SHADOWING"
        )
        if not keyed:
            return found
        return dataclasses.replace(found, ok=False, details=(*found.details, *keyed))

    def worktrees() -> Check:
        found = host.worktrees()
        return worktrees_check(found, command, sessions_kept(found, now))

    builds: dict[CheckName, Callable[[], Check]] = {
        CheckName.GATE: lambda: with_gate(CheckName.GATE.value, lambda g: gate_check(g, repo, now, command)),
        CheckName.SESSIONS: lambda: guarded(
            CheckName.SESSIONS.value, command, lambda: sessions_check(host.rows("sessions"), read_gate()[0], now)
        ),
        CheckName.GITHUB_APP: lambda: with_gate(
            CheckName.GITHUB_APP.value, lambda g: github_app_check(g, repo, command)
        ),
        CheckName.SHIPMILL: lambda: guarded(CheckName.SHIPMILL.value, command, shipmill),
        CheckName.CHECKOUT: lambda: guarded(
            CheckName.CHECKOUT.value, command, lambda: checkout_check(host.main(), checkout)
        ),
        CheckName.WORKTREES: lambda: guarded(CheckName.WORKTREES.value, command, worktrees),
        CheckName.PRUNE: lambda: guarded(CheckName.PRUNE.value, command, lambda: prune_check(host.prune(), command)),
    }
    return [builds[name]() for name in (list(CheckName) if only is None else [only])]


def text(found: Sequence[Check]) -> str:
    return "".join(f"{line}\n" for c in found for line in c.lines())


def as_json(found: Sequence[Check], refused: Sequence[Refusal]) -> str:
    """S-044-10: one object, the checks in the printed order, and the config's refused keys
    (S-052-11)"""
    return json.dumps({"checks": [c.record() for c in found], "refused": records(refused)}, indent=2) + "\n"


def exit_code(found: Sequence[Check]) -> int:
    """S-044-9: 0 when every check passes, 1 when one finds a problem or fails to run"""
    return 0 if all(c.ok for c in found) else 1
