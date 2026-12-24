"""Spec 160 section 2: `shipmill marker render <kind> key=value...`, the pair a session puts in a
text it posts, so it never spells a marker by hand. It prints the visible line and the marker line
`marker_text.render` gives, and refuses what the registry refuses: a kind no session writes, a key
the kind doesn't have, a key given twice, a value its type refuses, a missing required key. An
implement verdict is refused too (S-150-12): `shipmill triage verdict <n> implement` writes it with
its `Files:` line, which pr_gate.py reads as the allowed files (D-177); and an item naming the
issue a spec pull request is for (`spec_for`): `shipmill spec open` writes it (spec 053)"""

from collections.abc import Sequence

from shipmill import cli_command, marker_text
from shipmill.errors import ReleaseError
from shipmill.model import MARKS, Marker, Writer
from shipmill.operations import Code, refuse

RULE = "S-160-3"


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
        visible, line = marker_text.render(Marker.of(kind, repo, **values))
    except ReleaseError as error:
        raise refuse(Code.BAD_ARGUMENTS, f"{what} is refused: {error}", rule=RULE) from None
    return f"{visible}\n{line}"
