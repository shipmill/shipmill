"""The merge methods a repository's settings allow (spec 072)"""

from dataclasses import dataclass
from typing import Any

from shipmill.domain.errors import ShipmillError


@dataclass(frozen=True, slots=True)
class MergeMethods:
    """Which merge methods the repo's settings allow, as `GET /repos/<owner>/<repo>` gives them
    (Settings > General > Pull Requests): allow_squash_merge and allow_merge_commit"""

    squash: bool
    merge: bool

    @classmethod
    def parse(cls, found: Any) -> MergeMethods:
        """A field GitHub gave no boolean for stops it: the method's setting can't be told"""
        if not isinstance(found, dict):
            raise ShipmillError(f"gh api of the repo printed {str(found)[:300]}, not a repo")

        def allowed(key: str) -> bool:
            value = found.get(key)
            if not isinstance(value, bool):
                raise ShipmillError(
                    f"GitHub gave the repo's {key} as {value!r}, not true or false, so the merge methods it allows "
                    "can't be told (spec 072)"
                )
            return value

        return cls(allowed("allow_squash_merge"), allowed("allow_merge_commit"))
