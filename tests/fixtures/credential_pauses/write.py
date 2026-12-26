"""Writes credentials' pauses as the installed shipmill writes them, into the folder it is given. The files
beside it are shipmill 0.416.1's, the last release before the pause moved to v2 (spec 173, S-173-7), made with

    uv run --no-project --python 3.14 --with shipmill==0.416.1 python write.py <folder>

`python write.py --read <folder>` prints what that release reads from the pauses in a folder. `read.txt` is
its answer for these files, and for the same pauses as this tree writes them. It calls only names that release
has, so it doesn't run on this tree. Every value is made up: no credential is read"""

import datetime as dt
import sys
from pathlib import Path

from shipmill.claude_pause import LOGIN, Pause, load_pause, save_pause  # type: ignore[import-not-found]
from shipmill.walk import End  # type: ignore[import-not-found]

NOW = dt.datetime(2026, 12, 25, 9, 15, tzinfo=dt.UTC)
HOUR = dt.timedelta(hours=1)
PAUSES = {
    LOGIN: Pause(End.AUTH, "0b5f7c1e-1111-4111-8111-111111111111", NOW),
    "00000000000000a1": Pause(End.LIMIT, "0b5f7c1e-2222-4222-8222-222222222222", NOW, NOW + 3 * HOUR),
    "00000000000000a2": Pause(End.LIMIT, "0b5f7c1e-3333-4333-8333-333333333333", NOW),
    "00000000000000a3": Pause(End.LIMIT, "0b5f7c1e-4444-4444-8444-444444444444", NOW, NOW + HOUR, None, NOW + HOUR),
    "00000000000000a4": Pause(End.AUTH, "0b5f7c1e-5555-4555-8555-555555555555", NOW, None, NOW + HOUR),
}


def read(folder: Path) -> list[str]:
    """Each pause in folder, its fields as that release reads them"""
    found = []
    for path in sorted(folder.glob("*.json")):
        pause = load_pause(folder, path.stem)
        assert pause is not None
        until = pause.until(path.stem, dt.timedelta(hours=24))
        found.append(f"{path.stem}: {pause.record()} holds={pause.holds} until={until}")
    return found


if __name__ == "__main__":
    if sys.argv[1] == "--read":
        print("\n".join(read(Path(sys.argv[2]))))
    else:
        for credential, pause in PAUSES.items():
            save_pause(Path(sys.argv[1]), credential, pause)
