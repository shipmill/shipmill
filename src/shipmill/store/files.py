"""Spec 158, spec 166 section 7 (S-9): the item cache's file and where it sits, lifted from
`item_cache.py`: its name, `items-v<N>.db`, in the gate's state folder; another schema's file
swept once no one writes it (S-158-10); and whether the folder is on a network file system or in
a folder a sync client keeps, where WAL's locks don't hold (S-158-13), read from the host's mounts.

The one `store` module on the import test's `RE_ALLOWED`: it reads a file name, a folder's path
and `mount`'s lines, no GitHub text.
"""

import datetime as dt
import re
import subprocess
from pathlib import Path

from shipmill.store.codec import SCHEMA

NAME = f"items-v{SCHEMA}.db"
FILE = re.compile(r"items-v(?P<schema>[1-9]\d*)\.db")
KEEP_OLD = dt.timedelta(days=7)  # S-158-10: another schema's file not written for this long is deleted
# S-158-13: file systems WAL's locks don't hold on, by the type `mount` or /proc/mounts names
NETWORK = frozenset({"nfs", "nfs4", "smbfs", "cifs", "smb3", "afpfs", "webdav", "fuse.sshfs", "9p"})
# S-158-13: folders a sync client keeps (iCloud Drive, a File Provider, Dropbox, OneDrive)
SYNCED = re.compile(r"/(?:Library/Mobile Documents|Library/CloudStorage|Dropbox|OneDrive)(?:/|$)")


def state_folder(cwd: Path) -> Path | None:
    """The gate's state folder of the clone cwd is in, `<git common dir>/shipmill`; None outside a
    git checkout, where there is no cache to write"""
    proc = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    return Path(proc.stdout.strip()) / "shipmill" if proc.returncode == 0 and proc.stdout.strip() else None


def mount_type(path: Path, mounts: str) -> str | None:
    """The file system type of the mount path sits on, from `mount`'s lines (`dev on /x (apfs,
    local)`) or /proc/mounts' (`dev /x ext4 rw`): the longest mount point that holds it"""
    best: tuple[int, str] | None = None
    target = str(path.resolve())
    for line in mounts.splitlines():
        darwin = re.fullmatch(r".+? on (?P<point>/.*?) \((?P<type>[^,)]+)[,)].*", line)
        linux = re.fullmatch(r"\S+ (?P<point>/\S*) (?P<type>\S+) .*", line)
        found = darwin or linux
        if found is None:
            continue
        point = found["point"].replace("\\040", " ")
        inside = target == point or target.startswith(point.rstrip("/") + "/")
        if inside and (best is None or len(point) > best[0]):
            best = (len(point), found["type"])
    return None if best is None else best[1]


MOUNT = "/sbin/mount"  # by its path: macOS and the BSDs keep it in /sbin, which a launchd PATH may lack


def mounts() -> str:
    """The host's mounts: /proc/mounts on Linux, `/sbin/mount`'s lines elsewhere, whatever PATH holds"""
    proc_mounts = Path("/proc/mounts")
    if proc_mounts.exists():
        return proc_mounts.read_text(encoding="utf-8")
    return subprocess.run([MOUNT], capture_output=True, text=True, check=True).stdout


def synced(path: Path, listed: str | None = None) -> str | None:
    """S-158-13: why WAL's locks don't hold where path sits (a network file system, or a folder a
    sync client keeps); None on a local disk. listed stands in for the host's mounts"""
    resolved = str(path.resolve())
    if SYNCED.search(resolved) is not None:
        return f"{resolved} is in a synced folder"
    kind = mount_type(path, mounts() if listed is None else listed)
    if kind is not None and kind.lower() in NETWORK:
        return f"{resolved} is on a network file system ({kind})"
    return None


def sweep(folder: Path, at: dt.datetime) -> None:
    """S-158-10: delete another schema's items-v<M>.db, with its -wal and -shm, not written for
    KEEP_OLD; keep one written since, which a gate or session on that version still uses"""
    for path in folder.glob("items-v*.db"):
        found = FILE.fullmatch(path.name)
        if found is None or int(found["schema"]) == SCHEMA:
            continue
        written = max(
            dt.datetime.fromtimestamp(p.stat().st_mtime, dt.UTC)
            for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm"))
            if p.exists()
        )
        if at - written >= KEEP_OLD:
            for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
                p.unlink(missing_ok=True)
