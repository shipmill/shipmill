"""A config file read as the commands read the working tree's: strictly, by `policy.load`"""

import sys
from pathlib import Path

from shipmill import policy


def settings_at(path: Path, platform: str = sys.platform) -> policy.Settings:
    return policy.load(path.read_text(encoding="utf-8"), path.name, platform)


def whole(text: str) -> str:
    """A config of a table or two as one that loads: with a `name`, and releases off, where its top sets neither"""
    top = text.partition("[")[0]
    return "".join(line for key, line in LEAST.items() if f"{key} = " not in top) + text


LEAST = {"name": 'name = "demo"\n', "mode": 'mode = "off"\n'}
