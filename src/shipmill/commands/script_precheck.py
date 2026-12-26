"""`shipmill script precheck` (spec 103, Part 1): the gate's pre-check run by hand, conditional REST reads
that tell whether anything in the repo moved since the reads kept, with no GraphQL query. `forge.precheck`
names each read and what is kept of it. The gate's tick and `state watch` call its `read` (S-173-16)"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.precheck import KeptRead, PrecheckReads, Transport, kept_reads
from shipmill.domain.grammar import RepoName
from shipmill.forge.precheck import gh_transport, paths, read_all

NAME = "script precheck"
HELP = "whether anything in a repo moved since the reads kept, in conditional REST reads alone; exit 1 when it did"


class Outcome(StrEnum):
    MOVED = "moved"
    UNCHANGED = "unchanged"


@dataclass(frozen=True, slots=True)
class Prechecked(ops.Result):
    """What to keep for the next pre-check, the paths that moved, a failed read among them, and how many reads
    were made and answered 304"""

    outcome: Outcome
    reads: tuple[KeptRead, ...]
    moved: tuple[str, ...]
    requests: int
    not_modified: int


def read(asked: Sequence[str], kept: Sequence[KeptRead], transport: Transport, at_once: int = 1) -> PrecheckReads:
    """The reads of asked, each against the entry kept for its path, at_once of them together"""
    return PrecheckReads.of(read_all(asked, kept, transport, at_once))


def kept_at(path: Path) -> tuple[KeptRead, ...]:
    """The reads kept in a file: a list of reads, or this command's own answer"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return kept_reads(data["reads"] if isinstance(data, dict) and "reads" in data else data)
    except (OSError, ValueError) as exc:
        raise ShipmillError(f"--kept {path}: {exc}") from exc


def run(argv: Sequence[str]) -> Prechecked:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("repository", metavar="owner/repo", type=RepoName)
    parser.add_argument("--default", required=True, help="the default branch whose head is read")
    parser.add_argument("--workflow", action="append", default=[], help="a watched workflow's file (repeatable)")
    parser.add_argument("--kept", type=Path, help="a JSON file of the reads kept last time")
    args = parser.parse_args(argv)
    kept = () if args.kept is None else kept_at(args.kept)
    found = read(paths(str(args.repository), args.default, args.workflow), kept, gh_transport())
    outcome = Outcome.MOVED if found.moved else Outcome.UNCHANGED
    return Prechecked(NAME, outcome, found.reads, found.moved, len(found.reads), found.not_modified)
