"""The git operations the bot needs, on a checkout whose remote is origin"""

import datetime as dt
import os
import re
import signal
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.tag import Tag
from shipmill.domain.release.version import PATTERN, TAG_PREFIX, Version
from shipmill.policy.table import CONFIG_PATH, branch_in

REMOTE = "origin"
WORKFLOWS = ".github/workflows/"  # the CI a run resolves at its own commit, not at the tree it releases
_SQUASHED = re.compile(r" \(#([1-9][0-9]*)\)$")  # a squash merge's subject ends with its number (D-96)
_MERGED = re.compile(r"^Merge pull request #([1-9][0-9]*)\b")  # a merge commit's subject (D-96)
# #2491, docs/retry-policy.md: git's network reads run once more after GIT_PAUSE seconds when
# their stderr reads a transient network failure, and never after an auth or missing-ref one
GIT_READS = frozenset({"fetch", "ls-remote"})  # the only commands Git.read runs: a push may have landed
GIT_PAUSE = 5.0  # seconds before the one rerun, as gh_call.GH_PAUSE
GIT_TRANSIENT = re.compile(
    r"could not resolve host|connection (?:reset|refused|timed out)|operation (?:timed out|too slow)"
    r"|failed to connect to|the remote end hung up|early EOF|unexpected disconnect|returned error: 5\d\d"
    r"|\bHTTP 5\d\d\b",
    re.IGNORECASE,
)
GIT_REFUSED = re.compile(  # never transient, whatever else git printed beside it
    r"authentication failed|invalid username or password|permission denied|could not read (?:username|password)"
    r"|terminal prompts disabled|repository not found|couldn't find remote ref|not found"
    r"|returned error: 4\d\d|\bHTTP 4\d\d\b",
    re.IGNORECASE,
)

PUSH_UNSURE = "the push may have landed: read the ref on origin before pushing it again"

# #3799: a connection that hangs without closing never fails by itself, and a gate's tick waits as long as its
# git does, so git's network commands end after a limit (docs/retry-policy.md)
LIMITS: Mapping[str, float] = {"ls-remote": 300.0, "fetch": 3600.0, "push": 3600.0}
"""Seconds a network command may take in all. They end what will never answer, so each is far past a slow
command that works: ls-remote gets a list of refs, a fetch may bring a whole large repository, and a push
runs the checkout's own pre-push hook first"""
LOW_SPEED = {"GIT_HTTP_LOW_SPEED_LIMIT": "1", "GIT_HTTP_LOW_SPEED_TIME": "300"}
"""git's own limit over HTTP, which ends a stalled read long before LIMITS: under 1 byte/s for 300 s"""
GRACE = 10.0  # seconds git has after SIGTERM to remove its lock files before SIGKILL


def transient(stderr: str) -> bool:
    """Whether a failed git network read's stderr reads a transient network failure (an
    unresolved host, a reset, refused, or timed-out connection, the remote hanging up, a 5xx),
    and no refused auth or missing repository or ref"""
    return GIT_TRANSIENT.search(stderr) is not None and GIT_REFUSED.search(stderr) is None


def pull_numbers(subjects: list[str]) -> list[int]:
    """The pull requests commit subjects name, each once, in the subjects' order: `<title>
    (#N)` for a squash, `Merge pull request #N` for a merge commit; any other subject names none"""
    found: list[int] = []
    for subject in subjects:
        named = _SQUASHED.search(subject) or _MERGED.match(subject)
        if named is not None and int(named[1]) not in found:
            found.append(int(named[1]))
    return found


def is_network(args: Sequence[str]) -> bool:
    """Whether git's arguments, its subcommand first, are one of the commands with a limit"""
    return bool(args) and args[0] in LIMITS


def run_git(
    before: Sequence[str],
    args: Sequence[str],
    *,
    stdin: bytes | None = None,
    env: Mapping[str, str] | None = None,
    cwd: str | os.PathLike[str] | None = None,
    limits: Mapping[str, float] = LIMITS,
    grace: float = GRACE,
) -> subprocess.CompletedProcess[bytes]:
    """`git <before> <args>`, args starting at the subcommand, in env (None: this process's). One stopped at
    its limit is a failure whose stderr names the command and reads a timeout; every process it started is
    stopped with it"""
    given = dict(os.environ if env is None else env)
    if list(args[:1]) != ["push"] and not LOW_SPEED.keys() & given.keys():
        # never on a push, which is quiet while git packs and while origin's hooks run. A local command
        # has it too, since in a partial clone it may fetch
        given.update(LOW_SPEED)
    cmd = ["git", *before, *args]
    limit = limits.get(args[0]) if args else None
    if limit is None:
        return subprocess.run(cmd, input=stdin, capture_output=True, env=given, cwd=cwd, check=False)
    with subprocess.Popen(
        cmd,
        stdin=None if stdin is None else subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=given,
        cwd=cwd,
    ) as proc:
        try:
            out, err = proc.communicate(stdin, timeout=limit)
        except subprocess.TimeoutExpired:
            out, err = _stopped(proc, grace)
            if proc.returncode != 0:  # 0: it finished just as it was stopped
                err += f"\ngit {args[0]} gave no answer in {limit:g} s and was stopped: operation timed out".encode()
        except BaseException:  # as subprocess.run: an interrupt leaves no git behind
            proc.kill()
            raise
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def run_git_text(
    before: Sequence[str],
    args: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    cwd: str | os.PathLike[str] | None = None,
    limits: Mapping[str, float] = LIMITS,
) -> subprocess.CompletedProcess[str]:
    """run_git with its output as UTF-8 text"""
    done = run_git(before, args, env=env, cwd=cwd, limits=limits)
    out, err = done.stdout.decode("utf-8"), done.stderr.decode("utf-8", errors="replace")
    return subprocess.CompletedProcess(done.args, done.returncode, out, err)


def _stopped(proc: subprocess.Popen[bytes], grace: float) -> tuple[bytes, bytes]:
    """Stop git and every process under it, and return what it had written. git's own helpers outlive a git
    that is killed alone (git-remote-https, ssh), so the tree is read first; it is no process group, whose
    git could neither ask a person for a password nor end with the job that started it. SIGTERM lets git
    remove its lock files, which would fail every later fetch"""
    tree = _under({proc.pid}, _processes())
    proc.terminate()
    _signal(tree, signal.SIGTERM)
    try:
        out, err = proc.communicate(timeout=grace)
    except subprocess.TimeoutExpired:
        out, err = b"", b""
    now = _processes()
    left = {pid: name for pid, name in tree.items() if now.get(pid, (0, ""))[1] == name}
    _signal(left | _under(set(left), now), signal.SIGKILL)
    proc.kill()  # nothing once it has ended
    proc.wait()
    return out, err


def _processes() -> dict[int, tuple[int, str]]:
    """Each process's parent and program by its pid, as `ps` tells them; none where ps can't run, and then
    git alone is stopped"""
    try:
        listed = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,comm="], capture_output=True, check=False)
    except OSError:
        return {}
    found = {}
    for line in listed.stdout.decode(errors="replace").splitlines():
        pid, parent, name = line.split(None, 2)
        found[int(pid)] = (int(parent), name)
    return found


def _under(roots: set[int], processes: Mapping[int, tuple[int, str]]) -> dict[int, str]:
    """The processes started under roots, at any depth, with their programs"""
    found: dict[int, str] = {}
    parents = set(roots)
    while parents:
        children = {pid: name for pid, (parent, name) in processes.items() if parent in parents and pid not in found}
        found |= children
        parents = set(children)
    return found


def _signal(pids: Mapping[int, str], number: signal.Signals) -> None:
    for pid in pids:
        try:
            os.kill(pid, number)
        except ProcessLookupError:
            continue  # it has ended


class Git:
    def __init__(
        self,
        root: Path,
        name: str = "",
        email: str = "",
        sleep: Callable[[float], None] = time.sleep,
        limits: Mapping[str, float] = LIMITS,
        grace: float = GRACE,
    ) -> None:
        self.root = root
        self._limits, self._grace = limits, grace  # the network commands' (#3799); a test passes its own
        self._sleep = sleep  # the wait before a network read's rerun (#2491); a test passes its own
        self._identity = ("-c", f"user.name={name}", "-c", f"user.email={email}") if name else ()
        self.env: dict[str, str] = {}  # extra environment for git, such as GIT_COMMITTER_DATE
        self._common: Path | None = None  # common_dir's answer, read once per instance (#2512)
        # #2502: one instance is one gate tick's git, so origin's default branch, the landing
        # branch, and each origin/<branch> fetch are read once per instance, never again
        self._default: str | None = None
        self._landing: str | None = None
        self._tracked: set[str] = set()
        self._configs: dict[str, str | None] = {}

    def common_dir(self) -> Path:
        """The checkout's git common dir, shared by its worktrees: `git rev-parse
        --git-common-dir`, a relative answer joined with root; read once, then kept"""
        if self._common is None:
            common = Path(self.run("rev-parse", "--git-common-dir").strip())
            self._common = common if common.is_absolute() else self.root / common
        return self._common

    def _proc(
        self, args: tuple[str, ...], stdin: bytes | None = None, extra: Mapping[str, str] | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        return run_git(
            ("-C", str(self.root), *self._identity),
            args,
            stdin=stdin,
            env={**os.environ, **self.env, **(extra or {})},
            limits=self._limits,
            grace=self._grace,
        )

    def _attempt(self, args: tuple[str, ...], stdin: bytes | None) -> tuple[subprocess.CompletedProcess[bytes], bool]:
        """git run once, and whether it ran again: a network read (GIT_READS) follows
        docs/retry-policy.md's read rule, so a failure whose stderr reads a transient network
        failure runs once more after GIT_PAUSE seconds (#2491); anything else runs once"""
        proc = self._proc(args, stdin)
        if proc.returncode == 0 or not args or args[0] not in GIT_READS:
            return proc, False
        if not transient(proc.stderr.decode(errors="replace")):
            return proc, False
        self._sleep(GIT_PAUSE)
        return self._proc(args, stdin), True

    def run(self, *args: str, stdin: bytes | None = None) -> str:
        """git's stdout; a failure raises, naming git's error, and for a network read whether it
        was run again (#2491)"""
        proc, again = self._attempt(args, stdin)
        if proc.returncode != 0:
            err = proc.stderr.decode(errors="replace").strip()
            rerun = f", run again after {GIT_PAUSE:g} s" if again else ""
            raise ShipmillError(f"git {' '.join(args)} failed{rerun}: {err}")
        return proc.stdout.decode()

    def read(self, *args: str) -> str:
        """`git fetch` or `git ls-remote` through run, which runs it again once after a transient
        network failure (#2491); anything else is refused, since a write may have landed"""
        if not args or args[0] not in GIT_READS:
            raise ValueError(f"git {' '.join(args[:1])} is not a network read: only {sorted(GIT_READS)} run again")
        return self.run(*args)

    def run_bytes(self, *args: str) -> bytes:
        proc = self._proc(args)
        if proc.returncode != 0:
            raise ShipmillError(f"git {' '.join(args)} failed: {proc.stderr.decode(errors='replace').strip()}")
        return proc.stdout

    def apply(self, patch: bytes) -> str:
        """Apply a patch to the index and work tree with a 3-way merge; the error, or ''"""
        proc = self._proc(("apply", "--3way", "--index", "-"), patch)
        return "" if proc.returncode == 0 else proc.stderr.decode(errors="replace").strip()

    def ok(self, *args: str, stdin: bytes | None = None) -> bool:
        """Whether git succeeded; a network read runs again once after a transient failure (#2491)"""
        return self._attempt(args, stdin)[0].returncode == 0

    def sha(self, rev: str = "HEAD") -> str:
        return self.run("rev-parse", "--verify", f"{rev}^{{commit}}").strip()

    def show(self, rev: str, path: str) -> str | None:
        proc = self._proc(("show", f"{rev}:{path}"))
        return proc.stdout.decode() if proc.returncode == 0 else None

    def is_ancestor(self, ancestor: str, rev: str) -> bool:
        return self.ok("merge-base", "--is-ancestor", ancestor, rev)

    def first_parent(self, rev: str) -> str:
        return self.sha(f"{rev}^1")

    def first_parent_count(self, rev: str = "HEAD") -> int:
        return int(self.run("rev-list", "--count", "--first-parent", rev).strip())

    def commit_time(self, rev: str = "HEAD") -> dt.datetime:
        return dt.datetime.fromisoformat(self.run("show", "-s", "--format=%cI", rev).strip())

    def commits_since(self, since: str, rev: str) -> dict[str, dt.datetime]:
        """The commits in rev and not in since, each with its committer time"""
        out = self.run("log", "--format=%H %cI", rev, f"^{since}")
        return {sha: dt.datetime.fromisoformat(when) for sha, when in (line.split(" ", 1) for line in out.splitlines())}

    def merged_pulls(self, since: str, rev: str) -> list[int]:
        """The pull requests merged between since and rev: those the subjects of the
        first-parent commits in rev and not in since name, newest first (D-96)"""
        return pull_numbers(self.run("log", "--first-parent", "--format=%s", f"{since}..{rev}").splitlines())

    def changed_paths(self, since: str, rev: str = "HEAD") -> list[str]:
        return [p for p in self.run("diff", "--name-only", f"{since}..{rev}").splitlines() if p]

    def differs(self, a: str, b: str, path: str) -> bool:
        """Whether the trees of a and b differ under path; a git error raises rather than read as unchanged"""
        args = ("diff", "--quiet", "--no-ext-diff", a, b, "--", path)
        proc = self._proc(args)
        if proc.returncode not in (0, 1):
            raise ShipmillError(f"git {' '.join(args)} failed: {proc.stderr.decode(errors='replace').strip()}")
        return proc.returncode == 1

    def tags(self) -> list[Tag]:
        """Release tags (v + a version) with their commit and creation time, oldest first;
        other tags are not the bot's and are skipped"""
        out = self.run(
            "for-each-ref",
            "--format=%(refname:strip=2)%09%(*objectname)%09%(objectname)%09%(creatordate:iso-strict)",
            "refs/tags",
        )
        found = []
        for line in out.splitlines():
            name, peeled, obj, date = line.split("\t")
            if not name.startswith(TAG_PREFIX) or not PATTERN.fullmatch(name[len(TAG_PREFIX) :]):
                continue
            found.append(Tag(Version.of_tag(name), peeled or obj, dt.datetime.fromisoformat(date)))
        return sorted(found, key=lambda t: t.date)

    def default_branch(self) -> str:
        """origin's default branch, as `git ls-remote --symref origin HEAD` names it; asked once
        per instance (#2502)"""
        if self._default is None:
            head = self.read("ls-remote", "--symref", REMOTE, "HEAD")
            found = re.search(r"^ref: refs/heads/(\S+)\s+HEAD$", head, re.MULTILINE)
            if found is None:
                raise ShipmillError(f"origin of {self.root} names no default branch")
            self._default = found.group(1)
        return self._default

    def track(self, branch: str) -> None:
        """origin's branch fetched into refs/remotes/origin/<branch>, past a rewrite, with the
        tags, as watch_state.py fetches it; at most once per instance, and not at all once
        settled marked it current (#2502, D-158). The branch reaches git only inside a
        refs/heads/ refspec, never as an option (#889)"""
        if branch in self._tracked:
            return
        self.read("fetch", "-q", "--force", "--tags", REMOTE, f"+refs/heads/{branch}:refs/remotes/{REMOTE}/{branch}")
        self._tracked.add(branch)

    def settled(self, branch: str) -> None:
        """Mark refs/remotes/origin/<branch> current, as the gate's pre-check found it (D-158):
        track fetches it no more for this instance"""
        self._tracked.add(branch)

    def tracked(self, branch: str) -> bool:
        """Whether this instance fetched origin's branch, or found it current"""
        return branch in self._tracked

    def landing_branch(self) -> str:
        """The branch releases land on, which the landing checks compare against: the `branch`
        the config at origin's default branch sets, else that default branch (#694). origin's
        default branch is fetched first (track) and its config read at the trusted ref, never
        from the working tree, which a session may have left on a pull request's branch (D-16,
        D-48, #697); read once per instance (#2502)"""
        if self._landing is None:
            trusted = self.default_branch()
            text = self.config_at(trusted)
            named = None if text is None else branch_in(text, f"{CONFIG_PATH} at {REMOTE}/{trusted}")
            self._landing = trusted if named is None else named
        return self._landing

    def config_at(self, branch: str) -> str | None:
        """The config's text at origin's branch, current first (track), read from git at that
        ref, never from the working tree (D-16); None without one. Read once per instance and
        branch (#2502)"""
        if branch not in self._configs:
            self.track(branch)
            self._configs[branch] = self.show(f"refs/remotes/{REMOTE}/{branch}", CONFIG_PATH.as_posix())
        return self._configs[branch]

    def landing_tracked(self) -> str | None:
        """The landing branch when this instance read it and has origin's copy current, else None"""
        return self._landing if self._landing is not None and self._landing in self._tracked else None

    def remote_branch(self, branch: str) -> str | None:
        out = self.read("ls-remote", "--heads", REMOTE, f"refs/heads/{branch}").split()
        return out[0] if out else None

    def remote_tag(self, tag: str) -> bool:
        return bool(self.read("ls-remote", "--tags", REMOTE, f"refs/tags/{tag}").strip())

    def remote_tag_commit(self, tag: str) -> str | None:
        """The commit origin's tag points at, peeled past an annotated tag's object
        (`refs/tags/<tag>^{}`, which ls-remote lists only when asked by that name), else the ref
        itself for a lightweight tag; None without the tag"""
        name = f"refs/tags/{tag}"
        peeled = f"{name}^{{}}"
        refs: dict[str, str] = {}
        for line in self.read("ls-remote", "--tags", REMOTE, name, peeled).splitlines():
            if line.strip():
                obj, ref = line.split("\t", 1)
                refs[ref.strip()] = obj.strip()
        return refs.get(peeled, refs.get(name))

    def fetch(self, *refspecs: str) -> None:
        self.read("fetch", "-q", "--tags", REMOTE, *refspecs)

    def push(self, *refspecs: str, config: tuple[tuple[str, str], ...] = ()) -> str:
        """Push to origin; git's error when the remote rejected it (such as a ref that
        moved), else ''. An error that reads a network failure, a push stopped at its limit
        among them, ends with PUSH_UNSURE (#3799): it runs once, and may have landed. config
        holds git settings for this push alone, passed through GIT_CONFIG_* in git's
        environment, never its arguments, so a credential in them appears in no process
        argument (spec 054); they follow any GIT_CONFIG_* entries the environment already
        holds, which keep applying"""
        extra: dict[str, str] = {}
        if config:
            count = {**os.environ, **self.env}.get("GIT_CONFIG_COUNT", "0")
            if not count.isdecimal():
                raise ShipmillError(f"GIT_CONFIG_COUNT is {count!r}, not a count; nothing was pushed")
            start = int(count)
            extra["GIT_CONFIG_COUNT"] = str(start + len(config))
            for index, (key, value) in enumerate(config, start):
                extra[f"GIT_CONFIG_KEY_{index}"] = key
                extra[f"GIT_CONFIG_VALUE_{index}"] = value
        proc = self._proc(("push", "-q", REMOTE, *refspecs), extra=extra)
        if proc.returncode == 0:
            return ""
        error = proc.stderr.decode(errors="replace").strip()
        return f"{error}; {PUSH_UNSURE}" if transient(error) else error

    def dirty(self) -> bool:
        return bool(self.run("status", "--porcelain").strip())


def state_dir(git: Git) -> Path:
    """The gate's state folder: shared by every worktree of the checkout, and never committed"""
    return git.common_dir() / "shipmill"
