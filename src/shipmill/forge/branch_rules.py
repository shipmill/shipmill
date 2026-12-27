"""The one reader of a branch's rules, `RulesReader` through gh (S-175-13)"""

import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.branch_rules import Classic, Unreadable
from shipmill.forge import call
from shipmill.forge.gh_run import budget_folder

_HTTP = re.compile(r"\bHTTP (\d{3})\b")


class GhRules:
    """RulesReader through the person's gh"""

    def __init__(self, root: Path, gh: str = "gh", ledger: Path | None = None) -> None:
        self.root = root
        self.gh = gh
        self.ledger = ledger  # the host's budget folder each call records in (spec 155), None the real one

    def _api(self, path: str) -> Any:
        proc = call(
            [self.gh, "api", path],
            self.root,
            folder=lambda given: budget_folder(given, Path.home()) if self.ledger is None else self.ledger,
        )
        if proc.returncode != 0:
            message = proc.stderr.strip()[:300]
            status = _HTTP.search(proc.stderr)
            if status is not None and int(status[1]) in {403, 404}:
                raise Unreadable(f"GET {path} answered {status[1]}: {message}")
            raise ShipmillError(f"gh api {path} failed: {message}")
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError:
            raise ShipmillError(f"gh api {path} printed no JSON") from None

    def _list(self, path: str) -> Sequence[Mapping[str, Any]]:
        found = self._api(path)
        if not isinstance(found, list) or not all(isinstance(item, dict) for item in found):
            raise ShipmillError(f"gh api {path} printed something other than a list of objects")
        return found

    def branch_rules(self, repo: str, branch: str) -> Sequence[Mapping[str, Any]]:
        return self._list(f"repos/{repo}/rules/branches/{branch}?per_page=100")

    def ruleset(self, repo: str, ruleset_id: int) -> Mapping[str, Any]:
        found = self._api(f"repos/{repo}/rulesets/{ruleset_id}")
        if not isinstance(found, dict):
            raise ShipmillError(f"gh api repos/{repo}/rulesets/{ruleset_id} printed something other than an object")
        return found

    def rulesets(self, repo: str) -> Sequence[Mapping[str, Any]]:
        return self._list(f"repos/{repo}/rulesets?per_page=100")

    def protection(self, repo: str, branch: str) -> Classic:
        path = f"repos/{repo}/branches/{branch}/protection"
        try:
            found = self._api(path)
        except Unreadable as exc:  # GitHub's 404 tells an unprotected or a missing branch by its message
            if "Branch not protected" in str(exc):
                return Classic(True, None)
            if "Branch not found" in str(exc):
                return Classic(False, None)
            raise
        if not isinstance(found, dict):
            raise ShipmillError(f"gh api {path} printed something other than an object")
        return Classic(True, found)
