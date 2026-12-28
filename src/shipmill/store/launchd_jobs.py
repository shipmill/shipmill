"""This host's gate jobs, as the plists `shipmill launchd` writes hold them (specs 031, 047)"""

import os
import plistlib
import shlex
from collections.abc import Mapping
from pathlib import Path
from xml.parsers.expat import ExpatError

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential import KEY_FLAG
from shipmill.domain.gate.launchd_job import (
    DEFAULT_CHECK_EVERY,
    DEFAULT_TOOL,
    FLOATING,
    INTERVAL_FLAG,
    LABEL_PREFIX,
    LAUNCH_AGENTS,
    OPTIONS,
    SANDBOX_FLAG,
    UPGRADE,
    label,
    plist_of,
)


def read_job(repo: str, home: Path) -> dict[str, object] | None:
    """The repo's job as its plist holds it; None without one"""
    plist = plist_of(repo, home)
    if not plist.is_file():
        return None
    return _load(plist)


def _load(plist: Path) -> dict[str, object]:
    with plist.open("rb") as handle:
        try:
            found = plistlib.load(handle)
        except (ValueError, ExpatError) as exc:  # InvalidFileException is a ValueError
            raise ShipmillError(f"{plist} is not a plist: {exc}") from None
    if not isinstance(found, dict):
        raise ShipmillError(f"{plist} is not a launchd job")
    return found


def job_arguments(job: Mapping[str, object]) -> list[str]:
    args = job.get("ProgramArguments")
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise ShipmillError(f"the launchd job {job.get('Label')!r} has no ProgramArguments list of strings")
    return args


def job_every(job: Mapping[str, object]) -> int | None:
    """The minutes between two ticks of a launchd job, its StartInterval; None when it names none.
    The --every an older job passes its gate is read by nothing (D-179)"""
    interval = job.get("StartInterval")
    if isinstance(interval, int) and not isinstance(interval, bool):
        return interval // 60
    return None


def job_tool(job: Mapping[str, object]) -> str | None:
    """Where the job's uvx gets shipmill: the value after --from; None without one"""
    args = job_arguments(job)
    return args[args.index("--from") + 1] if "--from" in args[:-1] else None


def floating(job: Mapping[str, object] | None) -> str | None:
    """The job's source when it is the floating `@v0` git tag (OLD_TOOL, or FLOATING's pre-org
    URL): it runs the newest commit, so its CLI never lags, while the tag moves minutes before
    PyPI serves the release the plugin then pins (#597). None for any other job, or none"""
    tool = None if job is None else job_tool(job)
    return tool if tool in FLOATING else None


def gate_repos(home: Path) -> tuple[str, ...]:
    """The repos of this host's gate jobs, the plists `shipmill launchd` writes and `shipmill
    factory` reads (spec 047), by plist name: each job's repo is the owner/name after `gate` in
    its arguments, and its label must be that repo's. A job that names none, or another repo's,
    is refused, since a repo left out would read as relying on nothing"""
    folder = home / LAUNCH_AGENTS
    repos = []
    for plist in sorted(folder.glob(f"{LABEL_PREFIX}*.plist")):
        args = job_arguments(_load(plist))
        named = [args[i + 1] for i in range(1, len(args) - 1) if args[i] == "gate" and args[i - 1] not in OPTIONS]
        if len(named) != 1:
            raise ShipmillError(f"{plist} names no one repo after gate in its ProgramArguments")
        if f"{label(named[0])}.plist" != plist.name:
            raise ShipmillError(f"{plist} runs the gate for {named[0]}, whose job is {label(named[0])}")
        repos.append(named[0])
    return tuple(repos)


def cli_fix(job: dict[str, object] | None, repo: str) -> str:
    """S-031-17: how to bring a lagging gate CLI up to the latest release. Without a launchd
    job the gate is a tool install, which uv upgrades. A job on shipmill@latest looks the
    release up on each run, so it is run again now. A job on any other source (the old
    floating tag, a pinned --tool) is written again by the latest shipmill, whose job runs
    shipmill@latest, keeping its checkout, intervals, App key, Claude token file or Console API
    key file (S-100-9), and Claude Code flags (#570). S-138-15: the job keeps its StartInterval
    as --interval (#2571; --check-every before it), named only when it isn't the default, and
    is written without --every, which its gate no longer reads, whether or not it had one"""
    if job is None:
        return UPGRADE
    args = job_arguments(job)
    if job_tool(job) == DEFAULT_TOOL:
        return shlex.join(["launchctl", "kickstart", f"gui/{os.getuid()}/{label(repo)}"])
    checkout = job.get("WorkingDirectory")
    if not isinstance(checkout, str):
        raise ShipmillError(f"the launchd job for {repo} has no WorkingDirectory")
    command = ["uvx", DEFAULT_TOOL, "--repo", checkout, "launchd", repo]
    interval = job.get("StartInterval")
    minutes = interval // 60 if isinstance(interval, int) and not isinstance(interval, bool) else None
    if minutes is not None and minutes != DEFAULT_CHECK_EVERY:
        command += [INTERVAL_FLAG, str(minutes)]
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
