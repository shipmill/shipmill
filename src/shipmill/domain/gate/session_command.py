"""What a Bash command of a session runs, read without a shell: its GitHub calls, the items its
`shipmill gh` writes name, and the calls whose failure is the network's (S-095-9, S-138-3, D-183)"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.grammar import (
    COMMAND_PARTS,
    GIT_NETWORK,
    GITHUB_CALL,
    HELD_QUOTE,
    HEREDOC,
    ITEM_URL,
    NETWORK,
    NETWORK_CALL,
    PART_RESIDUE,
    QUOTED,
    REPO_NAMED,
    SHIPMILL_GH,
    Match,
    Pattern,
)


def without_heredocs(command: str) -> str:
    """A Bash command with each heredoc's body left out, its opening line kept (S-095-9)"""
    kept: list[str] = []
    body_end: str | None = None
    for line in command.split("\n"):
        if body_end is not None:
            body_end = None if line.strip() == body_end else body_end
            continue
        kept.append(line)
        if (opened := HEREDOC.search(line)) is not None:
            body_end = opened.group(2)
    return "\n".join(kept)


def runs_github(command: str) -> bool:
    """A Bash command that runs gh or shipmill gh in one of its parts (S-095-9)"""
    bare = QUOTED.sub('""', without_heredocs(command))
    return any(GITHUB_CALL.match(part) is not None for part in COMMAND_PARTS.split(bare))


def github_call(block: Mapping[str, object]) -> str | None:
    """A tool_use block's id when it is a Bash call running gh or shipmill gh (S-095-9)"""
    given, called = block.get("input"), block.get("id")
    if block.get("type") != "tool_use" or block.get("name") != "Bash" or not isinstance(called, str):
        return None
    command = given.get("command") if isinstance(given, dict) else None
    return called if isinstance(command, str) and runs_github(command) else None


WRITE_VERBS = frozenset({"comment", "edit", "close", "reopen", "merge", "review", "ready"})
GH_NOUNS = frozenset({"issue", "pr"})
CREATE = "create"


@dataclass(frozen=True, slots=True)
class GhWrite:
    """Spec 138 (S-138-3): a `shipmill gh issue|pr` write a Bash command runs on the gate's repo:
    the number it names, None for a create, whose number its result prints"""

    number: int | None


def same_repo(named: str, repo: str) -> bool:
    """A `-R`/`--repo` value or a URL's repo names repo: OWNER/REPO, HOST/OWNER/REPO, or its URL,
    in any case"""
    found = REPO_NAMED.fullmatch(named)
    return found is not None and found.group(1).lower() == repo.lower()


def gh_write(words: Sequence[str], repo: str) -> GhWrite | None:
    """The write a `shipmill gh` call's words (after `gh`) make on repo: an issue or pr write verb
    with the number its first selector names (a number or the item's URL), or a create; None for a
    read verb, a write with no number, or one whose `-R`/`--repo` or URL names another repo"""
    named: list[str] = []
    positional: list[str] = []
    given = iter(words)
    for word in given:
        if word in ("-R", "--repo"):
            named.append(next(given, ""))
        elif word.startswith("--repo="):
            named.append(word.removeprefix("--repo="))
        elif word.startswith("-R") and not word.startswith("--"):
            named.append(word[2:])
        elif not word.startswith("-"):
            positional.append(word)
    if any(not same_repo(n, repo) for n in named):
        return None
    if len(positional) < 2 or positional[0] not in GH_NOUNS:
        return None
    verb = positional[1]
    if verb == CREATE:
        return GhWrite(None)
    if verb not in WRITE_VERBS:
        return None
    for word in positional[2:]:
        if word.isascii() and word.isdigit() and int(word) > 0:
            return GhWrite(int(word))
        url = ITEM_URL.fullmatch(word)
        if url is not None:
            return GhWrite(int(url.group(2))) if same_repo(url.group(1), repo) else None
    return None


def gh_writes(command: str, repo: str) -> list[GhWrite]:
    """Spec 138 (S-138-3): the `shipmill gh issue|pr` writes a Bash command runs on repo, read
    without a shell as runs_github reads one: a heredoc's body is no command, and a quoted word
    is one word, never a command part"""
    quoted: list[str] = []

    def held(found: Match) -> str:
        quoted.append(found.group(0)[1:-1])
        return f"\x00{len(quoted) - 1}\x00"

    bare = QUOTED.sub(held, without_heredocs(command))
    writes: list[GhWrite] = []
    for part in COMMAND_PARTS.split(bare):
        called = SHIPMILL_GH.match(part)
        if called is None:
            continue
        words = [HELD_QUOTE.sub(lambda q: quoted[int(q.group(1))], w) for w in part[called.end() :].split()]
        write = gh_write(words, repo)
        if write is not None:
            writes.append(write)
    return writes


# #2668: git's global options that take the next word as their value, skipped to find its subcommand
GIT_VALUED = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env"})
# #2668: the git subcommands that talk to a remote; every other one (commit, bisect, rebase, ...)
# is local, and what it prints, a hook's or a test run's, is the project's
GIT_REMOTE = frozenset({"fetch", "pull", "push", "clone", "ls-remote", "remote update", "submodule update"})
# #2493 (D-183): the parts beside a network call that print none of the project's text: the
# shell's own builtins, anywhere, and filters of the output piped into them
SHELL_PART = frozenset({"cd", "pushd", "popd", "echo", "printf", "true", ":", "set"})
PIPED_FILTER = frozenset(
    {"head", "tail", "grep", "egrep", "tee", "wc", "jq", "sort", "uniq", "cut", "tr", "sed", "awk", "cat"}
)


def git_remote(words: Sequence[str]) -> bool:
    """#2668 (D-183): a git call's words after git talk to a remote: its subcommand, found past
    git's global options (-C <dir>, -c k=v, --git-dir=<dir>, --no-pager, ...), is one of GIT_REMOTE"""
    at = 0
    while at < len(words) and words[at].startswith("-"):
        at += 2 if words[at] in GIT_VALUED else 1
    named = words[at : at + 2]
    return bool(named) and (named[0] in GIT_REMOTE or " ".join(named) in GIT_REMOTE)


def network_call(command: str) -> Pattern | None:
    """#2493 (D-183): how a Bash call's failed output reads as the network's, None when its output
    is not a network call's alone. One of its parts runs gh or shipmill, or git with a subcommand
    that talks to a remote (NETWORK_CALL, git_remote), and each other part is a shell builtin of
    SHELL_PART, a filter of PIPED_FILTER reading a pipe, or what a redirection leaves. A call that
    runs any other program, a local git call (whose hooks run the project's commands) or a test
    run chained with a push among them, answers with that program's output too, which is the
    project's. NETWORK reads a gh or shipmill call's output; GIT_NETWORK, git's own failure lines
    alone, reads one with a git part, since a push's or pull's hooks print the project's text"""
    bare = QUOTED.sub('""', without_heredocs(command))
    found: Pattern | None = None
    piped, start = False, 0
    for split in [*COMMAND_PARTS.finditer(bare), None]:
        part = bare[start : len(bare) if split is None else split.start()]
        words = part.split()
        called = NETWORK_CALL.match(part)
        if called is not None and called.group("program") != "git":
            found = found or NETWORK
        elif called is not None and git_remote(part[called.end() :].split()):
            found = GIT_NETWORK
        elif PART_RESIDUE.fullmatch(part) is None and not (
            words[0] in SHELL_PART or (piped and words[0] in PIPED_FILTER)
        ):
            return None
        if split is None:
            break
        piped, start = split.group() == "|", split.end()
    return found
