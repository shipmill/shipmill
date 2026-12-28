"""The disks of this machine: the free space a `disk` pause of the host lifts on (spec 095), and the mounts that
tell the item cache a network file system (S-158-13)"""

import shutil
import subprocess
from pathlib import Path

MOUNT = "/sbin/mount"  # by its path: macOS and the BSDs keep it in /sbin, which a launchd PATH may lack


def free_space(folder: Path) -> int:
    """The bytes free on the file system holding folder"""
    return shutil.disk_usage(folder).free


def mounts() -> str:
    """The host's mounts: /proc/mounts on Linux, `/sbin/mount`'s lines elsewhere, whatever PATH holds"""
    proc_mounts = Path("/proc/mounts")
    if proc_mounts.exists():
        return proc_mounts.read_text(encoding="utf-8")
    return subprocess.run([MOUNT], capture_output=True, text=True, check=True).stdout
