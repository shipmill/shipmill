"""The workflows of a repository that call shipmill's reusable ones, by the names `init` writes them
under, and what the release workflow's land job says of who lands (spec 054): text checks, not a YAML
parse"""

import re
from pathlib import Path

CALLER = Path(".github") / "workflows" / "release.yml"  # calls shipmill's prepare.yml and land.yml
OPERATE_CALLER = Path(".github") / "workflows" / "operate.yml"  # calls shipmill's operate.yml on a schedule
DOWNSTREAM_CALLER = Path(".github") / "workflows" / "downstream.yml"  # calls shipmill's downstream.yml (spec 032)

ENVIRONMENT = "shipmill-land"  # the environment the opt-in names by default
SECRET = "SHIPMILL_LAND_KEY"  # the environment's secret holding the App's private key
OWNER = "shipmill"  # the owner of shipmill's own repository, whose land.yml callers call
BOT_LAND = f"{OWNER}/shipmill/.github/workflows/land.yml"
_OPT_IN = re.compile(r"^[ \t]+land-environment:[ \t]*(?P<value>[^#\n]*?)[ \t]*(?:#.*)?$", re.MULTILINE)
_JOB = re.compile(r"^  [\w-]+:[ \t]*(?:#.*)?$", re.MULTILINE)
_BOT_LAND_USES = re.compile(rf"^[ \t]+uses:[ \t]*['\"]?{re.escape(BOT_LAND)}@", re.MULTILINE | re.IGNORECASE)


def land_environment(caller: str) -> str | None:
    """The environment the release workflow's land job names with `land-environment`, the
    opt-in (spec 054); None when it sets none or sets it empty. A text check, not a YAML parse"""
    for found in _OPT_IN.finditer(caller):
        value = found["value"].strip().strip("'\"")
        if value:
            return value
    return None


def opts_in_to_bot_land(caller: str) -> bool:
    """Whether a job of the release workflow calls shipmill's own land.yml, not a local copy,
    and sets `land-environment` (spec 054). A text check, not a YAML parse: a job runs to the
    next two-space key"""
    starts = [m.start() for m in _JOB.finditer(caller)] + [len(caller)]
    for start, end in zip(starts, starts[1:], strict=False):
        job = caller[start:end]
        if _BOT_LAND_USES.search(job) and land_environment(job) is not None:
            return True
    return False


def other_owner(repo: str | None) -> str | None:
    """repo's owner when it isn't shipmill's, compared case-insensitively as GitHub does; None
    for shipmill's owner or an unknown repo"""
    if repo is None:
        return None
    owner = repo.split("/", 1)[0]
    return None if owner.lower() == OWNER else owner
