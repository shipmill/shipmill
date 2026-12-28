"""The rules GitHub holds for a branch and its tags: rulesets and classic protection (spec 054), as
`merge-checks`, `decide classify` and doctor's rows read them"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from shipmill.domain.errors import ShipmillError


class Unreadable(ShipmillError):
    """A read GitHub answered 403 or 404: a login without admin, or no such thing"""


@dataclass(frozen=True, slots=True)
class Classic:
    """A branch's classic protection: exists says the branch is on GitHub, body is the
    protection, None when the branch has none"""

    exists: bool
    body: Mapping[str, Any] | None


def ref_matches(pattern: str, ref: str) -> bool:
    """Whether a ruleset's ref_name pattern matches ref: ~ALL matches every ref, ** any path,
    * and ? one segment's characters, as GitHub's fnmatch does"""
    if pattern == "~ALL":
        return True
    parts = re.split(r"(\*\*|\*|\?)", pattern)
    wild = {"**": ".*", "*": "[^/]*", "?": "[^/]"}
    return re.fullmatch("".join(wild.get(p, re.escape(p)) for p in parts), ref) is not None
