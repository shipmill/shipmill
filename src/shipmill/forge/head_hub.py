"""`domain.items.head_hub` on GitHub, every call through one `Writer`"""

import datetime as dt
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.check_entries import newest_checks
from shipmill.domain.gate.merge_verdict import GREEN, Check, GateError
from shipmill.domain.grammar import SHA
from shipmill.domain.items.head_hub import HeadChecks, PullHead
from shipmill.forge.check_reads import rollup_entries
from shipmill.forge.writer import Writer


class HeadHub:
    def __init__(self, writer: Writer) -> None:
        self._writer = writer

    @property
    def repo(self) -> str:
        return self._writer.repo

    def pull_head(self, number: int) -> PullHead:
        words = ("pr", "view", str(number), "-R", self.repo, "--json", "headRefOid,statusCheckRollup")
        try:
            view = json.loads(self._writer.read(*words))
        except json.JSONDecodeError:
            view = None
        sha = view.get("headRefOid") if isinstance(view, dict) else None
        if not isinstance(sha, str) or SHA.fullmatch(sha) is None:
            raise ShipmillError(f"gh pr view {number} named no head, so a question there can't name it")
        try:
            return PullHead(sha, _tally(view.get("statusCheckRollup") or []))
        except GateError as error:
            raise ShipmillError(f"the checks of #{number} can't be read: {error}") from None

    def pull_updated(self, number: int) -> dt.datetime:
        words = ("pr", "view", str(number), "-R", self.repo, "--json", "updatedAt")
        try:
            return dt.datetime.fromisoformat(json.loads(self._writer.read(*words))["updatedAt"]).astimezone(dt.UTC)
        except ValueError, TypeError, KeyError:
            raise ShipmillError(f"gh pr view {number} named no time it was updated at") from None


def _tally(rollup: Sequence[Mapping[str, Any]]) -> HeadChecks:
    """The newest run of each check, as the merge gate picks it, so a run that a newer one replaced
    counts for nothing (#2968)"""
    ends = Counter(_end(check) for check in newest_checks(rollup_entries(dict(entry) for entry in rollup)))
    return HeadChecks(**ends)


def _end(check: Check) -> str:
    if not check.done or check.conclusion == "EXPECTED":  # a required status nobody has posted yet
        return "pending"
    if check.conclusion not in GREEN:
        return "failed"
    return "passed" if check.conclusion == "SUCCESS" else check.conclusion.lower()
