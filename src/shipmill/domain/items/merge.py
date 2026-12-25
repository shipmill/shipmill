"""A merge gh's arguments ask for, read once by `forge.gh_merge` for the merge's operation (spec 171
section 3): which pull request, and what `gh pr merge`'s flags say of the method and the body"""

from dataclasses import dataclass

PLACEHOLDER = ("{owner}", "{repo}")
"""gh api fills them with the current repo"""


@dataclass(frozen=True, slots=True)
class Merge:
    """A merge gh's arguments ask for: the pull request by number, or by the selector gh
    resolves (a branch; None for the current branch's), in repo (owner/name; None for the
    repo gh picks: GH_REPO, else the checkout's)"""

    command: str  # as the refusal names it, such as `gh pr merge`
    number: int | None
    selector: str | None
    repo: str | None  # gh api's {owner} and {repo} placeholders kept, for target to fill

    def target(self, default: str) -> str:
        """The repo the merge is in: repo, its placeholders filled from default, else default"""
        if self.repo is None:
            return default
        owner, name = self.repo.split("/")
        default_owner, default_name = default.split("/")
        owner = default_owner if owner == PLACEHOLDER[0] else owner
        return f"{owner}/{default_name if name == PLACEHOLDER[1] else name}"


@dataclass(frozen=True, slots=True)
class MergeFlags:
    """What the credit reads of `gh pr merge`'s flags: the method, the body given by --body or
    by --body-file (its path, `-` for stdin), and whether it only turns auto-merge off"""

    method: str | None  # squash, merge, or rebase; None when no flag names one
    body: str | None
    body_file: str | None
    disable_auto: bool
