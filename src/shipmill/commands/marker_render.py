"""`shipmill marker render <kind> key=value...` (spec 160 section 2): the pair a session puts in a
text it posts, its visible line and its marker line, so it never spells a marker by hand. It refuses
what the registry refuses: a kind no session writes, a key the kind doesn't have or given twice, a
value its type refuses, a missing required key. A pair an operation alone writes is refused too: an
implement verdict (`triage verdict` writes it with its `Files:` line, D-177) and an item naming the
issue a spec pull request is for (`spec open`, spec 053). It reads no config and no GitHub"""

from collections.abc import Sequence
from dataclasses import dataclass

from shipmill import cli_command, ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import MARKS, Marker, Writer
from shipmill.ops import Code, refuse
from shipmill.store import checkout

NAME = "marker render"
HELP = "a marker's pair, its visible line and its marker line, for a text a session posts (spec 160)"
RULE = "S-160-3"


@dataclass(frozen=True, slots=True)
class Rendered(ops.Result):
    """The pair, to paste into a body"""

    pair: str


def render(kind: str, pairs: Sequence[str], repo: str) -> str:
    """The pair of a kind a session writes, from `key=value` arguments, a list's values joined by
    commas, its refs read as items of repo (the item's own); a refusal with BAD_ARGUMENTS names
    every problem at once"""
    what = f"shipmill marker render {kind}"
    found = MARKS.get(kind)
    if found is None:
        raise refuse(Code.BAD_ARGUMENTS, f"{what} is refused: {kind!r} is no marker kind model.MARKS lists", rule=RULE)
    if Writer.SESSION not in found.writers:
        writers = ", ".join(w.value for w in found.writers)
        raise refuse(
            Code.BAD_ARGUMENTS, f"{what} is refused: {kind} is written by {writers}, never by a session", rule=RULE
        )
    values: dict[str, object] = {}
    problems: list[str] = []
    for pair in pairs:
        name, equals, value = pair.partition("=")
        key = found.key(name) if equals and name and value else None
        if not equals or not name or not value:
            problems.append(f"{pair!r} is no key=value")
        elif name in values:
            problems.append(f"key {name} is given twice")
        elif key is None:
            problems.append(f"{name} is no key of {kind}")
        else:
            values[name] = value.split(",") if key.many else value
    if problems:
        raise refuse(Code.BAD_ARGUMENTS, f"{what} is refused: " + "; ".join(problems), rule=RULE)
    if kind == "verdict" and values.get("word") == "implement":
        cli = cli_command()
        raise refuse(
            Code.VERDICT_BY_OPERATION,
            f"{what} word=implement is refused: an implement verdict is written by `{cli} triage verdict`, which "
            "writes its `Files:` line so pr_gate.py reads the allowed files (spec 150, D-177), never by hand",
            f"{cli} triage verdict <n> implement --plan-file <file> --files <path>...",
        )
    if kind == "item" and "spec_for" in values:
        cli = cli_command()
        raise refuse(
            Code.SPEC_FOR_BY_OPERATION,
            f"{what} spec_for=... is refused: the issue a spec pull request is for is written by `{cli} spec open`, "
            "which checks the spec and the issue first (spec 053), never by hand; into a pull request the App opened "
            f"before the pair, `{cli} spec adopt <PR>` writes it",
            f"{cli} spec open docs/specs/NNN-<slug>.md --issue <n>",
        )
    try:
        visible, line = codec.render(Marker.of(kind, repo, **values))
    except ShipmillError as error:
        raise refuse(Code.BAD_ARGUMENTS, f"{what} is refused: {error}", rule=RULE) from None
    return f"{visible}\n{line}"


def run(argv: Sequence[str]) -> Rendered:
    parser = arguments(NAME, f"Print {HELP}, refusing what the registry refuses.")
    parser.add_argument("kind", help="the marker's kind, such as verdict")
    parser.add_argument("keys", nargs="*", metavar="KEY=VALUE", help="its keys; a list's values joined by commas")
    parser.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the item's repo (default: the checkout's)")
    args = parser.parse_args(argv)
    repo = args.item_repo or checkout.origin(args.repo)
    if repo is None:
        raise ShipmillError(f"{args.repo} has no GitHub origin to read refs against; name the item's repo with -R")
    return Rendered(NAME, render(args.kind, args.keys, repo))
