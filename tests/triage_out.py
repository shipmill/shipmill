"""What a fake state runner does with watch_state.py --triage-out (#2789): `shipmill status
--item` (text), `--summary`, and `queue` take their issues from the triage_state.py read
watch_state.py writes there instead of running triage_state.py again. A fake that answers
triage_state.py's command on its own is wrapped in Triaged, which answers a watch_state.py
command naming --triage-out by writing the fake's triage_state.py answer there first, so the
fake's answers stay as they were"""

import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from shipmill import script_commands
from shipmill.bundle import skills_dir
from shipmill.commands.state_triage import ALWAYS

from .moved_commands import ran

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


def answering(proc: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    """A fake's JSON lines as `shipmill state triage` prints them (spec 169): one object with the rows
    and, from a last line without a number, the room; a run that failed as its refusal"""
    if proc.returncode not in (0, 1):
        refusal = {"code": "FAILED", "rule": None, "message": proc.stderr.strip(), "fix": None}
        failed = {"ok": False, "command": "state triage", "refusals": [refusal]}
        return subprocess.CompletedProcess(proc.args, proc.returncode, json.dumps(failed) + "\n", "")
    lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    answer = {
        "ok": True,
        "command": "state triage",
        "repo": "o/r",
        "action": proc.returncode == 1,
        "rows": [line for line in lines if "number" in line],
        "room": next((line for line in lines if "number" not in line), None),
        "notes": proc.stderr.splitlines(),
    }
    return subprocess.CompletedProcess(proc.args, proc.returncode, json.dumps(answer) + "\n", "")


def as_lines(proc: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    """`shipmill state triage`'s answer as a JSON line per row, without the fields that don't apply to it,
    then the room under --wip, the notes on stderr; a run that gave none exits as it did, its stderr why"""
    answer: dict[str, Any] = json.loads(proc.stdout) if proc.stdout.startswith("{") else {"ok": False}
    if not answer["ok"]:
        return subprocess.CompletedProcess(proc.args, proc.returncode, "", script_commands.child_failure(proc) or "")
    rows = [
        {k: v for k, v in row.items() if k in ALWAYS or (v is not None and v is not False)} for row in answer["rows"]
    ]
    room = [] if answer["room"] is None else [answer["room"]]
    out = "".join(f"{json.dumps(line, sort_keys=True)}\n" for line in (*rows, *room))
    said = "".join(f"{note}\n" for note in answer["notes"])
    return subprocess.CompletedProcess(proc.args, proc.returncode, out, said + (proc.stderr or ""))


def triage_lines(cwd: Path | None, words: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """`shipmill state triage <words>` run in this process on the checkout cwd, the working folder when
    None, its answer read by as_lines"""
    done = ran("state", "triage", *(() if cwd is None else ("--repo", str(cwd))), *words)
    return as_lines(subprocess.CompletedProcess(["shipmill", "state", "triage", *words], done.code, done.out, done.err))


class Triaged:
    """fake, with each watch_state.py command naming --triage-out answered as watch_state.py
    does: fake's answer to its triage_state.py command written to the file first"""

    def __init__(self, fake: Runner) -> None:
        self.fake = fake

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        out = triage_out(cmd)
        if out is not None:
            out.write_text(as_lines(self.fake(triage_command(cmd))).stdout, encoding="utf-8")
        return self.fake(cmd)


def answer_triage_out(fake: Runner, cmd: list[str]) -> None:
    """A fake's first step for each command: a watch_state.py command naming --triage-out gets
    the fake's own triage_state.py answer written there, as watch_state.py writes its read"""
    out = triage_out(cmd)
    if out is not None:
        out.write_text(as_lines(fake(triage_command(cmd))).stdout, encoding="utf-8")
