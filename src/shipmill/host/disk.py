"""The free disk of this machine, which a `disk` pause of the host lifts on (spec 095)"""

import shutil
from pathlib import Path


def free_space(folder: Path) -> int:
    """The bytes free on the file system holding folder"""
    return shutil.disk_usage(folder).free
