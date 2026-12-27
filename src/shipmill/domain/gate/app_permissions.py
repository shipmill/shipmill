"""The App's permissions (spec 004): the table a session's token asks for, each narrower table (the product's,
a component's, the tick's, the land's and the notice's), the optional ones (D-77), and a narrowed
`app-token`'s own (D-90). An access word is GitHub's; nothing here asks GitHub"""

import enum
from collections.abc import Callable, Mapping, Sized
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError


class Access(enum.StrEnum):
    READ = "read"
    WRITE = "write"

    def covers(self, need: Access) -> bool:
        """write covers read"""
        return self is Access.WRITE or need is Access.READ


@dataclass(frozen=True, slots=True)
class Permission:
    key: str  # the name GitHub's API gives it
    label: str  # the name GitHub's settings page gives it
    access: Access
    serves: str = ""  # an optional permission's use, which its warning names

    def named(self) -> str:
        return f"{self.label}: {self.access}"


@dataclass(frozen=True, slots=True, kw_only=True)
class OptionalPermission(Permission):
    """D-77, spec 060: a permission the App asks for beyond PERMISSIONS, with the check saying
    whether a repo's config turns on what it serves. The warnings name it, needed or not; the
    gate's notice files an item for it only where a config needs it (D-9)"""

    needed: Callable[[Declares], bool]
    by: str  # the config that turns it on, as the notice's item names it for each repo (spec 060)


class Declares(Protocol):
    """What an optional permission's check reads of a repo's config: the environments it declares"""

    @property
    def environments(self) -> Sized: ...


def declares_environments(policy: Declares) -> bool:
    """Deployments: read's check: the config declares an environment, whose deployments the
    report reads"""
    return bool(policy.environments)


# The spec's table: what a session needs on the repo, and nothing more. installation()
# requires every one, so adding one here stops every gate whose installation hasn't
# accepted it (D-63); a new permission goes in OPTIONAL_PERMISSIONS instead (D-77)
PERMISSIONS = (
    Permission("contents", "Contents", Access.WRITE),
    Permission("pull_requests", "Pull requests", Access.WRITE),
    Permission("issues", "Issues", Access.WRITE),
    Permission("actions", "Actions", Access.WRITE),
    Permission("workflows", "Workflows", Access.WRITE),
    Permission("checks", "Checks", Access.READ),
    Permission("statuses", "Commit statuses", Access.READ),
    Permission("discussions", "Discussions", Access.READ),
    Permission("metadata", "Metadata", Access.READ),
)


# D-77: what the App asks for beyond PERMISSIONS. A session's token asks for one only where
# the installation grants it, and an installation without it still launches sessions;
# doctor and the gate's GitHub preflight name it as a warning saying what to accept. Each entry
# comes with its `needed` check (spec 060), so this table stays the one place one is added
OPTIONAL_PERMISSIONS: tuple[OptionalPermission, ...] = (
    OptionalPermission(
        "deployments",
        "Deployments",
        Access.READ,
        "the report reads the environments' deployments with it",
        needed=declares_environments,
        by="[environments]",
    ),
)


# Spec 038, D-47: the coordinator's second token, over the product's repos: it reads their code
# and items and files and links issues there; it never writes contents, pull requests, actions,
# or workflows
PRODUCT_PERMISSIONS = (
    Permission("contents", "Contents", Access.READ),
    Permission("issues", "Issues", Access.WRITE),
    Permission("pull_requests", "Pull requests", Access.READ),
    Permission("metadata", "Metadata", Access.READ),
)


# Spec 065, D-84: a component's read token, over its product's other repos: it reads their code,
# issues, and pull requests, and writes nothing anywhere
READ_PERMISSIONS = (
    Permission("contents", "Contents", Access.READ),
    Permission("issues", "Issues", Access.READ),
    Permission("pull_requests", "Pull requests", Access.READ),
    Permission("metadata", "Metadata", Access.READ),
)


# Spec 093: the tick's read token, over the gate's repo and the product's repos the watch reads
# there: it reads everything a tick reads and writes nothing. Each entry is a permission of the
# session's table at no more than its access (D-90's rule), so the App needs no new permission
TICK_READ_PERMISSIONS = (
    Permission("actions", "Actions", Access.READ),
    Permission("checks", "Checks", Access.READ),
    Permission("contents", "Contents", Access.READ),
    Permission("discussions", "Discussions", Access.READ),
    Permission("issues", "Issues", Access.READ),
    Permission("pull_requests", "Pull requests", Access.READ),
    Permission("statuses", "Commit statuses", Access.READ),
    Permission("metadata", "Metadata", Access.READ),
)


# D-77: the tick's read token asks deployments read too, only where the installation grants it
TICK_OPTIONAL_PERMISSIONS: tuple[Permission, ...] = tuple(
    p for p in OPTIONAL_PERMISSIONS if p.key == "deployments" and p.access is Access.READ
)


# Spec 054: the token `shipmill land --app-key` pushes the protected branches with: the release
# and sync commits, and a hotfix's cherry-picked merges, which may touch .github/workflows/
LAND_PERMISSIONS = (
    Permission("contents", "Contents", Access.WRITE),
    Permission("workflows", "Workflows", Access.WRITE),
)


# Spec 060, S-060-14: the permission notice's token over the whole installation reads its repos,
# their configs, and their issues, and writes nothing
NOTICE_PERMISSIONS = (
    Permission("metadata", "Metadata", Access.READ),
    Permission("contents", "Contents", Access.READ),
    Permission("issues", "Issues", Access.READ),
)


# D-90: what `shipmill app-token --permission` may name: the session's table and its optional
# permissions (D-77), each at no more than its access there
_NARROWABLE: dict[str, Permission] = {p.key: p for p in PERMISSIONS + OPTIONAL_PERMISSIONS}


# GitHub grants it to every installation token, asked or not
IMPLIED = Permission("metadata", "Metadata", Access.READ)


def _narrow_refusal(given: str, reason: str) -> ShipmillError:
    return ShipmillError(f"--permission {given!r}: {reason}; no token was asked for (D-90)")


@dataclass(frozen=True, slots=True)
class Narrowing:
    """D-90: the permissions a narrowed `shipmill app-token` asks GitHub for instead of a
    session's table: each one the table knows, at no more than the table's access, one per
    name, sorted by name. Its token is cached apart from the session's `app-token.json`"""

    permissions: tuple[Permission, ...]

    def __post_init__(self) -> None:
        keys = [p.key for p in self.permissions]
        if not keys or keys != sorted(set(keys)):
            raise ShipmillError("a narrowed token asks for one or more permissions, each named once, sorted by name")
        for p in self.permissions:
            known = _NARROWABLE.get(p.key)
            if known is None or not known.access.covers(p.access):
                raise ShipmillError(f"a narrowed token asks for no permission beyond the App's table, got {p.named()}")

    @classmethod
    def parse(cls, given: tuple[str, ...]) -> Narrowing:
        """The repeatable `--permission <name>=<read|write>`; a malformed one, a name the table
        doesn't know, an access word but read or write, an access above the table's, or one
        name at two accesses raises before any request. The same one twice is one"""
        chosen: dict[str, Permission] = {}
        for each in given:
            name, equals, word = each.partition("=")
            if not equals or not name or "=" in word:
                raise _narrow_refusal(each, "it is <name>=<read|write>, such as contents=write")
            known = _NARROWABLE.get(name)
            if known is None:
                raise _narrow_refusal(each, f"the App's table has no {name!r}; it has {', '.join(sorted(_NARROWABLE))}")
            if word not in (Access.READ.value, Access.WRITE.value):
                raise _narrow_refusal(each, f"the access is read or write, not {word!r}")
            access = Access(word)
            if not known.access.covers(access):
                raise _narrow_refusal(each, f"the App's table has {known.named()}, and a token asks for no more")
            prior = chosen.get(name)
            if prior is not None and prior.access is not access:
                raise _narrow_refusal(each, f"{name} is also asked as {prior.access}; name it once")
            chosen[name] = Permission(known.key, known.label, access, known.serves)
        if not chosen:
            raise ShipmillError("--permission names no permission; no token was asked for (D-90)")
        return cls(tuple(chosen[key] for key in sorted(chosen)))

    @property
    def cache(self) -> str:
        """The token's cache file, beside the session's `app-token.json` and never it, nor a
        product or read token's: each part is a table's name and its access, sorted by name"""
        return "app-token-" + "-".join(f"{p.key}-{p.access}" for p in self.permissions) + ".json"


def missing(granted: Mapping[str, Access], table: tuple[Permission, ...] = PERMISSIONS) -> list[Permission]:
    """The table's permissions the installation lacks, or grants only read where write is needed"""
    return [p for p in table if (have := granted.get(p.key)) is None or not have.covers(p.access)]


ACCESS_WORDS = {"read": Access.READ, "write": Access.WRITE, "admin": Access.WRITE}  # admin covers write
