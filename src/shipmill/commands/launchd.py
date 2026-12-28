"""`shipmill launchd` (specs 009, 103, 138, 175): one repo's gate job on this Mac, written and loaded, printed, or
unloaded and deleted. The gate's checkout is put at the default branch's head before the job is written"""

import os
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential import KEY_FLAG, TOKEN_FLAG, TokenSource
from shipmill.domain.gate.launchd_job import (
    CHECK_EVERY_FLAG,
    DEFAULT_CHECK_EVERY,
    DEFAULT_TOOL,
    INTERVAL_FLAG,
    INTERVAL_MAX,
    SANDBOX_FLAG,
)
from shipmill.forge.app_api import Clock, utc_now
from shipmill.host import checkout
from shipmill.host.app_key import check_key
from shipmill.host.claude import absolute, key_source, read_key, read_token, token_source
from shipmill.host.gate_checkout import GitCheckout, check_origin
from shipmill.host.git import Git
from shipmill.host.launchd import Launchd, build, is_temporary
from shipmill.host.sandbox import EXPERIMENTAL
from shipmill.ops import launchd_job
from shipmill.ops.checkout import refresh
from shipmill.policy.agents import AgentsConfig
from shipmill.policy.table import CONFIG_PATH
from shipmill.store.gates import NEEDS_SANDBOX

NAME = "launchd"
HELP = "run the gate for a dedicated checkout every few minutes (macOS)"


@dataclass(frozen=True, slots=True)
class JobInstalled(ops.Result):
    """The job written at `plist` and loaded: its run every `interval` minutes, its log, and the [agents] prompt
    its sessions start with"""

    repo: str
    plist: str
    interval: int
    log: str
    prompt: str


@dataclass(frozen=True, slots=True)
class JobPrinted(ops.Result):
    """`--print`: the job's plist as it would be written, with nothing installed"""

    repo: str
    plist: str
    document: str


@dataclass(frozen=True, slots=True)
class JobRemoved(ops.Result):
    """`--remove`: the plist deleted, null where the repo had no job"""

    repo: str
    plist: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Place:
    """What the command runs with besides its arguments; a test passes its own"""

    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    home: Path = field(default_factory=Path.home)
    jobs: Callable[[], launchd_job.Jobs] = Launchd
    skip: Callable[[str], bool] = is_temporary  # the PATH folders a job's programs aren't taken from
    now: Clock = utc_now


def told(line: str) -> None:
    """A line for the person, on stderr"""
    print(line, file=sys.stderr, flush=True)


def _api_key(given: Path | None, sandboxed: bool, repo: str) -> Path | None:
    """The key file's absolute path, for the job's arguments, once the gate's own read passes it: a file the gate
    would refuse is refused before anything is written (S-100-9), and one without the sandbox before it is read
    (S-100-22, D-144). The key read stays here"""
    if given is None:
        return None
    source = key_source(given)
    if not sandboxed:
        fix = f"run shipmill launchd {repo} {SANDBOX_FLAG} {KEY_FLAG} {source.path}"
        raise ShipmillError(f"{KEY_FLAG} needs {SANDBOX_FLAG}: {NEEDS_SANDBOX}; fix: {fix}", fix)
    read_key(source)
    return source.path


def run(argv: Sequence[str], place: Place | None = None) -> JobInstalled | JobPrinted | JobRemoved:
    parser = arguments(
        NAME,
        "Install, print or remove the launchd job that runs the gate for one repo. --repo is the gate's own"
        " checkout, clean and detached, which the job works in.",
    )
    parser.add_argument("slug", metavar="owner/name", help="the GitHub repo; --repo is its gate checkout")
    parser.add_argument(
        INTERVAL_FLAG,
        CHECK_EVERY_FLAG,  # #2571: the old name, still accepted
        dest="interval",
        type=int,
        default=DEFAULT_CHECK_EVERY,
        help=(
            f"minutes between runs, the job's StartInterval, each run a cheap pre-check and the change check"
            f" on a move, 1..{INTERVAL_MAX} (default: {DEFAULT_CHECK_EVERY}); {CHECK_EVERY_FLAG} is the same option"
        ),
    )
    parser.add_argument("--tool", default=DEFAULT_TOOL, help=f"where uvx gets shipmill (default: {DEFAULT_TOOL})")
    parser.add_argument("--claude-arg", action="append", default=[], help="extra flag for the session (repeatable)")
    parser.add_argument(
        SANDBOX_FLAG,
        action="store_true",
        help=(
            "pass --sandbox to the job's gate: its headless sessions run in Claude Code's sandbox (spec 087);"
            f" {EXPERIMENTAL}"
        ),
    )
    parser.add_argument(
        "--app-key",
        type=Path,
        help="pass the private key of the App in [agents] app_id to the job's gate (made absolute)",
    )
    credentials = parser.add_mutually_exclusive_group()  # S-100-7: one credential per gate
    credentials.add_argument(
        TOKEN_FLAG,
        type=Path,
        help="pass the Claude token file's path (never the token) to the job's gate (made absolute)",
    )
    credentials.add_argument(
        KEY_FLAG,
        type=Path,
        help="pass the Console API key file's path (never the key) to the job's gate (made absolute)",
    )
    parser.add_argument("--print", action="store_true", help="print the job's plist; install nothing")
    parser.add_argument("--remove", action="store_true", help="unload and delete the repo's job")
    args = parser.parse_args(argv)
    here = place or Place()
    repo: str = args.slug
    if args.remove:
        removed = launchd_job.remove(here.jobs(), repo, here.home)
        return JobRemoved(NAME, repo=repo, plist=None if removed is None else str(removed))
    api_key = _api_key(args.anthropic_api_key, args.sandbox, repo)
    if args.sandbox:  # #2082: stderr only, never written into the job or --print's plist
        told(EXPERIMENTAL)
    root = checkout.top(args.repo)
    git = Git(root)
    check_origin(git, repo)
    app_key = None if args.app_key is None else absolute(args.app_key)  # a symlink kept (#2560)
    token = None if args.claude_token is None else token_source(args.claude_token, here.home).path
    made = build(
        repo,
        root,
        args.tool,
        args.claude_arg,
        here.home,
        here.environ.get("PATH", ""),
        here.skip,
        app_key=app_key,
        claude_token=token,
        sandbox=args.sandbox,
        check_minutes=args.interval,
        anthropic_api_key=api_key,
    )
    if args.print:
        return JobPrinted(NAME, repo=repo, plist=str(made.plist), document=made.document.decode())
    jobs = here.jobs()
    # a dedicated checkout, at the default branch's head; strict: one on a branch is refused
    refresh(GitCheckout(git), here.now, told)
    agents = AgentsConfig.load(root)  # as the gate reads it: the job would fail on every run without it
    if app_key is not None:  # as would a key for no App, or one the gate refuses
        if agents.app_id is None:
            raise ShipmillError(f"--app-key names an App's key, but [agents] in {CONFIG_PATH} sets no app_id")
        check_key(app_key)
    if token is not None:  # S-035-9: a token file the gate would refuse fails every tick
        read_token(TokenSource(token, named=True))
    launchd_job.install(jobs, made)
    return JobInstalled(
        NAME, repo=repo, plist=str(made.plist), interval=args.interval, log=str(made.log), prompt=agents.prompt
    )
