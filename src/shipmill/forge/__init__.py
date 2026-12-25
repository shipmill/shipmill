"""v2's forge (spec 166 section 8): GitHub's reads and the one call path every gh call takes,
`forge.call`, lifted from `GitHubReads`, `item_list`, `item_facts`, `github_budget`, `gh_call`,
`call_ledger`, `gh_kind` and `scripts/gh_call.py` in 4.0's eighth to tenth pull requests. It
imports `domain`, `policy`, `host` and itself, never `ops` and never `store`.

The call path: `call` (`forge.call_path`, F-2), the budget (`forge.budget`, its per-bucket
record `BudgetRecord`, F-3, and a call it holds back `BudgetHold`, O-9), the call ledger
(`forge.call_ledger`), the kinds and the retry rules (`forge.gh_kind`, F-4), gh_call.py's rules
(`forge.gh_call`, F-6) and the reading of gh's output (`forge.gh_output`, F-9).
`RelationFailed` names a native relation's failure (O-8).

The names load on first use, so a reader of `forge`'s reads (`item_rules` through
`forge.item_facts`) loads no process or command-line module with the call path (#3114)"""

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from shipmill.forge.budget import BudgetHold as BudgetHold
    from shipmill.forge.budget import BudgetRecord as BudgetRecord
    from shipmill.forge.call_path import call as call
    from shipmill.forge.relation import RelationFailed as RelationFailed

_LAZY = {
    "BudgetHold": "shipmill.forge.budget",
    "BudgetRecord": "shipmill.forge.budget",
    "call": "shipmill.forge.call_path",
    "RelationFailed": "shipmill.forge.relation",
}


def __getattr__(name: str) -> object:
    """`forge.call`, `forge.BudgetRecord`, `forge.BudgetHold` and `forge.RelationFailed`, each
    imported from its module the first time it is read"""
    module = _LAZY.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    found = getattr(importlib.import_module(module), name)
    globals()[name] = found
    return found
