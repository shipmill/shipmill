"""Spec 155, Kinds: the one kind of each gh call, from its words alone, which decides what runs
again after a failure (D-188). A read changes nothing; an idempotent write sets a target state,
so running it twice is the same as once; a marked write creates something (a comment, an issue,
a pull request) and runs again only after a read shows its marker absent; a once write is
anything else, and runs again only when GitHub refused it before any request went through"""

import re
from collections.abc import Sequence
from enum import StrEnum

from shipmill.app_gh import api_endpoint, api_flags, is_read


class Kind(StrEnum):
    READ = "read"
    IDEMPOTENT = "idempotent"
    MARKED = "marked"
    ONCE = "once"

    @property
    def write(self) -> bool:
        return self is not Kind.READ


# gh commands whose every run sets a target state; with --comment they also post one, so they
# are idempotent only without it
_SETS = frozenset(
    {
        ("issue", "edit"),
        ("pr", "edit"),
        ("release", "edit"),
        ("label", "edit"),
        ("issue", "close"),
        ("issue", "reopen"),
        ("pr", "close"),
        ("pr", "reopen"),
        ("pr", "ready"),
    }
)
_CREATES = frozenset({("issue", "comment"), ("pr", "comment"), ("issue", "create"), ("pr", "create")})
_IDEMPOTENT_METHODS = frozenset({"PUT", "PATCH", "DELETE"})
# `gh api` POST endpoints that create a comment, an issue, or a pull request, and the one POST
# that only adds labels, which adds nothing for a label already there
_MARKED_POSTS = (
    re.compile(r"repos/[^/]+/[^/]+/issues"),
    re.compile(r"repos/[^/]+/[^/]+/pulls"),
    re.compile(r"repos/[^/]+/[^/]+/issues/\d+/comments"),
)
_LABELS_POST = re.compile(r"repos/[^/]+/[^/]+/issues/\d+/labels")


def has_flag(args: Sequence[str], flag: str) -> bool:
    """Whether gh's args before `--` carry flag, alone or as `flag=value`. A value spelled as the
    flag reads as the flag, which only ever moves a call to a kind that runs again less"""
    head = args[: list(args).index("--")] if "--" in args else args
    return any(arg == flag or arg.startswith(f"{flag}=") for arg in head)


def kind(args: Sequence[str]) -> Kind:
    """S-155: the kind of gh's args (those after gh), by spec 155's table"""
    if is_read(args):
        return Kind.READ
    words = list(args)
    if words[:1] == ["api"]:
        return _api_kind(words[1:])
    pair = (words[0], words[1]) if len(words) > 1 else (words[0], "")
    if pair in _CREATES:
        if pair[1] == "comment" and has_flag(words, "--edit-last"):
            return Kind.IDEMPOTENT
        return Kind.MARKED
    if pair in _SETS:
        return Kind.ONCE if has_flag(words, "--comment") else Kind.IDEMPOTENT
    if pair == ("label", "create"):
        return Kind.IDEMPOTENT if has_flag(words, "--force") or has_flag(words, "-f") else Kind.ONCE
    if pair == ("pr", "merge"):
        pinned = has_flag(words, "--match-head-commit") or has_flag(words, "--auto")
        return Kind.IDEMPOTENT if pinned else Kind.ONCE
    return Kind.ONCE


def _api_kind(args: Sequence[str]) -> Kind:
    """A `gh api` write: PUT, PATCH, or DELETE of one request is idempotent, and so is a POST that
    adds labels; a POST that creates a comment, an issue, or a pull request with its body in a
    field is marked; anything else (a GraphQL mutation, a --paginate write, another POST) runs once"""
    if "--paginate" in args:
        return Kind.ONCE
    endpoint = api_endpoint(args)
    if endpoint == "graphql":
        return Kind.ONCE
    method, fields, has_input = api_flags(args)
    verb = (method or ("POST" if fields or has_input else "GET")).upper()
    if verb in _IDEMPOTENT_METHODS:
        return Kind.IDEMPOTENT
    if verb != "POST":
        return Kind.ONCE
    if _LABELS_POST.fullmatch(endpoint):
        return Kind.IDEMPOTENT
    bodied = any(name.partition("=")[0] == "body" for name in fields) or has_input
    if bodied and any(pattern.fullmatch(endpoint) for pattern in _MARKED_POSTS):
        return Kind.MARKED
    return Kind.ONCE


def one_request(args: Sequence[str]) -> bool:
    """Whether gh's args make one request: `gh api` without --paginate. Any other command may make
    several, and a refusal partway leaves the ones before it done"""
    return list(args[:1]) == ["api"] and "--paginate" not in args
