"""The rules GitHub holds for a branch and its tags: rulesets and classic protection (spec 054), as
`merge-checks`, `decide classify` and doctor's rows read them"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from shipmill.domain.errors import ShipmillError


class Unreadable(ShipmillError):
    """A read GitHub answered 403 or 404: a login without admin, or no such thing"""


@dataclass(frozen=True, slots=True)
class Classic:
    """A branch's classic protection: exists says the branch is on GitHub, body is the
    protection, None when the branch has none"""

    exists: bool
    body: Mapping[str, Any] | None


class RulesReader(Protocol):
    """What the landing row reads, with the person's gh; each raises Unreadable on a 403 or a
    404, another ShipmillError when gh fails otherwise"""

    def branch_rules(self, repo: str, branch: str) -> Sequence[Mapping[str, Any]]:
        """GET repos/<repo>/rules/branches/<branch>: every active rule on the branch"""
        ...

    def ruleset(self, repo: str, ruleset_id: int) -> Mapping[str, Any]:
        """GET repos/<repo>/rulesets/<id>: its conditions, rules, and bypass actors"""
        ...

    def rulesets(self, repo: str) -> Sequence[Mapping[str, Any]]:
        """GET repos/<repo>/rulesets: the repository's rulesets, its organization's included"""
        ...

    def protection(self, repo: str, branch: str) -> Classic:
        """GET repos/<repo>/branches/<branch>/protection"""
        ...


def ref_matches(pattern: str, ref: str) -> bool:
    """Whether a ruleset's ref_name pattern matches ref: ~ALL matches every ref, ** any path,
    * and ? one segment's characters, as GitHub's fnmatch does"""
    if pattern == "~ALL":
        return True
    parts = re.split(r"(\*\*|\*|\?)", pattern)
    wild = {"**": ".*", "*": "[^/]*", "?": "[^/]"}
    return re.fullmatch("".join(wild.get(p, re.escape(p)) for p in parts), ref) is not None
