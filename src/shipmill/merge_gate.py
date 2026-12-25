"""Spec 055: the merge runs the gate (S-055-1 to S-055-3).

`shipmill gh pr merge <n>`, as the App, runs `script pr-gate` on pull request n
before gh runs, and merges only the head it read READY: an unpinned merge is pinned to it, a
merge pinned elsewhere is refused. The merge API's `PUT repos/<o>/<r>/pulls/<n>/merge` never
reaches the gate as the App: `shipmill gh` refuses it before any token (S-119-9, S-049-10). Any other
outcome, a gate that can't start or prints no verdict included, refuses the merge: it fails
closed. Every rule that decides whether a pull request may land is a verdict of pr_gate.py;
nothing here judges the pull request itself. A QUEUED verdict raises Queued, so the merge, still
refused, labels the pull request queued_label (S-056-8), save one held behind a fork's approved
pull request, its refusal code FORK_FIRST, which is refused with that code and no label (D-219).
The merge and the gate's tick read its JSON (S-154-4, S-171-20); nothing parses its lines.
"""

import json
import re
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import quote

from shipmill.app_gh import Merge, merge_pins, pinned
from shipmill.operations import Code, Next, Refusal, Refused, refuse
from shipmill.ops.refusal import HOLD_CODES
from shipmill.script_commands import SCRIPT, child

_READY = "READY"
_QUEUED = "QUEUED"
_WINDOW_HOLDS = {code.value for code in HOLD_CODES.values()}
_QUEUED_EXIT = 10  # pr_gate.py's exit for a held pull request the land window waits on (spec 056)
_HEAD = re.compile(r"[0-9a-fA-F]{40}")


class Queued(Refused):
    """S-056-8: pr_gate.py reads the pull request QUEUED, so the merge is refused like any other
    verdict but READY, and `shipmill gh` labels it queued_label before exiting 2; its one refusal
    is GATE_QUEUED, a step the gate takes (S-154-3)"""

    def __init__(self, message: str) -> None:
        super().__init__([Refusal(Code.GATE_QUEUED, message, None, Next.GATE)])


# the command and gh's env in, its exit code, stdout, and stderr out; OSError when it can't start
GateRun = Callable[[Sequence[str], Mapping[str, str]], subprocess.CompletedProcess[str]]


def run_gate(cmd: Sequence[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(cmd), capture_output=True, text=True, env=dict(env), check=False)


def gate_command(number: int, repo: str, top: Path, bot: str) -> list[str]:
    """`script pr-gate` on pull request number of repo, reading the checkout top's default branch, with
    the App's bot login as the login agents write as, in a child of its own with the App's env
    (`script_commands.child`)"""
    return gates_command((number,), repo, top, bot)


def gates_command(numbers: Sequence[int], repo: str, top: Path, bot: str | None, *, cache: bool = True) -> list[str]:
    """gate_command's on every pull request of numbers in one process (S-141-5), as JSON, with no
    --bot-login when the tick passes none; never --park or --wait, so it writes nothing to
    GitHub; without cache, --no-cache: the tick writes no item cache row (S-158-8)"""
    if not numbers:
        raise ValueError("pr_gate.py reads at least one pull request")
    login = [] if bot is None else ["--bot-login", bot]
    rows = [] if cache else ["--no-cache"]
    where = ["-R", repo, "--checkout", str(top)]
    return [*child(SCRIPT, "pr-gate"), *map(str, numbers), *where, *rows, *login, "--json"]


def _entries(stdout: str) -> tuple[list[dict[str, Any]], list[str]]:
    """The entries of `script pr-gate`'s JSON that hold a number, a verdict and its lines, and the messages
    of its refusals (a state it can't judge, a gh failure); neither when it printed no object"""
    try:
        found = json.loads(stdout)
    except ValueError:
        return [], []
    if not isinstance(found, dict):
        return [], []
    said = [str(r["message"]) for r in found.get("refusals") or [] if isinstance(r, dict) and "message" in r]
    prs = found.get("prs")
    read = [
        entry
        for entry in (prs if isinstance(prs, list) else [])
        if isinstance(entry, dict)
        and isinstance(entry.get("number"), int)
        and isinstance(entry.get("verdict"), str)
        and isinstance(entry.get("lines"), list)
        and entry["lines"]
        and all(isinstance(line, str) for line in entry["lines"])
    ]
    return read, said


def verdicts(stdout: str, numbers: Sequence[int]) -> dict[int, tuple[str, str | None, list[str]]]:
    """S-141-5, S-171-20: the verdict of each pull request of numbers in `script pr-gate`'s JSON: its word,
    its full head (None for any other) and its lines; one with no entry is left out"""
    entries, _ = _entries(stdout)
    return {e["number"]: (e["verdict"], _head(e), e["lines"]) for e in reversed(entries) if e["number"] in numbers}


def refusal(stdout: str) -> str:
    """What `script pr-gate` refused with when it judged nothing, from its JSON; empty without one"""
    _, said = _entries(stdout)
    return said[0] if said else ""


def _first(entry: dict[str, Any]) -> tuple[str | None, Next]:
    """S-154-4: the fix and next of the entry's first refusal; none: no fix, and the step is yours"""
    found = entry.get("refusals")
    first = found[0] if isinstance(found, list) and found and isinstance(found[0], dict) else {}
    fix = first.get("fix")
    try:
        step = Next(first.get("next", Next.YOU))
    except ValueError:
        step = Next.YOU
    return (fix if isinstance(fix, str) else None), step


def _codes(entry: dict[str, Any]) -> set[str]:
    """The codes of the entry's refusals, as --json names them (S-154-4)"""
    found = entry.get("refusals")
    return {str(r["code"]) for r in found if isinstance(r, dict) and "code" in r} if isinstance(found, list) else set()


def _head(entry: dict[str, Any]) -> str | None:
    """The full head SHA the entry was judged at; None for anything else"""
    head = entry.get("head")
    return head.lower() if isinstance(head, str) and _HEAD.fullmatch(head) else None


def hold_gate(
    merge: Merge, number: int, repo: str, top: Path, bot: str, gh_args: list[str], env: Mapping[str, str], run: GateRun
) -> list[str]:
    """S-055-1 to S-055-3: gh's args for the merge once pr_gate.py, run with the App's env,
    reads pull request number READY at head H: pinned to H when they pin nothing, as given
    when they pin H. Raises, so gh never runs, for any other exit, a gate that can't start, one that
    prints no object or no entry for number, a READY that names no full head, and a pin to another
    SHA; for QUEUED (exit 10) it raises Queued (S-056-8), save one whose refusals hold FORK_FIRST, a
    PR held behind a fork's approved one (D-218), refused (D-219) with that code and labelled nothing, so
    the land window's queue never hands it, and one that names no window hold, which is no verdict
    (GATE_NO_VERDICT, #3260). Any other verdict is GATE_NOT_READY with
    the fix and next of the entry's first refusal, its message the entry's lines (S-154-4)"""
    pins = merge_pins(gh_args)  # before the gate: a pin that can't be read refuses the merge
    cmd = gate_command(number, repo, top, bot)
    refused = f"{merge.command} is refused"
    try:
        proc = run(cmd, env)
    except OSError as exc:
        raise refuse(
            Code.GATE_NO_VERDICT,
            f"{refused}: pr_gate.py can't be started ({exc}), so the merge fails closed (spec 055)",
        ) from None
    entries, failed = _entries(proc.stdout)
    entry = next((e for e in entries if e["number"] == number), None)
    if entry is None:
        said = proc.stderr.strip() or "\n".join(f"pr_gate: {m}" for m in failed) or proc.stdout.strip() or "nothing"
        raise refuse(
            Code.GATE_NO_VERDICT,
            f"{refused}: pr_gate.py printed no verdict for #{number} (exit {proc.returncode}), so the merge fails "
            f"closed (spec 055); it said:\n{said}",
        )
    verdict: str = entry["verdict"]
    shown = "\n".join(entry["lines"])
    if _codes(entry) & {Code.FORK_FIRST.value}:  # D-219, #3258: no land-window hold, so no queued_label
        fix, step = _first(entry)
        raise refuse(
            Code.FORK_FIRST,
            f"{refused}: pr_gate.py reads #{number} {verdict} (exit {proc.returncode}) until a fork's approved pull "
            f"request lands first (D-218)\n{shown}",
            fix,
            step,
        )
    if proc.returncode == _QUEUED_EXIT and verdict == _QUEUED:  # S-056-8
        if not _codes(entry) & _WINDOW_HOLDS:  # #3260: the label is the land window's alone (D-219)
            raise refuse(
                Code.GATE_NO_VERDICT,
                f"{refused}: pr_gate.py reads #{number} {verdict} (exit {proc.returncode}) and names no land window "
                f"hold, so the merge fails closed (spec 055)\n{shown}",
            )
        raise Queued(f"{refused}: pr_gate.py reads #{number} {verdict} (exit {proc.returncode})\n{shown}")
    if proc.returncode != 0 or verdict != _READY:
        fix, step = _first(entry)  # S-154-4: whose step the gate's first refusal is
        raise refuse(
            Code.GATE_NOT_READY,
            f"{refused}: pr_gate.py reads #{number} {verdict} (exit {proc.returncode})\n{shown}",
            fix,
            step,
        )
    head = _head(entry)
    if head is None:
        raise refuse(
            Code.GATE_NO_VERDICT,
            f"{refused}: pr_gate.py reads #{number} READY but names no full head SHA, so the head it judged can't "
            f"be pinned and the merge fails closed (spec 055)\n{shown}",
        )
    other = next((pin for pin in pins if pin.lower() != head), None)
    if other is not None:
        raise refuse(
            Code.HEAD_MOVED,
            f"{refused}: it pins #{number}'s head to {other}, and pr_gate.py reads #{number} READY at {head}: the "
            "head moved since it was read; read the pull request again, and merge the head the gate judged (spec 055)",
            f"gh pr view {number} --json headRefOid -q .headRefOid",
        )
    return gh_args if pins else pinned(gh_args, head)


def label_args(repo: str, number: int, label: str) -> list[str]:
    """S-056-8: gh's args that add label to pull request number of repo; the REST call, which
    takes a label the repo lacks too"""
    return ["api", "--silent", "-X", "POST", f"repos/{repo}/issues/{number}/labels", "-f", f"labels[]={label}"]


def unlabel_args(repo: str, number: int, label: str) -> list[str]:
    """S-056-8: gh's args that remove label from pull request number of repo"""
    return ["api", "--silent", "-X", "DELETE", f"repos/{repo}/issues/{number}/labels/{quote(label, safe='')}"]
