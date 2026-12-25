"""Spec 041 (#1645): `shipmill link` and `shipmill unlink`, the one command that records a hold
between issues and pull requests, and removes it. It runs github-issue-triage's chains.py link or
unlink, the one implementation of a link (GitHub's native relation, and where the forge refuses
it the wait's record, S-160-23), its cycle refusal, and the product's routing (spec 038), from the
checkout, so a link written here and one a skill script writes are the same link. A reference is
`#N`, the checkout's own repo, or `owner/repo#N`. chains.py's logic is the package's
shipmill.scripts.chains since spec 148, and run_chains calls it in process."""

import contextlib
import io
import json
import os
import re
import subprocess
import sys
import traceback
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shipmill import cli_command, script_commands
from shipmill.bundle import skills_dir
from shipmill.errors import ReleaseError
from shipmill.model import ItemRef
from shipmill.operations import Code, refuse

OWN = re.compile(r"#(?P<number>[1-9]\d*)")
FULL = re.compile(r"(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#(?P<number>[1-9]\d*)")
CODED_LINE = re.compile(r"^[A-Z][A-Z_]*: ")  # chains.py's refusal line: `error: <CODE>: <message>`

# Runs chains.py from the checkout, whose config decides whom its writes post as (D-14)
ChainsRunner = Callable[[list[str], Path], subprocess.CompletedProcess[str]]


def parse(text: str, origin: str | None) -> ItemRef:
    """`#N` of the checkout's origin, or `owner/repo#N`; anything else is refused, naming it.
    S-153-1, S-153-8: OWN and FULL stay this command's boundary, with its own refusals, and the
    reference is a `model.ItemRef`"""
    given = text.strip()
    if OWN.fullmatch(given) is not None:
        if origin is None:
            raise ReleaseError(f"{text!r} names no repo and the checkout has no GitHub origin: write owner/repo#N")
        return ItemRef.parse(given, home=origin)
    if FULL.fullmatch(given) is not None:
        return ItemRef.parse(given)
    raise ReleaseError(f"{text!r} is no reference: write #N or owner/repo#N")


@dataclass(frozen=True, slots=True)
class LinkRequest:
    """One link or unlink: the item that waits (or the parent), the item it waits on (or the
    child), and how"""

    remove: bool
    item: ItemRef
    other: ItemRef
    child: bool
    product: bool = False
    no_text: bool = False
    by_wait: bool = False  # S-160-23: `shipmill wait`'s link, which posts the waits-on comment itself

    def command(self, python: str, script: Path, bot_login: str | None = None) -> list[str]:
        how = "--child" if self.child else "--blocked-by"
        found = [python, str(script), "unlink" if self.remove else "link", str(self.item), how, str(self.other)]
        if self.product:
            found.append("--product")
        if self.no_text:
            found.append("--no-text")
        if self.by_wait:
            found.append("--by-wait")
        if bot_login is not None:  # D-62: its records alone are shipmill's own (#3110)
            found += ["--bot-login", bot_login]
        return found


# The checkout's App bot login, `<slug>[bot]`, for chains.py's --bot-login (D-62); None without one
BotLogin = Callable[[Path], str | None]


def app_bot_login(
    root: Path,
    environ: Mapping[str, str] = os.environ,
    home: Path | None = None,
    login: Callable[[int, Path], str] | None = None,
) -> str | None:
    """#3110: the login whose records chains.py counts as shipmill's own (D-62), as the skills pass
    it: the App's `<slug>[bot]`, read with the key the session's `shipmill gh` uses (GET /app,
    app_login). None without [agents] app_id, and None when that key isn't on this host, where
    chains.py counts a Bot's records as before and `shipmill gh` refuses any write itself"""
    from shipmill.agents import app_id_of
    from shipmill.app import Openssl, UrllibApi, app_login, session_key

    app_id = app_id_of(root)
    if app_id is None:
        return None
    key = session_key(app_id, environ, Path.home() if home is None else home)
    if not key.is_file():
        return None
    return (login or app_login(Openssl(), UrllibApi()))(app_id, key)


def run_chains(
    cmd: list[str], cwd: Path, graphql: Callable[[str, dict[str, str | int]], dict[str, Any]] | None = None
) -> subprocess.CompletedProcess[str]:
    """The command `python chains.py <words>` as LinkRequest.command spells it, run in process
    (spec 148, S-148-9): shipmill.scripts.chains' main with the words after the script and cwd as
    the checkout whose config its writes follow, what it printed and its exit code returned as the
    process's were. No file is loaded, no process started for it, and the current folder stays.
    graphql stands in for chains.py's gh graphql runner, as a test passes one (D-208);
    None runs gh"""
    from shipmill.scripts import chains  # loads triage_state.py: only when a link runs

    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            if graphql is None:
                code = chains.main(cmd[2:], checkout=cwd)
            else:
                code = chains.main(cmd[2:], run=graphql, checkout=cwd)
        except SystemExit as exc:
            code = script_commands.exit_code(exc.code)
        except Exception:  # noqa: BLE001 - #2858: as the child ended on any error, its traceback on stderr and exit 1
            traceback.print_exc()
            code = 1
    return subprocess.CompletedProcess(cmd, code, out.getvalue(), err.getvalue())


def chains_script() -> Path:
    """The script a link's command names, as `python chains.py` would run it: run_chains runs its
    logic in process, and a runner given in its place gets the command as it was. Its path is the
    command table's (#2879)"""
    return skills_dir() / script_commands.COMMANDS[script_commands.SCRIPT]["chains"]


def run_link(
    request: LinkRequest, root: Path, runner: ChainsRunner = run_chains, login: BotLogin = app_bot_login
) -> int:
    """Runs chains.py's link or unlink from the checkout and passes its output and exit code
    on: 0 when the link is in place (or gone), 2 naming what was refused. login gives the
    checkout's App bot login, which chains.py takes as --bot-login (#3110)"""
    if request.remove and (request.product or request.no_text or request.by_wait):
        raise ReleaseError("unlink takes neither --product, --no-text nor --by-wait")
    proc = runner(request.command(sys.executable, chains_script(), login(root)), root)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    return proc.returncode


# spec 147: chains.py's --json codes, as spec 143's
_CODES = {
    "CYCLE": Code.CYCLE,
    "CROSS_REPO": Code.CROSS_REPO,
    "ISSUE_ON_PULL_REQUEST": Code.ISSUE_ON_PULL_REQUEST,
    "BAD_ARGUMENTS": Code.BAD_ARGUMENTS,
    "FAILED": Code.FAILED,
}
LINK_STATES = frozenset({"linked", "already linked", "text only", "not linked"})


def run_json(
    request: LinkRequest, root: Path, runner: ChainsRunner = run_chains, login: BotLogin = app_bot_login
) -> tuple[str, str | None]:
    """S-147-9: chains.py's link or unlink with --json, read from its one object, never its
    prose: the link's state and, beside `text only`, the forge's refusal; a refusal raises
    `Refused` with chains.py's code. gh's own stderr passes on. login as run_link's (#3110)"""
    if request.remove and (request.product or request.no_text or request.by_wait):
        raise refuse(Code.BAD_ARGUMENTS, "unlink takes neither --product, --no-text nor --by-wait", rule="S-147-9")
    proc = runner([*request.command(sys.executable, chains_script(), login(root)), "--json"], root)
    sys.stderr.write(proc.stderr)
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    try:
        found = json.loads(lines[-1]) if lines else None
    except json.JSONDecodeError:
        found = None
    if not isinstance(found, dict) or not isinstance(found.get("ok"), bool):
        raise ReleaseError(
            f"chains.py {'unlink' if request.remove else 'link'} --json printed no object (exit {proc.returncode})"
        )
    if found["ok"]:
        state, error = found.get("link"), found.get("error")
        if state not in LINK_STATES or not (error is None or isinstance(error, str)) or proc.returncode != 0:
            raise ReleaseError(f"chains.py --json printed an object shipmill can't read: {lines[-1][:120]!r}")
        return str(state), error
    code, message = _CODES.get(str(found.get("code"))), found.get("message")
    if code is None or not isinstance(message, str):
        raise ReleaseError(f"chains.py --json printed a refusal shipmill can't read: {lines[-1][:120]!r}")
    if code is Code.FAILED:
        raise refuse(code, message)
    raise refuse(code, message, f"{cli_command()} link --help" if code is Code.BAD_ARGUMENTS else None)
