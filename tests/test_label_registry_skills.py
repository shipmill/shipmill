"""Spec 128, "Skill scripts are checked against it": the skill scripts' label constants and
setup_state.py's wanted labels agree with `shipmill.label_registry`. The scripts run on Python
3.10 with no dependencies and can't import the registry, so this test holds them to it"""

import ast
import importlib.util
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.label_registry import REGISTRY, ConfigKey, Label, Prefix, Registry, Wanted
from shipmill.model import LabelName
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


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ss() -> ModuleType:
    return load("setup_state", SKILLS / "shipmill-setup" / "scripts" / "setup_state.py")


@dataclass(frozen=True)
class Config:
    """What a test config sets that decides which labels the registry wants"""

    text: str
    agents: bool = False
    app_id: bool = False
    roles: tuple[str, ...] = ()
    queued: str | None = None  # the land window's queued label, None without [land.window]
    revert: bool = False  # [autonomy] revert above observe
    blocker: str | None = None  # [gates] blocker_label, None for its default


CONFIGS = {
    "no [agents]": Config('mode = "release"\n'),
    "[agents] with app_id and two roles": Config(
        '[agents]\nprompt = "x"\napp_id = 123\n\n[agents.roles]\ninfra = ["octocat"]\nlegal = ["hubot"]\n',
        agents=True,
        app_id=True,
        roles=("infra", "legal"),
    ),
    "[land.window] with a queued_label": Config(
        '[land.window]\ntimezone = "UTC"\nqueued_label = "rollout:queued"\n', queued="rollout:queued"
    ),
    "[autonomy] revert propose": Config('[autonomy]\nrevert = "propose"\n', revert=True),
    "[gates] blocker_label": Config('[gates]\nblocker_label = "stop-ship"\n', blocker="stop-ship"),
}


def wanted_by_registry(config: Config) -> dict[str, tuple[str, str]]:
    """The labels the registry wants under a config, each with its color and description: a
    record's `wanted` against the config, a config key's label under the config's name for it,
    and the role prefix once for role:maintainer and once for each role [agents.roles] defines"""
    when = {
        Wanted.ALWAYS: True,
        Wanted.AGENTS: config.agents,
        Wanted.APP_ID: config.agents and config.app_id,
        Wanted.LAND_WINDOW: config.queued is not None,
        Wanted.REVERT: config.revert,
        Wanted.BY_WRITER: False,
        Wanted.NEVER: False,
    }
    wanted: dict[str, tuple[str, str]] = {}
    for label in REGISTRY:
        if when[label.wanted]:
            wanted.update(names_of(label, config))
    return wanted


def names_of(label: Label, config: Config) -> dict[str, tuple[str, str]]:
    style = (label.color.value, label.description.value)
    identity = label.identity
    if isinstance(identity, LabelName):
        return {identity.value: style}
    if isinstance(identity, ConfigKey):
        named = {("gates", "blocker_label"): config.blocker, ("land.window", "queued_label"): config.queued}
        key = (identity.section, identity.key)
        assert key in named and identity.default is not None, f"a wanted config key this test doesn't read: {identity}"
        return {named[key] or identity.default.value: style}
    assert isinstance(identity, Prefix) and identity.value == "role:", (
        f"a wanted prefix this test doesn't read: {identity}"
    )
    return {
        f"role:{name}": (label.color.value, label.description.value.format(name=name))
        for name in ("maintainer", *config.roles)
    }


@pytest.mark.parametrize("config", CONFIGS.values(), ids=CONFIGS.keys())
def test_s128_4_setup_wants_exactly_the_registry_labels_with_its_colors(
    ss: ModuleType, tmp_path: Path, config: Config
) -> None:
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "shipmill.toml").write_text(config.text, encoding="utf-8")
    assert ss.wanted_labels(tmp_path) == wanted_by_registry(config)


@pytest.mark.parametrize("condition", [Wanted.AGENTS, Wanted.APP_ID, Wanted.LAND_WINDOW, Wanted.REVERT])
def test_s128_4_some_config_turns_on_each_condition(condition: Wanted) -> None:
    styles = {(label.color.value, label.description.value) for label in REGISTRY if label.wanted is condition}
    assert any(style in styles for config in CONFIGS.values() for style in wanted_by_registry(config).values())
