"""The launchd job that runs `shipmill gate` for one repo on a Mac, as data: its label, its plist and what the
plist says. The repo side, what the session does, is the config's [agents] section.

launchd starts jobs with a minimal PATH, so the job carries one built from where claude, gh, git and
uvx live"""

import os
import plistlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential import KEY_FLAG
from shipmill.domain.grammar import LABEL_UNSAFE

TOOLS = ("claude", "gh", "git", "uvx")
BASE_PATH = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")
# where the job's uvx gets shipmill: the latest release on PyPI, which uvx looks up on each run
# (spec 031); a job written before it runs the floating major tag, which can lag a release. It
# only starts the tick: one whose version differs from the plugin's re-executes as `uvx
# shipmill==<plugin version>` before it reads GitHub (D-164), since a plist can't name that version
DEFAULT_TOOL = "shipmill@latest"
OLD_TOOL = "git+https://github.com/shipmill/shipmill@v0"
FLOATING = (OLD_TOOL, "git+https://github.com/romamo/shipmill@v0")  # the @v0 sources, the pre-org URL too
UPGRADE = "uv tool upgrade shipmill"  # the fix for a lagging `uv tool install shipmill`
DEFAULT_CHECK_EVERY = 5  # minutes between runs, the pre-check's, `shipmill launchd --interval`'s default
INTERVAL_MAX = 24 * 60  # S-138-15: --interval's range is 1..INTERVAL_MAX
# #2571: the job's StartInterval in minutes; --check-every, its old name, stays an alias
INTERVAL_FLAG = "--interval"
CHECK_EVERY_FLAG = "--check-every"
# #848: the first tick after a FileVault login runs before DNS is back; uv's default 3 HTTP
# retries give up in about 7 s, 8 back off for about a minute
UV_HTTP_RETRIES = "8"
LAUNCH_AGENTS = Path("Library") / "LaunchAgents"  # the jobs' folder, under the home folder
LABEL_PREFIX = "dev.shipmill.gate."  # each gate job's label, and its plist's name, begins with it
OPTIONS = ("--repo", "--from")  # the job's options before the gate whose value could read "gate"
SANDBOX_FLAG = "--sandbox"  # the gate's headless sessions run in Claude Code's sandbox (spec 087)


@dataclass(frozen=True, slots=True)
class LaunchdJob:
    label: str
    plist: Path
    log: Path
    document: bytes


def label(repo: str) -> str:
    owner, _, name = repo.partition("/")
    if not owner or not name or "/" in name:
        raise ShipmillError(f"repo must be owner/name, got {repo!r}")
    return LABEL_PREFIX + LABEL_UNSAFE.sub("-", f"{owner}.{name}".lower())


def plist_of(repo: str, home: Path) -> Path:
    """Where the repo's job is, there or not"""
    return home / LAUNCH_AGENTS / f"{label(repo)}.plist"


def job_path(tools: Sequence[Path]) -> str:
    folders: list[str] = []
    for folder in [str(t.parent) for t in tools] + list(BASE_PATH):
        if folder not in folders:
            folders.append(folder)
    return os.pathsep.join(folders)


def check_interval(check: int) -> None:
    """S-138-15: --interval (--check-every) within 1..1440 minutes"""
    if not 1 <= check <= INTERVAL_MAX:
        raise ShipmillError(f"{INTERVAL_FLAG} must be 1..{INTERVAL_MAX} minutes, got {check}")


def job(
    repo: str,
    checkout: Path,
    tool: str,
    tools: Sequence[Path],
    claude_args: Sequence[str],
    home: Path,
    *,
    app_key: Path | None = None,
    claude_token: Path | None = None,
    sandbox: bool = False,
    check_minutes: int = DEFAULT_CHECK_EVERY,
    anthropic_api_key: Path | None = None,
) -> LaunchdJob:
    """The job's plist; tools, the programs of `TOOLS` in its order; app_key, the App's private key,
    and claude_token, the Claude token file's path (spec 035), or anthropic_api_key, the Console API
    key file's path (S-100-9), go into the gate's arguments. Never the token or the key itself:
    the gate reads the file on each tick, and the plist has no CLAUDE_CODE_OAUTH_TOKEN or
    ANTHROPIC_API_KEY. sandbox puts
    --sandbox after --refresh (spec 087); without it the arguments are as before. Spec 103:
    the job runs every check_minutes, its StartInterval, the pre-check's interval; its gate
    runs the change check on the tick that sees a move, so the job passes it no --every
    (S-138-15)"""
    check_interval(check_minutes)
    name = label(repo)
    log = home / "Library" / "Logs" / "shipmill" / f"{name}.log"
    args = [str(tools[TOOLS.index("uvx")]), "--from", tool, "shipmill", "--repo", str(checkout), "gate", repo]
    args += ["--refresh"]
    if sandbox:
        args += [SANDBOX_FLAG]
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
            "EnvironmentVariables": {"PATH": job_path(tools), "UV_HTTP_RETRIES": UV_HTTP_RETRIES},
            "StandardOutPath": str(log),
            "StandardErrorPath": str(log),
        }
    )
    return LaunchdJob(name, plist_of(repo, home), log, document)
