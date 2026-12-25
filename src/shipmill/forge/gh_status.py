"""`shipmill gh`'s own `--status` (spec 090): `issue|pr comment <n> --status` writes the item's one status
comment, as `shipmill progress` does. gh never sees the flag"""

from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.forge.gh_kind import scan
from shipmill.forge.gh_merge import named_repo
from shipmill.forge.gh_output import ITEM_URL, NUMBER
from shipmill.forge.gh_text import BODY_FLAGS, COMMENT_FLAGS, GROUP_FLAGS, BodyRead, helped, split, switched

STATUS = "--status"
_STATUS_REFUSED = ("--edit-last", "--delete-last", "--create-if-none", "--web", "-w", "--editor", "-e")
_STATUS_WHY = "it writes the item's one status comment, creating it once and editing it after (spec 090)"


@dataclass(frozen=True, slots=True)
class StatusWrite:
    """S-090-1: a status write `gh issue|pr comment <n> --status` asks for: the command as a
    refusal names it, the item's repo as the args name it (a URL's, else -R's; None for the repo gh
    picks), its number, and the text the session gave"""

    what: str  # such as `gh issue comment`
    repo: str | None
    number: int
    text: str

    def target(self, default: str | None) -> str:
        """The item's repo: the one the args name, else default, the repo gh works on; exit 2
        without one"""
        repo = self.repo or default
        if repo is None:
            raise ShipmillError(
                f"{self.what} {self.number} {STATUS} is refused: {_STATUS_WHY}, and its repo can't be told here; "
                "name it with -R owner/name"
            )
        return repo


def status_write(args: Sequence[str], read: BodyRead) -> tuple[StatusWrite | None, list[str]]:
    """S-090-1, S-090-4: the status write shipmill's `--status` asks for, and gh's args without
    it; None and args as given without the flag (one that is another flag's value, such as a
    body, is no flag). It exits 2 before anything is read or written: on any command but `issue
    comment` and `pr comment`; given twice or with a value; with no --body or --body-file, or both;
    with --edit-last, --delete-last, --create-if-none, --web, or --editor; or naming no one
    item by its number or URL. With --help gh prints its help and writes nothing. Nothing after `--` is a flag"""
    head = list(args[: args.index("--")]) if "--" in args else list(args)
    if not any(arg == STATUS or arg.startswith(f"{STATUS}=") for arg in head):
        return None, list(args)
    group = head[0] if head else ""
    sub = None
    if group in GROUP_FLAGS:
        positional, _ = scan(args[1:], GROUP_FLAGS[group].long, GROUP_FLAGS[group].short)
        sub = positional[0] if positional else None
    if sub != "comment":
        named = " ".join(a for a in head[:2] if not a.startswith(STATUS))
        raise ShipmillError(
            f"{STATUS} is refused on gh {named}: only `gh issue comment <n>` and `gh pr comment <n>` take it, since "
            f"{_STATUS_WHY}"
        )
    what = f"gh {group} comment"
    kept, taken, tail = split(args, COMMENT_FLAGS, lambda name, _: name == STATUS)
    if not taken:  # only another flag's value, such as a body
        return None, list(args)
    if len(taken) > 1 or taken[0][1]:
        how = f"given {len(taken)} times" if len(taken) > 1 else f"given a value ({taken[0][1]!r})"
        raise ShipmillError(f"{what} {STATUS} is {how}; it is a switch: pass it once, alone")
    rest = [*kept, *tail]
    positional, flags = scan(rest[1:], COMMENT_FLAGS.long, COMMENT_FLAGS.short)
    if helped(flags):
        return None, rest
    given = next((name for name in _STATUS_REFUSED if switched(flags, name)), None)
    if given is not None:
        raise ShipmillError(
            f"{what} {STATUS} with {given} is refused: {_STATUS_WHY}; pass its text with --body or --body-file alone"
        )
    bodies = [(name, value) for name, value in flags if name in BODY_FLAGS]
    if not bodies:
        raise ShipmillError(
            f"{what} {STATUS} with no --body or --body-file is refused: {_STATUS_WHY}, from the text given; write "
            "it to a file and pass --body-file"
        )
    names = {name for name, _ in bodies}
    if names & {"--body", "-b"} and names & {"--body-file", "-F"}:
        raise ShipmillError(f"{what} takes --body or --body-file, not both")
    targets = positional[1:]
    url = ITEM_URL.fullmatch(targets[0]) if len(targets) == 1 else None
    numbered = NUMBER.fullmatch(targets[0]) if len(targets) == 1 else None
    repo: str | None
    if url is not None:
        repo, number = url.group(1), int(url.group(2))
    elif numbered is not None:
        repo, number = named_repo(rest), int(numbered.group(1))
    else:
        named = "names none" if not targets else f"names {' '.join(targets)}"
        raise ShipmillError(
            f"{what} {STATUS} {named}: {_STATUS_WHY}, and needs one item by its number or URL to find that comment"
        )
    name, value = bodies[-1]
    text = value if name in ("--body", "-b") else read(name, value)
    return StatusWrite(what, repo, number, text), rest
