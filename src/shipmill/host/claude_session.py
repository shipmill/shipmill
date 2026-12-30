"""Claude Code's sessions on this host: the ones it lists, and a start of one, interactive (`claude --bg`) or
headless (`claude -p`, detached from the tick, D-17). A headless one's `--settings` JSON is made here: what it
keeps of the person's settings file (spec 139), the gate's own keys, and the sandbox (spec 087). The command
and the process environment are `domain.gate.session_launch`'s. Lifted from `gate.py` (spec 173, slice 8)"""

import json
import os
import signal
import subprocess
import sys
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential import HEADLESS_ONLY, HEADLESS_ONLY_FIX, ApiKey, Token, session_env
from shipmill.domain.gate.session_launch import (
    HEADLESS_TOOLS,
    Session,
    background_command,
    gate_read,
    headless_command,
    headless_env,
    session_name,
)
from shipmill.domain.gate.watch_host import GATES
from shipmill.domain.gate.worktrees import tree_session
from shipmill.domain.grammar import ATTACH_HINT
from shipmill.domain.items.origin import GATE_ENV, SESSION_ENV
from shipmill.host.sandbox import Sandbox, deny_file
from shipmill.policy.roles import GATE_MAINTAINER

USER_SETTINGS = Path(".claude") / "settings.json"  # under the gate process's home
PLUGIN_ENTRY = "shipmill@shipmill"  # the one enabledPlugins entry carried (D-50)
# #2702: --setting-sources alone doesn't keep these out. A gate's workspace is under the home, so
# Claude Code's walk up the parent folders loads the home's CLAUDE.md files as the project's, and
# auto-memory has its own switch; every headless session's --settings sets both
HOME_INSTRUCTIONS = (".claude/**", "CLAUDE*.md")  # under the home, in claudeMdExcludes

Runner = Callable[[list[str], Path], str]  # (command, cwd) -> its stdout
EnvRunner = Callable[[list[str], Path, Mapping[str, str]], str]  # (command, cwd, env) -> its stdout
Spawner = Callable[[list[str], Path, Path, Mapping[str, str]], int]  # (command, cwd, log, env) -> its pid


def unloaded(home: Path | None) -> dict[str, object]:
    """The --settings keys that keep the user's own CLAUDE.md files and auto-memory out of a
    headless session (spec 139, #2702); the repo's own CLAUDE.md still loads"""
    keys: dict[str, object] = {"autoMemoryEnabled": False}
    if home is not None:
        keys["claudeMdExcludes"] = [str(home / pattern) for pattern in HOME_INSTRUCTIONS]
    return keys


def checkout_reads(workspace: Path, home: Path | None) -> tuple[str, ...]:
    """#2221: the allow rules a headless session started in workspace gains for its gate's own
    checkout, the folder it runs in or whose spec 116 worktree (`.claude/worktrees/gate-<id>`) it
    runs in, when that checkout is where shipmill-setup puts it, `<home>/<GATES>/<owner>/<name>`:
    one read-only rule naming that owner/name. None for any other folder, or with no home"""
    if home is None:
        return ()
    root = workspace.absolute()
    if tree_session(root) is not None:
        root = root.parent.parent.parent
    try:
        under = root.relative_to(home.absolute() / GATES)
    except ValueError:
        return ()
    if len(under.parts) != 2:
        return ()
    rule = gate_read(*under.parts)
    return () if rule is None else (rule,)


@dataclass(frozen=True, slots=True)
class UserCarried:
    """S-139-2, S-139-3: what a headless session keeps of the user's settings file. settings holds
    hooks as they are, model, and the shipmill@shipmill entry of enabledPlugins; deny, the
    permissions.deny rules as they are; env, the user's env, which goes into the session's process
    environment and never into an argument (D-176), and which the gate's own keys override"""

    settings: Mapping[str, object]
    deny: tuple[str, ...]
    env: Mapping[str, str]

    @classmethod
    def read(cls, home: Path | None) -> UserCarried:
        """home's ~/.claude/settings.json; nothing with home None or without the file (S-139-4).
        A file that can't be read or isn't a JSON object, or a carried key of the wrong type, exits
        2 naming both, and no session starts"""
        path = None if home is None else home / USER_SETTINGS
        if path is None or not path.is_file():
            return cls({}, (), {})
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ShipmillError(f"{path} can't be read ({exc}); no headless session starts") from None
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ShipmillError(f"{path} is not JSON ({exc}); no headless session starts") from None
        if not isinstance(data, dict):
            raise ShipmillError(f"{path} is not a JSON object; no headless session starts")

        def wrong(key: str, kind: str) -> ShipmillError:
            return ShipmillError(f"{path}: {key} is not {kind}; no headless session starts")

        settings: dict[str, object] = {}
        hooks = data.get("hooks", {})
        if not isinstance(hooks, dict):
            raise wrong("hooks", "an object")
        if hooks:
            settings["hooks"] = hooks
        model = data.get("model")
        if model is not None and not isinstance(model, str):
            raise wrong("model", "a string")
        if model is not None:
            settings["model"] = model
        plugins = data.get("enabledPlugins", {})
        if not isinstance(plugins, dict):
            raise wrong("enabledPlugins", "an object")
        if PLUGIN_ENTRY in plugins:
            settings["enabledPlugins"] = {PLUGIN_ENTRY: plugins[PLUGIN_ENTRY]}
        perms = data.get("permissions", {})
        if not isinstance(perms, dict):
            raise wrong("permissions", "an object")
        deny = perms.get("deny", [])
        if not isinstance(deny, list) or not all(isinstance(rule, str) for rule in deny):
            raise wrong("permissions.deny", "a list of strings")
        env = data.get("env", {})
        if not isinstance(env, dict) or not all(isinstance(v, str) for v in env.values()):
            raise wrong("env", "an object of strings")
        return cls(settings, tuple(deny), env)

    def into(self, settings: Mapping[str, object]) -> dict[str, object]:
        """settings, the gate's --settings JSON, with these keys beside it and the user's deny
        rules before any it holds (a sandbox's); settings' own keys win"""
        merged: dict[str, object] = {**self.settings, **settings}
        if not self.deny:
            return merged
        found = settings.get("permissions", {})
        if not isinstance(found, dict):
            raise ShipmillError(f"the session's settings hold permissions as {type(found).__name__}, not an object")
        held = found.get("deny", [])
        if not isinstance(held, list):
            raise ShipmillError(f"the session's settings hold permissions.deny as {held!r}, not a list")
        return {**merged, "permissions": {**found, "deny": [*self.deny, *held]}}


def parse_sessions(text: str, repo: str) -> list[Session]:
    """This repo's gate sessions from `claude agents --json`"""
    try:
        rows = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ShipmillError(f"claude agents --json printed no JSON: {exc}") from None
    if not isinstance(rows, list):
        raise ShipmillError("claude agents --json: expected a JSON array")
    prefix = session_name(repo)
    sessions = []
    for row in rows:
        name = str(row.get("name") or "")
        if row.get("kind") == "background" and (name == prefix or name.startswith(prefix + " ")):
            sessions.append(Session(str(row["id"]), name, row.get("status"), row.get("state")))
    return sessions


def parse_launched(text: str) -> str:
    """The session id `claude --bg` prints, in its `claude attach <id>` hint"""
    found = ATTACH_HINT.search(text)
    if found is None:
        raise ShipmillError(f"claude --bg printed no session id: {text.strip()[:300]}")
    return found.group(1)


class Claude(Protocol):
    @property
    def args(self) -> tuple[str, ...]:
        """The --claude-arg flags every launched session gets"""
        ...

    def sessions(self, workspace: Path, repo: str) -> list[Session]: ...
    def launch(
        self,
        workspace: Path,
        name: str,
        text: str,
        env: Mapping[str, str] | None = None,
        token: Token | None = None,
    ) -> str:
        """Start a background session; env, when given, is its `--settings` env (spec 004);
        token, when given, goes into the process env of `claude --bg` only (spec 035)"""
        ...

    def start(
        self,
        workspace: Path,
        name: str,
        text: str,
        session: uuid.UUID,
        log: Path,
        env: Mapping[str, str] | None = None,
        token: Token | None = None,
        *,
        maintainer: str,
        sandbox: Sandbox | None = None,
    ) -> int:
        """Start a headless `claude -p` session detached from the tick (D-17); its pid.
        maintainer is the login the headless paragraph names (spec 062); sandbox, when given,
        what its one `--settings` JSON and its allowlist gain (spec 087)"""
        ...

    def stop(self, session: str) -> None: ...


def run_command(cmd: list[str], cwd: Path, env: Mapping[str, str] | None = None, timeout: float | None = None) -> str:
    """Run cmd, no gh, in the gate's own environment, or in env when given (an interactive launch with a
    token, spec 035); its stdout, or ShipmillError naming the first words, also when it runs past
    timeout seconds (None waits for it)"""
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
            env=None if env is None else dict(env),
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise ShipmillError(f"{' '.join(cmd[:3])} didn't answer in {timeout:g} s") from None
    if proc.returncode != 0:
        raise ShipmillError(f"{' '.join(cmd[:3])} failed: {(proc.stderr or proc.stdout).strip()[:500]}")
    return proc.stdout


if sys.platform == "win32":

    def _hold(log: IO[bytes]) -> None:
        """The gate runs on macOS and Linux"""

else:
    import fcntl

    def _hold(log: IO[bytes]) -> None:
        """Shared, so only a probe, which asks for the whole lock for an instant, ever waits on another"""
        fcntl.flock(log.fileno(), fcntl.LOCK_SH)


def spawn_detached(cmd: list[str], cwd: Path, log: Path, env: Mapping[str, str]) -> int:
    """Start cmd with env in a new process session, stdin from /dev/null and its output
    appended to log, and return without waiting for it (D-17): the tick that starts it exits,
    it goes on. The log is locked first, and cmd inherits the locked file as its output, so the lock
    tells that it runs even when the tick dies before it records the pid (#3809,
    `store.session_log.SessionLog.held`)"""
    log.parent.mkdir(parents=True, exist_ok=True)
    try:
        with log.open("ab") as out:
            _hold(out)
            proc = subprocess.Popen(
                cmd,
                cwd=cwd,
                env=dict(env),
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
    except OSError as exc:
        raise ShipmillError(f"{' '.join(cmd[:2])} could not start: {exc}") from None
    return proc.pid


def stop_group(pid: int) -> bool:
    """SIGTERM to the process group pid leads: a headless session's own, as spawn_detached
    starts it in a new session (spec 048, STALLED); False when no such group is left"""
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        return False
    except PermissionError as exc:
        raise ShipmillError(f"the gate can't stop process group {pid} ({exc}); fix: kill -TERM -{pid}") from None
    return True


class ClaudeCli:
    def __init__(
        self,
        args: Sequence[str] = (),
        run: Runner = run_command,
        spawn: Spawner = spawn_detached,
        environ: Mapping[str, str] = os.environ,
        run_in: EnvRunner = run_command,
        home: Path | None = None,
    ) -> None:
        self.args = tuple(args)  # extra flags for the launched session, such as --permission-mode
        self._home = home  # whose ~/.claude/settings.json a headless session carries from (spec 139)
        self._run = run  # the gate's own env: `claude agents`, `claude stop`, a launch without a token
        self._spawn = spawn
        self._environ = environ  # the gate's own env, which a headless session inherits
        self._run_in = run_in  # an interactive launch with a token, in the env session_env gives it

    def sessions(self, workspace: Path, repo: str) -> list[Session]:
        return parse_sessions(self._run(["claude", "agents", "--json", "--cwd", str(workspace)], workspace), repo)

    def launch(
        self,
        workspace: Path,
        name: str,
        text: str,
        env: Mapping[str, str] | None = None,
        token: Token | None = None,
    ) -> str:
        """`claude --bg`; with env, `--settings` follows the name. The settings JSON is a
        process argument `ps` shows, so env never holds a token (spec 004); a token goes into
        the process env of this one command (spec 035); a key file never does (S-100-8)"""
        if isinstance(token, ApiKey):
            raise ShipmillError(f"{HEADLESS_ONLY}; no session starts", HEADLESS_ONLY_FIX)
        settings = None if env is None else json.dumps({"env": dict(env)})
        cmd = background_command(name, settings, self.args, text)
        if token is None:
            return parse_launched(self._run(cmd, workspace))
        return parse_launched(self._run_in(cmd, workspace, session_env(self._environ, token)))

    def start(
        self,
        workspace: Path,
        name: str,
        text: str,
        session: uuid.UUID,
        log: Path,
        env: Mapping[str, str] | None = None,
        token: Token | None = None,
        *,
        maintainer: str,
        sandbox: Sandbox | None = None,
    ) -> int:
        """`headless_command`, detached. With sandbox (spec 087), the same one `--settings` JSON
        carries its sandbox and permissions and its env gains the uv cache and gh config
        folders, and the allowlist's Edit and Write are narrowed to the write scope; nothing is
        written to a settings file. A token or a key file (specs 035, 100) goes into the
        process env alone, never an argument; its file's path, never its value, is denied to
        the session, sandboxed or not, after every read entry and grant, wherever it lives
        (S-087-3, S-100-20)"""
        # every headless session's hooks read it as a gate session: its uv run starts only
        # Python and the project's tools (D-82), and its Stop hook reads whom its final message
        # may not ask without a request on GitHub (spec 062)
        # and shipmill gh writes the pull requests it opens as this session's, by its id (S-119-3)
        gate_env = {GATE_ENV: "1", GATE_MAINTAINER: maintainer, SESSION_ENV: str(session)}
        allowed = HEADLESS_TOOLS
        user = UserCarried.read(self._home)
        carried: dict[str, object]
        if sandbox is None:
            carried = {"env": {**(env or {}), **gate_env}}
        else:
            carried = {"env": {**(env or {}), **sandbox.env, **gate_env}, **sandbox.settings}
            allowed = sandbox.tools(HEADLESS_TOOLS)
        # #2221: the fixed part, then the read of this gate's own checkout alone (D-14)
        allowed = " ".join((allowed, *checkout_reads(workspace, self._home)))
        carried = user.into({**unloaded(self._home), **carried})
        if token is not None:
            # the path as named, which a launchd job keeps a link (#2560), then the file it
            # resolves to, last, so neither name reads the token or key, even one outside
            # ~/.config/shipmill (S-087-3, S-100-20, #2572)
            for path in dict.fromkeys((token.path, token.path.resolve())):
                carried = deny_file(carried, path)
        cmd = headless_command(session, name, allowed, json.dumps(carried), self.args, text)
        # the user's env under the token's keys, and under the --settings env, which Claude Code
        # applies over its process environment: the gate's own keys win (D-176)
        process = headless_env(session_env({**self._environ, **user.env}, token))
        return self._spawn(cmd, workspace, log, process)

    def stop(self, session: str) -> None:
        self._run(["claude", "stop", session], Path.cwd())
