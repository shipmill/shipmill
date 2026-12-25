"""v2's settings (spec 166 section 6): the whole of .github/shipmill.toml read into one typed
`Settings` by `load`, strictly (R-2, R-4, R-9, O-5), the raw read `raw` (R-14), the refused key
`RefusedKey` (O-10), and the section types and their parsers, lifted from `policy.py`, `config.py`,
`agents.py`, `autonomy.py`, `decide.py`, `environments.py`, `sandbox.py`, `land_window.py`,
`downstream.py`, `requires.py`, `schedule.py` and `roadmap.py`, the old ones left importing their names
back. This package exports every name an old module imported from `policy.py` (S-166-1).

It imports only `domain` and itself, and the old modules `ALLOWED` names (`tests/test_v2_imports.py`),
so `ops` can import it with no cycle; `tomllib` is imported only here (R-14).

The names load on first use, as `forge`'s do: an `__init__` that imported its modules would make
two threads importing the package for the first time, one through `__init__` and one through a
module of it (`autonomy` imports `policy.autonomy`), wait on each other's import lock and
fail with `_DeadlockError`, as the intake run's reads did beside its `state.watch` import"""

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shipmill.policy.refused_key import NOTHING as NOTHING
    from shipmill.policy.refused_key import KeyCode as KeyCode
    from shipmill.policy.refused_key import RefusedKey as RefusedKey
    from shipmill.policy.release import PRIORITY as PRIORITY
    from shipmill.policy.release import BumpConfig as BumpConfig
    from shipmill.policy.release import BumpFrom as BumpFrom
    from shipmill.policy.release import ChangelogConfig as ChangelogConfig
    from shipmill.policy.release import HooksConfig as HooksConfig
    from shipmill.policy.release import Lane as Lane
    from shipmill.policy.release import LaneRule as LaneRule
    from shipmill.policy.release import Mode as Mode
    from shipmill.policy.release import NoticesConfig as NoticesConfig
    from shipmill.policy.release import Style as Style
    from shipmill.policy.release import VersionFiles as VersionFiles
    from shipmill.policy.release import VersionLine as VersionLine
    from shipmill.policy.release import releases_off as releases_off
    from shipmill.policy.settings import Policy as Policy
    from shipmill.policy.settings import Settings as Settings
    from shipmill.policy.settings import judged as judged
    from shipmill.policy.settings import load as load
    from shipmill.policy.settings import read_settings as read_settings
    from shipmill.policy.table import CONFIG_PATH as CONFIG_PATH
    from shipmill.policy.table import Invalid as Invalid
    from shipmill.policy.table import Table as Table
    from shipmill.policy.table import UnknownKeys as UnknownKeys
    from shipmill.policy.table import Unparsed as Unparsed
    from shipmill.policy.table import raw as raw

    # declared for the type checker alone: a module `__getattr__` it saw would type every name
    # this package doesn't export as object, so a misspelled or dropped import would pass strict mypy
    SOAK_REMOVED: str
else:
    _LAZY = {
        **dict.fromkeys(("NOTHING", "KeyCode", "RefusedKey"), "shipmill.policy.refused_key"),
        **dict.fromkeys(
            (
                "PRIORITY",
                "BumpConfig",
                "BumpFrom",
                "ChangelogConfig",
                "HooksConfig",
                "Lane",
                "LaneRule",
                "Mode",
                "NoticesConfig",
                "Style",
                "VersionFiles",
                "VersionLine",
                "releases_off",
            ),
            "shipmill.policy.release",
        ),
        **dict.fromkeys(("Policy", "Settings", "judged", "load", "read_settings"), "shipmill.policy.settings"),
        **dict.fromkeys(("CONFIG_PATH", "Invalid", "Table", "UnknownKeys", "Unparsed", "raw"), "shipmill.policy.table"),
    }

    def __getattr__(name: str) -> object:
        """Each exported name, imported from its module the first time it is read. SOAK_REMOVED,
        the line a load raised for [lanes.stable] min_soak_days before spec 052: the old reader's
        catalogue holds it, so it is read from there when asked and `policy/` holds no catalogued
        key (R-4). It goes with the old reader at 4.6"""
        if name == "SOAK_REMOVED":
            from shipmill.policy import legacy

            return legacy.soak_removed()
        module = _LAZY.get(name)
        if module is None:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
        found = getattr(importlib.import_module(module), name)
        globals()[name] = found
        return found
