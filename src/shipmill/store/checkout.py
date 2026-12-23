"""What a read takes from a checkout: the direction's files in the working tree. It reads files, never
GitHub"""

from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.policy.direction import OutsideRepo, Text


def _utf8(data: bytes, where: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ShipmillError(f"{where} is not UTF-8 text: {exc}") from None


def working_tree(root: Path) -> Text:
    """The direction's files as the working tree has them. A file whose links lead out of its
    folder, or a folder out of the repo, is `OutsideRepo` and is never read"""

    def text(relative: str) -> str | None:
        path = root / relative
        if not path.is_file():
            return None
        folder = path.parent.resolve()
        if not path.resolve().is_relative_to(folder) or not folder.is_relative_to(root.resolve()):
            raise OutsideRepo(f"{relative} is a link out of its folder")
        return _utf8(path.read_bytes(), str(path))

    return text
