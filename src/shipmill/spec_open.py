"""`spec open` (spec 053): open a spec's pull request that the spec gate can follow.

Every check runs before the first write: the path, `specs.py check`, the spec's status, the
App, the leak check of --body-file (spec 081), the feature issue, the branch on origin, and that
no file it commits changed on the default branch since the working tree's base (#1623), and
`specs.py contradictions --new-only` on the spec against origin's default branch, so an
amendment answers only for the findings its copy there doesn't have (spec 099).
Then one commit, checked for leaks before it is pushed, on `spec/NNN-<slug>` from
origin's default branch and its push, the pull request whose body opens with the `item spec_for=#N`
pair (spec 160) above its `Spec for #N` line, and the
feature verdict on #N in comments.md's Feature template, then the hold comment `shipmill wait`
posts, its `waits-on` pair holding the issue on the pull request until it merges (S-160-23). It
never files the feature issue and asks no question. `spec adopt` (spec_adopt.py) writes the pair
into a pull request opened before it.
"""

import os
import re
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol

from shipmill import item_marks, verdicts
from shipmill.app_gh import pull_url
from shipmill.domain.items.origin import (
    GATE_ENV,
    NO_SESSION,
    ORIGIN_KEY,
    SESSION_ENV,
    Origin,
    OriginLines,
    SessionId,
    carries_origin,
    with_origin,
)
from shipmill.domain.marks.agent_marker import marked
from shipmill.errors import ReleaseError
from shipmill.gitrepo import REMOTE, Git
from shipmill.model import ItemRef, Kind
from shipmill.ops.link import hold_text
from shipmill.scripts import specs as _specs

_PATH = re.compile(r"docs/specs/(\d{3,})-([a-z0-9]+(?:-[a-z0-9]+)*)\.md")
_GOAL = re.compile(r"G-[1-9][0-9]*")
QUALITY_BAR = "quality bar"
APPROVED = "approved"
NO_ISSUE = (
    "a spec pull request needs its feature issue: pass --issue N, the issue the maintainer filed or the "
    "accepted opportunity the spec is for; spec open never files it (spec 053), and nothing was written"
)


@dataclass(frozen=True, slots=True)
class SpecPath:
    """A spec's file, docs/specs/NNN-<slug>.md, relative to the repo's root"""

    number: str  # NNN, as the file name writes it
    slug: str

    @classmethod
    def parse(cls, text: str) -> SpecPath:
        found = _PATH.fullmatch(text)
        if found is None:
            raise ReleaseError(
                "a spec's path is docs/specs/NNN-<slug>.md, relative to the repo's root, its slug lowercase words "
                f"joined by '-'; got {text!r}"
            )
        return cls(found.group(1), found.group(2))

    @property
    def path(self) -> PurePosixPath:
        return PurePosixPath(f"docs/specs/{self.number}-{self.slug}.md")

    @property
    def branch(self) -> str:
        return f"spec/{self.number}-{self.slug}"


@dataclass(frozen=True, slots=True)
class Spec:
    """What spec open reads of a spec, through specs.py: its title, its status, and the goal
    ids its `serves:` line names (none for `serves: quality bar` or without the line)"""

    title: str
    status: str
    goals: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Record:
    """What GitHub holds at a number of the repo: an issue or a pull request, open or not"""

    kind: Kind  # S-153-2
    open: bool


class Checkout(Protocol):
    """The git side of spec open, on the repo's checkout and its origin"""

    def default_branch(self) -> str:
        """origin's default branch"""
        ...

    def remote_branch(self, branch: str) -> str | None:
        """The branch's commit on origin; None when origin has no such branch"""
        ...

    def stale(self, base: str, paths: Sequence[PurePosixPath]) -> tuple[PurePosixPath, ...]:
        """The paths whose content on origin's base differs from their content at the merge-base
        of the working tree's commit and that head: a change landed since the tree was made,
        which publishing the tree's copy would undo (#1623). A path absent at both reads the same"""
        ...

    def contradictions(self, base: str, spec: PurePosixPath) -> tuple[str, ...]:
        """`specs.py contradictions --new-only` on the working tree's spec against origin's base
        (spec 099): one line per finding the base's copy of the spec doesn't also yield, none when
        it finds nothing; raises when it can't run"""
        ...

    def publish(
        self, branch: str, base: str, paths: Sequence[PurePosixPath], message: str, vet: Callable[[str], None]
    ) -> None:
        """Push branch to origin: one commit on origin's base holding the working tree's paths;
        vet gets the push's refspec, `<commit>:refs/heads/<branch>`, before it is sent, and
        raises to stop it"""
        ...


class Leaks(Protocol):
    """The leak check (spec 081) on what spec open sends; each raises before anything is sent"""

    def body(self, text: str) -> None:
        """--body-file's text, as the pull request's body sends it"""
        ...

    def push(self, refspec: str) -> None:
        """The commit a push of refspec to origin would send"""
        ...


class Hub(Protocol):
    """The GitHub side of spec open; every write goes as `shipmill gh` writes"""

    def record(self, number: int) -> Record | None:
        """The issue or pull request at number; None when the repo has neither"""
        ...

    def open_pull(self, title: str, body: str, head: str, base: str) -> str:
        """Open the pull request; its URL"""
        ...

    def comment(self, number: int, body: str) -> None: ...

    def hold(self, number: int, body: str) -> None:
        """Post the hold comment, its `waits-on` pair opening it, through `shipmill wait`'s route"""
        ...


SESSION_FLAG = "--session"


@dataclass(frozen=True, slots=True)
class SessionFlag:
    """S-119-5: the `--session` of a command of shipmill's own that opens a pull request
    (`spec open`, `revert open`), and, in a session `shipmill gate` started (GATE_ENV is `1`),
    the session's id the gate put in SESSION_ENV; gate is None elsewhere. Read with `lines`
    before the command's first write"""

    given: str | None
    gate: SessionId | None

    @classmethod
    def of(cls, given: str | None, environ: Mapping[str, str]) -> SessionFlag:
        """The flag as given, with the gate's session read from environ; an id in SESSION_ENV
        that is no UUID exits 2 here, before any write, rather than in shipmill gh after the push"""
        return cls(given, SessionId.of_env(environ) if environ.get(GATE_ENV) == "1" else None)

    def lines(self, command: str) -> OriginLines:
        """The origin lines the command writes as its body's last paragraph: in a gate session the
        gate's id with gate, the lines shipmill gh would write (S-119-4), so the body holds them as
        the App or as the host; elsewhere a UUID with steered and `none` with hand. Exits 2 for
        a flag given in a gate session, none given outside one, and a value neither a UUID nor
        none"""
        if self.gate is not None:
            if self.given is not None:
                raise ReleaseError(
                    f"{command} {SESSION_FLAG} is refused in a session shipmill gate started ({GATE_ENV}=1): "
                    f"its origin is the gate's, read from {SESSION_ENV} (spec 119); drop {SESSION_FLAG}. "
                    "Nothing was written"
                )
            return OriginLines(self.gate, Origin.GATE)
        if self.given is None:
            raise ReleaseError(
                f"{command} needs {SESSION_FLAG} outside a session shipmill gate started, to write its pull "
                f"request's origin lines (spec 119): {SESSION_FLAG} <your Claude Code session's id> writes "
                f"`{ORIGIN_KEY}: steered`, {SESSION_FLAG} {NO_SESSION} writes `{ORIGIN_KEY}: hand` for a person "
                "with no session. Nothing was written"
            )
        if self.given == NO_SESSION:
            return OriginLines(SessionId(None), Origin.HAND)
        try:
            session = SessionId(self.given.lower())
        except ReleaseError:
            raise ReleaseError(
                f"{command} {SESSION_FLAG} {self.given!r} is no session id: a UUID (8-4-4-4-12 hex) or "
                f"{NO_SESSION} (spec 119). Nothing was written"
            ) from None
        return OriginLines(session, Origin.STEERED)


@dataclass(frozen=True, slots=True)
class Request:
    """`spec open`'s arguments: the spec's path, --issue, --session (S-119-5), each --with, and
    --body-file"""

    path: str
    issue: int | None
    session: SessionFlag
    with_paths: tuple[str, ...] = ()
    body_file: Path | None = None


def open_spec(
    top: Path, repo: str, request: Request, checkout: Checkout, hub: Hub, app: Callable[[], None], leaks: Leaks
) -> str:
    """S-053-1 to S-053-7: every check, then the writes; the pull request's URL. app raises,
    as `shipmill gh` would before a write, when the App isn't available. Any failure before
    the writes raises with nothing written: no branch, commit, push, or GitHub write. S-081-12:
    leaks checks --body-file's text before the first write, and the commit before its push.
    S-119-5: the body ends with the origin lines --session names, or in a gate session the
    gate's; outside one without --session it exits 2 before any write"""
    if request.issue is None:
        raise ReleaseError(NO_ISSUE)
    if request.issue < 1:
        raise ReleaseError(f"--issue is the feature issue's number, 1 or more; got {request.issue}")
    spec_path = SpecPath.parse(request.path)
    if not plain_file(top, spec_path.path):
        raise ReleaseError(f"no spec file at {spec_path.path} in {top}; write it with specs.py new first")
    paths = (spec_path.path, *with_paths(top, spec_path.path, request.with_paths))
    text = _body_text(request.body_file)
    check_specs(top)
    spec = approved_spec(top, spec_path)
    app()
    origin = request.session.lines("spec open")  # S-119-5: once the App is known, before any write
    if carries_origin(text):
        raise ReleaseError(
            f"--body-file {request.body_file} carries a Shipmill-Session: or Shipmill-Origin: line, which spec open "
            f"writes itself (spec 119): take it out, and name the session with {SESSION_FLAG} outside a gate session. "
            "Nothing was written"
        )
    if request.body_file is not None:
        leaks.body(text)
    issue = request.issue
    check_issue(repo, issue, hub.record(issue))
    base = checkout.default_branch()
    branch = spec_path.branch
    if checkout.remote_branch(branch) is not None:
        raise ReleaseError(
            f"origin already has the branch {branch}: a pull request for this spec may be open; update that branch, "
            "or delete it once nothing needs it"
        )
    behind = checkout.stale(base, paths)
    if behind:
        listed = ", ".join(path.as_posix() for path in behind)
        raise ReleaseError(
            f"{listed} changed on {base} since the working tree's base, and the spec pull request would commit the "
            f"working tree's copy over that change: rebase onto {base} first; nothing was written"
        )
    findings = checkout.contradictions(base, spec_path.path)
    if findings:  # S-099-9
        listed = "\n".join(findings)
        raise ReleaseError(
            f"{spec_path.path} names what {REMOTE}/{base} or the decisions log lacks, so nothing was written; fix "
            f"each in the spec, or name what it adds on an `Adds:` line of its Behaviour:\n{listed}"
        )
    checkout.publish(branch, base, paths, f"Spec {spec_path.number}: {lowered(spec.title)}", leaks.push)
    lead = f"{item_marks.pair(repo, spec_for=f'#{issue}')}\nSpec for #{issue}"
    body = f"{lead}\n\n{text}" if text else lead
    body = with_origin(body, origin)
    try:
        url = hub.open_pull(f"Spec {spec_path.number}: {spec.title}", body, branch, base)
    except ReleaseError as exc:
        raise ReleaseError(f"{exc}\nthe branch {branch} is pushed, but its pull request isn't open") from None
    left = f"the branch {branch} is pushed and its pull request may be open, but #{issue} carries no verdict"
    try:
        opened, number = pull_url(url)
    except ReleaseError as exc:
        raise ReleaseError(f"{exc}\n{left}") from None
    if opened.lower() != repo.lower():
        raise ReleaseError(f"gh opened the pull request {url}, not one of {repo}\n{left}")
    try:
        hub.comment(issue, verdict(spec, spec_path, repo, number))
    except ReleaseError as exc:
        raise ReleaseError(f"{exc}\nthe pull request {url} is open, but #{issue} carries no verdict") from None
    try:
        hub.hold(issue, hold(repo, number))
    except ReleaseError as exc:
        raise ReleaseError(f"{exc}\n#{issue} carries its verdict, but no hold on {url}") from None
    return url


def check_issue(repo: str, issue: int, found: Record | None) -> None:
    """S-053-4: --issue names an open issue of the repo; found is what GitHub holds at it"""
    if found is None:
        raise ReleaseError(f"#{issue} is no issue of {repo}; --issue names the spec's open feature issue")
    if found.kind is Kind.PULL:
        raise ReleaseError(f"#{issue} in {repo} is a pull request; --issue names the spec's open feature issue")
    if not found.open:
        raise ReleaseError(f"#{issue} in {repo} is closed; --issue names the spec's open feature issue")


def approved_spec(top: Path, spec_path: SpecPath) -> Spec:
    """S-053-5: the spec at top, its status approved"""
    spec = read_spec(top, spec_path.path)
    if spec.status != APPROVED:
        raise ReleaseError(
            f"{spec_path.path} is {spec.status}, and a spec pull request opens for an approved spec: set "
            f"`status: {APPROVED}` once it holds what the maintainer approves by merging it"
        )
    return spec


def verdict(spec: Spec, spec_path: SpecPath, repo: str, pull: int) -> str:
    """The feature verdict of comments.md's Feature template, its `verdict` pair first (spec 160),
    the prose under it for people: the hold sentence names the spec pull request alone, as
    owner/repo#N, so the issue reads BLOCKED until it merges (#772)"""
    serves = f" Serves: {', '.join(spec.goals)}." if spec.goals else ""
    goals = {"serves": spec.goals} if spec.goals else {}
    return (
        f"{verdicts.pair(repo, 'feature', **goals)}\n"
        f"Triage: **feature**.{serves} The behaviour is new, so spec {spec_path.number} sets it, with its acceptance "
        "criteria, before anything is built.\n\n"
        f"The spec is in #{pull} (`{spec_path.path}`), with its acceptance criteria. Merging it is the approval, as "
        "is an answer on it that takes every recommendation, after which shipmill merges it once it is green; the "
        "build starts once it merges.\n\n"
        f"On hold: the build waits on {repo}#{pull}, the spec PR."
    )


def hold(repo: str, pull: int) -> str:
    """The hold comment on the feature issue, as `shipmill wait <issue> --on <repo>#<pull>` posts
    it: the `waits-on` pair naming the spec pull request, which holds the issue until it merges
    (S-160-23); the verdict's prose holds nothing"""
    return marked(hold_text(ItemRef(repo, pull), repo, "the spec pull request merging"))


def lowered(title: str) -> str:
    """The title with its first letter lowercased, for the commit's subject; a first word with
    another capital, an acronym or a name such as GitHub, keeps its case"""
    first = title.split(" ", 1)[0]
    if any(letter.isupper() for letter in first[1:]):
        return title
    return title[:1].lower() + title[1:]


def with_paths(top: Path, spec: PurePosixPath, given: Sequence[str]) -> tuple[PurePosixPath, ...]:
    """Each --with path: a regular file of the working tree, named relative to the repo's
    root, once, and not the spec itself"""
    found: list[PurePosixPath] = []
    for text in given:
        path = PurePosixPath(text)
        if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] == ".git":
            raise ReleaseError(f"--with {text}: name a file inside the repo, relative to its root")
        if path == spec or path in found:
            raise ReleaseError(f"--with {text} is in the commit already; name each file once")
        if not plain_file(top, path):
            raise ReleaseError(f"--with {text}: no such file in {top} (a symlink or folder doesn't count)")
        found.append(path)
    return tuple(found)


def plain_file(top: Path, path: PurePosixPath) -> bool:
    """A regular file at path under top, reached through no symlink: neither the file nor any
    folder on its way, so nothing outside the repo can reach the commit"""
    found = top / path
    return found.is_file() and found.resolve() == top.resolve().joinpath(*path.parts)


def _body_text(path: Path | None) -> str:
    """--body-file's text, without leading or trailing blank lines; empty without one"""
    if path is None:
        return ""
    try:
        return path.read_text(encoding="utf-8").strip("\n")
    except (OSError, UnicodeDecodeError) as exc:
        raise ReleaseError(f"--body-file {path} can't be read: {exc}") from None


def _specs_command(*words: str) -> list[str]:
    """A `specs.py` command as the package's module runs it (S-148-8): in a child whose current
    directory is the repo's root, since the module reads the specs, the decisions log and git
    from there, and a call in this process would have to change the current directory; -P keeps
    that directory off sys.path, so a repo's own `argparse.py` or `shipmill/` shadows nothing"""
    return [sys.executable, "-P", "-m", _specs.__name__, *words]


def check_specs(top: Path) -> None:
    """`specs.py check` in the repo's root, as CI runs it; its messages when it fails"""
    done = subprocess.run(_specs_command("check"), cwd=top, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        said = "\n".join(part.strip() for part in (done.stdout, done.stderr) if part.strip())
        raise ReleaseError(f"the specs don't pass specs.py check, so nothing was written:\n{said}")


def read_spec(top: Path, path: PurePosixPath) -> Spec:
    """The spec's title, status, and goals, as specs.py parses them"""
    parsed, problems = _specs.parse(top / path)
    if parsed is None or problems:
        raise ReleaseError("\n".join(problems))
    serves: str | None = parsed.serves
    goals: tuple[str, ...] = ()
    if serves is not None and serves.strip() != QUALITY_BAR:
        goals = tuple(name.strip() for name in serves.split(","))
        odd = [name for name in goals if _GOAL.fullmatch(name) is None]
        if odd:
            raise ReleaseError(
                f"{path}'s serves: line names {', '.join(map(repr, odd))}; it names goal ids (G-n) or "
                f"'{QUALITY_BAR}' alone"
            )
    return Spec(str(parsed.title), str(parsed.status), goals)


class GitCheckout:
    """Checkout on a real checkout: the commit is built in a scratch index from origin's base,
    so the working tree, the index, and the current branch stay as they were"""

    def __init__(self, top: Path) -> None:
        self._top = top
        self._git = Git(top)

    def default_branch(self) -> str:
        return self._git.default_branch()

    def remote_branch(self, branch: str) -> str | None:
        return self._git.remote_branch(branch)

    def stale(self, base: str, paths: Sequence[PurePosixPath]) -> tuple[PurePosixPath, ...]:
        tracking = self._fetch(base)
        since = self._git.run("merge-base", "HEAD", tracking).strip()
        return tuple(path for path in paths if self._git.differs(since, tracking, path.as_posix()))

    def contradictions(self, base: str, spec: PurePosixPath) -> tuple[str, ...]:
        self._fetch(base)
        done = subprocess.run(
            _specs_command(
                "contradictions",
                "--new-only",  # S-099-15: an amendment answers only for the findings it adds
                "--base",
                f"{REMOTE}/{base}",
                spec.as_posix(),
            ),
            cwd=self._top,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if done.returncode == 0:
            return ()
        findings = tuple(line for line in done.stdout.splitlines() if line.strip())
        if done.returncode == 1 and findings:  # a crash exits 1 too, with no finding printed
            return findings
        said = "\n".join(part.strip() for part in (done.stdout, done.stderr) if part.strip())
        raise ReleaseError(f"specs.py contradictions can't read {spec}, so nothing was written:\n{said}")

    def _fetch(self, base: str) -> str:
        """Fetch origin's base into its tracking ref; the ref"""
        tracking = f"refs/remotes/{REMOTE}/{base}"
        self._git.run("fetch", "-q", REMOTE, f"+refs/heads/{base}:{tracking}")
        return tracking

    def publish(
        self, branch: str, base: str, paths: Sequence[PurePosixPath], message: str, vet: Callable[[str], None]
    ) -> None:
        tracking = self._fetch(base)
        with tempfile.TemporaryDirectory() as folder:
            scratch = Git(self._top)
            scratch.env = {"GIT_INDEX_FILE": str(Path(folder) / "index")}
            scratch.run("read-tree", tracking)
            for path in paths:
                mode = "100755" if os.stat(self._top / path).st_mode & stat.S_IXUSR else "100644"
                blob = self._git.run("hash-object", "-w", "--", path.as_posix()).strip()
                scratch.run("update-index", "--add", "--cacheinfo", f"{mode},{blob},{path.as_posix()}")
            tree = scratch.run("write-tree").strip()
        if tree == self._git.run("rev-parse", f"{tracking}^{{tree}}").strip():
            listed = ", ".join(p.as_posix() for p in paths)
            raise ReleaseError(f"{listed} read the same on {REMOTE}/{base}: the spec pull request would change nothing")
        commit = self._git.run("commit-tree", tree, "-p", tracking, "-m", message).strip()
        refspec = f"{commit}:refs/heads/{branch}"
        vet(refspec)  # S-081-12: no hook sees this push
        failed = self._git.push(refspec)
        if failed:
            raise ReleaseError(f"git push of {branch} to {REMOTE} failed: {failed}")
