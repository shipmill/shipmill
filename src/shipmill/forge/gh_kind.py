"""Spec 155, Kinds: the one kind of each gh call, from its words alone, which decides what runs
again after a failure (D-188). A read changes nothing; an idempotent write sets a target state,
so running it twice is the same as once; a marked write creates something (a comment, an issue,
a pull request) and runs again only after a read shows its marker absent; a once write is
anything else, and runs again only when GitHub refused it before any request went through.

Spec 166, F-4: this module owns how gh's words read (`is_read`, `api_endpoint`, `api_flags`,
spec 037's read list, `shipmill gh`'s) and the retry rules that read them (`retried`,
`unsure`, `WRITE_UNSURE`, `on_terminal`, `reads_stdin`)"""

import sys
from collections.abc import Mapping, Sequence
from enum import StrEnum

from shipmill.forge import gh_call
from shipmill.forge.gh_output import API_HOST, LABELS_POST, MARKED_POSTS


class Kind(StrEnum):
    READ = "read"
    IDEMPOTENT = "idempotent"
    MARKED = "marked"
    ONCE = "once"

    @property
    def write(self) -> bool:
        return self is not Kind.READ


# gh commands whose every run sets a target state; a close or reopen given a comment also posts
# it, so it is idempotent only without one (`comments`)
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


def has_flag(args: Sequence[str], flag: str) -> bool:
    """Whether gh's args before `--` carry flag, alone or as `flag=value`. A value spelled as the
    flag reads as the flag, which only ever moves a call to a kind that runs again less"""
    head = args[: list(args).index("--")] if "--" in args else args
    return any(arg == flag or arg.startswith(f"{flag}=") for arg in head)


# The flags of gh's close and reopen that take a value; any other is a switch
_CLOSE_LONG = frozenset({"--comment", "--duplicate-of", "--reason", "--repo"})
_CLOSE_SHORT = frozenset("crR")


def comments(args: Sequence[str]) -> bool:
    """#3343: whether a close's or reopen's args (those after the subcommand) give a comment, as
    `--comment` or `-c` in any form gh reads: its value joined, after `=`, or next, behind other
    short switches too (`-dc text`)"""
    _, flags = scan(args, _CLOSE_LONG, _CLOSE_SHORT)
    return any(name in ("-c", "--comment") for name, _ in flags)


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
    if pair in _SETS:  # an edit's -c is no comment (`gh label edit -c` is its color)
        closes = pair[1] in ("close", "reopen")
        return Kind.ONCE if closes and comments(words[2:]) else Kind.IDEMPOTENT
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
    if LABELS_POST.fullmatch(endpoint):
        return Kind.IDEMPOTENT
    bodied = any(name.partition("=")[0] == "body" for name in fields) or has_input
    if bodied and any(pattern.fullmatch(endpoint) for pattern in MARKED_POSTS):
        return Kind.MARKED
    return Kind.ONCE


def one_request(args: Sequence[str]) -> bool:
    """Whether gh's args make one request: `gh api` without --paginate. Any other command may make
    several, and a refusal partway leaves the ones before it done"""
    return list(args[:1]) == ["api"] and "--paginate" not in args


# -- gh's words as gh reads them, of `shipmill gh` (S-030-13, S-037-4, S-037-5) ----------------

# The flags of `gh api` that take a value, as gh's own parser reads them; any other flag is a switch
API_LONG = frozenset(
    {
        "--cache",
        "--field",
        "--header",
        "--hostname",
        "--input",
        "--jq",
        "--method",
        "--preview",
        "--raw-field",
        "--template",
    }
)
API_SHORT = frozenset("FHqXpft")
METHOD_FLAGS = ("-X", "--method")


def scan(
    args: Sequence[str], long_values: frozenset[str], short_values: frozenset[str]
) -> tuple[list[str], list[tuple[str, str]]]:
    """gh's positional arguments and its flags with their values, in order. A value flag takes
    the next argument, or its rest after `=` (or, for a short one, after its letter); nothing
    after `--` is a flag"""
    positional: list[str] = []
    flags: list[tuple[str, str]] = []
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            positional.extend(args[index:])
            break
        if arg.startswith("--"):
            name, equals, value = arg.partition("=")
            if name in long_values and not equals and index < len(args):
                value, index = args[index], index + 1
            flags.append((name, value))
        elif arg.startswith("-") and len(arg) > 1:
            for at, letter in enumerate(arg[1:], start=2):
                if letter not in short_values:
                    flags.append((f"-{letter}", ""))
                    continue
                value = arg[at:].removeprefix("=")
                if not value and index < len(args):
                    value, index = args[index], index + 1
                flags.append((f"-{letter}", value))
                break
        else:
            positional.append(arg)
    return positional, flags


# A group reads with the subcommands named, or with any (None). Every command not named here
# is a write, so a gh subcommand added later is refused until it is listed: `shipmill gh` fails
# safe, where the delivery hook's is_gh_write fails open (D-54)
HOST_READS: Mapping[str, frozenset[str] | None] = {
    "help": None,
    "version": None,
    "status": None,
    "search": None,
    "issue": frozenset({"list", "view", "status"}),
    "pr": frozenset({"list", "view", "status", "diff", "checks"}),
    "release": frozenset({"list", "view", "download"}),
    "label": frozenset({"list"}),
    "run": frozenset({"list", "view", "watch", "download"}),
    "workflow": frozenset({"list", "view"}),
    "repo": frozenset({"view", "list", "clone"}),
    "secret": frozenset({"list"}),
    "variable": frozenset({"list", "get"}),
    "cache": frozenset({"list"}),
    "ruleset": frozenset({"list", "view", "check"}),
    "gist": frozenset({"list", "view"}),
    "org": frozenset({"list"}),
    "project": frozenset({"list", "view", "field-list", "item-list"}),
    "auth": frozenset({"status", "token"}),
    "config": frozenset({"get", "list"}),
    "alias": frozenset({"list"}),
    "extension": frozenset({"list"}),
    # it waits for events for minutes, so as a write it would hold the bucket's write turn as long (#3808);
    # the subscription it makes or reuses is its account's own and ends by itself
    "event": frozenset({"listen"}),
}
NESTED_READS: Mapping[tuple[str, str], frozenset[str]] = {  # a subcommand with its own
    ("event", "subscription"): frozenset({"list", "view"}),
}
READ_METHODS = frozenset({"GET", "HEAD"})
API_FIELDS = frozenset({"-f", "-F", "--field", "--raw-field"})


def is_read(args: Sequence[str]) -> bool:
    """Whether gh's args only read, by the list spec 037 names; anything else is a write. The
    command comes first, its subcommand right after it and that one's own next, as `product_refusal` reads them, so
    no flag can make gh run another subcommand than the one checked; `--help` makes nothing a
    read. Only the arguments before `--` name the command"""
    if not args:
        return True  # gh alone prints its help
    head = list(args[: args.index("--")]) if "--" in args else list(args)
    if head == ["--version"]:
        return True
    if not head or head[0].startswith("-"):
        return False
    group = head[0]
    if group == "api":
        return _api_read(args[1:])
    if group not in HOST_READS:
        return False
    subs = HOST_READS[group]
    if subs is None or (len(head) > 1 and head[1] in subs):
        return True
    return len(head) > 2 and head[2] in NESTED_READS.get((group, head[1]), frozenset())


def api_endpoint(args: Sequence[str]) -> str:
    """The endpoint `gh api`'s args (those after `api`) name, its host and slashes stripped and
    in lower case, as `_api_read` reads it; empty when none is given"""
    positional, _ = scan(args, API_LONG, API_SHORT)
    return API_HOST.sub("", positional[0]).strip("/").lower() if positional else ""


def api_flags(args: Sequence[str]) -> tuple[str | None, list[str], bool]:
    """`gh api`'s args (those after `api`) as gh reads them: its last -X/--method (None without
    one), its fields as given (`name=value`), and whether it passes --input"""
    _, flags = scan(args, API_LONG, API_SHORT)
    methods = [value for name, value in flags if name in METHOD_FLAGS]
    fields = [value for name, value in flags if name in API_FIELDS]
    return (methods[-1] if methods else None), fields, any(name == "--input" for name, _ in flags)


def _api_read(args: Sequence[str]) -> bool:
    """`gh api`: GET or HEAD, given with -X/--method or implied (no field and no --input, which
    make gh POST); graphql only with every query given inline and none holding a mutation, since
    a query from a file (`-F query=@file`) or --input isn't read here"""
    positional, flags = scan(args, API_LONG, API_SHORT)
    fields = [value for name, value in flags if name in API_FIELDS]
    has_input = any(name == "--input" for name, _ in flags)
    endpoint = API_HOST.sub("", positional[0]).strip("/").lower() if positional else ""
    if endpoint == "graphql":
        queries = [
            (name, value.partition("=")[2])
            for name, value in flags
            if name in API_FIELDS and value.partition("=")[0] == "query"
        ]
        from_file = any(name in ("-F", "--field") and query.startswith("@") for name, query in queries)
        return not has_input and not from_file and not any("mutation" in query for _, query in queries)
    methods = [value for name, value in flags if name in METHOD_FLAGS]
    if methods:
        return methods[-1].upper() in READ_METHODS
    return not fields and not has_input


# -- the retry rules that read them, lifted from github_budget (#2490, #2670) ---------


def on_terminal() -> bool:
    """Whether shipmill's stdin, stdout, or stderr is a terminal, where gh prints its tables,
    colours, and prompts, so its stdio is left alone"""
    return any(stream is not None and stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr))


WRITE_UNSURE = (
    "shipmill gh: {command} failed on a transient GitHub or network error and was not run again, since it may "
    "have gone through; read the item before you retry it (`gh issue view <n> --comments`, `gh pr view <n> "
    "--comments`, or `gh api repos/<owner>/<repo>/issues/<n>/comments`), and if the network is down wait a "
    "minute first (docs/retry-policy.md)"
)
STREAMS = ("--paginate", "--watch")  # flags whose output comes as it goes, so it is never captured


def reads_stdin(args: Sequence[str]) -> bool:
    """Whether gh's args read its stdin: a `-` value (`--body-file -`, `--input -`, `-F -`) or a
    field's `@-`"""
    return any(arg == "-" or arg.endswith("@-") or arg.endswith("=-") for arg in args)


def retried(argv: Sequence[str]) -> bool:
    """Whether gh's argv is a read gh_call.run runs again (its `gh_read`: a list or view, a GET
    through gh api, a GraphQL query) that `is_read` takes for a read too, so a GraphQL query from
    a file or one naming a mutation past its first word is never run twice; save one whose output
    streams (`--paginate`, `--watch`) and one that reads its stdin, which went to the first run
    (`reads_stdin`)"""
    words = list(argv)
    if any(word == flag or word.startswith(f"{flag}=") for word in words for flag in STREAMS):
        return False
    return bool(gh_call.gh_read(words)) and is_read(words[1:]) and not reads_stdin(words[1:])


def unsure(argv: Sequence[str], code: int, stderr: str) -> bool:
    """Whether a write gh ran failed on a transient error (a 5xx, a timeout, a reset or refused
    connection, a cut-off response), after which it may have gone through; never a read, a
    success, or a failure GitHub answered with a 4xx"""
    if code == 0 or is_read(argv[1:]) or gh_call.GH_CLIENT_ERROR.search(stderr):
        return False
    return gh_call.GH_TRANSIENT.search(stderr) is not None
