"""A repo's decisions log: in its working tree, `docs/decisions/` when it holds a `D-<n>.md`, else DECISIONS.md or
docs/decisions.md, whichever is there; and at a commit, with a number of git calls that doesn't grow with the log"""

import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision_log import FOLDER, LOGS, DecisionLog, by_number
from shipmill.host.spec_folder import ready

LOG_HELP = f"the log, a file or the folder of its entries (default: {FOLDER}/, {' or '.join(LOGS)}, the first with it)"


class DecisionFile:
    """The log at path in the checkout at root, one file or a folder with a file for each entry"""

    def __init__(self, root: Path, path: Path, *, folder: bool = False) -> None:
        self._root = root
        self.path = path
        self.folder = folder

    @classmethod
    def found(cls, root: Path, given: Path | None = None) -> DecisionFile | None:
        """The log given, else the one there is; None when none is given and there is none. A single file whose
        entries have a folder of their own names that folder, so its page still leads to the log; and a folder
        with no entry yet names the single file beside it, so the log isn't started a second time"""
        if given is None:
            single = next((Path(path) for path in LOGS if (root / path).is_file()), None)
            folder = Path(FOLDER)
        else:
            single, folder = given, given if (root / given).is_dir() else folder_of(given)
        if _entries(root / folder):
            return cls(root, folder, folder=True)
        if given is not None and folder == given and not (root / given).is_file():
            beside = next((path for path in _singles(folder) if (root / path).is_file()), None)
            return cls(root, folder, folder=True) if beside is None else cls(root, beside)
        return None if single is None else cls(root, single)

    @classmethod
    def to_add(cls, root: Path, given: Path | None = None) -> DecisionFile:
        """The log an entry is added to: the folder docs/decisions/ when none is given and there is none"""
        return cls.found(root, given) or cls(root, Path(FOLDER), folder=True)

    def log(self) -> DecisionLog:
        """The log as it is now; refused when there is none"""
        found = self.log_or_none()
        if found is None:
            raise ShipmillError(f"no decisions log at {self.path}")
        return found

    def log_or_none(self) -> DecisionLog | None:
        """The log as it is now; None before its first entry"""
        if not self.folder:
            if not (self._root / self.path).is_file():
                return None
            return DecisionLog(self.path.as_posix(), {self.path.as_posix(): self._text(self.path)})
        own = _entries(self._root / self.path)
        if not own:
            return None
        odd = sorted(p.name for p in (self._root / self.path).glob("*.md") if p.is_file() and p.name not in own)
        beside = [path for path in _singles(self.path) if (self._root / path).is_file()]
        return DecisionLog(
            self.path.as_posix(),
            {(self.path / name).as_posix(): self._text(self.path / name) for name in own},
            folder=True,
            others={path.as_posix(): self._text(path) for path in (*beside, *(self.path / name for name in odd))},
        )

    def page(self) -> Path | None:
        """The page a folder of its own needs, `decisions.md` beside `decisions/`; None when a single file is there"""
        if any((self._root / path).exists() for path in _singles(self.path)):
            return None
        return self.path.with_suffix(".md")

    def ready(self, *paths: str) -> None:
        """Refuse a log that can't be written, or one of its files"""
        whole = self._root / self.path
        ready(whole, self.path, folder=self.folder)
        if self.path != Path(FOLDER) and whole.is_dir() and not _entries(whole) and any(whole.iterdir()):
            raise ShipmillError(f"{self.path} is a folder of other files, not a decisions log")
        for path in paths:
            ready(self._root / path, Path(path))

    def write(self, texts: Mapping[str, str]) -> None:
        """Write files of the log, by their paths, in order"""
        for path, text in texts.items():
            (self._root / path).parent.mkdir(parents=True, exist_ok=True)
            (self._root / path).write_bytes(text.encode("utf-8"))

    def _text(self, path: Path) -> str:
        """A file's text as its bytes have it, a carriage return included"""
        try:
            return (self._root / path).read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ShipmillError(f"{path} is not UTF-8 text: {exc}") from None


def folder_of(single: Path) -> Path:
    """The folder a single-file log's entries have once each is a file of its own: the standard one of its repo for
    DECISIONS.md, else the folder of its name beside it"""
    return single.parent / FOLDER if single.name == LOGS[0] else single.with_suffix("")


def _singles(folder: Path) -> tuple[Path, ...]:
    """The single files whose entries the folder would hold"""
    beside = folder.with_suffix(".md")
    top = folder.parent.parent
    return (top / LOGS[0], beside) if folder == top / FOLDER else (beside,)


def _entries(folder: Path) -> tuple[str, ...]:
    """The names of a folder's entry files, by number"""
    return by_number(path.name for path in folder.glob("D-*.md") if path.is_file())


def blobs(root: Path, names: Sequence[str]) -> list[bytes | None]:
    """Each blob git knows by the name given, an id or `<commit>:<path>`, in one git call; None for one it lacks"""
    if not names:
        return []
    asked = "".join(f"{name}\n" for name in names).encode()
    cmd = ["git", "-C", str(root), "cat-file", "--batch"]
    done = subprocess.run(cmd, input=asked, capture_output=True, check=False)
    if done.returncode != 0:
        raise ShipmillError(f"git cat-file in {root} failed: {done.stderr.decode(errors='replace').strip()}")
    found: list[bytes | None] = []
    at = 0
    for _ in names:
        end = done.stdout.index(b"\n", at)
        head = done.stdout[at:end]
        at = end + 1
        if head.endswith((b" missing", b" ambiguous")):
            found.append(None)
            continue
        size = int(head.rsplit(b" ", 1)[1])
        found.append(done.stdout[at : at + size])
        at += size + 1
    return found


def committed(root: Path, commit: str) -> dict[str, str]:
    """Every file of the log at a commit, by its path: the single files there are and each entry's own, a plain file
    each. Two git calls, however many decisions there are"""
    cmd = ["git", "-C", str(root), "ls-tree", "--full-tree", "-z", commit, "--", *LOGS, f"{FOLDER}/"]
    done = subprocess.run(cmd, capture_output=True, check=False)
    if done.returncode != 0:
        raise ShipmillError(f"git ls-tree in {root} failed: {done.stderr.decode(errors='replace').strip()}")
    ids: dict[str, str] = {}
    for line in filter(None, done.stdout.split(b"\0")):
        meta, _, name = line.decode("utf-8", errors="surrogateescape").partition("\t")
        mode, kind, blob = meta.split(" ")
        if kind == "blob" and mode in ("100644", "100755"):
            ids[name] = blob
    paths = [path for path in LOGS if path in ids] + list(by_number(path for path in ids if path not in LOGS))
    texts = blobs(root, [ids[path] for path in paths])
    return {p: (t or b"").decode("utf-8", errors="surrogateescape") for p, t in zip(paths, texts, strict=True)}
