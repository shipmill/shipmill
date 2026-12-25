"""`shipmill window` (spec 056): the hours a held pull request may merge in, from the config committed at
`--ref`, and whether they are open now. GitHub is asked for the last held merge only when the
config has the section"""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.forge.held_merges import Graphql, last_held_merge
from shipmill.forge.repo_gh import RepoGh
from shipmill.store import checkout

NAME = "window"
HELP = "the land window's hours, whether it is open, and when the next held pull request may merge (spec 056)"


@dataclass(frozen=True, slots=True)
class NoWindow(ops.Result):
    """The config sets no [land.window]"""

    configured: bool = False


@dataclass(frozen=True, slots=True)
class Window(ops.Result):
    """The land window now, each time in its own zone; opens or closes is null when it doesn't come"""

    configured: bool
    timezone: str
    open: bool
    opens: dt.datetime | None
    closes: dt.datetime | None
    labels: tuple[str, ...]
    bypass_labels: tuple[str, ...]
    queued_label: str
    spacing_minutes: int
    last_held_merge: dt.datetime | None
    next_merge: dt.datetime


def read(settings: policy.Settings, github: Graphql, now: dt.datetime) -> Window | NoWindow:
    window = settings.land_window
    if window is None:
        return NoWindow(NAME)
    last = last_held_merge(github, window.labels)
    state = window.state(now)

    def local(moment: dt.datetime) -> dt.datetime:
        return moment.astimezone(window.zone).replace(microsecond=0)

    return Window(
        NAME,
        configured=True,
        timezone=window.zone_name,
        open=state.open,
        opens=None if state.opens is None else local(state.opens),
        closes=None if state.closes is None else local(state.closes),
        labels=tuple(window.labels),
        bypass_labels=tuple(window.bypass_labels),
        queued_label=window.queued_label,
        spacing_minutes=window.spacing_minutes,
        last_held_merge=None if last is None else local(last),
        next_merge=local(window.next_merge(last, now)),
    )


def run(
    argv: Sequence[str], github: Callable[[Path], Graphql] = RepoGh, now: dt.datetime | None = None
) -> Window | NoWindow:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("--ref", default="origin/HEAD", help="the ref whose config is read (default: origin/HEAD)")
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    return read(checkout.settings_at(root, args.ref), github(root), now or dt.datetime.now(dt.UTC))
