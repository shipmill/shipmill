"""The gate's launch record, `gate.json` in its state folder, and the worktrees its sessions run in
(specs 102 and 116): the launches' types, reading and writing them, which of them still run, and why a
session's worktree stays. Lifted from `gate.py`, which imports each name back, for `factory`'s
worktrees check (spec 169, slice 22). The types sit with their codec and not in `domain`, since a
launch's mode is `policy`'s. It imports no gate"""

import datetime as dt
import json
import os
import subprocess
import uuid
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path

from shipmill.claude_pause import NAMED as CREDENTIAL_NAMED
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Holder
from shipmill.domain.gate.gate_records import LIVE, minutes_between
from shipmill.gitrepo import Git
from shipmill.policy.agents import Mode
from shipmill.store.gate_records import moment, text, write

RECORD = "gate.json"
StartTime = Callable[[int], str | None]  # pid -> its process's start time; None when no such process
SESSION_TREES = Path(".claude") / "worktrees"  # spec 116: under the gate's checkout, each session's worktree
SESSION_TREE = "gate-"  # a session's worktree's name, before its session id


@dataclass(frozen=True, slots=True)
class Process:
    """A headless session's process: its pid and its start time as `ps -o lstart=` prints it,
    None when the process was gone before it could be read. A pid alone could be reused"""

    pid: int
    started: str | None

    def __post_init__(self) -> None:
        if isinstance(self.pid, bool) or not isinstance(self.pid, int) or self.pid < 1:
            raise ValueError(f"pid must be a positive integer, got {self.pid!r}")
        if self.started is not None and (not isinstance(self.started, str) or not self.started.strip()):
            raise ValueError(f"started must be a non-empty string or null, got {self.started!r}")


@dataclass(frozen=True, slots=True)
class Deaths:
    """A run of sessions in a row that ended dead (#500): how many, and the launch of
    the first"""

    count: int
    since: dt.datetime

    def __post_init__(self) -> None:
        if isinstance(self.count, bool) or not isinstance(self.count, int) or self.count < 1:
            raise ValueError(f"dead count must be a positive integer, got {self.count!r}")


@dataclass(frozen=True, slots=True)
class Claimed:
    """Spec 102: the claims a launch wrote, gate.json's claims: their holder, `gate <session
    id>`, the numbers, and the until they were last written with, which tells a still-working
    tick when a renewal is due without reading GitHub"""

    holder: Holder
    numbers: tuple[int, ...]
    until: dt.datetime

    def __post_init__(self) -> None:
        if not self.numbers or any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in self.numbers):
            raise ValueError(f"claims.numbers must be issue or pull request numbers, got {self.numbers!r}")
        moment = self.until
        if moment.utcoffset() != dt.timedelta(0) or moment.second or moment.microsecond:
            raise ValueError(f"claims.until must be a UTC time to the minute, got {moment.isoformat()}")

    def record(self) -> dict[str, object]:
        return {"holder": str(self.holder), "numbers": list(self.numbers), "until": self.until.isoformat()}

    @classmethod
    def of(cls, data: object) -> Claimed:
        if not isinstance(data, dict) or set(data) != {"holder", "numbers", "until"}:
            raise ValueError("claims: expected exactly holder, numbers, and until")
        if not isinstance(data["holder"], str) or not isinstance(data["numbers"], list):
            raise ValueError("claims: holder must be a string and numbers a list")
        try:
            holder = Holder(data["holder"])
        except ShipmillError as exc:
            raise ValueError(f"claims: {exc}") from None
        return cls(holder, tuple(data["numbers"]), moment(data["until"], "claims.until"))

    def due(self, now: dt.datetime, minutes: int) -> bool:
        """S-102-9: the claims are less than half of claim_minutes from their until"""
        return self.until - now < dt.timedelta(minutes=minutes) / 2


@dataclass(frozen=True, slots=True)
class Launch:
    """The last session the gate started, and the findings it started it for; process is set
    for a headless launch (D-17) and None for an interactive one; deaths, the dead sessions in
    a row right before it (#500), None when the one before it ran; item, the item's brief()
    line (`NEW #774`), None in a gate.json written before spec 048 (S-048-14); stopped, when a
    STALLED tick first sent its process group SIGTERM (spec 048), None while the gate never did;
    credential, the credential it ran with as its pause names it (spec 089), never the token;
    sandboxed, a headless launch that ran in spec 087's sandbox, whose log the first tick after
    its end reads for the sandbox's refusals (S-087-14); claims, the claims it wrote before it
    started the session (spec 102), None when it wrote none or once the tick after its end
    released them; worktree, the directory its session started in, recorded only with
    [agents] max_sessions above 1 (spec 116), None otherwise"""

    fingerprint: str
    session: str
    at: dt.datetime
    process: Process | None = None
    deaths: Deaths | None = None
    item: str | None = None
    stopped: dt.datetime | None = None
    credential: str | None = None  # spec 089: credential_id of what it ran with; None before spec 089
    sandboxed: bool = False  # spec 087: absent, false, in one written before it or launched without --sandbox
    claims: Claimed | None = None  # spec 102: absent in one written before it, or with no claim left
    worktree: Path | None = None  # spec 116: absent at max_sessions 1, and in one written before it

    def __post_init__(self) -> None:
        if self.worktree is not None and (not isinstance(self.worktree, Path) or not self.worktree.is_absolute()):
            raise ValueError(f"worktree must be an absolute path, got {self.worktree!r}")
        if not isinstance(self.sandboxed, bool):
            raise ValueError(f"sandboxed must be true or false, got {self.sandboxed!r}")
        if self.sandboxed and self.process is None:
            raise ValueError("sandboxed needs a headless launch's process; an interactive session is never sandboxed")
        if self.credential is not None and (
            not isinstance(self.credential, str) or CREDENTIAL_NAMED.fullmatch(self.credential) is None
        ):
            raise ValueError(f"credential must be login or 16 hex digits, got {self.credential!r}")
        if self.item is not None and (not isinstance(self.item, str) or not self.item.strip()):
            raise ValueError(f"item must be a non-empty string, got {self.item!r}")
        if self.stopped is not None and self.process is None:
            raise ValueError("stopped needs a headless launch's process; an interactive session is never STALLED")

    @property
    def mode(self) -> Mode:
        return Mode.INTERACTIVE if self.process is None else Mode.HEADLESS

    @property
    def named(self) -> str:
        """The item as a RUNNING line names it"""
        return "item not recorded" if self.item is None else self.item

    def minutes(self, now: dt.datetime) -> int:
        """Whole minutes since the launch, as of now"""
        return minutes_between(self.at, now)


@dataclass(frozen=True, slots=True)
class Launches:
    """gate.json (spec 116): newest, the newest launch, today's object, and live, every other
    launch whose session's end isn't recorded yet, each a headless one, tracked by its own
    process (D-17); live is None for a gate.json without the key, as written at max_sessions 1
    or before spec 116, which reads as its one launch and no other (S-116-3)"""

    newest: Launch
    live: tuple[Launch, ...] | None = None

    def __post_init__(self) -> None:
        others = () if self.live is None else self.live
        if any(launch.process is None for launch in others):
            raise ValueError("live: every launch in it must be a headless one, with its pid and start time")
        sessions = [self.newest.session, *(launch.session for launch in others)]
        if len(set(sessions)) != len(sessions):
            raise ValueError("live: a session must appear once in gate.json, its newest launch included")

    @property
    def others(self) -> tuple[Launch, ...]:
        """The launches besides the newest whose end isn't recorded: none without live"""
        return () if self.live is None else self.live


def launch_of(data: object) -> Launch:
    """One launch object of gate.json; one without mode, as written before headless mode, is an
    interactive launch, one without dead, as written before #500, follows a session that ran,
    one without item, as written before spec 048, names no item (S-048-14), one without stopped
    follows a session the gate never stopped, and one without worktree was written at
    max_sessions 1 or before spec 116"""
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    fingerprint, session = text(data["fingerprint"], "fingerprint"), text(data["session"], "session")
    process = None
    if Mode(data.get("mode", Mode.INTERACTIVE.value)) is Mode.HEADLESS:
        uuid.UUID(session)
        process = Process(data["pid"], data["started"])
    deaths = None
    if "dead" in data:
        dead = data["dead"]
        if not isinstance(dead, dict) or set(dead) != {"count", "since"}:
            raise ValueError("dead: expected exactly count and since")
        deaths = Deaths(dead["count"], moment(dead["since"], "dead.since"))
    at = moment(data["at"], "at")
    item = data.get("item")  # S-048-14: absent in one written before spec 048
    stopped = moment(data["stopped"], "stopped") if "stopped" in data else None
    credential = data.get("credential")  # spec 089: absent in one written before it
    sandboxed = data.get("sandboxed", False)  # spec 087: absent in one written before it, or unsandboxed
    claims = Claimed.of(data["claims"]) if "claims" in data else None  # spec 102
    worktree = None
    if "worktree" in data:  # spec 116: absent at max_sessions 1, and in one written before it
        if not isinstance(data["worktree"], str) or not data["worktree"]:
            raise ValueError(f"worktree must be a non-empty path, got {data['worktree']!r}")
        worktree = Path(data["worktree"])
    return Launch(
        fingerprint,
        session,
        at,
        process,
        deaths,
        item,
        stopped,
        credential,
        sandboxed,
        claims,
        worktree,
    )


def malformed(path: Path, exc: Exception) -> ShipmillError:
    """A gate.json the gate can't read. It names the sessions still running, which nothing else
    records, so unlike the gate's other state files its fix never deletes it: it is moved aside
    once none of them runs"""
    return ShipmillError(
        f"{path} is malformed ({exc}); it records the sessions the gate started, which may still run",
        f"check that no session {path} names still runs, then mv {path} {path}.malformed",
    )


def load_launches(path: Path) -> Launches | None:
    """gate.json, its newest launch and its live list (spec 116); None without the file"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        live = None
        if LIVE in data:
            if not isinstance(data[LIVE], list):
                raise ValueError(f"live must be a list of launches, got {data[LIVE]!r}")
            live = tuple(launch_of(entry) for entry in data[LIVE])
        newest = launch_of({k: v for k, v in data.items() if k != LIVE})
        return Launches(newest, live)
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise malformed(path, exc) from None


def load_launch(path: Path) -> Launch | None:
    """gate.json's newest launch, as launch_of reads it; None without the file"""
    found = load_launches(path)
    return None if found is None else found.newest


def save_launch(path: Path, launch: Launch) -> None:
    """gate.json with launch as its newest, keeping the live list the file holds, if any"""
    found = load_launches(path)
    others = None if found is None else found.live
    kept = None if others is None else tuple(o for o in others if o.session != launch.session)
    save_launches(path, Launches(launch, kept))


def save_launches(path: Path, launches: Launches) -> None:
    """gate.json: the newest launch's object, and live only when launches has it (spec 116),
    written to a temporary file and moved into place, so no reader finds half a file"""
    record = launch_record(launches.newest)
    if launches.live is not None:
        record[LIVE] = [launch_record(launch) for launch in launches.live]
    write(path, record, ordered=False)


def launch_record(launch: Launch) -> dict[str, object]:
    """An interactive launch's record is the one written before headless mode; dead is written
    only after a run of dead sessions (#500), stopped only once a STALLED tick stopped it, and
    worktree only with max_sessions above 1 (spec 116)"""
    record: dict[str, object] = {"fingerprint": launch.fingerprint, "session": launch.session}
    if launch.item is not None:  # S-048-14: beside its fingerprint
        record["item"] = launch.item
    record["at"] = launch.at.isoformat()
    if launch.process is not None:
        record |= {"mode": launch.mode.value, "pid": launch.process.pid, "started": launch.process.started}
    if launch.deaths is not None:
        record["dead"] = {"count": launch.deaths.count, "since": launch.deaths.since.isoformat()}
    if launch.stopped is not None:
        record["stopped"] = launch.stopped.isoformat()
    if launch.credential is not None:
        record["credential"] = launch.credential
    if launch.sandboxed:  # spec 087: an unsandboxed launch's record is the one before it
        record["sandboxed"] = True
    if launch.claims is not None:  # spec 102: a launch that claimed nothing has the record before it
        record["claims"] = launch.claims.record()
    if launch.worktree is not None:  # spec 116: written only with max_sessions above 1
        record["worktree"] = str(launch.worktree)
    return record


def start_time(pid: int) -> str | None:
    """The process's start time, `ps -p <pid> -o lstart=` (macOS and Linux), in the C locale so
    every tick reads it the same; None when no process has that pid"""
    env = {**os.environ, "LC_ALL": "C"}
    proc = subprocess.run(["ps", "-p", str(pid), "-o", "lstart="], capture_output=True, text=True, check=False, env=env)
    started = proc.stdout.strip()
    if proc.returncode != 0 or not started:
        return None
    return started


def running_launches(launches: Launches | None, started: StartTime, now: dt.datetime) -> set[str]:
    """The sessions of gate.json whose process runs (D-17), and those launched at now, this
    tick's, whose process has only just started"""
    every = () if launches is None else (launches.newest, *launches.others)
    return {
        o.session
        for o in every
        if o.at == now
        or (o.process is not None and o.process.started is not None and started(o.process.pid) == o.process.started)
    }


def session_tree(root: Path, session: str) -> Path:
    """Spec 116 (S-116-10): the worktree a session started above max_sessions 1 runs in,
    `<gate checkout>/.claude/worktrees/gate-<session id>`"""
    return root.absolute() / SESSION_TREES / f"{SESSION_TREE}{uuid.UUID(session)}"


def tree_session(path: Path) -> str | None:
    """The session id a worktree's path names as session_tree places it,
    `<checkout>/.claude/worktrees/gate-<session id>`; None for any other path"""
    if path.parent.name != SESSION_TREES.name or path.parent.parent.name != SESSION_TREES.parent.name:
        return None
    named = path.name.removeprefix(SESSION_TREE)
    if named == path.name:
        return None
    try:
        session = str(uuid.UUID(named))
    except ValueError:
        return None
    return session if session == named else None


def tree_kept(git: Git, path: Path, trees: Collection[Path], default: Callable[[], str]) -> str | None:
    """S-116-12: why a session's worktree stays, None once it is proved clean and landed: no
    worktree of trees lies inside it, `git status --porcelain` in it prints nothing, untracked
    files included, and its HEAD is contained in a local branch or in origin/<default>, with
    default() read only when no local branch holds it"""
    inside = sorted(t for t in trees if path.resolve() in t.resolve().parents)
    if inside:
        return f"holds worktree {inside[0]}"
    tree = Git(path)
    changed = tree.run("status", "--porcelain", "--untracked-files=all").splitlines()
    if changed:
        return f"uncommitted changes ({len(changed)} {'path' if len(changed) == 1 else 'paths'})"
    head = tree.run("rev-parse", "--verify", "HEAD^{commit}").strip()
    if git.run("for-each-ref", "--count=1", "--contains", head, "refs/heads").strip():
        return None
    branch = default()  # inside a ref pattern only, never an argument git could read as an option (#889)
    if git.run("for-each-ref", "--count=1", "--contains", head, f"refs/remotes/origin/{branch}").strip():
        return None
    return f"HEAD {head[:12]} is on no local branch and not in origin/{branch}"
