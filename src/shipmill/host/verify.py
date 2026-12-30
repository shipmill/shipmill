"""Spec 064: check that a repo's verification commands, [agents] verify, work from a headless
gate session, where and as such a session would run them.

The check adds a worktree detached at origin/<default> under <checkout>/.claude/worktrees, the
folder implementers' worktrees use, and removes it when the check ends, however it ends (D-24).
Each command goes through three steps in the list's order, and the first that fails names its
result; a command that fails step 1 or 2 is not run:

1. The allowlist: each of its parts (its simple commands, as the delivery hook splits them, and
   those inside its `$(...)` and backtick substitutions) matches an allow rule and no deny rule
   of a headless session: HEADLESS_TOOLS, HEADLESS_DENIED, the gate's --claude-arg tool flags,
   and the settings files' permissions, as Claude Code matches a Bash rule, past the wrappers it
   strips; a deny rule wins, and a substitution that can't be read is denied
2. The delivery hook a gate session loads judges each part, with SHIPMILL_GATE=1 (D-82), in the
   directory a `cd` before it set
3. The run: `$SHELL -c` in the worktree, in a headless session's environment, for at most 30
   minutes; exit 127 names the program the PATH lacks. With `shipmill gate --sandbox` (spec 087,
   S-087-16) it runs through srt with the session's filesystem and network rules, a refusal reads
   `refused by sandbox`, and without srt on the gate's PATH the command reads `not checked`

The gate runs it on a real headless LAUNCH tick (gate.verified) when verify.json holds no result
for the fingerprint of its inputs, or holds a failing one retry_hours old (S-064-6, S-064-7).
"""

import hashlib
import importlib.util
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.command_rules import (
    Allowlist,
    Hook,
    HookRefusal,
    Part,
    every_part,
    flag_rules,
    rules,
    substitutions,
)
from shipmill.domain.gate.plugin_install import effective
from shipmill.domain.gate.sandbox_refusal import refused_detail
from shipmill.domain.gate.session_launch import HEADLESS_DENIED, HEADLESS_TOOLS, headless_env
from shipmill.domain.gate.verified import WORKTREES, Planned, Result, VerifyEntry
from shipmill.domain.gate.watch_release import PLUGIN
from shipmill.domain.items.origin import GATE_ENV as GATE_SESSION
from shipmill.domain.items.origin import SESSION_ENV
from shipmill.host.hook_test import SETTINGS, HookRunner, pre_command, run_hook
from shipmill.host.plugin import LIST, listed_installs, session_project
from shipmill.host.sandbox import Sandbox

TIMEOUT = 30 * 60.0  # seconds a command may run before the check stops it
POLL = 0.05  # seconds between looks at whether a command exited
TAIL = 64 * 1024  # bytes of a command's stderr kept, its end, which holds the line a result names
PREFIX = "shipmill-verify-"  # the check's worktree is PREFIX and 8 hex digits
NOT_FOUND = 127  # the shell's exit when it can't find a command's program
# the shell's own commands, which no PATH holds and exit 127 never names
BUILTINS = frozenset({".", ":", "[", "cd", "echo", "eval", "exec", "exit", "export", "set", "source", "test", "unset"})
_REFUSAL = re.compile(r"^shipmill hook (?P<rule>[A-Za-z0-9_-]+): ")  # the hook's first stderr line
SRT = "srt"  # Anthropic's sandbox runtime, which Claude Code's sandbox is built on (spec 087)
NO_SRT = "srt is not on the gate's PATH"  # a sandboxed check's detail when step 3 can't run (S-087-16)
Git = Callable[[list[str], Path], str]  # (command, cwd) -> its stdout; ShipmillError when it fails


def permissions(path: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """A settings file's permissions.allow and permissions.deny; () each when it doesn't exist.
    A file that isn't a JSON object, or a list that isn't strings, exits 2 naming it"""
    if not path.is_file():
        return (), ()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ShipmillError(f"{path} is not JSON ({exc}), so its permissions can't be read") from None
    if not isinstance(data, dict):
        raise ShipmillError(f"{path} is not a JSON object, so its permissions can't be read")
    perms = data.get("permissions", {})
    if not isinstance(perms, dict):
        raise ShipmillError(f"{path}: permissions is not an object")
    found: list[tuple[str, ...]] = []
    for key in ("allow", "deny"):
        value = perms.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ShipmillError(f"{path}: permissions.{key} is not a list of strings")
        found.append(tuple(value))
    return found[0], found[1]


@dataclass(frozen=True, slots=True)
class Headless:
    """What a headless gate session gets: its tool flags and its process environment"""

    allowed: tuple[str, ...]  # HEADLESS_TOOLS and the --claude-arg allow rules
    disallowed: tuple[str, ...]  # HEADLESS_DENIED and the --claude-arg deny rules
    env: Mapping[str, str]  # the session's process env, SHIPMILL_GATE=1 included
    home: Path  # whose ~/.claude/settings.json the session reads

    @classmethod
    def of(cls, claude_args: Sequence[str], environ: Mapping[str, str], home: Path) -> Headless:
        """As ClaudeCli.start starts a session: HEADLESS_TOOLS and HEADLESS_DENIED, the gate's
        --claude-arg flags, and headless_env with GATE_SESSION set and SESSION_ENV naming a
        session, a fresh id as each started session gets (S-119-3), as its --settings env sets
        them for the session's tools"""
        allow, deny = flag_rules(claude_args)
        env = {**headless_env(environ), GATE_SESSION: "1", SESSION_ENV: str(uuid.uuid4())}
        return cls((*rules(HEADLESS_TOOLS), *allow), (*rules(HEADLESS_DENIED), *deny), env, home)

    def allowlist(self, worktree: Path, checkout: Path) -> Allowlist:
        """The rules for a gate session: the flags', then the user's deny rules alone, which the
        gate carries into a session's --settings while its --setting-sources leaves the user's
        allow rules out (S-139-5), then the project's (tracked, so read from worktree at
        origin/<default>) and the local settings' permissions, read from the checkout the gate's
        sessions start in, since an untracked file is never in worktree. The flags' rules carry
        the read of that checkout ClaudeCli.start adds for its gate's repo alone (#2221)"""
        from shipmill.host.claude_session import checkout_reads

        project, local = SETTINGS
        _, user_deny = permissions(self.home / ".claude" / "settings.json")
        allow, deny = [*self.allowed, *checkout_reads(checkout, self.home)], [*self.disallowed, *user_deny]
        for path in (worktree / project, checkout / local):
            more, less = permissions(path)
            allow += more
            deny += less
        return Allowlist(tuple(allow), tuple(deny))


def _load(script: Path) -> ModuleType:
    """The hook's script as a module, named after its path, so its dataclasses find it"""
    name = f"shipmill_delivery_{hashlib.sha256(str(script).encode()).hexdigest()[:12]}"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, script)
    if spec is None or spec.loader is None:
        raise ShipmillError(f"{script} can't be loaded as the delivery hook's script")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class DeliveryHook:
    """The delivery hook of the plugin install at root (its CLAUDE_PLUGIN_ROOT): the parts are
    its own script's `commands`, and each part goes to the PreToolUse command its hooks.json
    declares for Bash, run as Claude Code runs it, as the hook self-test does (spec 026)"""

    def __init__(self, root: Path, shell: str = "/bin/sh", run: HookRunner = run_hook) -> None:
        self.root = root
        self._command, self._timeout = pre_command(root / "hooks" / "hooks.json")
        self._script = _load(root / "hooks" / "delivery.py")
        self._shell = shell
        self._run = run

    def parts(self, command: str, cwd: Path) -> list[Part]:
        """The command's simple commands; the whole line as one when shlex can't split it, as
        the hook then lets it pass"""
        try:
            found = self._script.commands(command, cwd)
        except ValueError:
            return [Part(command.strip(), command.split()[0], command.strip())]
        return [Part(s.text(), s.words[0], shlex.join(s.words), s.cwd) for s in found]

    def refusal(self, part: Part, cwd: Path, env: Mapping[str, str]) -> HookRefusal | None:
        """The hook's refusal of the part, run in cwd, as a PreToolUse Bash input whose cwd is
        the directory a `cd` before the part set (cwd when none did), as the hook reads the whole
        line in a session; None when it lets the part run, which is any exit but 2, as Claude
        Code reads it"""
        stdin = json.dumps(
            {
                "session_id": "00000000-0000-4000-8000-000000000000",
                "transcript_path": "",
                "cwd": str(part.cwd or cwd),
                "permission_mode": "default",
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": part.text, "description": "shipmill's check of [agents] verify"},
                "tool_use_id": "toolu_shipmill_verify",
            }
        )
        done = self._run(
            [self._shell, "-c", self._command], stdin, cwd, {**env, "CLAUDE_PLUGIN_ROOT": str(self.root)}, self._timeout
        )
        if done.code != 2:
            return None
        said = done.stderr.strip().splitlines()
        first = said[0] if said else "no stderr"
        m = _REFUSAL.match(first)
        instead = next((line for line in said if line.startswith("Instead: ")), "")
        return HookRefusal(m["rule"] if m else first, instead)


@dataclass(frozen=True, slots=True)
class Ran:
    """A command's exit code, None when it was stopped past its limit, and its stderr"""

    code: int | None
    stderr: str


Shell = Callable[[list[str], Path, Mapping[str, str], float], Ran]  # (argv, cwd, env, timeout)


def _exited(pid: int, timeout: float) -> bool:
    """Whether the child pid exits within timeout, left unreaped, so its pid, the id of its
    process group, can't be reused before the group is killed"""
    deadline = time.monotonic() + timeout
    while os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None:
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL)
    return True


def run_shell(argv: list[str], cwd: Path, env: Mapping[str, str], timeout: float) -> Ran:
    """argv in its own process group, stdin from /dev/null, stdout dropped, and stderr into a
    file, so a child holding it never keeps the check waiting; when argv exits, or past timeout,
    the whole group is killed, so a test runner's children stop and none outlives the worktree"""
    with tempfile.TemporaryFile() as stderr:
        try:
            proc = subprocess.Popen(
                argv,
                cwd=cwd,
                env=dict(env),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=stderr,
                start_new_session=True,
            )
        except OSError as exc:
            raise ShipmillError(f"{argv[0]} could not start: {exc}") from None
        with proc:
            exited = _exited(proc.pid, timeout)
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:  # nothing of the group is left
                pass
            except PermissionError:  # macOS's answer for a group whose one process is argv, exited
                if not exited:
                    raise
            code = proc.wait()
        if not exited:
            return Ran(None, "")
        size = stderr.seek(0, os.SEEK_END)
        stderr.seek(max(0, size - TAIL))
        return Ran(code, stderr.read().decode(errors="replace"))


def missing(parts: Sequence[Part], cwd: Path, path: str) -> str | None:
    """The first part's program that the PATH lacks (a relative path is read from cwd); None
    when every program is found"""
    for part in parts:
        for program in part.programs():
            if program in BUILTINS:
                continue
            if "/" in program:
                if not os.access(cwd / os.path.expanduser(program), os.X_OK):
                    return program
            elif shutil.which(program, path=path) is None:
                return program
    return None


def last_line(text: str) -> str:
    lines = [line for line in text.strip().splitlines() if line.strip()]
    return lines[-1].strip()[:300] if lines else "no stderr"


@dataclass(frozen=True, slots=True)
class Confined:
    """Spec 087's sandbox for step 3 (S-087-16): srt as the gate's PATH finds it (None: not
    there, so step 3 doesn't run), and the sandbox a session gets, whose filesystem and network
    rules srt reads and whose env the command runs with"""

    srt: str | None
    sandbox: Sandbox

    @classmethod
    def of(cls, sandbox: Sandbox, path: str) -> Confined:
        return cls(shutil.which(SRT, path=path), sandbox)

    def key(self) -> dict[str, object]:
        """What the check's fingerprint holds of it: srt's path, the rules but the listing of
        ~/.claude/projects, which grows with each worktree, and the env it adds"""
        return {"srt": self.srt, "rules": dict(self.sandbox.pinned), "env": dict(self.sandbox.env)}


@contextmanager
def srt_settings(confined: Confined | None) -> Iterator[Path | None]:
    """srt's settings file, the session's rules, outside the worktree and gone when the block
    ends; None without the sandbox or without srt"""
    if confined is None or confined.srt is None:
        yield None
        return
    with tempfile.TemporaryDirectory(prefix="shipmill-srt-") as folder:
        settings = Path(folder) / "settings.json"
        settings.write_text(json.dumps(confined.sandbox.rules, indent=2) + "\n", encoding="utf-8")
        yield settings


@contextmanager
def worktree(checkout: Path, default: str, git: Git) -> Iterator[Path]:
    """A worktree detached at origin/<default> under the checkout's .claude/worktrees, removed
    when the block ends, however it ends (D-24)"""
    folder = checkout / WORKTREES / f"{PREFIX}{secrets.token_hex(4)}"
    git(["git", "-C", str(checkout), "worktree", "add", "--detach", str(folder), f"origin/{default}"], checkout)
    try:
        yield folder
    finally:
        git(["git", "-C", str(checkout), "worktree", "remove", "--force", str(folder)], checkout)


def judge(
    command: str,
    where: Path,
    allowlist: Allowlist,
    session: Headless,
    hook: Hook,
    shell: Shell,
    timeout: float,
    confined: Confined | None = None,
    settings: Path | None = None,
) -> VerifyEntry:
    """One command through the three steps; the first that fails names its result. The
    allowlist judges the commands of its substitutions as parts too, as Claude Code does; the
    hook gets the parts its own splitter finds, as it gets the line in a session. With the
    sandbox on (spec 087, S-087-16), step 3 runs the command through srt with the session's
    rules (settings) and env, a nonzero exit whose output carries the sandbox's refusal reads
    refused by sandbox, and without srt step 3 doesn't run and the command reads not checked"""
    parts = hook.parts(command, where)
    try:
        inner = [p for body in substitutions(command) for p in every_part(body, where, hook)]
    except ValueError:
        if "$(" in command or "`" in command:  # fail closed: what can't be read can't be allowed
            detail = f"can't read the command substitution in `{command}`, so no rule can allow it"
            return VerifyEntry(command, Result.DENIED, detail)
        inner = []  # an unclosed quote and no substitution: the shell's own error
    for part in (*parts, *inner):
        if (denied := allowlist.denial(part)) is not None:
            return VerifyEntry(command, Result.DENIED, denied)
    for part in parts:
        if (refused := hook.refusal(part, where, session.env)) is not None:
            return VerifyEntry(command, Result.REFUSED, refused.detail(part.text))
    if confined is None:
        ran = shell([session.env.get("SHELL") or "/bin/sh", "-c", command], where, session.env, timeout)
    elif confined.srt is None or settings is None:
        return VerifyEntry(command, Result.NOT_CHECKED, NO_SRT)
    else:
        env = {**session.env, **confined.sandbox.env}
        ran = shell([confined.srt, "--settings", str(settings), command], where, env, timeout)
    if ran.code is None:
        return VerifyEntry(command, Result.TIMED_OUT, f"stopped after {timeout / 60:g} minutes")
    if ran.code == 0:
        return VerifyEntry(command, Result.OK, "")
    if confined is not None and (refusal := refused_detail(ran.stderr)) is not None:
        return VerifyEntry(command, Result.SANDBOX_REFUSED, refusal)
    if ran.code == NOT_FOUND:
        path = session.env.get("PATH", "")
        if (program := missing(parts, where, path)) is not None:
            return VerifyEntry(command, Result.NOT_FOUND, f"{program} is not on the gate's PATH: {path}")
        return VerifyEntry(command, Result.NOT_FOUND, f"exit 127: {last_line(ran.stderr)}")
    return VerifyEntry(command, Result.FAILED, f"exit {ran.code}: {last_line(ran.stderr)}")


def check(
    commands: Sequence[str],
    checkout: Path,
    default: str,
    session: Headless,
    hook: Hook,
    git: Git,
    shell: Shell = run_shell,
    timeout: float = TIMEOUT,
    confined: Confined | None = None,
) -> list[VerifyEntry]:
    """Each command's entry, in the list's order, from one worktree at origin/<default>, which
    is gone when this returns or raises; with confined, each runs in the session's sandbox"""
    with worktree(checkout, default, git) as where, srt_settings(confined) as settings:
        allowlist = session.allowlist(where, checkout)
        return [
            judge(command, where, allowlist, session, hook, shell, timeout, confined, settings) for command in commands
        ]


def fingerprint(
    commands: Sequence[str],
    session: Headless,
    settings: Sequence[str | None],
    plugin: str,
    confined: Confined | None = None,
) -> str:
    """What a result holds for: the list, the session's tool flags, the settings files' text
    (None for a file that doesn't exist), the gate's PATH, the version of the plugin whose
    hook step 2 runs, and with the sandbox on, its rules and srt (S-087-16). A change to any of
    them checks again; without the sandbox the fingerprint is the one before spec 087"""
    inputs: dict[str, object] = {
        "commands": list(commands),
        "allowed": list(session.allowed),
        "disallowed": list(session.disallowed),
        "settings": list(settings),
        "path": session.env.get("PATH", ""),
        "plugin": plugin,
    }
    if confined is not None:
        inputs["sandbox"] = confined.key()
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def plugin_root(checkout: Path, run: Git, home: Path) -> tuple[Path, str]:
    """The folder and version of the shipmill@shipmill install a session in the checkout loads,
    whose delivery hook step 2 runs, as the hook self-test finds it (spec 026)"""
    common = run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], checkout)
    installs = listed_installs(run(LIST, checkout))
    install = effective(installs, session_project(checkout, common))
    if install is None:
        raise ShipmillError(f"no {PLUGIN} install applies to {checkout}, so no delivery hook can judge the commands")
    return install.files(home), str(install.version)


def _read(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.is_file() else None


def _settings_text(name: str, read: Callable[[], str | None]) -> str | None:
    """A settings file's text for the fingerprint; one that isn't UTF-8 is a shipmill error, as
    permissions makes it, so the tick reads `couldn't check` and still starts the session"""
    try:
        return read()
    except UnicodeDecodeError as exc:
        raise ShipmillError(f"{name} is not UTF-8 ({exc}), so its permissions can't be read") from None


def plan(
    commands: tuple[str, ...],
    checkout: Path,
    session: Headless,
    default: Callable[[], str],
    show: Callable[[str, str], str | None],
    plugin: Callable[[], tuple[Path, str]],
    git: Git,
    sandbox: Callable[[], Sandbox] | None = None,
) -> Planned:
    """The gate's check of the list: its fingerprint, read from the user's settings, the
    project's at origin/<default>, which the check's worktree holds, and the checkout's local
    ones; and the check, with the hook of the plugin install a session loads. sandbox, with
    `shipmill gate --sandbox` (spec 087), builds the session's sandbox, which step 3 runs in
    through srt as the gate's PATH finds it"""
    branch = default()
    project, local = SETTINGS
    user = session.home / ".claude" / "settings.json"
    texts = (
        _settings_text(str(user), lambda: _read(user)),
        _settings_text(f"origin/{branch}:{project}", lambda: show(f"origin/{branch}", project.as_posix())),
        _settings_text(str(checkout / local), lambda: _read(checkout / local)),
    )
    root, version = plugin()
    path = session.env.get("PATH", "")
    shell = shutil.which("sh", path=path) or "/bin/sh"
    confined = None if sandbox is None else Confined.of(sandbox(), path)
    found = fingerprint(commands, session, texts, version, confined)
    return Planned(
        found, lambda: check(commands, checkout, branch, session, DeliveryHook(root, shell), git, confined=confined)
    )
