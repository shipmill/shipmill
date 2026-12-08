"""`review record` (spec 055): the App's record of a review of a pull request's head.

github-pr-triage's landing session records its reviewer's verdict on the head it reviewed, and
`pr_gate.py` reads an agent's code pull request UNREVIEWED until such a record covers the head it
judges. The record is a pull request review posted as the App: event COMMENT, `commit_id` the
head, and a body whose first line is the verdict's marker, then, after a second look at a refusal
(spec 075), the findings line with its counts, followed by the reviewer's report, and last the
`## Landing` section: the landing level and evidence `decide classify --pr` gives at the head (spec
083). Spec 118: the writer's line, naming the session that records it, follows the marker and the
findings line, and a session that pushed a commit to the pull request records no review of it.
D-155: given `--test-proof`, the `test_proof.py --json` object the reviewer saved at the head, its
`<!-- shipmill:test-proof <VERDICT> <kind> -->` line follows the writer's, and pr_gate.py lands an
agent's `Kind: fix` pull request only on a record whose line reads `PROVEN fix`.
Every check runs before the write: the head's form, the writer's, the test proof's file, the
report's file, the App, the
leak check of the report (spec 081), that the head is still the pull request's current one, that
no commit names the writer, and the classify at it; a failure writes nothing.
"""

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from shipmill.errors import ReleaseError

_SHA = re.compile(r"[0-9a-f]{40}")
_SESSION = re.compile(r"[a-z0-9-]{1,64}")
# S-118-7: a commit message's trailer line naming the session that wrote it, the key in any case
_TRAILER = re.compile(r"shipmill-session:[ \t]*([A-Za-z0-9-]{1,64})", re.IGNORECASE)
# GitHub lists at most 250 commits of a pull request, so a list that long may be cut
COMMITS_CAP = 250


class Verdict(StrEnum):
    """The reviewer's verdict on the head"""

    MERGE = "merge"
    REFUSE = "refuse"

    @property
    def marker(self) -> str:
        """The body's first line, which pr_gate.py reads"""
        return f"<!-- shipmill:review {self.value} -->"


@dataclass(frozen=True, slots=True)
class Findings:
    """S-075-4: the second look's marks over a refusal's findings: confirmed, rejected, and minor"""

    KEYS = ("confirmed", "rejected", "minor")
    _FORM = "--findings is confirmed=N,rejected=N,minor=N, each key once with a whole number of 0 or more"

    confirmed: int
    rejected: int
    minor: int

    def __post_init__(self) -> None:
        for key in self.KEYS:
            count = getattr(self, key)
            if count < 0:
                raise ReleaseError(f"{self._FORM}; {key} is {count}")

    @classmethod
    def parse(cls, text: str) -> Findings:
        """`confirmed=N,rejected=N,minor=N`, the keys in any order; anything else raises"""
        counts: dict[str, int] = {}
        for part in text.split(","):
            key, sep, value = part.partition("=")
            if not sep:
                raise ReleaseError(f"{cls._FORM}; {part!r} in {text!r} is not key=N")
            if key not in cls.KEYS:
                raise ReleaseError(f"{cls._FORM}; {key!r} in {text!r} is not one of {', '.join(cls.KEYS)}")
            if key in counts:
                raise ReleaseError(f"{cls._FORM}; {key} is given twice in {text!r}")
            if re.fullmatch(r"[0-9]+", value) is None:
                raise ReleaseError(f"{cls._FORM}; {key}={value!r} in {text!r} is not a whole number of 0 or more")
            counts[key] = int(value)
        missing = [key for key in cls.KEYS if key not in counts]
        if missing:
            raise ReleaseError(f"{cls._FORM}; {text!r} lacks {', '.join(missing)}")
        return cls(counts["confirmed"], counts["rejected"], counts["minor"])

    def check(self, verdict: Verdict) -> None:
        """S-075-5: a refusal stands on a confirmed finding, and a confirmed finding refuses"""
        if verdict is Verdict.REFUSE and self.confirmed == 0:
            raise ReleaseError(
                "--verdict refuse with --findings confirmed=0: the second look confirmed no finding, so record "
                "--verdict merge with these counts; nothing was written"
            )
        if verdict is Verdict.MERGE and self.confirmed > 0:
            raise ReleaseError(
                f"--verdict merge with --findings confirmed={self.confirmed}: a confirmed finding refuses, so record "
                "--verdict refuse; nothing was written"
            )

    @property
    def line(self) -> str:
        """The body's line right after the verdict's marker, its keys in one order"""
        return f"<!-- shipmill:findings confirmed={self.confirmed} rejected={self.rejected} minor={self.minor} -->"


@dataclass(frozen=True, slots=True)
class Head:
    """A pull request's head commit, its full 40-character SHA, lowercase"""

    sha: str

    def __post_init__(self) -> None:
        if _SHA.fullmatch(self.sha) is None:
            raise ReleaseError(f"--head is the reviewed head's full SHA, 40 hex characters; got {self.sha!r}")

    @classmethod
    def parse(cls, text: str) -> Head:
        return cls(text.lower() if re.fullmatch(r"[0-9a-fA-F]{40}", text) else text)

    def __str__(self) -> str:
        return self.sha


@dataclass(frozen=True, slots=True)
class SessionId:
    """S-118: a Claude Code session's id, letters, digits, and dashes of 1 to 64 characters, kept
    in lowercase, the form it is compared in"""

    value: str

    def __post_init__(self) -> None:
        if _SESSION.fullmatch(self.value) is None:
            raise ReleaseError(
                "--writer is the recording session's id, letters, digits, and dashes of 1 to 64 characters; "
                f"got {self.value!r}; nothing was read or written"
            )

    @classmethod
    def parse(cls, text: str) -> SessionId:
        return cls(text.lower() if re.fullmatch(r"[A-Za-z0-9-]{1,64}", text) else text)

    @property
    def line(self) -> str:
        """S-118-8: the body's line naming the session that wrote the record"""
        return f"<!-- shipmill:writer {self.value} -->"

    def __str__(self) -> str:
        return self.value


class ProofVerdict(StrEnum):
    """test_proof.py's verdict (spec 076)"""

    PROVEN = "PROVEN"
    UNPROVEN = "UNPROVEN"
    NO_TEST = "NO_TEST"
    BASELINE_RED = "BASELINE_RED"


class ProofKind(StrEnum):
    """The change kind test_proof.py read"""

    FIX = "fix"
    REFACTOR = "refactor"


# the verdicts test_proof.py gives for each kind
_PROOF_VERDICTS = {
    ProofKind.FIX: frozenset({ProofVerdict.PROVEN, ProofVerdict.UNPROVEN, ProofVerdict.NO_TEST}),
    ProofKind.REFACTOR: frozenset({ProofVerdict.PROVEN, ProofVerdict.UNPROVEN, ProofVerdict.BASELINE_RED}),
}
_PROOF_KEYS = ("verdict", "kind", "first_commit", "test_files", "checks")
_CHECK_KEYS = {"name": str, "ok": bool, "detail": str, "output": list}


@dataclass(frozen=True, slots=True)
class Proof:
    """D-155: test_proof.py's verdict on the reviewed head, as its `--json` object gives it"""

    verdict: ProofVerdict
    kind: ProofKind

    def __post_init__(self) -> None:
        if self.verdict not in _PROOF_VERDICTS[self.kind]:
            raise ReleaseError(f"test_proof.py gives no {self.verdict} for {self.kind}")

    @classmethod
    def read(cls, path: Path) -> Proof:
        """--test-proof's file, `test_proof.py ... --json`'s output; anything else raises naming it"""
        try:
            return cls.parse(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as exc:
            raise ReleaseError(f"--test-proof {path} can't be read: {exc}; nothing was written") from None
        except ReleaseError as exc:
            raise ReleaseError(
                f"--test-proof {path} is not test_proof.py --json's output: {exc}; nothing was written"
            ) from None

    @classmethod
    def parse(cls, text: str) -> Proof:
        try:
            shown = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ReleaseError(f"it is not JSON ({exc})") from None
        if not isinstance(shown, dict):
            raise ReleaseError("it is not one JSON object")
        missing = [key for key in _PROOF_KEYS if key not in shown]
        if missing:
            raise ReleaseError(f"it lacks {', '.join(missing)}")
        kind = _member(ProofKind, "kind", shown["kind"])
        proof = cls(_member(ProofVerdict, "verdict", shown["verdict"]), kind)
        first = shown["first_commit"]
        if kind is ProofKind.FIX and not (isinstance(first, str) and _SHA.fullmatch(first)):
            raise ReleaseError(f"first_commit is a full commit SHA for fix; got {first!r}")
        if kind is ProofKind.REFACTOR and first is not None:
            raise ReleaseError(f"first_commit is null for refactor; got {first!r}")
        files = shown["test_files"]
        if not isinstance(files, list) or not all(isinstance(name, str) for name in files):
            raise ReleaseError(f"test_files is a list of paths; got {files!r}")
        checks = shown["checks"]
        if not isinstance(checks, list) or not all(_is_check(check) for check in checks):
            raise ReleaseError(f"each check is {{name, ok, detail, output}}; got {checks!r}")
        if proof.verdict is ProofVerdict.PROVEN and not (checks and all(check["ok"] for check in checks)):
            raise ReleaseError("it reads PROVEN with a check that failed or no check")
        return proof

    @property
    def line(self) -> str:
        """The header line pr_gate.py reads, after the writer's"""
        return f"<!-- shipmill:test-proof {self.verdict} {self.kind} -->"


def _member[E: StrEnum](enum: type[E], key: str, value: object) -> E:
    """value as one of enum's members, named exactly; anything else raises naming them"""
    names = [str(member) for member in enum]
    if not isinstance(value, str) or value not in names:
        raise ReleaseError(f"{key} {value!r} is not one of {', '.join(names)}")
    return enum(value)


def _is_check(check: object) -> bool:
    return isinstance(check, dict) and all(isinstance(check.get(key), kind) for key, kind in _CHECK_KEYS.items())


@dataclass(frozen=True, slots=True)
class Commit:
    """A commit of the pull request: its SHA and its whole message"""

    sha: str
    message: str

    def sessions(self) -> frozenset[SessionId]:
        """The sessions its message names on a `Shipmill-Session: <id>` line of its own"""
        found = (_TRAILER.fullmatch(line.strip()) for line in self.message.splitlines())
        return frozenset(SessionId.parse(match.group(1)) for match in found if match)


class Hub(Protocol):
    """The GitHub side of review record; every call goes as `shipmill gh` makes it"""

    def head(self, number: int) -> str:
        """Pull request number's current head SHA"""
        ...

    def commits(self, number: int) -> Sequence[Commit]:
        """Pull request number's commits, every page; raises when they can't be read"""
        ...

    def post(self, number: int, head: Head, body: str) -> None:
        """Post the review: event COMMENT, commit_id head, and body"""
        ...


@dataclass(frozen=True, slots=True)
class Request:
    """`review record`'s arguments: the pull request, --head, --verdict, --body-file, --writer, and
    the optional --findings, each as its text or parsed, and the optional --test-proof file (D-155)"""

    number: int
    head: str
    verdict: Verdict
    body_file: Path
    writer: SessionId | str
    findings: Findings | str | None = None
    test_proof: Path | None = None


def record(
    request: Request,
    hub: Hub,
    app: Callable[[], None],
    leaks: Callable[[str], None],
    landing: Callable[[Head], Sequence[str]] | None = None,
) -> str:
    """S-055-16: the checks, then the review; the line saying what was recorded. app raises, as
    `shipmill gh` would before a write, when the App isn't available. Any failure raises with
    nothing written. S-075-4: given findings, their line follows the verdict's marker.
    S-081-12: leaks raises when the report holds what the leak check refuses. S-083-11: landing,
    which the CLI always gives, is `decide classify --pr`'s landing level and evidence lines at
    the head, read once the head is the current one, and the body ends with them under `##
    Landing`; it raises when classify fails, and then nothing is written. S-118-6 to S-118-8: the
    writer is checked with the arguments, the commits read once the head is current, and the
    writer's line follows the marker and the findings line. D-155: given a test proof, its file is
    read and checked with the arguments, and its line follows the writer's"""
    if request.number < 1:
        raise ReleaseError(f"the pull request's number is 1 or more; got {request.number}")
    head = Head.parse(request.head)
    writer = SessionId.parse(request.writer) if isinstance(request.writer, str) else request.writer
    findings = Findings.parse(request.findings) if isinstance(request.findings, str) else request.findings
    if findings is not None:
        findings.check(request.verdict)
    proof = None if request.test_proof is None else Proof.read(request.test_proof)
    report = _report(request.body_file)
    app()
    leaks(report)
    current = hub.head(request.number)
    if current != head.sha:
        raise ReleaseError(
            f"--head {head} is not #{request.number}'s current head, {current}: the pull request moved since the "
            "review, so review its current head and record that; nothing was written"
        )
    _not_a_pusher(request.number, writer, hub.commits(request.number))
    section = None if landing is None else landing_section(landing(head))
    lines = [request.verdict.marker, *([] if findings is None else [findings.line]), writer.line]
    lines += [] if proof is None else [proof.line]
    body = "\n\n".join(part for part in ("\n".join(lines), report, section) if part)
    hub.post(request.number, head, body)
    return f"recorded {request.verdict} for #{request.number} at {head}"


def _not_a_pusher(number: int, writer: SessionId, commits: Sequence[Commit]) -> None:
    """S-118-7: a session that pushed a commit to the pull request records no review of it, and a
    list of GitHub's cap may be cut, so it can't show the writer pushed none"""
    if len(commits) >= COMMITS_CAP:
        raise ReleaseError(
            f"#{number} lists {len(commits)} commits, GitHub's cap, so the list may be cut and can't show that "
            f"session {writer} pushed none of them; nothing was written"
        )
    for commit in commits:
        if writer in commit.sessions():
            raise ReleaseError(
                f"session {writer} pushed commit {commit.sha[:7]} to #{number}, so its review is another session's; "
                "nothing was written"
            )


def landing_section(lines: Sequence[str]) -> str:
    """S-083-11: the review's `## Landing` section, the landing level then one item per piece of
    evidence; classify always gives the level, so no lines is a classify that broke"""
    if not lines:
        raise ReleaseError("decide classify gave no landing level, so no review was recorded")
    return "## Landing\n\n" + "\n".join(f"- {line}" for line in lines)


def _report(path: Path) -> str:
    """--body-file's text, the reviewer's report, without leading or trailing blank lines"""
    try:
        return path.read_text(encoding="utf-8").strip("\n")
    except (OSError, UnicodeDecodeError) as exc:
        raise ReleaseError(f"--body-file {path} can't be read: {exc}") from None
