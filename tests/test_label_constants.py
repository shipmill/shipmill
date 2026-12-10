"""Spec 128, "Writers take their names from it": no module in src/shipmill/ but the registry
holds a label's name, color or description as a constant of its own (S-128-2), and the modules
that moved onto the registry write what they wrote before"""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from shipmill import github, moves, revert, state_labels
from shipmill.label_registry import HOLDER_SAYS, REGISTRY, STEP_SAYS, Prefix, description, look
from shipmill.triage_states import Holder, Step

SRC = Path(__file__).resolve().parent.parent / "src" / "shipmill"
REGISTRY_FILE = "label_registry.py"
# Constants whose strings are a label's word with another meaning, so no label constant
ELSEWHERE = {
    ("autonomy.py", "REVERT"): "the [autonomy] key of spec 079, not the revert label",
    ("item_status.py", "VERDICT_HOLDER"): "triage verdicts, which share postponed's and upstream's words",
}
PREFIXES = tuple(label.identity.value for label in REGISTRY if isinstance(label.identity, Prefix))
NAMES = frozenset(name for label in REGISTRY for name in label.names)
TEXTS = frozenset(
    {label.description.value for label in REGISTRY}
    | {former.value for label in REGISTRY for former in label.former}
    | set(HOLDER_SAYS.values())
    | set(STEP_SAYS.values())
)
COLORS = frozenset(label.color.value for label in REGISTRY)


def _is_name(text: str) -> bool:
    """A label's name as the code spells it: a record's name, a prefix, or a name a prefix covers"""
    return text in NAMES or any(text.startswith(prefix) for prefix in PREFIXES)


def _named(node: ast.expr) -> list[str] | None:
    """The strings a constant's value spells as names, when it is only strings: a string, an
    f-string's leading text, or a tuple, list, set, frozenset() or a dict's keys of them; None
    for any other value"""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        first = node.values[0] if node.values else None
        return [first.value] if isinstance(first, ast.Constant) and isinstance(first.value, str) else None
    if isinstance(node, ast.Tuple | ast.List | ast.Set):
        items = node.elts
    elif isinstance(node, ast.Dict):
        if any(key is None for key in node.keys):
            return None
        items = [key for key in node.keys if key is not None]
    elif (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("frozenset", "set", "tuple")
    ):
        if len(node.args) != 1 or node.keywords:
            return None
        return _named(node.args[0])
    else:
        return None
    found: list[str] = []
    for item in items:
        named = _named(item)
        if named is None:
            return None
        found += named
    return found


def _constants(tree: ast.Module) -> Iterator[tuple[str, ast.expr]]:
    """Each module-level assignment to an upper-case name, with its value; `A, B = "a", "b"`
    gives each name its own value"""
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            pairs: list[tuple[ast.expr, ast.expr]] = [(target, statement.value) for target in statement.targets]
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            pairs = [(statement.target, statement.value)]
        else:
            continue
        while pairs:
            target, value = pairs.pop(0)
            if isinstance(target, ast.Tuple) and isinstance(value, ast.Tuple) and len(target.elts) == len(value.elts):
                pairs += zip(target.elts, value.elts, strict=True)
            elif isinstance(target, ast.Name) and target.id.lstrip("_").isupper():
                yield target.id, value


def label_constants(file: str, source: str) -> list[str]:
    """S-128-2: each module-level constant of the source that holds a label's name (only label
    names, or a prefix), or any label's color or description, as `file:line NAME: why`"""
    found: list[str] = []
    for target, value in _constants(ast.parse(source)):
        if (file, target) in ELSEWHERE:
            continue
        named = _named(value)
        if named and all(_is_name(text) for text in named):
            found.append(f"{file}:{value.lineno} {target}: the label names {', '.join(named)}")
            continue
        for node in ast.walk(value):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value in TEXTS:
                    found.append(f"{file}:{node.lineno} {target}: a label's description {node.value!r}")
                elif node.value in COLORS:
                    found.append(f"{file}:{node.lineno} {target}: a label's color {node.value!r}")
    return found


def test_s128_2_no_module_but_the_registry_holds_a_label_constant() -> None:
    found = [
        line
        for path in sorted(SRC.glob("*.py"))
        if path.name != REGISTRY_FILE
        for line in label_constants(path.name, path.read_text(encoding="utf-8"))
    ]
    assert found == [], "take these from shipmill.label_registry:\n" + "\n".join(found)


def test_s128_2_github_has_no_label_descriptions() -> None:
    assert not hasattr(github, "_LABEL_DESCRIPTIONS")


@pytest.mark.parametrize(
    "source",
    [
        'HOLD_LABEL = "shipmill-hold"',
        'ROLE_PREFIX = "role:"',
        'HOLDER, STEP, ZONE = "holder:", "step:", "zone:"',
        'ROLE_LABEL = f"role:{MAINTAINER}"',
        'MAINTAINER_LABELS = frozenset({"human", f"role:{MAINTAINER}"})',
        'OPPORTUNITY = ("opportunity", "planned")',
        'LABEL_COLOR = "b60205"',
        'LOOKS = {PROJECT: ("5319e7", "A project head the maintainer added (spec 106)")}',
        '_DESCRIBED = {"x": "Opened by shipmill: a release or deploy waiting for a person"}',
        'STEP_SAYS = {"build": "Next step: an agent builds it"}',
    ],
)
def test_s128_2_the_scan_finds_a_label_constant(source: str) -> None:
    assert label_constants("planted.py", source)


@pytest.mark.parametrize(
    "source",
    [
        "HOLD_LABEL = HOLD",
        "ROLE_LABEL = label_registry.ROLE + MAINTAINER",
        'TRIAGE_VERDICTS = frozenset({"opportunity", "feature", "postponed"})',  # verdicts, not only labels
        'HELD = "HELD"',  # names are compared as the code spells them
        'REVERT = "revert"',
    ],
)
def test_s128_2_the_scan_passes_what_is_no_label_constant(source: str) -> None:
    assert label_constants("autonomy.py" if source.startswith("REVERT") else "other.py", source) == []


# What each writer created a label with before spec 128 moved it onto the registry
CREATED_BEFORE = {
    "shipmill-proposal": "Opened by shipmill: a release or deploy waiting for a person",
    "shipmill-upgrade": "Opened by shipmill: a config upgrade waiting for the maintainer's decision",
    "shipmill-permission": "A permission the App's owner grants and accepts on its installation",
    "role:maintainer": "A step for the maintainer role: its people do it",
    "incident": "Opened by shipmill; holds releases while open",  # the fallback, the incident's
    "sev-1": "Opened by shipmill; holds releases while open",  # a configured incident_label
}


@pytest.mark.parametrize(("name", "before"), sorted(CREATED_BEFORE.items()))
def test_github_creates_each_label_with_the_description_it_gave_before(name: str, before: str) -> None:
    assert github.created_description(name) == before


def test_moves_create_their_labels_as_before() -> None:
    assert moves.LOOKS == {
        "project": ("5319e7", "A project head the maintainer added (spec 106)"),
        "focus": ("fbca04", "A project head the maintainer put in focus (spec 108)"),
        "held": ("d93f0b", "A project head the maintainer put on hold (spec 108)"),
        "planned": ("1d76db", "Accepted opportunity, goes through the spec gate"),
    }


def test_revert_creates_its_label_as_before() -> None:
    assert (revert.LABEL, revert.LABEL_COLOR, revert.LABEL_DESCRIPTION) == (
        "revert",
        "b60205",
        "Backs out merges that turned the default branch red (spec 079)",
    )
    assert look("revert") == (revert.LABEL_COLOR, revert.LABEL_DESCRIPTION)


def test_state_labels_are_created_as_before() -> None:
    assert state_labels.COLORS == {"holder:": "1d76db", "step:": "5319e7", "zone:": "fbca04"}
    assert state_labels.description("holder:maintainer") == "Waits on the maintainer (written by shipmill)"
    assert state_labels.description("step:build") == "Next step: an agent builds it (written by shipmill)"
    assert state_labels.description("zone:scope") == "Its open question's zone: scope (written by shipmill)"
    with pytest.raises(ValueError):
        state_labels.description("holder:somebody")
    with pytest.raises(ValueError):
        state_labels.description("bug")


def test_the_registry_says_each_holder_and_step() -> None:
    assert set(HOLDER_SAYS) == {holder.value for holder in Holder}
    assert set(STEP_SAYS) == {step.value for step in Step}
    for holder in Holder:
        assert description(f"holder:{holder.value}") == f"{HOLDER_SAYS[holder.value]} (written by shipmill)"


def test_a_name_no_record_covers_has_no_description() -> None:
    with pytest.raises(KeyError):
        description("sev-1")
