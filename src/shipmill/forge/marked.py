"""Spec 155's marked writes (S-155-8), as spec 166 section 8 amends them: a write that creates a
comment, an issue or a pull request carries the `call` pair `domain.marks.codec` registers and renders
(D-197) as the last lines of its body, so after an ambiguous or a limit failure `forge.call` reads
the write back before it runs it again: the pair found, the write landed; not found, it runs once
more with the same pair. A write whose body comes in none of the forms below, or whose body the
pair would take past GitHub's limit, carries none, and is a once write. docs/retry-policy.md
(D-174, D-188) is the policy it follows"""

import datetime as dt
import json
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.items.kind import Kind as ItemKind
from shipmill.domain.marks.codec import CALL_KIND, Marker, render, written
from shipmill.forge.gh_kind import API_FIELDS, API_LONG, API_SHORT, Kind, api_endpoint, kind, reads_stdin

# The call kind names no ref, so no repo shows in its pair; the codec asks for one all the same
_REPO = "shipmill/shipmill"
ID_BYTES = 8  # an id is 16 random hex digits
BACK_SINCE = dt.timedelta(seconds=60)  # a read back lists what changed since the first run's start less this
PER_PAGE = "100"
# GitHub's limit on a body, in characters (`agent_marker.BODY_LIMIT`, which forge doesn't import):
# a body already cut to it, as `GhCli` cuts one, is sent as it came, a once write
BODY_LIMIT = 65_536

# `gh issue|pr comment|create`'s flags that take a value, as gh's own parser reads them
_LONG = frozenset(
    {
        "--assignee",
        "--base",
        "--body",
        "--body-file",
        "--head",
        "--label",
        "--milestone",
        "--project",
        "--recover",
        "--repo",
        "--reviewer",
        "--template",
        "--title",
    }
)
_SHORT = frozenset("BFHRTablmprt")  # -e (--editor), -w (--web) and pr create's -f (--fill) take none
_BODY = ("--body", "-b")
_BODY_FILE = ("--body-file", "-F")


def new_id() -> str:
    return secrets.token_hex(ID_BYTES)


def pair(call: str) -> tuple[str, str]:
    """The call pair of id call, its visible line and its marker line, as the codec renders it"""
    return render(Marker.of(CALL_KIND, _REPO, id=call))


def ending(body: str) -> str | None:
    """The id of the call pair body's last lines are, None when they are none"""
    lines = body.splitlines()
    last = next((n for n in range(len(lines), 0, -1) if lines[n - 1].strip()), None)
    if last is None:
        return None
    for line, claimed, found in written(body, _REPO):
        if line == last and claimed == CALL_KIND and isinstance(found, Marker):
            return str(found.values["id"])
    return None


def with_call(body: str, call: str) -> str:
    """body ending with the call pair of id call, after a blank line; a body that already ends
    with a call pair is returned as it is, so a retried write never carries two"""
    if ending(body) is not None:
        return body
    visible, line = pair(call)
    text = body.rstrip()
    return f"{text}\n\n{visible}\n{line}" if text else f"{visible}\n{line}"


@dataclass(frozen=True, slots=True)
class Marked:
    """A marked write's argv with its body ending in the call pair, the stdin gh is fed on each
    run, the pair's id and marker line, and what it creates, which says where it is read back:
    the item kind it creates (`domain.items.kind.Kind`, an issue or a pull request), None for a comment
    on the item `number` names; its repo (gh api's `{owner}/{repo}` when the write names none,
    read as gh reads it), the branch a pull request comes from when the write names it, and
    whether gh prints the created record's JSON (`gh api`) or its URL"""

    argv: tuple[str, ...]
    stdin: str | None
    id: str
    line: str
    target: ItemKind | None
    repo: str
    number: int | None = None
    head: str | None = None
    api: bool = False

    def read_back(self, started: dt.datetime) -> list[str]:
        """gh's args for the read back: the comments, the issues or the pull requests changed
        since the first run's start less BACK_SINCE"""
        since = (started - BACK_SINCE).astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if self.target is None:
            path = f"repos/{self.repo}/issues/{self.number}/comments?since={since}&per_page={PER_PAGE}"
            return ["api", "--paginate", path]
        if self.target is ItemKind.ISSUE:
            query = f"state=all&sort=created&direction=desc&per_page={PER_PAGE}&since={since}"
            return ["api", f"repos/{self.repo}/issues?{query}"]
        if self.head is not None:
            named = [] if self.repo.startswith("{") else ["-R", self.repo]
            return ["pr", "list", "--head", self.head, "--state", "all", "--json", "url,body", *named]
        return ["api", f"repos/{self.repo}/pulls?state=all&sort=created&direction=desc&per_page={PER_PAGE}"]

    def landed(self, stdout: str) -> str | None:
        """What gh would have printed for the write when the read back's answer holds its marker
        line: the record's URL, or its JSON for `gh api`; None when none holds it. An answer that
        isn't the read's JSON raises ValueError"""
        for record in _records(stdout):
            if self.target is ItemKind.ISSUE and "pull_request" in record:
                continue
            body = record.get("body")
            if not isinstance(body, str) or not any(line.strip() == self.line for line in body.splitlines()):
                continue
            if self.api:
                return json.dumps(record) + "\n"
            url = record.get("html_url", record.get("url"))
            return f"{url}\n" if isinstance(url, str) else "\n"
        return None


def _records(stdout: str) -> list[dict[str, object]]:
    """The records of a read back's answer: one JSON list, or one per page as `--paginate` prints
    them back to back"""
    decoder = json.JSONDecoder()
    found: list[dict[str, object]] = []
    at, text = 0, stdout.strip()
    while at < len(text):
        value, end = decoder.raw_decode(text, at)
        if not isinstance(value, list):
            raise ValueError("a read back answered something other than a list")
        found.extend(item for item in value if isinstance(item, dict))
        at = end
        while at < len(text) and text[at].isspace():
            at += 1
    return found


Read = Callable[[str], str | None]  # a path, relative to the call's folder, to its text; None when unreadable


def reader(cwd: Path | None) -> Read:
    """A body file's text, as gh would read it from the call's folder"""

    def read(path: str) -> str | None:
        where = Path(path) if cwd is None else cwd / path
        try:
            return where.read_text(encoding="utf-8")
        except OSError, UnicodeDecodeError:
            return None

    return read


def mark(
    argv: Sequence[str],
    stdin: str | None,
    read: Read,
    make: Callable[[], str] = new_id,
) -> Marked | None:
    """S-155-8: argv (gh and its args) as a marked write that carries a call pair, in each body
    form spec 155 lists; None for any other call, and for a marked write whose body comes in none
    of them (an editor, `--fill`, a stdin shipmill doesn't hold, two bodies), a once write"""
    args = list(argv[1:])
    if not args or kind(args) is not Kind.MARKED:
        return None
    if args[0] == "api":
        return _api(argv, args, stdin, read, make)
    return _porcelain(argv, args, stdin, read, make)


def _walk(
    args: Sequence[str], long_values: frozenset[str], short_values: frozenset[str]
) -> tuple[list[str], list[tuple[int, int, str, str]]]:
    """gh's positional arguments, and each flag before `--` with where it stands in args (its
    first index and the one past it), its name and its value, as `gh_kind.scan` reads them; a
    bundle of switches is read as one switch, so a value hidden in one is never found"""
    positional: list[str] = []
    flags: list[tuple[int, int, str, str]] = []
    at = 0
    while at < len(args):
        arg = args[at]
        if arg == "--":
            positional.extend(args[at + 1 :])
            break
        if arg.startswith("--"):
            name, equals, value = arg.partition("=")
            if name in long_values and not equals and at + 1 < len(args):
                flags.append((at, at + 2, name, args[at + 1]))
                at += 2
                continue
            flags.append((at, at + 1, name, value))
        elif arg.startswith("-") and len(arg) > 1:
            letter = arg[1]
            if letter in short_values:
                value = arg[2:].removeprefix("=")
                if not value and len(arg) == 2 and at + 1 < len(args):
                    flags.append((at, at + 2, f"-{letter}", args[at + 1]))
                    at += 2
                    continue
                flags.append((at, at + 1, f"-{letter}", value))
            else:
                flags.append((at, at + 1, arg, ""))
        else:
            positional.append(arg)
        at += 1
    return positional, flags


def _named_repo(value: str) -> str:
    """owner/name of a `-R` value: `owner/name`, `HOST/owner/name`, or a URL"""
    parts = [part for part in value.rstrip("/").split("/") if part]
    return "/".join(parts[-2:])


def _item(given: str) -> tuple[str | None, int] | None:
    """A comment's item as gh takes it: its number (`#` allowed), or its URL with the repo in it"""
    if given.startswith(("https://", "http://")):
        parts = [part for part in given.split("?")[0].split("#")[0].split("/") if part]
        if len(parts) >= 5 and parts[-2] in ("issues", "pull") and parts[-1].isdigit():
            return f"{parts[-4]}/{parts[-3]}", int(parts[-1])
        return None
    number = given.removeprefix("#")
    return (None, int(number)) if number.isdigit() and int(number) > 0 else None


def _porcelain(
    argv: Sequence[str], args: list[str], stdin: str | None, read: Read, make: Callable[[], str]
) -> Marked | None:
    """`gh issue|pr comment|create`: `--body`, `-b`, `--body=`, appended to; `--body-file <path>`
    and `-F <path>`, the file read and fed on stdin as `--body-file -`; `--body-file -` with stdin
    held, appended to it"""
    positional, flags = _walk(args, _LONG, _SHORT)
    bodies = [flag for flag in flags if flag[2] in (*_BODY, *_BODY_FILE)]
    if len(bodies) != 1 or len(positional) < 2:
        return None
    start, end, name, value = bodies[0]
    named = [_named_repo(v) for _, _, n, v in flags if n in ("--repo", "-R") and v]
    repo = named[-1] if named else "{owner}/{repo}"
    number: int | None = None
    if positional[1] == "comment":
        if len(positional) < 3:
            return None
        item = _item(positional[2])
        if item is None:
            return None
        repo, number = item[0] or repo, item[1]
    heads = [v for _, _, n, v in flags if n in ("--head", "-H") and v]
    target = None if number is not None else ItemKind.PULL if positional[0] == "pr" else ItemKind.ISSUE
    if name in _BODY:
        text: str | None = value
    elif value == "-":
        text = stdin
    else:
        text = None if reads_stdin(args) else read(value)
    if text is None:
        return None
    call = ending(text) or make()  # a body already ending with a call pair keeps its id
    body = with_call(text, call)
    if len(body) > BODY_LIMIT:  # a body cut to fit GitHub's limit has no room for the pair
        return None
    words = list(args)
    fed = stdin
    if name in _BODY:
        words[start:end] = ["--body", body]
    else:
        words[start:end] = ["--body-file", "-"]
        fed = body
    head = heads[-1] if heads else None
    return Marked((argv[0], *words), fed, call, pair(call)[1], target, repo, number, head, api=False)


def _api(argv: Sequence[str], args: list[str], stdin: str | None, read: Read, make: Callable[[], str]) -> Marked | None:
    """`gh api` POST to an issue's comments, the issues or the pulls: `-f body=`, `--raw-field
    body=`, `-F body=`, `--field body=`, appended to; `-F body=@<path>`, the file read and passed
    as `-f body=`; `--input <path>` (or `-` with stdin held) JSON with a `body` string, its body
    appended to and the JSON fed on stdin as `--input -`"""
    _, flags = _walk(args[1:], API_LONG, API_SHORT)
    bodies = [flag for flag in flags if flag[2] in API_FIELDS and flag[3].partition("=")[0] == "body"]
    inputs = [flag for flag in flags if flag[2] == "--input"]
    if len(bodies) + len(inputs) != 1:
        return None
    parts = api_endpoint(args[1:]).partition("?")[0].split("/")
    target: ItemKind | None
    if len(parts) == 4 and parts[3] in ("issues", "pulls"):
        target, number = (ItemKind.ISSUE if parts[3] == "issues" else ItemKind.PULL), None
    elif len(parts) == 6 and parts[3] == "issues" and parts[5] == "comments" and parts[4].isdigit():
        target, number = None, int(parts[4])
    else:
        return None
    repo = f"{parts[1]}/{parts[2]}"
    words = list(args)
    fed = stdin
    if bodies:
        start, end, name, value = bodies[0]
        text: str | None = value.partition("=")[2]
        if text is not None and name in ("-F", "--field") and text.startswith("@"):
            name, text = "-f", None if text == "@-" else read(text[1:])
        if text is None:
            return None
        call = ending(text) or make()  # a body already ending with a call pair keeps its id
        body = with_call(text, call)
        if len(body) > BODY_LIMIT:
            return None
        words[start + 1 : end + 1] = [name, f"body={body}"]
    else:
        start, end, _, value = inputs[0]
        given = stdin if value == "-" else None if reads_stdin(args) else read(value)
        if given is None:
            return None
        try:
            record = json.loads(given)
        except json.JSONDecodeError:
            return None
        if not isinstance(record, dict) or not isinstance(record.get("body"), str):
            return None
        call = ending(record["body"]) or make()
        record["body"] = with_call(record["body"], call)
        if len(record["body"]) > BODY_LIMIT:
            return None
        words[start + 1 : end + 1] = ["--input", "-"]
        fed = json.dumps(record)
    return Marked((argv[0], *words), fed, call, pair(call)[1], target, repo, number, None, api=True)
