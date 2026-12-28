"""The branch a release commit waits on while CI runs, from `prepare`'s push to `cleanup`'s delete"""

from shipmill.domain.release.version import Version

WORK_PREFIX = "shipmill/"
BLOCKING_BRANCH = WORK_PREFIX.rstrip("/")
"""A branch named the prefix itself blocks every work branch: git can't hold both refs/heads/X and
refs/heads/X/..."""


def work_branch(version: Version) -> str:
    return f"{WORK_PREFIX}{version.tag}"


def blocked(work: str) -> str:
    """The problem and the fix when origin's BLOCKING_BRANCH stands in the way of a work branch"""
    return f"origin has a branch '{BLOCKING_BRANCH}', which blocks the work branch {work}; delete or rename it"
