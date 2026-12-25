"""`shipmill leaks check` (S-081-13): what a write of a text to a repo would be refused for. It reads
no config: the private file, the checkout's .env files and the text alone (spec 081, D-94)"""

import os
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import FIELD_WORDS, is_plain_repo
from shipmill.domain.leaks import FIX, Destination, Finding, Text, Visibility, blanked, refused_lines, warned_lines
from shipmill.forge.call_ledger import host_ledger
from shipmill.forge.vet import Vet
from shipmill.forge.visibility import Capture, HostVisibility, through
from shipmill.host.git import Git
from shipmill.ops.leak_check import Found, Outcome, withheld
from shipmill.policy.private_file import Private, account_home
from shipmill.store.gates import origin_repo

NAME = "leaks check"
HELP = "exit 2 naming each finding a write of a file or stdin to a repo would be refused for"


@dataclass(frozen=True, slots=True)
class LeaksCheck(ops.Result):
    """What a leak check found: the repo the text goes to with its visibility, None when it wasn't
    read or couldn't be, and `destination`, how the check took them; every finding and warning; what
    to do about the findings; and what gh said of a visibility it couldn't read"""

    outcome: Outcome
    repo: str | None
    visibility: Visibility | None
    destination: str
    findings: tuple[Found, ...]
    warnings: tuple[Found, ...]
    fix: str | None
    unread: tuple[str, ...]

    @classmethod
    def of(
        cls,
        command: str,
        destination: Destination,
        findings: Sequence[Finding],
        warnings: Sequence[Finding],
        fix: str,
        unread: Sequence[str] = (),
    ) -> Self:
        return cls(
            command=command,
            outcome=Outcome.FOUND if findings else Outcome.CLEAN,
            repo=destination.repo,
            visibility=destination.visibility,
            destination=destination.said(),
            findings=tuple(Found.of(finding) for finding in findings),
            warnings=tuple(Found.of(finding) for finding in warnings),
            fix=fix if findings else None,
            unread=tuple(unread),
        )

    def lines(self) -> list[str]:
        """The text a person reads: gh's error, then the refusal with its first findings and the
        fix, or the first warnings; nothing for a clean text with none"""
        if self.outcome is Outcome.FOUND:
            said = [found.said for found in self.findings]
            return [*self.unread, *refused_lines(f"shipmill {self.command}", self.destination, said, self.fix or "")]
        return [*self.unread, *warned_lines([found.said for found in self.warnings])]


@dataclass(frozen=True, slots=True)
class Here:
    """The host a leak command runs on: the account's home, which holds the private file and which
    no variable or option replaces (D-94), the environment, how gh is run, and stdin's bytes"""

    home: Path
    environ: Mapping[str, str]
    capture: Capture
    stdin: Callable[[], bytes]

    @classmethod
    def now(cls) -> Here:
        gh = through(lambda env: host_ledger(env, Path.home()).folder.parent)
        return cls(account_home(), os.environ, gh, lambda: sys.stdin.buffer.read())


def read(root: Path, to: str | None, field: str | None, file: str | None, here: Here) -> LeaksCheck:
    """What the text of file, or of stdin without one, holds for a write to `to`, else to the
    checkout's origin, else to no repo. A byte that doesn't decode is U+FFFD, the text around it
    still read, as `shipmill gh` reads stdin"""
    if not root.is_dir():
        raise ShipmillError(f"--repo {root} is not a folder")
    private = Private.load(here.home)
    git = Git(root)
    top = Path(git.run("rev-parse", "--show-toplevel").strip()) if git.ok("rev-parse", "--show-toplevel") else None
    visibility = HostVisibility(here.environ, here.capture)
    vet = Vet(private, top, visibility, here.environ)
    source = None if file == "-" else file
    where = "the text on stdin" if source is None else f"the file {source}"
    try:
        raw = here.stdin() if source is None else _bytes(source)
        text = Text(where if field is None else f"the {field}", raw.decode("utf-8", errors="replace"), source)
        repo = to if to is not None or top is None else origin_repo(top)
        vetted = vet.read(f"shipmill {NAME}", [text], repo)
        unread = [blanked(line, vet.known()) for line in visibility.failed]
    except ShipmillError as exc:
        raise withheld(exc, vet.known()) from None
    return LeaksCheck.of(NAME, vetted.destination, vetted.findings, vetted.warnings, FIX, unread)


def _bytes(source: str) -> bytes:
    try:
        return Path(source).read_bytes()
    except OSError as exc:
        raise ShipmillError(f"{source} can't be read: {exc.strerror}") from None


def run(argv: Sequence[str], here: Here | None = None) -> LeaksCheck:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument(
        "--to", metavar="owner/name", help="the GitHub repo the text goes to (default: the checkout's origin, if any)"
    )
    parser.add_argument("--field", metavar="NAME", help="what a finding calls the text, as `the NAME` (such as body)")
    parser.add_argument("file", nargs="?", metavar="FILE", help="the text to check (default, or `-`: stdin)")
    try:
        args = parser.parse_args(argv)
        # neither message quotes the value, which may be the secret, and nothing has been read to know
        if args.to is not None and not is_plain_repo(args.to):
            raise ops.refuse(
                ops.Code.BAD_ARGUMENTS, "--to needs owner/name of letters, digits, '.', '-', or '_', one `/` between"
            )
        if args.field is not None and FIELD_WORDS.fullmatch(args.field) is None:
            raise ops.refuse(
                ops.Code.BAD_ARGUMENTS,
                "--field names the text in words of letters, digits, '.', '-', or '_', one space apart",
            )
        return read(args.repo, args.to, args.field, args.file, Here.now() if here is None else here)
    except ShipmillError as exc:
        raise withheld(exc) from None
