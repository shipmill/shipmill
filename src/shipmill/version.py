"""Versions the bot reads and cuts. Their type and grammar moved into `domain.version` (spec 166
build 4); this module imports each name back, so its importers keep working"""

from shipmill.domain.version import _PRE_RANK as _PRE_RANK
from shipmill.domain.version import _SEMVER_PRE as _SEMVER_PRE
from shipmill.domain.version import PATTERN as PATTERN
from shipmill.domain.version import TAG_PREFIX as TAG_PREFIX
from shipmill.domain.version import ZERO as ZERO
from shipmill.domain.version import Part as Part
from shipmill.domain.version import Version as Version
