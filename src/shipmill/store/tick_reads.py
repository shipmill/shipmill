"""The folder a tick's tier reads leave their files in (specs 046, 103 and 141): `known.json`, what the
change check read, and `snapshot.json`, which a tier 6 read patches. Lifted from `gate.py`'s `WatchState`
(spec 173, slice 11)"""

import json
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path

KNOWN = "known.json"  # what the change check read, for the next tick's pre-check


class ReadsFolder:
    """S-141-8: the state directory, or on a dry run a scratch folder holding a copy of the files
    named, removed with this object, so a dry run writes nothing in the state directory"""

    def __init__(self, state: Path, *, dry_run: bool = False, copied: tuple[str, ...] = ()) -> None:
        self._state, self._dry_run, self._copied = state, dry_run, copied
        self._scratch: tempfile.TemporaryDirectory[str] | None = None

    def at(self) -> Path:
        if not self._dry_run:
            return self._state
        if self._scratch is None:
            self._scratch = tempfile.TemporaryDirectory(prefix="shipmill-dry-run-")
            for name in self._copied:
                if (self._state / name).is_file():
                    shutil.copy2(self._state / name, Path(self._scratch.name) / name)
        return Path(self._scratch.name)

    def keep_known(self, known: Mapping[str, object]) -> None:
        path = self.at() / KNOWN
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(known, indent=2) + "\n", encoding="utf-8")
