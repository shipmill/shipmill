"""The config file, .github/shipmill.toml, and the strict reader every section parser uses:
one file, one section per layer (D-4). `Table`, `loads`, the raw read and the branch rules
are `policy`'s since spec 166 section 6 (R-1), and `[trends]` too; each is imported back. The
one-table readers below keep their behaviour for their callers until those move (R-2)"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.policy.table import _REQUIRED as _REQUIRED
from shipmill.policy.table import CONFIG_PATH as CONFIG_PATH
from shipmill.policy.table import Table as Table
from shipmill.policy.table import _branch_refusal as _branch_refusal
from shipmill.policy.table import branch_in as branch_in
from shipmill.policy.table import branch_name as branch_name
from shipmill.policy.table import loads as loads
from shipmill.policy.table import raw as _parse
from shipmill.policy.trends import BASELINE as BASELINE
from shipmill.policy.trends import BUCKET_DAYS as BUCKET_DAYS
from shipmill.policy.trends import LOG_SIGMA as LOG_SIGMA
from shipmill.policy.trends import REPORT_SIGMA as REPORT_SIGMA
from shipmill.policy.trends import Series as Series
from shipmill.policy.trends import TrendsConfig as TrendsConfig


def config_path(root: Path) -> Path:
    """The file shipmill reads its settings from: .github/shipmill.toml"""
    path = root / CONFIG_PATH
    if not path.is_file():
        raise ShipmillError(f"no release policy at {path}")
    return path


def read(path: Path) -> Mapping[str, Any]:
    """The file's TOML; a syntax error names the file"""
    return loads(path.read_text(encoding="utf-8"), str(path))


def read_unchecked(path: Path) -> Mapping[str, Any]:
    """The file's TOML with no requires check, for a reader of one table that a newer config
    must not stop (S-038-4: the credential helpers read [product] alone); a syntax error still
    names the file"""
    return loads_unchecked(path.read_text(encoding="utf-8"), str(path))


def loads_unchecked(text: str, where: str) -> Mapping[str, Any]:
    """text's TOML with no requires check, as `read_unchecked` reads a file: for another
    repo's config, read for one table (spec 038's doctor); a syntax error names where"""
    return _parse(text, where)


def policy_branch(root: Path) -> str | None:
    """The top-level `branch` the checkout's config sets, the branch releases land on, which
    the landing checks compare against (#694); None without a config or without the key. Read
    alone, with no requires check, as a reader of one key a newer config must not stop"""
    path = root / CONFIG_PATH
    if not path.is_file():
        return None
    return branch_in(path.read_text(encoding="utf-8"), str(path))
