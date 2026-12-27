"""The working tree's files, which a command edits and leaves uncommitted"""

from pathlib import Path


class WorkingTree:
    def __init__(self, top: Path) -> None:
        self._top = top

    def read(self, path: Path) -> bytes | None:
        """The file's bytes; None where there is no such file"""
        found = self._top / path
        return found.read_bytes() if found.exists() else None

    def write(self, path: Path, data: bytes) -> None:
        target = self._top / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
