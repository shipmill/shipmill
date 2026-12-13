"""What a fake state runner does with watch_state.py --triage-out (#2789): `shipmill status
--item` (text), `--summary`, and `queue` take their issues from the triage_state.py read
watch_state.py writes there instead of running triage_state.py again. A fake that answers
triage_state.py's command on its own is wrapped in Triaged, which answers a watch_state.py
command naming --triage-out by writing the fake's triage_state.py answer there first, so the
fake's answers stay as they were"""

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from shipmill.gate import skills_dir

TRIAGE_OUT = "--triage-out"
TRIAGE_STATE = skills_dir() / "github-issue-triage" / "scripts" / "triage_state.py"

Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]


def triage_out(cmd: list[str]) -> Path | None:
    """The file a watch_state.py command writes its triage_state.py read to, if it names one"""
    if not cmd[1].endswith("watch_state.py") or TRIAGE_OUT not in cmd:
        return None
    return Path(cmd[cmd.index(TRIAGE_OUT) + 1])


def triage_command(watch: list[str]) -> list[str]:
    """The triage_state.py command watch_state.py runs for watch: its repo, --json, and the
    --role, --bot-login, and --open-by-number flags status passes it"""
    flags: list[str] = []
    for at, arg in enumerate(watch):
        if arg in ("--role", "--bot-login"):
            flags += [arg, watch[at + 1]]
    by_number = ["--open-by-number"] if "--open-items" in watch else []
    return [sys.executable, str(TRIAGE_STATE), watch[2], "--json", *flags, *by_number]


class Triaged:
    """fake, with each watch_state.py command naming --triage-out answered as watch_state.py
    does: fake's answer to its triage_state.py command written to the file first"""

    def __init__(self, fake: Runner) -> None:
        self.fake = fake

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        out = triage_out(cmd)
        if out is not None:
            out.write_text(self.fake(triage_command(cmd)).stdout, encoding="utf-8")
        return self.fake(cmd)


def answer_triage_out(fake: Runner, cmd: list[str]) -> None:
    """A fake's first step for each command: a watch_state.py command naming --triage-out gets
    the fake's own triage_state.py answer written there, as watch_state.py writes its read"""
    out = triage_out(cmd)
    if out is not None:
        out.write_text(fake(triage_command(cmd)).stdout, encoding="utf-8")
