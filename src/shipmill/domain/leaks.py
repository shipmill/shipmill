"""The leak check's rules (spec 081, D-94), lifted from `leaks.py` (spec 169, slice 25): what a text
that would leave the machine may not hold, and how a finding is said. Three detectors refuse:

- `term`: a term of the private file, in a write to a public repo
- `secret-value`: the exact value of a secret from the checkout's untracked `.env` files or the
  private file's `secret_files`, in any repo
- `secret-format`: a known token format, in any repo, and each finding of a `Scanner`
  (`forge.gitleaks`, S-081-7)
- `private-repo`: an `owner/name` reference the private file's `repos` lists (S-081-20, D-107),
  or that the token at hand reads as private, with or without the private file (S-081-18), in a
  `shipmill gh` write to a public repo

A fourth, `high-entropy`, only warns: a long random-looking string outside lock files prints a
`shipmill leaks: warning:` line and changes no exit code (S-081-8).

A finding names a term, but a secret only by its variable and file, or by its format and its
first 4 characters: no line this module writes holds a secret's value (S-081-14), and `masked`
takes one out of the place a finding names too.

It reads nothing: `policy.private_file` reads the machine's file and the dotenv files, and the
callers gather the texts and the destination."""

import math
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Protocol

from shipmill.domain.errors import ShipmillError

SECRET_MIN = 8  # a secret value's least length, and a URL password's
SHOWN_PREFIX = 4  # a format's characters a finding may name
LISTED = 10  # the findings a refusal names before `and N more`
# a dotenv name holding one of these, in any case, gives a secret
_SECRET_WORDS = (
    "KEY",
    "TOKEN",
    "SECRET",
    "PASSWORD",
    "PASSWD",
    "PWD",
    "CREDENTIAL",
    "AUTH",
    "COOKIE",
    "SESSION",
    "DSN",
)
_DOTENV_LINE = re.compile(r"(?:export\s+)?([A-Za-z_][A-Za-z0-9_.-]*)\s*=\s*(.*)")
_URL_PASSWORD = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s/:@]*:([^\s/@]+)@")
_TEMPLATED = frozenset("${<*")  # a password holding one is a placeholder, such as ${TOKEN}
# a password that is, ignoring case, exactly one of these, or only x characters, is a placeholder
# too (D-128); one that only contains one, such as password1, is not
_PLACEHOLDERS = frozenset({"password", "passwd", "changeme", "secret", "example"})
_EDGE = r"[^\W_]"  # a letter or a digit, in any script


class Detector(StrEnum):
    TERM = "term"
    SECRET_VALUE = "secret-value"
    SECRET_FORMAT = "secret-format"
    PRIVATE_REPO = "private-repo"
    HIGH_ENTROPY = "high-entropy"


@dataclass(frozen=True, slots=True)
class Term:
    """A private term: its text as listed, and the pattern that finds it case-insensitively at
    word boundaries, any run of whitespace matching a space in it"""

    text: str
    pattern: re.Pattern[str]

    @classmethod
    def of(cls, text: str) -> Term:
        words = text.split()
        body = r"\s+".join(re.escape(word) for word in words)
        return cls(text, re.compile(rf"(?<!{_EDGE}){body}(?!{_EDGE})", re.IGNORECASE))


@dataclass(frozen=True, slots=True)
class Secret:
    """A secret value from a dotenv file: its variable, the file as a finding names it, and the
    value, which no repr, message, or finding holds"""

    name: str
    source: str
    value: str = field(repr=False)


def _secret_name(name: str) -> bool:
    upper = name.upper()
    return any(word in upper for word in _SECRET_WORDS)


def _unquoted(raw: str) -> str:
    """A dotenv value without its quotes, or, unquoted, without a trailing ` #` comment"""
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value.split(" #", 1)[0].rstrip()


def dotenv_secrets(text: str, source: str) -> list[Secret]:
    """The secrets a dotenv text gives: a `NAME=value` line (an optional `export`, quotes
    stripped) whose value has 8 characters or more and whose name holds a secret word, and the
    password of a URL value with `user:password@` of 8 characters or more, whatever the name.
    A line that isn't `NAME=value` gives none"""
    found: list[Secret] = []
    for line in text.splitlines():
        stripped = line.strip()
        matched = _DOTENV_LINE.fullmatch(stripped) if stripped and not stripped.startswith("#") else None
        if matched is None:
            continue
        name, value = matched.group(1), _unquoted(matched.group(2))
        if len(value) >= SECRET_MIN and _secret_name(name):
            found.append(Secret(name, source, value))
        url = _URL_PASSWORD.search(value)
        if url is not None and len(url.group(1)) >= SECRET_MIN:
            found.append(Secret(name, source, url.group(1)))
    return found


@dataclass(frozen=True, slots=True)
class _Format:
    name: str  # as a finding names it, such as `a GitHub token`
    pattern: re.Pattern[str]


_NOT_TOKEN = r"(?<![A-Za-z0-9_])"
_FORMATS = (
    _Format(
        "a GitHub token", re.compile(rf"{_NOT_TOKEN}(?:gh[pousr]_[A-Za-z0-9]{{36,}}|github_pat_[A-Za-z0-9_]{{22,}})")
    ),
    _Format("an Anthropic key", re.compile(rf"{_NOT_TOKEN}sk-ant-[A-Za-z0-9_-]{{20,}}")),
    _Format("an AWS access key id", re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Z0-9])")),
    _Format("a Slack token", re.compile(rf"{_NOT_TOKEN}xox[a-z]-[A-Za-z0-9-]{{10,}}")),
    # a block: its BEGIN line, any headers, then key material, not a mention of the header alone
    _Format(
        "a PEM private key",
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----\s+(?:[A-Za-z-]+:[^\n]*\n\s*)*[A-Za-z0-9+/=]{20,}"),
    ),
)
URL_PASSWORD = "a URL with a password"


@dataclass(frozen=True, slots=True)
class Text:
    """A text a write sends, with how a finding names where it is: `the body`, `the title`,
    `the field note`, `the --input file x.json`; path is the repo file it comes from, when it
    does, whose name tells a lock file the high-entropy warning skips"""

    where: str
    text: str
    path: str | None = None


@dataclass(frozen=True, slots=True)
class Finding:
    """What a detector found: the detector, where, the line (None in a text of one line), and
    what, as the refusal says it after `holds` or `names`; never a secret's value"""

    detector: Detector
    where: str
    line: int | None
    what: str

    def said(self) -> str:
        """As a refusal lists it: `term: the body, line 4, names the private term "Acme Rocket"`"""
        at = self.where if self.line is None else f"{self.where}, line {self.line},"
        verb = "names" if self.detector in (Detector.TERM, Detector.PRIVATE_REPO) else "holds"
        return f"{self.detector.value}: {at} {verb} {self.what}"


def _line(text: str, at: int) -> int | None:
    return text.count("\n", 0, at) + 1 if "\n" in text.rstrip("\n") else None


def _placeholder(password: str) -> bool:
    """S-081-6: a URL password that stands for one: templated (`${TOKEN}`, `<password>`), or,
    ignoring case, exactly a listed placeholder word or only x characters (D-128)"""
    lowered = password.lower()
    return bool(_TEMPLATED & set(password)) or lowered in _PLACEHOLDERS or set(lowered) == {"x"}


@dataclass(frozen=True, slots=True)
class _Held:
    """A known format in a text: where it starts and ends, and its name"""

    start: int
    end: int
    name: str


def _held(text: str) -> list[_Held]:
    """The known formats in text, in order"""
    found = [_Held(m.start(), m.end(), f.name) for f in _FORMATS for m in f.pattern.finditer(text)]
    for m in _URL_PASSWORD.finditer(text):
        password = m.group(1)
        if len(password) >= SECRET_MIN and not _placeholder(password):
            found.append(_Held(m.start(), m.end(), URL_PASSWORD))
    return sorted(found, key=lambda held: (held.start, held.name))


def _formats(text: str) -> list[tuple[int, str]]:
    """The known formats in text: where each starts, and how a finding names it, with at most
    its first 4 characters"""
    return [(held.start, f"{held.name} ({text[held.start : held.start + SHOWN_PREFIX]}…)") for held in _held(text)]


def blanked(text: str, known: Sequence[Secret] = ()) -> str:
    """S-081-14: text with each value of known, and each known format past its first 4
    characters, as `…`: an error's text, which may quote a ref or a path that holds one"""
    spans = [(held.start + SHOWN_PREFIX, held.end) for held in _held(text)]
    for secret in known:
        at = text.find(secret.value)
        while at >= 0:
            spans.append((at, at + len(secret.value)))
            at = text.find(secret.value, at + 1)
    out, done = "", 0
    for start, end in sorted(spans):
        if end > done:
            out += f"{text[done:start]}…" if start >= done else ""
            done = end
    return out + text[done:]


ENTROPY_RUN = 32  # a high-entropy string's least length
ENTROPY_BITS = 4.0  # its least Shannon entropy, in bits per character
WARNED = 5  # the high-entropy warnings printed before `and N more`
WARNING = "shipmill leaks: warning:"
_RUN = re.compile(rf"[A-Za-z0-9+/=_-]{{{ENTROPY_RUN},}}")
_HEX = re.compile(r"[0-9A-Fa-f]+")
_LOCK_FILES = frozenset({"package-lock.json"})  # beside every `*.lock`, such as uv.lock


def _lock_file(path: str | None) -> bool:
    if path is None:
        return False
    name = PurePosixPath(path).name
    return name.endswith(".lock") or name in _LOCK_FILES


def _entropy(run: str) -> float:
    """run's Shannon entropy in bits per character"""
    total = len(run)
    return -sum(count / total * math.log2(count / total) for count in Counter(run).values())


def _random_looking(run: str) -> bool:
    """S-081-8: a run holding a letter and a digit, not hex only (a commit SHA, a checksum), of
    4.0 bits per character or more"""
    letter = any(char.isalpha() for char in run)
    digit = any(char.isdigit() for char in run)
    return letter and digit and _HEX.fullmatch(run) is None and _entropy(run) >= ENTROPY_BITS


def high_entropy(texts: Sequence[Text]) -> list[Finding]:
    """The high-entropy strings in texts outside lock files, which warn and refuse nothing: a
    run of 32 or more characters of `A-Z a-z 0-9 + / = _ -` that looks random"""
    findings: list[Finding] = []
    for item in texts:
        if _lock_file(item.path):
            continue
        for m in _RUN.finditer(item.text):
            run = m.group(0)
            if _random_looking(run):
                what = f"a high-entropy string of {len(run)} characters ({run[:SHOWN_PREFIX]}…)"
                findings.append(Finding(Detector.HIGH_ENTROPY, item.where, _line(item.text, m.start()), what))
    return findings


def warned_lines(said: Sequence[str]) -> list[str]:
    """The lines of high-entropy warnings: at most 5, then `and N more`"""
    lines = [f"{WARNING} {line}" for line in said[:WARNED]]
    return [*lines, f"{WARNING} and {len(said) - WARNED} more"] if len(said) > WARNED else lines


def warning_lines(findings: Sequence[Finding]) -> list[str]:
    """`warned_lines` of high-entropy findings"""
    return warned_lines([finding.said() for finding in findings])


class Scanner(Protocol):
    """A secret scanner beside the built-in formats, such as `Gitleaks`"""

    def findings(self, texts: Sequence[str]) -> list[list[tuple[int, str]]]: ...


def scan(
    texts: Sequence[Text], terms: Sequence[Term], known: Sequence[Secret], scanner: Scanner | None = None
) -> list[Finding]:
    """Every refused finding in texts, in order of the texts and then of where each starts:
    terms (pass none for a repo that isn't public), the exact values of known, the known
    formats, and scanner's findings (gitleaks', when it is on PATH) where no built-in format
    starts"""
    findings: list[Finding] = []
    scanned = scanner.findings([item.text for item in texts]) if scanner is not None and texts else []
    for index, item in enumerate(texts):
        text = item.text
        found: list[tuple[int, Finding]] = []
        for term in terms:
            for m in term.pattern.finditer(text):
                what = f'the private term "{term.text}"'
                found.append((m.start(), Finding(Detector.TERM, item.where, _line(text, m.start()), what)))
        for secret in known:
            at = text.find(secret.value)
            if at >= 0:
                what = f"the value of {secret.name} from {secret.source}"
                found.append((at, Finding(Detector.SECRET_VALUE, item.where, _line(text, at), what)))
        built_in = _formats(text)
        for at, what in built_in:
            found.append((at, Finding(Detector.SECRET_FORMAT, item.where, _line(text, at), what)))
        if scanned:
            starts = {at for at, _ in built_in}
            for at, what in scanned[index]:
                if at not in starts:
                    found.append((at, Finding(Detector.SECRET_FORMAT, item.where, _line(text, at), what)))
        findings.extend(finding for _, finding in sorted(found, key=lambda pair: pair[0]))
    return findings


def masked(findings: Sequence[Finding], known: Sequence[Secret], scanner: Scanner | None = None) -> list[Finding]:
    """S-081-14: findings with no secret in the place each names, which holds one when a file's
    path or the name given to the text does: `blanked`, or, where scanner finds one, cut at the
    first secret, since a scanner gives no end"""
    places = list(dict.fromkeys(finding.where for finding in findings))
    if not places:
        return []
    scanned = scanner.findings(places) if scanner is not None else [[] for _ in places]
    shown: dict[str, str] = {}
    for place, found in zip(places, scanned, strict=True):
        starts = [at for at, _ in found]
        if starts:
            starts += [held.start for held in _held(place)]
            starts += [at for at in (place.find(secret.value) for secret in known) if at >= 0]
        shown[place] = f"{place[: min(starts)]}…" if starts else blanked(place, known)
    return [replace(finding, where=shown[finding.where]) for finding in findings]


class Visibility(StrEnum):
    PUBLIC = "public"
    PRIVATE = "private"
    INTERNAL = "internal"


@dataclass(frozen=True, slots=True)
class Destination:
    """Where a write goes: its repo (None for one that goes to no repo, such as a gist, or to a
    repo off github.com) and its visibility as read (None when it wasn't read or the read
    failed). Every one but a repo read as private or internal is checked as public"""

    repo: str | None
    visibility: Visibility | None

    @property
    def public(self) -> bool:
        return self.visibility not in (Visibility.PRIVATE, Visibility.INTERNAL)

    def said(self) -> str:
        if self.repo is None:
            return "it goes to no repo on github.com, so it is checked as public"
        if self.visibility is None:
            return f"{self.repo}, checked as public"
        return f"{self.repo} is {self.visibility.value}"


FIX = (
    "Rewrite the text in general terms: describe the case by its traits, never by the project,\n"
    "customer, or host it came from, and take the secret out. A person can post it with plain gh"
)


class LeakRefused(ShipmillError):
    """A write the leak check refused; its message is the whole stderr block, printed as it is,
    and kinds the kinds of leak it found (each finding's detector, or `private-file`), never a
    term or a value (S-147-2)"""

    def __init__(self, message: str, kinds: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.kinds = tuple(dict.fromkeys(kinds))


def refused_lines(command: str, destination: str, said: Sequence[str], fix: str) -> list[str]:
    """A refusal's lines: who refused and where the text went, up to 10 findings, `and N more`, then
    the fix"""
    lines = [f"{command}: refused, nothing was sent ({destination})"]
    lines.extend(f"  {line}" for line in said[:LISTED])
    if len(said) > LISTED:
        lines.append(f"  and {len(said) - LISTED} more")
    return [*lines, *fix.split("\n")]


def refusal(command: str, destination: Destination, findings: Sequence[Finding], fix: str = FIX) -> LeakRefused:
    """The exit 2 of a write with findings, as `refused_lines` says it (a push's fix says to
    rewrite its commits)"""
    lines = refused_lines(command, destination.said(), [finding.said() for finding in findings], fix)
    return LeakRefused("\n".join(lines), [finding.detector.value for finding in findings])


def missing_private(command: str, destination: Destination, path: Path) -> LeakRefused:
    """S-081-19, D-102: the exit 2 of a write to a public repo from a checkout with [agents]
    while the private file is missing, in a refusal's shape: an empty file is enough"""
    lines = [
        f"{command}: refused, nothing was sent ({destination.said()})",
        f"  private-file: {path} is missing, and this checkout's .github/shipmill.toml has [agents]",
        f"Create it, an empty one is enough: `mkdir -p {path.parent} && touch {path}`; then list your\n"
        "private names under terms, as docs/leaks.md describes",
    ]
    return LeakRefused("\n".join(lines), ["private-file"])


# An owner/name reference (S-081-18): a GitHub login (letters, digits, single inner hyphens, 39
# at most) and a repo name. In a github.com URL, https or ssh, the two parts after the host; else
# a bare pair standing alone: no letter, digit, `.`, `_`, `-`, `/`, `@`, `:`, or `~` before it
# (so no path's inner pair, other host's URL, npm scope, or `~/` path) and no `/` after it (so no
# path's leading pair). A pair whose either part holds no letter (a date, a fraction) is none,
# and so is a bare pair whose owner is a branch's prefix or a remote
_OWNER = r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}"
_NAME = r"[A-Za-z0-9._-]{1,100}"
_URL_REFERENCE = re.compile(rf"(?<![\w.-])(?:www\.)?github\.com[/:]({_OWNER})/({_NAME})", re.IGNORECASE)
_BARE_REFERENCE = re.compile(rf"(?<![\w.@:/~-])({_OWNER})/({_NAME})(?![\w.-])(?!/)")
_SITE_PATHS = frozenset(  # github.com's own pages, whose first part is no owner
    {"orgs", "settings", "apps", "marketplace", "sponsors", "topics", "users", "features", "notifications"}
)
# a branch's conventional prefix or a remote, whose bare pair (`fix/1480-x`, `origin/main`) is
# a ref, not a repo; a github.com URL with one is still read
_REF_PREFIXES = frozenset(
    {"bugfix", "chore", "docs", "feat", "feature", "fix", "hotfix", "origin", "refactor", "refs", "release", "spec"}
    | {"test", "upstream", "wip"}
)


def _references(text: str) -> list[tuple[int, str]]:
    """The owner/name references in text, each where it starts, a trailing `.` (a sentence's
    end) and `.git` dropped from its name"""
    found: list[tuple[int, str]] = []
    for pattern in (_URL_REFERENCE, _BARE_REFERENCE):
        for m in pattern.finditer(text):
            owner, name = m.group(1), m.group(2).rstrip(".").removesuffix(".git")
            if owner.lower() in (_SITE_PATHS if pattern is _URL_REFERENCE else _REF_PREFIXES):
                continue
            if name in ("", ".", "..") or not (_lettered(owner) and _lettered(name)):
                continue
            found.append((m.start(1), f"{owner}/{name}"))
    return sorted(found)


def _lettered(part: str) -> bool:
    return any(char.isalpha() for char in part)


def references(texts: Sequence[Text], own: str | None) -> list[str]:
    """S-081-18: the distinct owner/name references in texts, as first written, in order;
    case-insensitively distinct, and never own, the repo the write goes to"""
    seen = set() if own is None else {own.lower()}
    found: list[str] = []
    for item in texts:
        for _, repo in _references(item.text):
            if repo.lower() not in seen:
                seen.add(repo.lower())
                found.append(repo)
    return found


_LISTED_REPO = re.compile(rf"({_OWNER})/(\*|{_NAME})")


@dataclass(frozen=True, slots=True)
class ListedRepo:
    """A repo the private file's repos key lists as private (S-081-20, D-107): an owner and a
    name, or an owner alone (`owner/*`) for every repo of it, both lowercased, since GitHub
    reads them case-insensitively"""

    owner: str
    name: str | None  # None: every repo of owner

    @classmethod
    def of(cls, text: str) -> ListedRepo | None:
        """text as an `owner/name` or `owner/*` entry; None when it is neither. The name is read as
        `_references` reads a reference's, a trailing `.` and `.git` dropped, so an entry written
        `owner/name.git` still matches"""
        matched = _LISTED_REPO.fullmatch(text)
        if matched is None:
            return None
        given = matched.group(2)
        name = given.rstrip(".").removesuffix(".git") if given != "*" else given
        if name in ("", ".", ".."):
            return None
        return cls(matched.group(1).lower(), None if name == "*" else name.lower())

    def covers(self, repo: str) -> bool:
        """Whether this entry lists repo, an owner/name reference, in any case"""
        owner, _, name = repo.lower().partition("/")
        return owner == self.owner and self.name in (None, name)


def private_repos(
    texts: Sequence[Text],
    named: Sequence[str],
    visibility: Callable[[str], Visibility | None],
    listed: Sequence[ListedRepo],
) -> list[Finding]:
    """S-081-18, S-081-20, D-107: a `private-repo` finding at each reference in texts to a repo
    of named that listed covers, read by no token, or whose visibility reads private or
    internal, each read once; one neither listed nor read so (a read that fails, as the App's
    token reads another installation's private repo) counts as no private repo"""
    hidden = {
        repo.lower()
        for repo in named
        if any(entry.covers(repo) for entry in listed) or visibility(repo) in (Visibility.PRIVATE, Visibility.INTERNAL)
    }
    findings: list[Finding] = []
    for item in texts:
        for at, repo in _references(item.text):
            if repo.lower() in hidden:
                what = f"the private repo {repo}"
                findings.append(Finding(Detector.PRIVATE_REPO, item.where, _line(item.text, at), what))
    return findings
