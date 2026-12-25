"""The text a write of `shipmill gh` sends, for the leak check, and the repo it goes to (spec 081)"""

from collections.abc import Mapping, Sequence

from shipmill.domain.leaks import Text
from shipmill.forge import gh_output
from shipmill.forge.gh_kind import API_FIELDS, API_LONG, API_SHORT, scan
from shipmill.forge.gh_merge import MERGE_LONG, MERGE_SHORT, REPO_FLAGS, repo_value
from shipmill.forge.gh_text import API, GROUP_FLAGS, PLACEHOLDER, BodyRead, Flags, endpoint

# Per gh group: the flags that take a value, and, among them, those whose value names a file gh
# reads and sends; a group not listed takes only -R/--repo, so any other flag's value reads as
# an argument, which is checked all the same
_RELEASE_FLAGS = Flags(
    frozenset(
        {"--discussion-category", "--notes", "--notes-file", "--notes-start-tag", "--repo", "--target", "--title"}
    ),
    frozenset("nFRt"),
)
_WORKFLOW_FLAGS = Flags(frozenset({"--field", "--raw-field", "--ref", "--repo"}), frozenset("fFrR"))
_GIST_FLAGS = Flags(frozenset({"--add", "--desc", "--filename", "--remove"}), frozenset("adfr"))
_OTHER_FLAGS = Flags(frozenset({"--repo"}), frozenset("R"))
_SENT_FLAGS = {
    "issue": GROUP_FLAGS["issue"],
    "pr": Flags(GROUP_FLAGS["pr"].long | MERGE_LONG, GROUP_FLAGS["pr"].short | MERGE_SHORT),
    "api": API,
    "release": _RELEASE_FLAGS,
    "workflow": _WORKFLOW_FLAGS,
    "gist": _GIST_FLAGS,
}
_FILE_FLAGS = {  # the flags whose value is a file gh sends, and how a finding names its text
    "issue": {"--body-file": "the body", "-F": "the body"},
    "pr": {"--body-file": "the body", "-F": "the body"},
    "release": {"--notes-file": "the notes", "-F": "the notes"},
}
_FIELD_FILES = {"api": frozenset({"-F", "--field"}), "workflow": frozenset({"-F", "--field"})}  # key=@file
_FIELDS = {"api": API_FIELDS, "workflow": frozenset({"-f", "-F", "--field", "--raw-field"})}
_NAMED = {  # how a finding names a flag's value
    "--body": "the body",
    "-b": "the body",
    "--title": "the title",
    "-t": "the title",
    "--notes": "the notes",
    "-n": "the notes",
    "--subject": "the subject",
}


def _values(args: Sequence[str], flags: Flags) -> list[tuple[str | None, str]]:
    """Every text args hold, with the flag it is the value of (None for an argument): a value
    flag takes the next argument, or its rest after `=` or its letter, as `scan` reads it; a
    short cluster with no value flag in it is an argument itself, so a value bundled with a
    flag the table doesn't know (`-dtext`) is still read. Nothing after `--` is a flag"""
    found: list[tuple[str | None, str]] = []
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            found.extend((None, rest) for rest in args[index:])
            break
        if arg.startswith("--"):
            name, equals, value = arg.partition("=")
            if name in flags.long and not equals and index < len(args):
                value, index = args[index], index + 1
            if equals or name in flags.long:
                found.append((name, value))
            continue
        if not arg.startswith("-") or len(arg) == 1:
            found.append((None, arg))
            continue
        for at, letter in enumerate(arg[1:], start=2):
            if letter not in flags.short:
                continue
            value = arg[at:].removeprefix("=")
            if not value and index < len(args):
                value, index = args[index], index + 1
            found.append((f"-{letter}", value))
            if at > 2:  # letters before it the table may misread (`-dAcme` as -d, -A, -c...): the cluster too
                found.append((None, arg))
            break
        else:
            found.append((None, arg))
    return found


def sent_texts(args: Sequence[str], read: BodyRead) -> list[Text]:
    """S-081-1, S-081-2: every text gh's args send, as they reach gh: each argument, each flag's
    value (a title, a body, a label, a `-f name=value` field), and the content of each file the
    write reads (`--body-file`, `-F`, `--notes-file`, `--input`, an `@file` field, a gist's
    files), read with read; a file named `-` is stdin, which read gives as well (the caller
    hands gh the same text on its stdin). The args aren't changed"""
    if not args:
        return []
    group = args[0]
    texts: list[Text] = []
    files = _FILE_FLAGS.get(group, {})
    for name, value in _values(args[1:], _SENT_FLAGS.get(group, _OTHER_FLAGS)):
        if name is None:
            texts.append(Text("an argument", value))
        elif name in files:
            texts.append(Text(files[name], read(name, value)))
        elif name == "--input" and group == "api":
            where = "the --input on stdin" if value == "-" else f"the --input file {value}"
            texts.append(Text(where, read(name, value)))
        elif name in _FIELDS.get(group, frozenset()):
            key, _, text = value.partition("=")
            if name in _FIELD_FILES.get(group, frozenset()) and text.startswith("@"):
                text = read(name, text[1:])
            texts.append(Text(f"the field {key}", text))
        else:
            texts.append(Text(_NAMED.get(name, f"the {name}"), value))
    if group == "gist":
        texts.extend(_gist_files(args, read))
    return texts


def _gist_files(args: Sequence[str], read: BodyRead) -> list[Text]:
    """The local files a gist write uploads, `-` for stdin: `gh gist create`'s positional
    arguments past `create`, or stdin when it names none (`cat notes | gh gist create`); `gh
    gist edit`'s source file after the gist, else its `--add` file"""
    positional, flags = scan(args[1:], _GIST_FLAGS.long, _GIST_FLAGS.short)
    if not positional:
        return []
    if positional[0] in ("create", "new"):
        paths = positional[1:] or ["-"]
    elif positional[0] == "edit":
        added = [value for name, value in flags if name in ("-a", "--add")]
        paths = positional[2:3] or added[-1:]
    else:
        return []
    return [
        Text("the file on stdin" if path == "-" else f"the file {path}", read(f"gist {positional[0]}", path))
        for path in paths
    ]


def _named_target(args: Sequence[str]) -> tuple[bool, str | None]:
    """The repo an argument of an issue, pr, or repo command names over -R and the checkout's:
    (True, its owner/name), (True, None) for one read as public (a URL that names no repo on
    github.com, a repo without its owner, a project, which belongs to no repo), else (False, None)"""
    group = args[0]
    if group == "project":
        return True, None
    if group not in ("issue", "pr", "repo"):
        return False, None
    flags = _SENT_FLAGS.get(group, _OTHER_FLAGS)
    positional, _ = scan(args[1:], flags.long, flags.short)
    if group == "repo":
        if len(positional) < 2:
            return False, None
        matched = gh_output.REPO_NAMED.fullmatch(positional[1].removeprefix("https://").removesuffix(".git"))
        return True, None if matched is None else matched.group(1)
    for given in positional[1:]:
        if gh_output.ANY_URL.match(given):
            matched = gh_output.TARGET_URL.fullmatch(given)
            return True, None if matched is None else matched.group(1)
    return False, None


# #1372: gh's own command groups that act on one repo, the one -R, GH_REPO, or the checkout
# names; per group, its value flags and the flags that scope a command to an org, an owner, or
# the user instead, whose repo can't be placed. Any other first word (an alias, an extension,
# a group of the user's or the host's) writes where shipmill can't tell
_SCOPE_FLAGS = frozenset({"--org", "-o", "--owner", "--user", "-u"})
_REPO_GROUPS: Mapping[str, Flags | None] = {
    "issue": None,
    "pr": None,
    "repo": None,
    "release": None,
    "label": None,
    "run": None,
    "workflow": None,
    "cache": None,
    "browse": None,
    "agent-task": None,
    "ruleset": Flags(frozenset({"--org", "--repo", "--limit"}), frozenset("oRL")),
    "secret": Flags(
        frozenset({"--app", "--body", "--env", "--env-file", "--org", "--repos", "--repo", "--visibility"}),
        frozenset("abefoRrv"),
    ),
    "variable": Flags(
        frozenset({"--body", "--env", "--env-file", "--org", "--repos", "--repo", "--visibility"}),
        frozenset("befoRrv"),
    ),
    "attestation": Flags(
        frozenset(
            {
                "--owner",
                "--repo",
                "--bundle",
                "--digest-alg",
                "--hostname",
                "--limit",
                "--predicate-type",
                "--signer-repo",
                "--signer-workflow",
                "--cert-identity",
                "--cert-identity-regex",
                "--cert-oidc-issuer",
                "--custom-trusted-root",
                "--format",
                "--jq",
                "--template",
            }
        ),
        frozenset("oRbdLqt"),
    ),
}


def _unplaced(args: Sequence[str]) -> bool:
    """#1372: whether a write's repo can't be placed: its first word isn't one of gh's own
    groups that act on a repo, or a flag scopes it to an org, an owner, or the user"""
    if args[0] not in _REPO_GROUPS:
        return True
    flags = _REPO_GROUPS[args[0]]
    if flags is None:
        return False
    _, given = scan(args[1:], flags.long, flags.short)
    return any(name in _SCOPE_FLAGS for name, _ in given)


def write_repo(args: Sequence[str], default: str | None) -> str | None:
    """S-081-2, S-081-3: the repo a write goes to, as owner/name: for `gh api`, the endpoint's
    `repos/<owner>/<name>` (its {owner} and {repo} filled from default), and None for any other
    endpoint (graphql, a gist, the user), which names no repo; None for `gh gist`; the repo an
    issue's or a pull request's URL argument names, or `gh repo`'s repo argument; None for `gh
    project`; None for a write whose repo can't be placed (an alias, an extension, an org-,
    owner- or user-scoped command, #1372); else gh's -R/--repo, None when it names a repo off
    github.com, else default, the repo gh works on. None reads as public"""
    if not args:
        return default
    if args[0] == "gist":
        return None
    if args[0] == "api":
        positional, _ = scan(args[1:], API_LONG, API_SHORT)
        found = gh_output.REPOS_PATH.fullmatch(endpoint(positional[0])) if positional else None
        if found is None:
            return None
        owner, name = found.group(1), found.group(2)
        if PLACEHOLDER[0] in (owner, name) or PLACEHOLDER[1] in (owner, name):
            if default is None:
                return None
            default_owner, default_name = default.split("/")
            owner = default_owner if owner == PLACEHOLDER[0] else owner
            name = default_name if name == PLACEHOLDER[1] else name
        return f"{owner}/{name}"
    named, target = _named_target(args)
    if named:
        return target
    if _unplaced(args):
        return None
    head = args[: list(args).index("--")] if "--" in args else args
    if head and head[-1] in REPO_FLAGS:
        return None  # -R with no repo: gh refuses it, and nothing is sent
    given = repo_value(args)
    if given is None:
        return default
    matched = gh_output.REPO_NAMED.fullmatch(given)
    return None if matched is None else matched.group(1)
