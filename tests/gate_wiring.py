"""The command's own wiring of a tick, on a machine a test makes (spec 173, slice 18)"""

import argparse
from pathlib import Path

from shipmill import gate as old
from shipmill.commands import ahead
from shipmill.commands.gate import NAME, Machine, Wiring, parser
from shipmill.domain.gate.credential import Credential
from shipmill.domain.gate.tick_report import FAILING
from shipmill.forge.tick_read import TickReads
from shipmill.host.claude import HOST, TokenFs, inspect, named_source


def asked(words: list[str]) -> argparse.Namespace:
    """A gate's words, as a launchd job writes them, `--repo <path> gate <repo> ...`, as the command reads them"""
    repo, rest = ahead(words)
    assert rest[0] == NAME
    return parser().parse_args([*repo, *rest[1:]])


def wiring(
    root: Path, repo: str, *flags: str, machine: Machine | None = None, reads: TickReads | None = None
) -> Wiring:
    """What `shipmill --repo <root> gate <repo> <flags>` gives its tick"""
    args = parser().parse_args(["--repo", str(root), repo, *flags])
    return Wiring(args, machine or Machine(environ={}, home=root / "home"), reads)


def credential(given: Path | None, home: Path, key: Path | None = None, fs: TokenFs = HOST) -> Credential:
    """What the file one of the two flags names holds, or the default token file"""
    return inspect(named_source(given, key, home), fs)


def exit_of(decision: old.Decision) -> int:
    """The exit the gate's view gives a tick that decided so (spec 048, Q-1)"""
    return 2 if decision.action in FAILING else 0
