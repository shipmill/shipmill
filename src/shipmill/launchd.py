"""A launchd job that runs `shipmill gate` for one repo on a Mac: the host side of the
gate. The repo side, what the session does, is the config's [agents] section.

launchd starts jobs with a minimal PATH, so the job carries one built from where claude,
gh, git, and uvx live now, skipping folders under the temp directory: a terminal app's
shims there (cmux puts claude in one) vanish when the app restarts."""

import os
import plistlib
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from xml.parsers.expat import ExpatError

from shipmill import cli_command
from shipmill.claude_token import KEY_FLAG
from shipmill.errors import ReleaseError
from shipmill.plugin import GateCli
from shipmill.version import Version

TOOLS = ("claude", "gh", "git", "uvx")
BASE_PATH = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")
# where the job's uvx gets shipmill: the latest release on PyPI, which uvx looks up on each run
# (spec 031); a job written before it runs the floating major tag, which can lag a release
DEFAULT_TOOL = "shipmill@latest"
OLD_TOOL = "git+https://github.com/shipmill/shipmill@v0"
FLOATING = (OLD_TOOL, "git+https://github.com/romamo/shipmill@v0")  # the @v0 sources, the pre-org URL too
UPGRADE = "uv tool upgrade shipmill"  # the fix for a lagging `uv tool install shipmill`
DEFAULT_EVERY = 15  # least minutes between two change checks, `shipmill launchd --every`'s default (spec 103)
DEFAULT_CHECK_EVERY = 5  # minutes between runs, the pre-check's, `shipmill launchd --check-every`'s default
EVERY_MIN, EVERY_MAX = 5, 24 * 60  # --every's range, the gate's and the job's
EVERY_FLAG = "--every"
# #848: the first tick after a FileVault login runs before DNS is back; uv's default 3 HTTP
# retries give up in about 7 s, 8 back off for about a minute
UV_HTTP_RETRIES = "8"
_TEMP_ROOTS = ("/tmp/", "/private/tmp/", "/var/folders/", "/private/var/folders/")
LABEL_PREFIX = "dev.shipmill.gate."  # each gate job's label, and its plist's name, begins with it
OPTIONS = ("--repo", "--from")  # the job's options before the gate whose value could read "gate"
SANDBOX_FLAG = "--sandbox"  # the gate's headless sessions run in Claude Code's sandbox (spec 087)


@dataclass(frozen=True, slots=True)
class Job:
    label: str
    plist: Path
    log: Path
    document: bytes


def label(repo: str) -> str:
    owner, _, name = repo.partition("/")
    if not owner or not name or "/" in name:
        raise ReleaseError(f"repo must be owner/name, got {repo!r}")
    return LABEL_PREFIX + re.sub(r"[^a-z0-9.-]", "-", f"{owner}.{name}".lower())


def is_temporary(folder: str) -> bool:
    resolved = os.path.realpath(folder) + "/"
    temp = os.path.realpath(tempfile.gettempdir()) + "/"
    return resolved.startswith((temp, *_TEMP_ROOTS)) or folder.startswith(_TEMP_ROOTS)


def find_tool(name: str, path: str, skip: Callable[[str], bool] = is_temporary) -> Path:
    """The first executable `name` on `path` outside the folders `skip` rejects"""
    for folder in path.split(os.pathsep):
        candidate = Path(folder) / name
        if folder and not skip(folder) and candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    raise ReleaseError(f"{name} is not on PATH outside temporary folders; install it, then run this again")


def job_path(tools: Sequence[Path]) -> str:
    folders: list[str] = []
    for folder in [str(t.parent) for t in tools] + list(BASE_PATH):
        if folder not in folders:
            folders.append(folder)
    return os.pathsep.join(folders)


def check_every(every: int, check: int) -> None:
    """S-103-9: --every within 5..1440 minutes, and --check-every within 1..--every"""
    if not EVERY_MIN <= every <= EVERY_MAX:
        raise ReleaseError(f"--every must be {EVERY_MIN}..{EVERY_MAX} minutes, got {every}")
    if not 1 <= check <= every:
        raise ReleaseError(f"--check-every must be 1..{every} minutes (--every), got {check}")


def build(
    repo: str,
    checkout: Path,
    every_minutes: int,
    tool: str,
    claude_args: Sequence[str],
    home: Path,
    path: str,
    skip: Callable[[str], bool] = is_temporary,
    app_key: Path | None = None,
    claude_token: Path | None = None,
    sandbox: bool = False,
    check_minutes: int = DEFAULT_CHECK_EVERY,
    anthropic_api_key: Path | None = None,
) -> Job:
    """The job's plist; app_key, the App's private key, and claude_token, the Claude token
    file's path (spec 035), or anthropic_api_key, the Console API key file's path (S-100-9), go
    into the gate's arguments. Never the token or the key itself: the gate reads the file on
    each tick, and the plist has no CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY. sandbox puts
    --sandbox after --refresh (spec 087); without it the arguments are as before. Spec 103:
    the job runs every check_minutes, its StartInterval, the pre-check's interval, and passes
    --every every_minutes to the gate, the least time between two change checks"""
    check_every(every_minutes, check_minutes)
    found = [find_tool(t, path, skip) for t in TOOLS]
    name = label(repo)
    log = home / "Library" / "Logs" / "shipmill" / f"{name}.log"
    args = [str(found[TOOLS.index("uvx")]), "--from", tool, "shipmill", "--repo", str(checkout), "gate", repo]
    args += ["--refresh"]
    if sandbox:
        args += [SANDBOX_FLAG]
    args += [EVERY_FLAG, str(every_minutes)]
    if app_key is not None:
        args += ["--app-key", str(app_key)]
    if claude_token is not None:
        args += ["--claude-token", str(claude_token)]
    if anthropic_api_key is not None:
        args += [KEY_FLAG, str(anthropic_api_key)]
    # --claude-arg=<flag>: argparse reads a separate value that starts with a dash as an option
    # and refuses it, so `--claude-arg --allowedTools` would fail every tick
    args += [f"--claude-arg={extra}" for extra in claude_args]
    document = plistlib.dumps(
        {
            "Label": name,
            "ProgramArguments": args,
            "WorkingDirectory": str(checkout),
            "StartInterval": check_minutes * 60,
            "RunAtLoad": True,
            "AbandonProcessGroup": True,  # a headless session outlives the tick that started it (D-17)
            "EnvironmentVariables": {"PATH": job_path(found), "UV_HTTP_RETRIES": UV_HTTP_RETRIES},
            "StandardOutPath": str(log),
            "StandardErrorPath": str(log),
        }
    )
    return Job(name, home / "Library" / "LaunchAgents" / f"{name}.plist", log, document)


def _launchctl(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(["launchctl", *args], capture_output=True, text=True, check=False)
    if check and proc.returncode != 0:
        raise ReleaseError(f"launchctl {' '.join(args)} failed: {(proc.stderr or proc.stdout).strip()}")
    return proc


def _require_mac() -> None:
    if sys.platform != "darwin":
        raise ReleaseError(f"launchd runs on macOS; on Linux, run `{cli_command()} gate` from a systemd timer or cron")


def install(job: Job) -> None:
    """Write the job and (re)load it, so it runs once now and then every interval"""
    _require_mac()
    domain = f"gui/{os.getuid()}"
    if _launchctl("print", f"{domain}/{job.label}", check=False).returncode == 0:
        _launchctl("bootout", f"{domain}/{job.label}")
    job.plist.parent.mkdir(parents=True, exist_ok=True)
    job.log.parent.mkdir(parents=True, exist_ok=True)
    job.plist.write_bytes(job.document)
    _launchctl("bootstrap", domain, str(job.plist))


def loaded(repo: str) -> bool:
    """Whether the repo's gate job is loaded in this user's launchd domain, as `launchctl print`
    finds it; history --chart reads a gate whose job isn't as stopped (S-115-7)"""
    _require_mac()
    return _launchctl("print", f"gui/{os.getuid()}/{label(repo)}", check=False).returncode == 0


def remove(repo: str, home: Path) -> Path | None:
    """Unload and delete the repo's job; the plist path, or None when there was none"""
    _require_mac()
    name = label(repo)
    plist = home / "Library" / "LaunchAgents" / f"{name}.plist"
    domain = f"gui/{os.getuid()}"
    if _launchctl("print", f"{domain}/{name}", check=False).returncode == 0:
        _launchctl("bootout", f"{domain}/{name}")
    if not plist.is_file():
        return None
    plist.unlink()
    return plist


def read_job(repo: str, home: Path) -> dict[str, object] | None:
    """The repo's job as its plist holds it; None without one"""
    plist = home / "Library" / "LaunchAgents" / f"{label(repo)}.plist"
    if not plist.is_file():
        return None
    return _load(plist)


def _load(plist: Path) -> dict[str, object]:
    with plist.open("rb") as handle:
        try:
            found = plistlib.load(handle)
        except (ValueError, ExpatError) as exc:  # InvalidFileException is a ValueError
            raise ReleaseError(f"{plist} is not a plist: {exc}") from None
    if not isinstance(found, dict):
        raise ReleaseError(f"{plist} is not a launchd job")
    return found


def gate_repos(home: Path) -> tuple[str, ...]:
    """The repos of this host's gate jobs, the plists `shipmill launchd` writes and `shipmill
    factory` reads (spec 047), by plist name: each job's repo is the owner/name after `gate` in
    its arguments, and its label must be that repo's. A job that names none, or another repo's,
    is refused, since a repo left out would read as relying on nothing"""
    folder = home / "Library" / "LaunchAgents"
    repos = []
    for plist in sorted(folder.glob(f"{LABEL_PREFIX}*.plist")):
        args = job_arguments(_load(plist))
        named = [args[i + 1] for i in range(1, len(args) - 1) if args[i] == "gate" and args[i - 1] not in OPTIONS]
        if len(named) != 1:
            raise ReleaseError(f"{plist} names no one repo after gate in its ProgramArguments")
        if f"{label(named[0])}.plist" != plist.name:
            raise ReleaseError(f"{plist} runs the gate for {named[0]}, whose job is {label(named[0])}")
        repos.append(named[0])
    return tuple(repos)


def job_arguments(job: dict[str, object]) -> list[str]:
    args = job.get("ProgramArguments")
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise ReleaseError(f"the launchd job {job.get('Label')!r} has no ProgramArguments list of strings")
    return args


def job_tool(job: dict[str, object]) -> str | None:
    """Where the job's uvx gets shipmill: the value after --from; None without one"""
    args = job_arguments(job)
    return args[args.index("--from") + 1] if "--from" in args[:-1] else None


def cli_fix(job: dict[str, object] | None, repo: str) -> str:
    """S-031-17: how to bring a lagging gate CLI up to the latest release. Without a launchd
    job the gate is a tool install, which uv upgrades. A job on shipmill@latest looks the
    release up on each run, so it is run again now. A job on any other source (the old
    floating tag, a pinned --tool) is written again by the latest shipmill, whose job runs
    shipmill@latest, keeping its checkout, intervals, App key, Claude token file or Console API
    key file (S-100-9), and Claude Code flags (#570). S-103-10: a job whose gate has --every
    keeps it and its StartInterval as --check-every; a job written before spec 103, with no
    --every, keeps its StartInterval as its --every, so its change check runs no more often than
    its gate ran, and is written at the 5-minute --check-every default (amended in #2482). Such a
    job on shipmill@latest is written again too, since a kickstart would keep its interval"""
    if job is None:
        return UPGRADE
    args = job_arguments(job)
    if job_tool(job) == DEFAULT_TOOL and EVERY_FLAG in args[:-1]:
        return shlex.join(["launchctl", "kickstart", f"gui/{os.getuid()}/{label(repo)}"])
    checkout = job.get("WorkingDirectory")
    if not isinstance(checkout, str):
        raise ReleaseError(f"the launchd job for {repo} has no WorkingDirectory")
    command = ["uvx", DEFAULT_TOOL, "--repo", checkout, "launchd", repo]
    minutes = start_minutes(job)
    if EVERY_FLAG in args[:-1]:
        every = args[args.index(EVERY_FLAG) + 1]
        if every != str(DEFAULT_EVERY):
            command += [EVERY_FLAG, every]
        if minutes is not None and minutes != DEFAULT_CHECK_EVERY:
            command += ["--check-every", str(minutes)]
    elif minutes is not None and minutes != DEFAULT_EVERY:
        command += [EVERY_FLAG, str(minutes)]
    if "--app-key" in args[:-1]:
        command += ["--app-key", args[args.index("--app-key") + 1]]
    if "--claude-token" in args[:-1]:
        command += ["--claude-token", args[args.index("--claude-token") + 1]]
    if KEY_FLAG in args[:-1]:  # the job keeps its key file's path (S-100-9)
        command += [KEY_FLAG, args[args.index(KEY_FLAG) + 1]]
    if SANDBOX_FLAG in args:  # the job keeps its sandbox (spec 087)
        command += [SANDBOX_FLAG]
    command += [a for a in args if a.startswith("--claude-arg=")]
    return shlex.join(command)


def floating(job: dict[str, object] | None) -> str | None:
    """The job's source when it is the floating `@v0` git tag (OLD_TOOL, or FLOATING's pre-org
    URL): it runs the newest commit, so its CLI never lags, while the tag moves minutes before
    PyPI serves the release the plugin then pins (#597). None for any other job, or none"""
    tool = None if job is None else job_tool(job)
    return tool if tool in FLOATING else None


def start_minutes(job: dict[str, object]) -> int | None:
    """The job's StartInterval in whole minutes; None without one"""
    interval = job.get("StartInterval")
    return interval // 60 if isinstance(interval, int) and not isinstance(interval, bool) else None


def slow(job: dict[str, object] | None) -> int | None:
    """S-103-34: the minutes a job written before spec 103 (no --every in its gate's arguments)
    runs every, when that is longer than the 5-minute --check-every default; None for any other
    job, or none"""
    if job is None or EVERY_FLAG in job_arguments(job)[:-1]:
        return None
    minutes = start_minutes(job)
    return minutes if minutes is not None and minutes > DEFAULT_CHECK_EVERY else None


def gate_cli(version: Version, job: dict[str, object] | None, repo: str) -> GateCli:
    """S-031-17: the gate's CLI at version, run by job (None: a tool install), with cli_fix's
    fix; a job on @v0 owes that rewrite whether or not its CLI lags (#597), and so does a job
    written before spec 103 that runs slower than 5 minutes (S-103-34)"""
    return GateCli(version, cli_fix(job, repo), floating(job), slow(job))
