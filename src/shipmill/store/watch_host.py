"""Spec 169 slice 19 (S-169-30): what the watch reads of this host: the gate's launchd jobs and log, the
hands and the last launch its state folder keeps, the pauses its gates share and the credential they are
named by, the person's shipmill on PATH, and the user skills. Lifted from `state/watch.py`, which imports
each name back; `domain.gate.watch_host`, `domain.gate.watch_waits` and `domain.gate.watch_plugin` make the rows.
"""

import hashlib
import json
import os
import plistlib
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from xml.parsers.expat import ExpatError

from shipmill.domain.gate.gate_records import Hand
from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_host import GATE_PREFIX, checkout_missing_row, gate_job, gate_label
from shipmill.domain.gate.watch_plugin import PathCli, shown_answer, skill_shadowed_row
from shipmill.domain.gate.watch_release import PLUGIN
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.gate.watch_waits import LOGIN_CREDENTIAL, Pause, credential_pause, host_pause
from shipmill.domain.grammar import CLI_VERSION, UV_CACHE_ENVS
from shipmill.store.gate_records import hand_of

LAUNCH_AGENTS = Path("Library") / "LaunchAgents"  # the gate jobs' folder, under the home folder


def gate_plist(repo: str, home: Path) -> dict[str, object] | None:
    """The gate's launchd job for the repo, on a Mac, under home's LaunchAgents; None
    without one"""
    path = home / LAUNCH_AGENTS / f"{gate_label(repo)}.plist"
    if sys.platform != "darwin" or not path.is_file():
        return None
    with path.open("rb") as handle:
        found = plistlib.load(handle)
    if not isinstance(found, dict):
        raise WatchRefused(f"{path} is not a launchd job")
    return found


def launchctl_print(label: str) -> str | None:
    """`launchctl print` of the job in this user's GUI domain; None when it isn't loaded"""
    proc = subprocess.run(
        ["launchctl", "print", f"gui/{os.getuid()}/{label}"], capture_output=True, text=True, check=False
    )
    return proc.stdout if proc.returncode == 0 else None


def gate_log(plist: Mapping[str, object]) -> tuple[str | None, str | None]:
    """The gate's log, its text and its path: a job without a StandardOutPath names none, and one that
    hasn't been written has no text"""
    path = plist.get("StandardOutPath")
    if not isinstance(path, str):
        return None, None
    return Path(path).read_text(errors="replace") if Path(path).is_file() else None, path


def loaded_plist(path: Path) -> object:
    """A plist's content; a file that isn't one is refused"""
    with path.open("rb") as handle:
        try:
            return plistlib.load(handle)
        except (ValueError, ExpatError) as exc:  # InvalidFileException is a ValueError
            raise WatchRefused(f"{path} is not a plist: {exc}") from None


def checkout_missing_rows(
    agents: Path,
    platform: str,
    uid: int,
    printed: Callable[[str], str | None],
    cli: Callable[[], Sequence[str]],
) -> list[WatchRow]:
    """#1155: on a Mac, GATE_CHECKOUT_MISSING (checkout_missing_row) for each gate job on the host, this
    repo's or another's, whose WorkingDirectory is not a folder. agents is the LaunchAgents
    folder, printed `launchctl print` of a label, read for those jobs alone. Only
    dev.shipmill.gate.*.plist is read"""
    if platform != "darwin":
        return []
    rows = []
    for path in sorted(agents.glob(f"{GATE_PREFIX}*.plist")):
        job = gate_job(path, loaded_plist(path))
        folder = job[1].get("WorkingDirectory")
        if not isinstance(folder, str) or not folder:
            raise WatchRefused(f"{path} has no WorkingDirectory")
        if Path(folder).is_dir():
            continue
        rows.append(checkout_missing_row(path, job, uid, printed(path.stem), lambda p: (p / ".git").exists(), cli))
    return rows


def gate_environ(plist: Mapping[str, object] | None, environ: Mapping[str, str]) -> dict[str, str]:
    """The environment the gate's tick reads XDG_STATE_HOME from: its launchd job's
    EnvironmentVariables, since launchd hands a job none of a shell's, else this process's,
    for a gate run by hand"""
    if plist is None:
        return dict(environ)
    found = plist.get("EnvironmentVariables", {})
    if not isinstance(found, dict):
        raise WatchRefused(f"the gate job {plist.get('Label')}: EnvironmentVariables must be a dict")
    return {str(k): str(v) for k, v in found.items()}


# -- the gate's state folder ------------------------------------------------------------------


def json_of(path: Path) -> object:
    """A file's JSON; anything else is refused, naming its path"""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise WatchRefused(f"{path}: not JSON: {exc}") from None


def hands_of(path: Path) -> dict[str, Hand]:
    """handed.json's hands by key, each read as the gate reads it (store.gate_records.hand_of); {}
    without the file. A file that isn't the JSON object of hands the gate writes is refused, naming
    its path and the hand"""
    if not path.is_file():
        return {}
    data = json_of(path)
    if not isinstance(data, dict):
        raise WatchRefused(f"{path}: expected a JSON object of hands, as shipmill gate writes it")
    found = {}
    for key, entry in data.items():
        try:
            found[key] = hand_of(key, entry)
        except ValueError as exc:
            said = str(exc)
            raise WatchRefused(f"{path}: {said if said.startswith(key) else f'{key}: {said}'}") from None
    return found


def launch_record(record: Path) -> dict[str, object]:
    """gate.json's last launch, {} without the file; one that isn't a JSON object is refused"""
    if not record.is_file():
        return {}
    loaded = json_of(record)
    if not isinstance(loaded, dict):  # shipmill's gate.load_launch refuses it too
        raise WatchRefused(f"{record}: expected a JSON object, as shipmill gate writes it")
    return loaded


# -- the pauses and the credential -----------------------------------------------------------


# spec 089: the credentials' pauses every gate on the host shares, shipmill's claude_pause
PAUSES = Path("shipmill") / "claude"  # under $XDG_STATE_HOME, ~/.local/state without it
HOST_PAUSES = Path("shipmill") / "host"  # shipmill's host_pause.host_dir, under $XDG_STATE_HOME
TOKEN_DEFAULT = Path(".config") / "shipmill" / "claude-token"  # shipmill's claude_token.DEFAULT, under home
TOKEN_PREFIX = "sk-ant-oat"  # shipmill's claude_token.PREFIX
KEY_PREFIX = "sk-ant-api"  # shipmill's claude_token.API_KEY (spec 100)
KEY_FLAG = "--anthropic-api-key"  # shipmill's claude_token.KEY_FLAG


def pauses_folder(environ: Mapping[str, str], home: Path) -> Path:
    """shipmill's claude_pause.pauses_dir: $XDG_STATE_HOME/shipmill/claude, ~/.local/state when
    unset or empty; a relative one is refused"""
    base = environ.get("XDG_STATE_HOME", "")
    folder = Path(base) if base else home / ".local" / "state"
    if not folder.is_absolute():
        raise WatchRefused(f"XDG_STATE_HOME must be an absolute path, got {base!r}")
    return folder / PAUSES


def key_file(args: list[str]) -> Path | None:
    """Spec 100: the API key file the gate's sessions use, its job's --anthropic-api-key; None
    without the flag, as it has no default"""
    if KEY_FLAG not in args[:-1]:
        return None
    return Path(args[args.index(KEY_FLAG) + 1]).expanduser()


def token_file(args: list[str], home: Path) -> Path:
    """The token file the gate's sessions use: its job's --claude-token, else the default"""
    if token_named(args):
        return Path(args[args.index("--claude-token") + 1]).expanduser()
    return home / TOKEN_DEFAULT


def token_named(args: list[str]) -> bool:
    """Whether the job's --claude-token names the file, so a missing one is refused, not the login"""
    return "--claude-token" in args[:-1]


def token_refused(content: bytes, prefix: str = TOKEN_PREFIX) -> bool:
    """Whether shipmill's claude_token.checked refuses the content, or with KEY_PREFIX its
    read_key; nothing of it is shown"""
    if not content.strip() or any(b > 0x7E or (b < 0x20 and b not in b"\t\n\r") for b in content):
        return True
    text = content.decode("ascii")
    value = text[:-1] if text.endswith("\n") else text
    lines = [line for line in text.splitlines() if line.strip()]
    return len(lines) > 1 or any(c.isspace() for c in value) or not value.startswith(prefix)


def credential_name(token: Path, named: bool = False, key: bool = False) -> str | None:
    """shipmill's claude_pause.credential_id: 16 hex digits of the SHA-256 of the token file's
    content, or of the API key file's when key (spec 100, S-100-14), or login without the
    default token file; the file is read only to hash it, never shown.
    None for a file the gate refuses as claude_token.read_token or read_key does (a named one
    missing, not a regular file, another user's, group or others' to read, unreadable, or not a
    token or key): the gate stops at CLAUDE_AUTH and reads no pause"""
    try:
        found = token.stat()
    except FileNotFoundError:
        return None if named or key else LOGIN_CREDENTIAL
    except OSError:
        return None
    if not stat.S_ISREG(found.st_mode) or found.st_uid != os.getuid() or found.st_mode & 0o077:
        return None
    try:
        content = token.read_bytes()
    except OSError:
        return None
    refused = token_refused(content, KEY_PREFIX if key else TOKEN_PREFIX)
    return None if refused else hashlib.sha256(content).hexdigest()[:16]


def pause_record(path: Path) -> Pause | None:
    """A credential's pause (credential_pause); None without the file"""
    return credential_pause(path, json_of(path)) if path.is_file() else None


def host_pauses(folder: Path) -> list[Pause]:
    """The host's pauses (host_pause), lifted ones too: github_limit's by bucket, then the disk's"""
    limits = folder / "github_limit"
    paths = [("github_limit", p) for p in sorted(limits.glob("*.json"))] if limits.is_dir() else []
    return [host_pause(p, json_of(p), cause) for cause, p in [*paths, ("disk", folder / "disk.json")] if p.is_file()]


# -- shipmill on PATH and the user skills ----------------------------------------------------


VERSION_TIMEOUT = 10.0  # seconds a shipmill on PATH has to answer --version


class NoAnswer(Exception):
    """A shipmill on PATH that never answered --version: it timed out or couldn't start. A row,
    never a stop: the gate reads this script every tick, and no plugin check holds a session (D-164)"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def own_environments(prefix: str = sys.prefix, script: Path = Path(__file__)) -> tuple[Path, ...]:
    """The environment running the check: the interpreter's, and the virtual environment that
    holds this script, when one does (the one `uvx shipmill==<version> status` puts first on
    PATH for its own run, #236)"""
    found = [Path(prefix).resolve()]
    held = next((p for p in script.resolve().parents if (p / "pyvenv.cfg").is_file()), None)
    if held is not None and held not in found:
        found.append(held)
    return tuple(found)


def uvx_environment(program: Path) -> bool:
    """Whether a resolved program lives in an environment uv's cache made for one uvx run
    (<cache>/archive-v0/<id>/, the folder holding pyvenv.cfg): another run's, such as the gate's
    `uvx shipmill@latest`, whose bin its sessions inherit first on PATH, never a person's
    install; a `uv tool install` lives in uv's tools folder instead"""
    held = next((p for p in program.parents if (p / "pyvenv.cfg").is_file()), None)
    return held is not None and UV_CACHE_ENVS.fullmatch(held.parent.name) is not None


def path_shipmill(path: str, environments: Sequence[Path]) -> Path | None:
    """The first `shipmill` on path outside the environments: a folder whose `shipmill`
    resolves into one of them is skipped, as shipmill's cli_command() skips it (#236), and so is
    one in an environment of uv's cache, a uvx run's own. An empty or relative entry names the
    working folder, a checkout that may be a pull request's, so it is never searched"""
    for folder in path.split(os.pathsep):
        if not folder or not os.path.isabs(folder):
            continue
        found = shutil.which("shipmill", path=folder)
        if found is None:
            continue
        resolved = Path(found).resolve()
        if any(resolved == env or env in resolved.parents for env in environments) or uvx_environment(resolved):
            continue
        return Path(found)
    return None


def answer_version(program: Path, path: str, timeout: float = VERSION_TIMEOUT) -> subprocess.CompletedProcess[str]:
    """`<program> --version`, given path as its PATH and HOME only, never the watch's tokens, and timeout
    seconds; one that doesn't answer in time or can't start raises NoAnswer with the reason"""
    env = {"PATH": path, "HOME": str(Path.home())}
    try:
        return subprocess.run(
            [str(program), "--version"],
            capture_output=True,
            text=True,
            errors="replace",  # an arbitrary program's bytes: never a decode error (#628)
            check=False,
            env=env,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        raise NoAnswer(f"timed out after {timeout:g} s") from None
    except OSError as exc:
        raise NoAnswer(f"can't start: {exc.strerror or exc}") from None


def path_cli(
    path: str, environments: Sequence[Path], execute: Callable[[Path], subprocess.CompletedProcess[str]]
) -> PathCli | None:
    """The person's shipmill (S-031-26): the first on path outside environments, the
    ones running the check, with the version its --version printed; None without one. A
    non-zero exit predates --version (S-031-27), one that never answers is silent, and an exit 0
    that isn't `shipmill X.Y.Z` keeps its answer: all rows, never a stop, since the gate reads
    this script every tick (#628)"""
    program = path_shipmill(path, environments)
    if program is None:
        return None
    try:
        proc = execute(program)
    except NoAnswer as silent:
        return PathCli(program, None, silent.reason)
    if proc.returncode != 0:
        return PathCli(program, None)
    found = CLI_VERSION.fullmatch(proc.stdout.strip())
    if found is None:
        return PathCli(program, None, answer=shown_answer(proc.stdout))
    return PathCli(program, found.group(1))


# the home folder's user skills: one named like a shipmill skill answers a prompt's /<name>
# in place of the plugin's /shipmill:<name> (#236)
USER_SKILLS = (Path(".claude/skills"), Path(".agents/skills"))
PLUGIN_CACHE = Path(".claude/plugins/cache") / PLUGIN.partition("@")[2]  # the plugin's own copies, by version


def skill_names(skills: Path) -> list[str]:
    """shipmill's skills: the folders of skills that hold a SKILL.md"""
    return sorted(path.parent.name for path in skills.glob("*/SKILL.md"))


def shadow_rows(home: Path, names: list[str]) -> list[WatchRow]:
    """The links and copies of shipmill's skills, named in names, in the home folder's user
    skills (~/.claude/skills, ~/.agents/skills): a prompt's /<name> loads one of them in place
    of the plugin's (#236). A link into the plugin's cache is the plugin's own. A person's fix
    in their home folder, never an agent's. Only a folder with a SKILL.md loads as a skill, so
    a broken link or a plain file of that name shadows nothing"""
    cache = (home / PLUGIN_CACHE).resolve()
    rows = []
    for folder in USER_SKILLS:
        for name in names:
            path = home / folder / name
            if not (path / "SKILL.md").is_file():
                continue
            target = path.resolve()
            if target == cache or cache in target.parents:
                continue
            rows.append(skill_shadowed_row(name, path, target if path.is_symlink() else None))
    return rows
