"""`shipmill script decisions split` (spec 177 section 4): a decisions log that is one file turned into a folder with a
file for each entry, so two branches that each add one never conflict. It runs only when somebody runs it: the
single file stays supported"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision_log import LOGS
from shipmill.host.decision_file import DecisionFile, folder_of
from shipmill.ops import decision_add

NAME = "script decisions split"
HELP = "turn a decisions log that is one file into a file for each entry"
UPDATE_FIRST = (
    "before this lands, update every shipmill that reads this repo: the plugin, each pinned version, and a gate "
    "session already running; an older one reads the log as empty and says nothing"
)


@dataclass(frozen=True, slots=True)
class LogSplit(ops.Result):
    """The folder the entries are in now, the page the single file is left as, the ids moved, and what to do before
    the split lands"""

    folder: str
    page: str
    decisions: tuple[str, ...]
    update_first: str = UPDATE_FIRST


def run(argv: Sequence[str]) -> LogSplit:
    parser = arguments(
        NAME,
        f"{HELP.capitalize()}, byte for byte; the file keeps its text before the first one. "
        f"{UPDATE_FIRST.capitalize()}.",
    )
    parser.add_argument("--file", type=Path, help=f"the log (default: {' or '.join(LOGS)}, the first there is)")
    args = parser.parse_args(argv)
    log = DecisionFile.found(args.repo, args.file)
    if log is None:
        raise ShipmillError(f"no {' or '.join(LOGS)}: nothing has been decided yet")
    folder = log.path if log.folder else folder_of(log.path)
    moved = decision_add.split(log, DecisionFile(args.repo, folder, folder=True))
    return LogSplit(NAME, folder.as_posix(), log.path.as_posix(), moved)
