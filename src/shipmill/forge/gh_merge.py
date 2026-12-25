"""gh's words for a merge, `gh pr merge` and the merge API's PUT alike: read once into `domain`'s `Merge` and
`MergeFlags` for the merge's operation (spec 171 section 3), and said again with the head it pins, the body it
sends and the author it drops. The repo gh's `-R`/`--repo` names is read here too"""

from collections.abc import Sequence
from urllib.parse import quote, unquote

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.merge import Merge, MergeFlags
from shipmill.forge.gh_kind import API_LONG, API_SHORT, METHOD_FLAGS, scan
from shipmill.forge.gh_output import API_HOST, FULL_SHA, MERGE_PATH, NUMBER, PULL_URL, REPO_NAMED
from shipmill.policy.agents import MergeMethod

REPO_FLAGS = ("-R", "--repo")

# The flags of `gh pr merge` that take a value, as gh's own parser reads them; any other flag is a switch, so
# a value never reads as the pull request, and a flag between `pr` and `merge` is skipped
MERGE_LONG = frozenset({"--author-email", "--body", "--body-file", "--match-head-commit", "--subject", "--repo"})
MERGE_SHORT = frozenset("AbFtR")
_FIELD_FLAGS = frozenset({"-f", "-F", "--field", "--raw-field"})
_BODY_LONG = frozenset({"--body", "--body-file"})
_BODY_SHORT = frozenset("bF")
_METHODS = {
    "-s": "squash",
    "--squash": "squash",
    "-m": "merge",
    "--merge": "merge",
    "-r": "rebase",
    "--rebase": "rebase",
}


# -- the repo gh's -R names ----------------------------------------------------------------------


def named_repo(args: Sequence[str]) -> str | None:
    """The owner/name gh's `-R`/`--repo` names in args (`-R x`, `--repo x`, `--repo=x`, `-Rx`,
    `-R=x`), the last when given twice, as gh takes it; None when no flag names one. Nothing
    after `--` is a flag"""
    found = repo_value(args)
    if found is None:
        return None
    named = on_github(found)
    if named is None:
        raise ShipmillError(f"gh's -R/--repo is {found!r}; the App's token needs owner/name on github.com")
    return named


def on_github(repo: str) -> str | None:
    """The owner/name a -R value names on github.com; None for any other"""
    matched = REPO_NAMED.fullmatch(repo)
    if matched is None or any(part in {".", ".."} for part in matched.group(1).split("/")):
        return None
    return matched.group(1)


def repo_value(args: Sequence[str]) -> str | None:
    """The value of gh's last `-R`/`--repo` in args as written, unchecked; None without one"""
    found: str | None = None
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            break
        if arg in REPO_FLAGS:
            if index + 1 == len(args):
                raise ShipmillError(f"gh's {arg} needs a repo, such as owner/name")
            found = args[index + 1]
            index += 2
            continue
        if arg.startswith("--repo="):
            found = arg.removeprefix("--repo=")
        elif arg.startswith("-R") and len(arg) > 2:
            found = arg[2:].removeprefix("=")
        index += 1
    return found


# -- S-030-13: the merges `shipmill gh` holds -----------------------------------------------------


def merge_of(args: Sequence[str]) -> Merge | None:
    """The merge gh's args ask for: `pr merge [<number> | <url> | <branch>]`, flags anywhere,
    or `api` with `-X`/`--method PUT` on `repos/<owner>/<repo>/pulls/<n>/merge`; None for any
    other gh call, read from the arguments alone"""
    if not args or args[0] not in ("pr", "api"):
        return None
    if args[0] == "pr":
        positional, _ = scan(args[1:], MERGE_LONG, MERGE_SHORT)
        if not positional or positional[0] != "merge":
            return None
        selector = positional[1] if len(positional) > 1 else None
        named = named_repo(args)
        url = None if selector is None else PULL_URL.fullmatch(selector)
        if url is not None:
            return Merge("gh pr merge", int(url.group(2)), None, url.group(1))
        numbered = None if selector is None else NUMBER.fullmatch(selector)
        if numbered is not None:
            return Merge("gh pr merge", int(numbered.group(1)), None, named)
        return Merge("gh pr merge", None, selector, named)
    positional, flags = scan(args[1:], API_LONG, API_SHORT)
    methods = [value for name, value in flags if name in METHOD_FLAGS]
    if not positional or not methods or methods[-1].upper() != "PUT":
        return None
    # percent-decoded as GitHub decodes it: pulls/%37/merge merges #7
    path = unquote(API_HOST.sub("", positional[0]).lstrip("/").partition("?")[0])
    found = MERGE_PATH.fullmatch(path)
    if found is None:
        return None
    owner, name, number = found.groups()
    return Merge("gh api -X PUT .../merge", int(number), None, f"{owner}/{name}")


# -- S-030-24, S-055-2: the head a merge pins ---------------------------------------------------


def head_pins(args: Sequence[str]) -> tuple[str, list[str]]:
    """The pin a merge's args name, as a refusal names it, and each value given for it:
    `gh pr merge`'s --match-head-commit, or the merge API's sha field"""
    if args[0] == "pr":
        flag = "--match-head-commit"
        _, flags = scan(args[1:], MERGE_LONG, MERGE_SHORT)
        return flag, [value for name, value in flags if name == flag]
    _, flags = scan(args[1:], API_LONG, API_SHORT)
    fields = [value.partition("=") for name, value in flags if name in _FIELD_FLAGS]
    return "the sha field", [value for key, equals, value in fields if key == "sha" and equals]


def full_sha(value: str) -> bool:
    """Whether value is a head commit's full 40-character SHA, in either case"""
    return FULL_SHA.fullmatch(value) is not None


def merge_pins(args: Sequence[str]) -> list[str]:
    """S-055-2: the head SHAs a merge's args pin it to, in order; none when they pin none. The
    merge API's PUT with --input is refused: its body may hold a sha the args don't show, so
    the head the gate judged can't be pinned. `shipmill gh` refuses that PUT as the App before
    the gate (S-119-9, S-049-10), so only `gh pr merge` reaches here from it"""
    if args[0] == "api":
        _, flags = scan(args[1:], API_LONG, API_SHORT)
        if any(name == "--input" for name, _ in flags):
            raise ShipmillError(
                "gh api -X PUT .../merge is refused: with --input its sha can't be read, so the head pr_gate.py "
                f"judged can't be pinned (spec 055); pass the fields with -f, or run `{cli_command()} gh pr merge <n>`"
            )
    return head_pins(args)[1]


def pinned(args: Sequence[str], head: str) -> list[str]:
    """S-055-2: a merge's args pinned to head: `--match-head-commit <head>` for `gh pr merge`,
    `-f sha=<head>` for the merge API's PUT, added before any `--`. `shipmill gh` refuses that
    PUT as the App before the gate (S-119-9, S-049-10), so only `gh pr merge` reaches here from it"""
    pr = args[0] == "pr"
    longs, shorts = (MERGE_LONG, MERGE_SHORT) if pr else (API_LONG, API_SHORT)
    end = _flags_end(args, longs, shorts)
    added = ["--match-head-commit", head] if pr else ["-f", f"sha={head}"]
    return [*args[:end], *added, *args[end:]]


def _flags_end(args: Sequence[str], long_values: frozenset[str], short_values: frozenset[str]) -> int:
    """The index of the `--` after which gh reads no flag, as `scan` reads args (a flag's value
    is never it); len(args) when there is none"""
    index = 1
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            return index - 1
        if arg.startswith("--"):
            name, equals, _ = arg.partition("=")
            index += 1 if name in long_values and not equals else 0
        elif arg.startswith("-") and len(arg) > 1:
            letter = next((at for at, c in enumerate(arg[1:], start=2) if c in short_values), None)
            index += 1 if letter is not None and not arg[letter:] else 0
    return len(args)


# -- S-049-8, S-072-6: the flags of `gh pr merge` the credit and the method check read --------------


def merge_flags(args: Sequence[str]) -> MergeFlags:
    """The flags of `gh pr merge` in args, read as `merge_of` reads them; the last of a flag
    given twice counts, as gh takes it. Two methods, or --body with --body-file, exit 2, as
    gh refuses them too"""
    _, flags = scan(args[1:], MERGE_LONG, MERGE_SHORT)
    switched = [(name, value) for name, value in flags if value.lower() != "false"]  # --squash=false is off
    methods = {_METHODS[name] for name, _ in switched if name in _METHODS}
    if len(methods) > 1:
        raise ShipmillError(f"gh pr merge takes one of --merge, --rebase, or --squash; got {sorted(methods)}")
    bodies = [value for name, value in flags if name in ("--body", "-b")]
    files = [value for name, value in flags if name in ("--body-file", "-F")]
    if bodies and files:
        raise ShipmillError("gh pr merge takes --body or --body-file, not both")
    return MergeFlags(
        next(iter(methods), None),
        bodies[-1] if bodies else None,
        files[-1] if files else None,
        any(name == "--disable-auto" for name, _ in switched),
    )


def named_method(args: Sequence[str]) -> MergeMethod | None:
    """The method a merge's args name: `gh pr merge`'s --squash/-s or --merge/-m, read as
    `merge_flags` reads them, or the merge API's merge_method field, the last given; None for a
    rebase and when they name none"""
    if args[0] == "pr":
        method = merge_flags(args).method
    else:
        _, flags = scan(args[1:], API_LONG, API_SHORT)
        fields = [value.partition("=") for name, value in flags if name in _FIELD_FLAGS]
        given = [value for key, equals, value in fields if key == "merge_method" and equals]
        method = given[-1] if given else None
    return MergeMethod(method) if method in {m.value for m in MergeMethod} else None


# -- the words the merge's operation sends -----------------------------------------------------------


def merge_words(args: Sequence[str], head: str | None, body: str | None, as_person: bool) -> list[str]:
    """`gh pr merge`'s args as gh gets them: pinned to head when given (S-055-2), its author's email
    dropped when it goes out as a person (S-051-11), and with one `--body <body>` when given (specs
    049, 119)"""
    words = list(args) if head is None else pinned(args, head)
    words = without_author_email(words) if as_person else words
    return words if body is None else with_body(words, body)


def with_body(args: Sequence[str], body: str) -> list[str]:
    """`gh pr merge`'s args with every --body/-b and --body-file/-F and its value dropped, as
    `scan` reads them, and one `--body <body>` in their place, before any `--`; every other
    argument is kept as written, a short flag bundled with a dropped one too (`-sb x` keeps `-s`)"""
    return _merge_replaced(args, _BODY_LONG, _BODY_SHORT, ("--body", body))


def without_author_email(args: Sequence[str]) -> list[str]:
    """S-051-11: `gh pr merge`'s args with every --author-email/-A and its value dropped, as
    `with_body` drops a body: GitHub refuses it with a user access token and keeps the pull
    request's opener as the merge's author (D-133)"""
    return _merge_replaced(args, frozenset({"--author-email"}), frozenset("A"), ())


def _merge_replaced(
    args: Sequence[str], longs: frozenset[str], shorts: frozenset[str], added: Sequence[str]
) -> list[str]:
    """`gh pr merge`'s args with each of the flags longs and shorts name dropped with its
    value, and added before any `--`"""
    kept: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            index -= 1
            break
        if arg.startswith("--"):
            name, equals, _ = arg.partition("=")
            takes = name in MERGE_LONG and not equals and index < len(args)
            if name not in longs:
                kept.append(arg)
                kept.extend(args[index : index + 1] if takes else [])
            index += 1 if takes else 0
        elif arg.startswith("-") and len(arg) > 1:
            for at, letter in enumerate(arg[1:], start=2):
                if letter not in MERGE_SHORT:
                    continue
                takes = not arg[at:] and index < len(args)
                if letter in shorts:
                    kept.extend([arg[: at - 1]] if at > 2 else [])
                else:
                    kept.append(arg)
                    kept.extend(args[index : index + 1] if takes else [])
                index += 1 if takes else 0
                break
            else:
                kept.append(arg)
        else:
            kept.append(arg)
    return [*kept, *added, *args[index:]]


def pull_url(url: str) -> tuple[str, int]:
    """owner/name and the number of a pull request's URL on github.com"""
    found = PULL_URL.fullmatch(url.strip())
    if found is None:
        raise ShipmillError(f"gh pr view named the pull request {url.strip()!r}, not a github.com pull request URL")
    return found.group(1), int(found.group(2))


# -- S-056-8: the land window's queued label -----------------------------------------------------


def label_args(repo: str, number: int, label: str) -> list[str]:
    """gh's args that add label to pull request number of repo; the REST call, which takes a label
    the repo lacks too"""
    return ["api", "--silent", "-X", "POST", f"repos/{repo}/issues/{number}/labels", "-f", f"labels[]={label}"]


def unlabel_args(repo: str, number: int, label: str) -> list[str]:
    """gh's args that remove label from pull request number of repo"""
    return ["api", "--silent", "-X", "DELETE", f"repos/{repo}/issues/{number}/labels/{quote(label, safe='')}"]
