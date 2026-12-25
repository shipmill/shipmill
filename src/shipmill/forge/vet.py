"""The leak check itself (spec 081, D-94): what every command that sends a text out asks before it
does. `leaks check` and `leaks push` read what it found (`read`); `shipmill gh`, `spec open`,
`revert open`, `review record` and `pr open` are refused by it (`check`). Moved out of the old CLI in
spec 169's slice 25, so the rule has one copy"""

import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from shipmill.domain.leaks import (
    FIX,
    Destination,
    Finding,
    Secret,
    Text,
    Visibility,
    blanked,
    high_entropy,
    masked,
    missing_private,
    private_repos,
    references,
    refusal,
    scan,
    warning_lines,
)
from shipmill.host.git import Git
from shipmill.host.gitleaks import Gitleaks
from shipmill.policy.private_file import Private, secrets

type Placed = Callable[[Sequence[Finding]], list[Finding]]
"""Puts each finding where its text came from, as a push's are put on a file's own lines"""


def tracked_dotenvs(top: Path | None) -> list[str]:
    """The `.env` and `.env.*` files in top's root that git tracks, whose values are no secrets"""
    if top is None:
        return []
    names = [entry.name for entry in top.iterdir() if entry.name == ".env" or entry.name.startswith(".env.")]
    if not names:
        return []
    out = Git(top).run("ls-files", "-z", "--", *(f":(literal){name}" for name in names))
    return [name for name in out.split("\0") if name]


@dataclass(frozen=True, slots=True)
class Vetted:
    """What the check found in the texts of one write: where they go, the findings that refuse it,
    and the high-entropy strings, which only warn"""

    destination: Destination
    findings: tuple[Finding, ...]
    warnings: tuple[Finding, ...]


@dataclass(frozen=True, slots=True)
class Vet:
    """What the leak check reads besides the texts (spec 081): the private file as loaded, the
    checkout whose untracked .env files hold secrets (None outside one), the reader of a repo's
    visibility, and the env gitleaks is looked up in; for `shipmill gh` (D-102), the reader of a
    referenced owner/name's visibility (S-081-18; None: no reference is read) and whether the
    checkout has [agents] (S-081-19)"""

    private: Private
    top: Path | None
    visibility: Callable[[str], Visibility | None]
    environ: Mapping[str, str]
    referenced: Callable[[str], Visibility | None] | None = None
    agents: bool = False

    def known(self) -> tuple[Secret, ...]:
        """The secrets whose exact values are looked for"""
        return secrets(self.top, tracked_dotenvs(self.top), self.private)

    def read(self, command: str, texts: Sequence[Text], repo: str | None, placed: Placed = list) -> Vetted:
        """What texts, sent to repo (None: to no repo), hold: a private term when the repo is
        public, or a secret's exact value or a known token format in any repo, and their
        high-entropy strings (S-081-8). The repo's visibility is read only when a term is listed,
        the texts name another repo, or the private file is missing in a checkout with [agents]
        (S-081-3, S-081-4); to a public repo, the latter is refused in command's name (S-081-19)
        and each repo named is read once (S-081-18). Neither a finding's
        place nor the repo's name holds a secret (S-081-14)"""
        known = self.known()
        referenced = self.referenced
        named = [] if referenced is None else references(texts, repo)
        unguarded = self.agents and not self.private.present
        wanted = bool(self.private.terms or named or unguarded) and repo is not None
        destination = Destination(repo, self.visibility(repo) if wanted and repo is not None else None)
        if unguarded and destination.public:
            raise missing_private(command, destination, self.private.path)
        terms = self.private.terms if destination.public else ()
        scanner = Gitleaks.find(self.environ)
        findings = placed(scan(texts, terms, known, scanner))
        if referenced is not None and named and destination.public:
            findings.extend(private_repos(texts, named, referenced, self.private.repos))
        said = masked([*findings, *placed(high_entropy(texts))], known, scanner)
        if repo is not None:
            destination = replace(destination, repo=blanked(repo, known))
        return Vetted(destination, tuple(said[: len(findings)]), tuple(said[len(findings) :]))

    def check(
        self, command: str, texts: Sequence[Text], repo: str | None, fix: str = FIX, placed: Placed = list
    ) -> None:
        """Exits 2 with command's refusal when `read` finds anything; else prints the high-entropy
        warnings on stderr and lets the write go on"""
        vetted = self.read(command, texts, repo, placed)
        if vetted.findings:
            raise refusal(command, vetted.destination, vetted.findings, fix)
        for line in warning_lines(vetted.warnings):
            print(line, file=sys.stderr)
