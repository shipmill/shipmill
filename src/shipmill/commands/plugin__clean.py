"""`shipmill plugin-clean` (spec 039): the project- and local-scope installs of the shipmill plugin that shadow
the user install, for a person at their terminal. It lists them; with `--apply` it removes them"""

import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from shipmill.commands import arguments
from shipmill.forge.command import run_command
from shipmill.forge.plugin_release import latest_release
from shipmill.host.plugin import Runner
from shipmill.host.plugin_folders import HostInstalls, on_path
from shipmill.ops.plugin__clean import PluginClean, clean

NAME = "plugin-clean"
HELP = "the project- and local-scope installs of the plugin that shadow the user install; --apply removes them"


@dataclass(frozen=True)
class Machine:
    """What the command asks of this host, each a parameter a test passes (D-208)"""

    run: Runner = run_command
    home: Callable[[], Path] = Path.home
    terminal: Callable[[], bool] = lambda: sys.stdin.isatty()


def run(argv: Sequence[str], machine: Machine | None = None) -> PluginClean:
    parser = arguments(  # `--repo` is taken as before, and read by nothing: the installs are the host's
        NAME, "List the project- and local-scope installs of shipmill@shipmill that shadow the user install."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="uninstall each in its folder, restoring the folder's .claude/settings.json and settings.local.json;"
        " only from a terminal, and only with a user-scope install on the host",
    )
    args = parser.parse_args(argv)
    here = machine or Machine()
    home = here.home()
    latest = partial(latest_release, on_path(here.run), home)
    return clean(NAME, HostInstalls(here.run, home), latest, apply=args.apply, terminal=here.terminal())
