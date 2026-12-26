"""`shipmill usage` (spec 157): the usage windows `claude -p "/usage"` names in this session's
environment, and whether a session may dispatch several agents at once by `[agents] fanout_usage`. A
probe that fails or names no window, as with an API key, is no window read, and a fan-out
(S-157-9)"""

import os
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.usage_windows import Fanout, usage_windows
from shipmill.domain.gate.usage_windows import UsageWindow as Window
from shipmill.host import checkout
from shipmill.host.claude import EnvAuthRunner, run_auth_in, usage_text

NAME = "usage"
HELP = "Claude's usage windows, and whether a session may fan out by [agents] fanout_usage (spec 157)"


@dataclass(frozen=True, slots=True)
class Usage(ops.Result):
    """Each window with its percent used, the config's threshold, null when unset, and the answer"""

    windows: tuple[Window, ...]
    threshold: int | None
    fanout: bool


def read(settings: policy.Settings | None, environ: Mapping[str, str], run: EnvAuthRunner = run_auth_in) -> Usage:
    """The usage of the account environ signs claude in with, against the settings' threshold, None for
    a checkout without a config"""
    agents = None if settings is None else settings.agents
    program = shutil.which("claude", path=environ.get("PATH", ""))
    if program is None:
        raise ShipmillError("usage runs `claude -p /usage`, and claude isn't on PATH", "put claude on PATH")
    windows = usage_windows(usage_text(environ, program, None, run) or "")
    found = Fanout(windows, None if agents is None else agents.fanout_usage)
    return Usage(NAME, found.windows, found.threshold, found.fanout)


def run(argv: Sequence[str], environ: Mapping[str, str] = os.environ, claude: EnvAuthRunner = run_auth_in) -> Usage:
    args = arguments(NAME, f"Print {HELP}.").parse_args(argv)
    root = checkout.top(args.repo)
    return read(checkout.landed_settings(root), environ, claude)
