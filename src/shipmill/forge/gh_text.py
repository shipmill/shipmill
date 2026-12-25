"""gh's words for a plain text write, `issue`, `pr` and `api` spellings alike: read once into
`domain`'s `TextWrite`, said again with the body to send, and sent. A create whose body gh would take
from an editor, a browser or a file no one reads first is refused here, since it couldn't be marked"""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from urllib.parse import unquote

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Created
from shipmill.domain.items.item import Closed
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import LabelName, Labels
from shipmill.domain.items.text_write import Act, LabelMove, TextRecord, TextWrite, Went
from shipmill.domain.items.thread import Thread
from shipmill.domain.reference import ItemRef
from shipmill.forge import gh_output
from shipmill.forge.gh_kind import API_FIELDS, API_LONG, API_SHORT, METHOD_FLAGS, scan
from shipmill.forge.item_hub import read_thread

type BodyRead = Callable[[str, str], str]
"""A body flag and its path, `-` for stdin, in; the text out"""


@dataclass(frozen=True, slots=True)
class Flags:
    """The flags of one gh command that take a value, long and short; any other is a switch"""

    long: frozenset[str]
    short: frozenset[str]

    def __or__(self, other: Flags) -> Flags:
        return Flags(self.long | other.long, self.short | other.short)


def _flags(long: str, short: str) -> Flags:
    return Flags(frozenset(f"--{name}" for name in long.split()), frozenset(short))


COMMENT_FLAGS = _flags("body body-file repo", "bFR")  # and a review's, whose -a, -c and -r are switches
ISSUE_CREATE = _flags("assignee body body-file label milestone project recover repo template title", "abFlmpRTt")
PR_CREATE = ISSUE_CREATE | _flags("base head reviewer", "BHr")
CLOSE_FLAGS = _flags("comment reason duplicate-of repo", "crR")
EDIT_FLAGS = _flags(
    "add-assignee add-label add-project add-reviewer base body body-file milestone remove-assignee remove-label "
    "remove-project remove-reviewer repo title",
    "BbFmRt",
)
API = Flags(API_LONG, API_SHORT)
GROUP_FLAGS = {  # what finds the subcommand when a flag comes before it
    "issue": ISSUE_CREATE | COMMENT_FLAGS | CLOSE_FLAGS | EDIT_FLAGS,
    "pr": PR_CREATE | COMMENT_FLAGS | CLOSE_FLAGS | EDIT_FLAGS,
}
BODY_FLAGS = frozenset({"--body", "-b", "--body-file", "-F"})
_INLINE = frozenset({"--body", "-b", "--comment", "-c"})
_ACTS = {
    "comment": (Act.COMMENT, COMMENT_FLAGS),
    "create": (Act.CREATE, PR_CREATE),
    "new": (Act.CREATE, PR_CREATE),
    "edit": (Act.EDIT, EDIT_FLAGS),
    "close": (Act.CLOSE, CLOSE_FLAGS),
    "reopen": (Act.REOPEN, CLOSE_FLAGS),
    "review": (Act.REVIEW, COMMENT_FLAGS),
}
_REASONS = {"not planned": Closed.NOT_PLANNED, "not_planned": Closed.NOT_PLANNED, "duplicate": Closed.DUPLICATE}
PLACEHOLDER = ("{owner}", "{repo}")  # gh api fills them with the current repo
OPENS_PULL = "createPullRequest"  # the GraphQL mutation that opens a pull request
LABEL_KEYS = ("labels[]", "labels", "labels[][name]")  # gh api's fields that name a label
DECIDED_IN = "--decided-in"  # shipmill's own flag of `gh issue create`, never passed to gh


def split(
    args: Sequence[str], flags: Flags, take: Callable[[str, str], bool]
) -> tuple[list[str], list[tuple[str, str]], list[str]]:
    """args before any `--` less the flags take picks, with their values, read as gh reads them; the
    flags picked, in order; and args from `--` on. A short flag bundled with a picked one is kept
    (`-wb x` keeps `-w`). A flag with no value left is refused, as gh would"""
    kept: list[str] = []
    taken: list[tuple[str, str]] = []
    index = 0
    while index < len(args) and args[index] != "--":
        arg = args[index]
        index += 1
        if arg.startswith("--"):
            name, equals, value = arg.partition("=")
            takes = name in flags.long and not equals
            if takes and index == len(args):
                raise ShipmillError(f"gh's {name} needs a value")
            value = args[index] if takes else value
            if take(name, value):
                taken.append((name, value))
            else:
                kept.extend([arg, args[index]] if takes else [arg])
            index += 1 if takes else 0
            continue
        if not arg.startswith("-") or len(arg) == 1:
            kept.append(arg)
            continue
        for at, letter in enumerate(arg[1:], start=2):
            if letter not in flags.short:
                continue
            rest = arg[at:]
            if not rest and index == len(args):
                raise ShipmillError(f"gh's -{letter} needs a value")
            value = rest.removeprefix("=") if rest else args[index]
            if take(f"-{letter}", value):
                taken.append((f"-{letter}", value))
                kept.extend([arg[: at - 1]] if at > 2 else [])
            else:
                kept.extend([arg] if rest else [arg, args[index]])
            index += 0 if rest else 1
            break
        else:
            kept.append(arg)
    return kept, taken, list(args[index:])


def switched(flags: Sequence[tuple[str, str]], *names: str) -> bool:
    """Whether a switch in names is given and not turned off (`--web=false`)"""
    return any(name in names and value.lower() != "false" for name, value in flags)


def helped(flags: Sequence[tuple[str, str]]) -> bool:
    """Whether gh would print its help and write nothing"""
    return switched(flags, "-h", "--help")


def field(name: str, value: str) -> str | None:
    """The key of a gh api field flag's `key=value`; None for any other flag"""
    return value.partition("=")[0] if name in API_FIELDS and "=" in value else None


def endpoint(given: str) -> str:
    """gh api's endpoint as GitHub reads it: no host, leading slash, query or fragment, percent-decoded"""
    return unquote(gh_output.QUERY.split(gh_output.API_HOST.sub("", given).lstrip("/"), maxsplit=1)[0])


def path_parts(path: str) -> tuple[str, ...]:
    """An endpoint's parts as a server may read them, a host's among them: percent-decoded to the end, and empty,
    `.` and `..` parts resolved"""
    while (decoded := unquote(path)) != path:
        path = decoded
    found: list[str] = []
    for part in map(str.strip, path.replace("\\", "/").split("/")):
        if part == "..":
            del found[-1:]
        elif part not in ("", "."):
            found.append(part)
    return tuple(found)


def method(flags: Sequence[tuple[str, str]]) -> str:
    """The method gh api sends: its last -X/--method, else POST with a field or --input, else GET"""
    given = [value for name, value in flags if name in METHOD_FLAGS]
    if given:
        return given[-1].upper()
    return "POST" if any(name in API_FIELDS or name == "--input" for name, _ in flags) else "GET"


@dataclass(frozen=True, slots=True)
class TextCall:
    """gh's words for one write, and how they are said again: `kept` and `tail` are the words around its
    body, which goes back by `flag`. `plain` when the words as given carry a body that needs no change"""

    write: TextWrite
    given: tuple[str, ...]
    kept: tuple[str, ...]
    tail: tuple[str, ...]
    flag: str = "--body"
    plain: bool = False

    def words(self, body: str | None) -> list[str]:
        """gh's words with this body, None for a write that sends none"""
        if body is None or (self.plain and body == self.write.body):
            return list(self.given)
        said = ["-f", f"body={body}"] if self.flag == "body=" else [self.flag, body]
        return [*self.kept, *said, *self.tail]


def decided_in(args: Sequence[str]) -> tuple[int | None, list[str]]:
    """Spec 051: the record shipmill's `--decided-in <n>` names, and gh's words without it. Given to any
    command but `gh issue create`, twice, or with no number, it is refused"""
    head = list(args[: args.index("--")]) if "--" in args else list(args)
    if not any(arg == DECIDED_IN or arg.startswith(f"{DECIDED_IN}=") for arg in head):
        return None, list(args)
    refused = ShipmillError(
        f"{DECIDED_IN} is refused on gh {' '.join(a for a in head[:2] if not a.startswith(DECIDED_IN))}: it names the "
        "record that decided an issue, and only `gh issue create` takes it (spec 051); a pull request's decider comes "
        "from the issues its body closes, a merge's from its pull request"
    )
    if head[0] != "issue":
        raise refused
    kept, taken, tail = split(args, ISSUE_CREATE | Flags(frozenset({DECIDED_IN}), frozenset()), _is(DECIDED_IN))
    if not taken:  # only another flag's value, such as a title
        return None, list(args)
    rest = [*kept, *tail]
    positional, flags = scan(rest[1:], GROUP_FLAGS["issue"].long, GROUP_FLAGS["issue"].short)
    if not positional or positional[0] not in ("create", "new") or helped(flags):
        raise refused
    if len(taken) > 1:
        raise ShipmillError(f"{DECIDED_IN} is given {len(taken)} times; name the one record that decided this issue")
    number = gh_output.NUMBER.fullmatch(taken[0][1])
    if number is None:
        raise ShipmillError(
            f"{DECIDED_IN} is {taken[0][1]!r}; it takes the number of the issue or pull request that decided this "
            "issue, such as 793"
        )
    return int(number.group(1)), rest


def _is(*names: str) -> Callable[[str, str], bool]:
    return lambda name, _: name in names


# -- gh issue and gh pr --------------------------------------------------------------------------


def text_call(args: Sequence[str], default: str | None, read: BodyRead) -> TextCall | None:
    """The text write gh's words make; None for any other call. default is the repo gh works on when
    they name none, -R's already in it, and read gives a body file's text"""
    if not args or args[0] == "--":
        return None
    if args[0] == "api":
        return _api_call(args, default, read)
    if args[0] not in GROUP_FLAGS:
        return None
    group = GROUP_FLAGS[args[0]]
    positional, _ = scan(args[1:], group.long, group.short)
    if not positional or positional[0] not in _ACTS or (args[0], positional[0]) == ("issue", "review"):
        return None
    act, table = _ACTS[positional[0]]
    if act is Act.CREATE and args[0] == "issue":
        table = ISSUE_CREATE
    positional, flags = scan(args[1:], table.long, table.short)
    if helped(flags):
        return None
    what = f"gh {args[0]} {positional[0]}"
    if act is Act.CREATE and args[0] == "pr":
        return _opening(what, args, default)
    if act in (Act.COMMENT, Act.CREATE):
        _refuse_unread(what, flags)
    targets = () if act is Act.CREATE else tuple(positional[1:])
    on = tuple(ref for one in targets if (ref := item_ref(one, default)) is not None)
    reasons = [value for name, value in flags if name in ("--reason", "-r")]
    duplicate = Closed.DUPLICATE if any(name == "--duplicate-of" for name, _ in flags) else Closed.COMPLETED
    write = TextWrite(
        what=what,
        act=act,
        kind=Kind.ISSUE if args[0] == "issue" else Kind.PULL,
        repo=default,
        targets=targets,
        on=on,
        title=next((value for name, value in reversed(flags) if name in ("--title", "-t")), ""),
        labels=_moved(flags) if act is Act.EDIT else None,
        closes=(_REASONS.get(reasons[-1].lower(), Closed.COMPLETED) if reasons else duplicate)
        if act is Act.CLOSE
        else None,
    )
    comments = act in (Act.CLOSE, Act.REOPEN)
    picked = _is("--comment", "-c") if comments else _is(*BODY_FLAGS)
    kept, taken, tail = split(args, table, picked)
    names = {name for name, _ in taken}
    if names & {"--body", "-b"} and names & {"--body-file", "-F"}:
        raise ShipmillError(f"{what} takes --body or --body-file, not both")
    call = TextCall(write, tuple(args), tuple(kept), tuple(tail), "--comment" if comments else "--body")
    if act is Act.COMMENT and switched(flags, "--delete-last"):
        return call
    if not taken:
        if act is Act.REVIEW and switched(flags, "--approve", "-a"):
            return replace(call, write=replace(write, body=""))
        if act in (Act.COMMENT, Act.CREATE, Act.REVIEW):
            raise ShipmillError(
                f"{what} with no --body or --body-file is refused: shipmill gh marks the body it writes as an agent's "
                "(spec 050), and gh would ask for it in an editor or prompt; write it to a file and pass --body-file"
            )
        return call
    record = None
    if act is Act.EDIT:
        ref = write.one(f"the {'issue' if args[0] == 'issue' else 'pull request'}'s current body")
        record = f"repos/{ref.repo}/{'issues' if args[0] == 'issue' else 'pulls'}/{ref.number}"
    name, value = taken[-1]
    return replace(
        call,
        write=replace(write, body=value if name in _INLINE else read(name, value), record=record),
        plain=len(taken) == 1 and (name in _INLINE or value != "-"),
    )


def _opening(what: str, args: Sequence[str], repo: str | None) -> TextCall:
    """A pull request's opening, which is refused by its command: nothing else of it is read (S-156-8)"""
    return TextCall(TextWrite(what=what, act=Act.CREATE, kind=Kind.PULL, repo=repo), tuple(args), (), ())


def _opens_pull(given: str) -> bool:
    """Whether a POST on this endpoint opens a pull request, its repo named or by its numeric id"""
    parts = tuple(part.lower() for part in path_parts(gh_output.QUERY.split(given, maxsplit=1)[0]))
    return parts[-1:] == ("pulls",) and (parts[-4:-3] == ("repos",) or parts[-3:-2] == ("repositories",))


def item_ref(given: str, default: str | None) -> ItemRef | None:
    """The item gh's words name, by its URL or its number in default; None for a branch, or a number
    with no repo to place it in"""
    url = gh_output.ITEM_URL.fullmatch(given)
    if url is not None:
        return ItemRef(url.group(1), int(url.group(2)))
    number = gh_output.NUMBER.fullmatch(given)
    return ItemRef(default, int(number.group(1))) if number is not None and default is not None else None


def _refuse_unread(what: str, flags: Sequence[tuple[str, str]]) -> None:
    if switched(flags, "--edit-last"):
        raise ShipmillError(
            f"{what} --edit-last is refused: it edits a comment shipmill gh can't mark (spec 050); edit it with "
            "`gh api -X PATCH repos/<owner>/<repo>/issues/comments/<id> -f body=...` instead"
        )
    given = [name for name in ("--web", "-w", "--editor", "-e") if switched(flags, name)]
    if given:
        raise ShipmillError(
            f"{what} {given[0]} is refused: shipmill gh marks the body it writes as an agent's (spec 050), and "
            "can't mark one written in a browser or an editor; write it to a file and pass --body-file"
        )


def _moved(flags: Sequence[tuple[str, str]]) -> LabelMove | None:
    """The labels an edit's flags move, from gh's comma lists"""

    def names(flag: str) -> tuple[LabelName, ...]:
        parts = (part.strip() for name, value in flags if name == flag for part in value.split(","))
        return tuple(dict.fromkeys(LabelName(part) for part in parts if part))

    moves = {"--add-label", "--remove-label"}
    others = {name for name, _ in flags} - moves - {"--repo", "-R"}
    adds, removes = names("--add-label"), names("--remove-label")
    return LabelMove(adds=adds, removes=removes, alone=not others) if adds or removes else None


# -- gh api --------------------------------------------------------------------------------------


def _api_call(args: Sequence[str], default: str | None, read: BodyRead) -> TextCall | None:
    positional, flags = scan(args[1:], API_LONG, API_SHORT)
    if not positional:
        return None
    path = _placed(endpoint(positional[0]), default).rstrip("/")
    if path.lower() == "graphql":
        opens = _body_mutation(flags, read)
        return None if opens is None else _opening(f"gh api graphql with {opens}", args, default)
    verb = method(flags)
    if verb == "POST" and _opens_pull(positional[0]):
        return _opening(f"gh api {positional[0]}", args, default)
    if verb not in ("POST", "PUT", "PATCH", "DELETE"):
        return None
    creates = gh_output.API_CREATES.fullmatch(path) if verb == "POST" else None
    edits = gh_output.API_EDITS.fullmatch(path) if verb != "DELETE" else None  # GitHub takes POST for PATCH
    submits = gh_output.API_REVIEW_EVENTS.fullmatch(path)
    what = f"gh api {'-X PATCH ' if edits and verb == 'PATCH' else ''}{positional[0]}"
    if any(name == "--input" for name, _ in flags) and (creates or edits or submits):
        why = (
            "keeps the agent marker an edit's record was created with, or its lack (spec 050), and can't read a body "
            "from --input; pass it"
            if edits
            else "marks the body it creates as an agent's (spec 050) and can't read one from --input; pass the body"
        )
        raise ShipmillError(f"{what} with --input is refused: shipmill gh {why} with -F body=@<file> instead")
    if creates or edits or gh_output.API_LABELS.fullmatch(path) or gh_output.API_BY_ID.match(path):
        _refuse_hidden(what, positional[0], path, [] if creates else flags)
    found = creates or edits or gh_output.API_ITEM.match(path)
    number = gh_output.API_ITEM.match(path)
    ref = None if number is None or number[1].count("/") != 1 else ItemRef(number[1], int(number[2]))
    record = path if edits else None
    state = _last(flags, "state").lower() if ref is not None and edits else ""
    write = TextWrite(
        what=what,
        act=_api_act(path, creates is not None, record, state),
        kind=Kind.PULL if "/pulls" in path.lower() else Kind.ISSUE,
        repo=found[1] if found else None,
        targets=() if ref is None else (str(ref),),
        on=() if ref is None else (ref,),
        record=record,
        title=_last(flags, "title"),
        labels=_api_labels(path, verb, flags),
        closes=_REASONS.get(_last(flags, "state_reason").lower(), Closed.COMPLETED) if state == "closed" else None,
    )
    kept, taken, tail = split(args[1:], API, lambda name, value: field(name, value) == "body")
    call = TextCall(write, tuple(args), ("api", *kept), tuple(tail), "body=")
    if not taken:
        if creates:
            return replace(call, write=replace(write, body=""))
        return None if write.act is Act.OTHER else call
    name, value = taken[-1]
    body = value.partition("=")[2]
    filed = name in ("-F", "--field") and body.startswith("@")
    if body == "@-" and filed and write.act is Act.OTHER:
        raise ShipmillError(
            f"{what} reading its body from stdin is refused: shipmill gh reads a body before it is written (spec "
            "160), and gh couldn't read stdin again; pass it inline or with -F body=@<file>"
        )
    text = read(name, body[1:]) if filed else body
    return replace(call, write=replace(write, body=text), plain=len(taken) == 1 and not (filed and body == "@-"))


def _refuse_hidden(what: str, given: str, path: str, flags: Sequence[tuple[str, str]]) -> None:
    """A state, a label or a body shipmill gh would check, given where it isn't read"""
    if gh_output.API_BY_ID.match(path):
        raise ShipmillError(
            f"{what} is refused: shipmill gh can't tell which repo a numeric id names; write repos/<owner>/<repo>"
        )
    query = given.partition("#")[0].partition("?")[2]
    named = [unquote(part.partition("=")[0]) for part in query.split("&")]
    for name, value in flags:
        key, _, text = value.partition("=")
        filed = name in ("-F", "--field") and text.startswith("@")
        if field(name, value) and key != "body" and (filed or (_root(key) == "labels" and key not in LABEL_KEYS)):
            named.append(key)
    hidden = next((key for key in named if _root(key) in ("body", "labels", "state", "state_reason")), None)
    if hidden is not None:
        raise ShipmillError(
            f"{what} is refused: shipmill gh reads what a write does to its item first, and can't read {hidden} from "
            "a file, a label's id or the endpoint's query; pass it with -f state=<state>, -f 'labels[]=<name>' or "
            "-F body=@<file>"
        )


def _root(key: str) -> str:
    return key.partition("[")[0].lower()


def _api_act(path: str, creates: bool, record: str | None, state: str) -> Act:
    if creates:
        last = path.lower().split("/")[3:]
        return Act.CREATE if len(last) == 1 else Act.COMMENT if last[0] == "issues" else Act.REVIEW
    if gh_output.API_LABELS.fullmatch(path):
        return Act.EDIT
    if record is None:
        return Act.OTHER
    return Act.REOPEN if state == "open" else Act.EDIT


def _last(flags: Sequence[tuple[str, str]], key: str) -> str:
    return next((value.partition("=")[2] for name, value in reversed(flags) if field(name, value) == key), "")


def _placed(path: str, default: str | None) -> str:
    """An endpoint with gh's {owner} and {repo} filled from the repo gh works on"""
    if default is not None:
        for placeholder, value in zip(PLACEHOLDER, default.split("/"), strict=True):
            path = path.replace(placeholder, value)
    return path


def _api_labels(path: str, verb: str, flags: Sequence[tuple[str, str]]) -> LabelMove | None:
    """The labels a call moves: on an item's `labels` route, or by an item's `labels` field, which
    replaces them all"""
    named = [v.partition("=")[2] for n, v in flags if field(n, v) in LABEL_KEYS and v.partition("=")[2]]
    adds = tuple(LabelName(name) for name in named)
    route = gh_output.API_LABELS.fullmatch(path)
    if route is None:
        replaced = gh_output.API_ITEM.fullmatch(path) and any(field(n, v) in LABEL_KEYS for n, v in flags)
        return LabelMove(adds=adds, whole=True) if replaced else None
    if verb == "DELETE":
        return LabelMove(removes=(LabelName(route[1]),)) if route[1] else LabelMove(whole=True)
    unread = any(name == "--input" for name, _ in flags)
    return LabelMove(adds=adds, whole=verb == "PUT", unread=unread)


def query_texts(flags: Sequence[tuple[str, str]], read: BodyRead) -> list[str]:
    """The GraphQL a call sends, from its fields and from its --input's JSON object, its escapes decoded"""
    inputs = [value for name, value in flags if name == "--input"]
    queries = [(name, value.partition("=")[2]) for name, value in flags if field(name, value) in ("query", "mutation")]
    if "-" in inputs or any(name in ("-F", "--field") and query == "@-" for name, query in queries):
        raise ShipmillError(
            "gh api graphql reading its query from stdin is refused: shipmill gh reads it first for a mutation "
            "that writes a body it can't mark (spec 050), and gh couldn't read stdin again; pass the query "
            "inline (-f query=...) or from a file (-F query=@<file>)"
        )
    texts = [
        read(name, query[1:]) if name in ("-F", "--field") and query.startswith("@") else query
        for name, query in queries
    ]
    for path in inputs:
        try:
            pairs = json.loads(read("--input", path), object_pairs_hook=tuple)
        except ValueError:
            pairs = None
        if not isinstance(pairs, tuple):
            raise ShipmillError(
                f"gh api graphql with --input {path} is refused: it holds no JSON object, so shipmill gh can't read "
                "its query; pass the query inline (-f query=...) or from a file (-F query=@<file>)"
            )
        texts.extend(str(value) for key, value in pairs if key == "query")
    return texts


def _body_mutation(flags: Sequence[tuple[str, str]], read: BodyRead) -> str | None:
    """The GraphQL mutation that opens a pull request, None for a call that writes no body. Any other that
    writes one can neither be marked nor keep its record's marker, so it is refused: each takes the REST form"""
    texts = query_texts(flags, read)
    found = next((m.group(1) for m in map(gh_output.MUTATIONS.search, texts) if m is not None), None)
    if found is not None and found != OPENS_PULL:
        raise ShipmillError(
            f"gh api graphql with {found} is refused: it writes a body shipmill gh can't mark as an agent's "
            "or keep as its record's (spec 050); use the REST form instead, such as `gh api "
            "repos/<owner>/<repo>/issues/<n>/comments -f body=...` for a comment or `gh api -X PATCH "
            "repos/<owner>/<repo>/issues/<n> -F body=@<file>` for an edit"
        )
    return found


# -- the hub -------------------------------------------------------------------------------------

STEPS = '.[] | select(.state == "open") | [.html_url, [.labels[].name]] | @json'


@dataclass(frozen=True, slots=True)
class TextHub:
    """`ops.text_write`'s hub over one call: `read` runs a gh read as the identity that writes, `send`
    gives gh the write's words and passes on what it prints, and `author` says who decided a new issue,
    whom the write then goes out as. `login` is the App's bot, None where the host writes"""

    call: TextCall
    read: Callable[..., str]
    send: Callable[[list[str]], tuple[int, str]]
    author: Callable[[int | None], str | None]
    login: Callable[[], str]
    app: bool

    def thread(self, ref: ItemRef) -> Thread:
        return read_thread(self.read, ref, self.login())

    def record(self, path: str) -> TextRecord:
        """The text at a REST path; GitHub's null, a record written with no body, is empty"""
        found = self._json(path)
        body = found.get("body", 0)
        if body is not None and not isinstance(body, str):
            raise ShipmillError(f"gh api {path} answered no body, so the write didn't run")
        named = gh_output.API_ITEM.search(str(found.get("issue_url") or path))
        kind = None
        if gh_output.API_ITEM.fullmatch(path):
            pull = "/pulls/" in path.lower() or found.get("pull_request") is not None
            kind = Kind.PULL if pull else Kind.ISSUE
        return TextRecord(body or "", kind, ItemRef(named[1], int(named[2])) if named else None)

    def _json(self, path: str) -> Mapping[str, object]:
        try:
            found = json.loads(self.read("api", path))
        except json.JSONDecodeError:
            found = None
        if not isinstance(found, dict):
            raise ShipmillError(f"gh api {path} answered no JSON object, so the write didn't run")
        return found

    def steps(self, ref: ItemRef) -> list[tuple[ItemRef, Labels]]:
        """The issue's open sub-issues, each with its labels"""
        path = f"repos/{ref.repo}/issues/{ref.number}/sub_issues"
        found = []
        for line in self.read("api", "--paginate", path, "--jq", STEPS).splitlines():
            try:
                url, labels = json.loads(line)
                step = item_ref(url, None)
                names = Labels.of(name for name in labels if name)
            except ValueError, TypeError:
                step = None
            if step is None:
                raise ShipmillError(f"gh api {path} printed {line[:80]!r}, not a sub-issue, so the write didn't run")
            found.append((step, names))
        return found

    def head(self, ref: ItemRef) -> str:
        """A pull request's head commit in full"""
        path = f"repos/{ref.repo}/pulls/{ref.number}"
        head = self._json(path).get("head")
        sha = head.get("sha") if isinstance(head, dict) else None
        if not isinstance(sha, str) or len(sha) != 40:
            raise ShipmillError(f"gh api {path} named no head commit, so the write didn't run")
        return sha

    def write(self, body: str | None) -> Went:
        code, printed = self.send(self.call.words(body))
        lines = printed.strip().splitlines() if self.call.write.act is Act.CREATE else []
        url = gh_output.ITEM_URL.fullmatch(lines[-1].strip()) if lines else None
        if code != 0 or url is None or "/issues/" not in url[0]:
            return Went(code)
        return Went(code, Created(ItemRef(url[1], int(url[2])), Kind.ISSUE, self.call.write.title, url[0]))
