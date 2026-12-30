"""A repo's decisions log in its working tree: DECISIONS.md or docs/decisions.md, whichever is there"""

from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision_log import LOGS
from shipmill.host.spec_folder import read_text, ready


class DecisionFile:
    """The log at path in the checkout at root"""

    def __init__(self, root: Path, path: Path) -> None:
        self._file = root / path
        self.path = path

    @classmethod
    def found(cls, root: Path, given: Path | None = None) -> DecisionFile | None:
        """The log given, else the first there is; None when none is given and there is none"""
        if given is not None:
            return cls(root, given)
        return next((cls(root, Path(path)) for path in LOGS if (root / path).is_file()), None)

    @classmethod
    def to_add(cls, root: Path, given: Path | None = None) -> DecisionFile:
        """The log an entry is added to: docs/decisions.md when none is given and there is none"""
        return cls.found(root, given) or cls(root, Path(LOGS[-1]))

    def text(self) -> str:
        if not self._file.is_file():
            raise ShipmillError(f"no decisions log at {self.path}")
        return read_text(self._file, self.path)

    def text_or_none(self) -> str | None:
        """The log's text; None before its first entry"""
        return self.text() if self._file.is_file() else None

    def ready(self) -> None:
        """Refuse a path no log can be written at"""
        ready(self._file, self.path)

    def write(self, text: str) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._file.write_text(text, encoding="utf-8")
