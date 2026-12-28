"""Spec 128, "Skill scripts are checked against it": the skill scripts' label constants agree
with `shipmill.domain.items.label_registry`. The scripts run on Python
3.10 with no dependencies and can't import the registry, so this test holds them to it"""

import ast
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from shipmill.domain.items.label_registry import REGISTRY, Registry
from shipmill.script_commands import MOVED

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
# Spec 148: a script whose logic moved into the package keeps its constants in its module, which
# is held to the registry as the script was
MOVED_MODULES = [
    ROOT / "src" / Path(*module.split(".")).with_suffix(".py") for group in MOVED.values() for module in group.values()
]
# Spec 169: the triage read's rules and reads, moved out of state/triage.py with their constants, and
# the intake read's, moved out of state/intake.py with its command, whose flags have label defaults. Spec 171:
# the fork-first rule, moved out of pr_gate.py
LIFTED = [
    path
    for layer, pattern in (
        ("domain/items", "triage_*.py"),
        ("domain/items", "closed_rules.py"),
        ("forge", "triage_*.py"),
        ("commands", "state_intake.py"),
        ("commands", "state_triage.py"),
        ("domain/items", "intake_*.py"),
        ("domain/items", "plan_answers.py"),
        ("domain/items", "plan_rows.py"),
        ("domain/items", "project_rows.py"),
        ("domain/items", "goal_state_rows.py"),
        ("forge", "intake_*.py"),
        ("domain/gate", "fork_first.py"),
    )
    for path in (ROOT / "src" / "shipmill" / layer).glob(pattern)
]
SCRIPTS = sorted([*SKILLS.glob("*/scripts/*.py"), *MOVED_MODULES, *LIFTED])
CONSTANT = re.compile(r"(?:[A-Z0-9_]*_)?LABELS?")  # setup_state.py's LABELS too
FLAG = re.compile(r"--[a-z0-9-]+-label")
COLLECTIONS = ("frozenset", "set", "tuple", "list")


class Unreadable(Exception):
    """A label constant or default in a form the reader doesn't know, so it can't be checked"""


@dataclass(frozen=True)
class Found:
    """A label name a script holds: the constant or flag default holding it, and its line"""

    holder: str
    name: str
    line: int


def module_values(tree: ast.Module) -> dict[str, ast.expr]:
    """Each module-level name's assigned value"""
    values: dict[str, ast.expr] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.value is not None:
            for target in node.targets:
                if isinstance(target, ast.Name):
                    values[target.id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            values[node.target.id] = node.value
    return values


def strings(node: ast.expr, values: dict[str, ast.expr], seen: frozenset[str] = frozenset()) -> list[str]:
    """The strings a constant's value holds: a string, the items of a tuple, list, set or
    frozenset, a dict's keys, and the value of another module-level name. Another module's
    constant (`TRIAGE.DECIDED_LABEL`) is checked in its own script"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.Tuple | ast.List | ast.Set):
        return [s for item in node.elts for s in strings(item, values, seen)]
    if isinstance(node, ast.Dict):
        return [s for key in node.keys if key is not None for s in strings(key, values, seen)]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in COLLECTIONS:
        if node.keywords or len(node.args) > 1:
            raise Unreadable(ast.unparse(node))
        return strings(node.args[0], values, seen) if node.args else []
    if isinstance(node, ast.Name) and node.id in values and node.id not in seen:
        return strings(values[node.id], values, seen | {node.id})
    if isinstance(node, ast.Attribute):
        return []
    raise Unreadable(ast.unparse(node))


def found_in(source: str) -> list[Found]:
    """Every name in a script's module-level `*_LABEL` and `*_LABELS` constants and its
    `--…-label` defaults"""
    tree = ast.parse(source)
    values = module_values(tree)
    found: list[Found] = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            targets = [node.target.id]
        else:
            continue
        for name in (t for t in targets if CONSTANT.fullmatch(t)):
            found += [Found(name, s, node.lineno) for s in strings(values[name], values)]
    for call in ast.walk(tree):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)):
            continue
        if call.func.attr != "add_argument":
            continue
        flags = [a.value for a in call.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        default = next((k.value for k in call.keywords if k.arg == "default"), None)
        for flag in (f for f in flags if FLAG.fullmatch(f)):
            if default is None or (isinstance(default, ast.Constant) and default.value is None):
                continue
            found += [Found(f"{flag} default", s, call.lineno) for s in strings(default, values)]
    return found


def unrecorded(script: str, source: str, registry: Registry = REGISTRY) -> list[str]:
    """Each name the script holds that no registry record covers by name, prefix or example,
    as `<script>:<line>: <holder> holds <name>`"""
    try:
        found = found_in(source)
    except Unreadable as exc:
        return [f"{script}: a label constant or default this test can't read: {exc}"]
    return [f"{script}:{f.line}: {f.holder} holds {f.name!r}" for f in found if registry.covering(f.name) is None]


# -- S-128-3: the scripts' constants are the registry's names -------------------------------------


def test_s128_3_every_label_constant_in_the_skill_scripts_has_a_record() -> None:
    assert SCRIPTS, "no skill scripts found"
    problems = [p for path in SCRIPTS for p in unrecorded(str(path.relative_to(ROOT)), path.read_text("utf-8"))]
    assert problems == [], "names the label registry has no record for:\n" + "\n".join(problems)


def test_s128_3_the_check_reads_the_constants_it_names() -> None:
    names = {f.name for path in SCRIPTS for f in found_in(path.read_text("utf-8"))}
    # a sample of what the scripts hold: a plain constant, a tuple's, a flag's default
    assert {"needs-decision", "expedite", "fixed-date", "postponed", "incident", "planned"} <= names


@pytest.mark.parametrize(
    ("source", "problem"),
    [
        ('WAITING_LABEL = "waiting"\n', "x.py:1: WAITING_LABEL holds 'waiting'"),
        ('SKIP_LABELS = frozenset({"bug", "wontfix"})\n', "x.py:1: SKIP_LABELS holds 'wontfix'"),
        ('A = "stale"\nCLASS_LABELS = (A, "expedite")\n', "x.py:2: CLASS_LABELS holds 'stale'"),
        ('LABELS = {"postponed": 1, "later": 2}\n', "x.py:1: LABELS holds 'later'"),
        (
            'import argparse\np = argparse.ArgumentParser()\np.add_argument("--hold-label", default="frozen")\n',
            "x.py:3: --hold-label default holds 'frozen'",
        ),
    ],
)
def test_s128_3_a_name_without_a_record_fails_naming_the_script_and_constant(source: str, problem: str) -> None:
    assert unrecorded("x.py", source) == [problem]


@pytest.mark.parametrize(
    "source",
    [
        'ROLE_LABEL = "role:infra"\n',  # a prefix covers it
        'EXAMPLE_LABELS = ("rollout:high", "full-ci")\n',  # an example name
        'QUEUED_LABEL = "land-queued"\n',  # a config key's default
        "DIRECTION_LABEL: str = TRIAGE.DIRECTION_LABEL\n",  # checked in its own script
        'def f():\n    LOCAL_LABEL = "anything"\n',  # not module-level
        'import argparse\np = argparse.ArgumentParser()\np.add_argument("--incident-label")\n',  # no default
    ],
)
def test_s128_3_a_covered_name_passes(source: str) -> None:
    assert unrecorded("x.py", source) == []


def test_s128_3_a_form_the_check_cant_read_fails_rather_than_passes() -> None:
    assert unrecorded("x.py", 'X_LABEL = make("x")\n') == [
        "x.py: a label constant or default this test can't read: make('x')"
    ]


# -- S-128-4: setup_state.py's wanted labels are the registry's -----------------------------------
