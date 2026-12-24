"""Spec 148, S-148-9 for the whole tree, with fleet.py its last script: every file in
skills/*/scripts/ holds the guard and the shim alone, under 40 lines and Python 3.10 compatible; no
module under src/shipmill/ loads a skill script with spec_from_file_location; and fleet's, the merge
gate's and intake's child reads run the package's commands rather than a script's file"""

import ast
import importlib
import importlib.util
import inspect
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import script_commands
from shipmill.script_commands import COMMANDS, MOVED, SCRIPT, STATE, child, child_failure
from shipmill.scripts import fleet, pr_gate
from shipmill.state import intake

from . import source_tree

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
SRC = ROOT / "src" / "shipmill"
SCRIPTS = sorted(SKILLS.glob("*/scripts/*.py"))
FLEET = SKILLS / "github-ship-watch" / "scripts" / "fleet.py"
SCRIPT_NAMES = {path.name for path in SCRIPTS}
# the modules that still build a script's path as a read's command shape. Since spec 148's slice
# 8 (S-148-10) the gate's tiers and sweep read in process, on the words after the program of
# gate.py's watch_command, and the watch calls triage, chains, base_red, upstream and intake in
# process (#2879); cli.py's intake reads and link.py's chains run their module. Factory's and
# status's reads still start a child; the item walk went with `status --item` (#3048)
LEFT_FOR_S148_10 = {
    "factory.py": {"watch_state.py"},
    "gate.py": {"watch_state.py"},
    "state/watch.py": {"triage_state.py"},
    "status.py": {"triage_state.py"},
}


def words(path: Path) -> tuple[str, str]:
    """The command a script's path stands for, from the command table"""
    relative = path.relative_to(SKILLS)
    return next((group, name) for group, named in COMMANDS.items() for name, p in named.items() if p == relative)


COMMANDED = {Path("github-ship-watch", "scripts", f"{name}.py") for name in ("metrics", "trends")}
COMMANDED |= {Path("product-intake", "scripts", "plans.py"), Path("github-issue-triage", "scripts", "triage_state.py")}
"""The scripts of commands that moved to shipmill.commands (spec 169), which run the command"""


@pytest.mark.parametrize(
    "path", [path for path in SCRIPTS if path.relative_to(SKILLS) not in COMMANDED], ids=lambda p: p.name
)
def test_s148_9_every_script_is_the_guard_and_the_shim(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert len(text.splitlines()) < 40
    tree = ast.parse(text, feature_version=(3, 10))  # Python 3.10's grammar
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.ClassDef | ast.Assign | ast.Lambda)]
    group, name = words(path)
    *_, check, shim = tree.body
    assert ast.unparse(check) == f"_shipmill_guard.check(__file__, {(group, name)!r}, __name__ == '__main__')"
    assert ast.unparse(shim) == f"_shipmill_guard.shim(globals(), {MOVED[group][name]!r})"
    assert Path(inspect.getfile(importlib.import_module(MOVED[group][name]))).is_relative_to(SRC)


def test_s148_9_no_package_module_loads_a_skill_script_from_its_file() -> None:
    """verify.py's loader is the one left: it loads the delivery hook, which is no skill script"""
    loading = sorted(
        path.relative_to(SRC).as_posix()
        for path in source_tree.files()
        if "spec_from_file_location" in source_tree.source(path)
    )
    assert loading == ["verify.py"]


def path_parts(tree: ast.Module) -> set[str]:
    """The file names a module builds a path from: an operand of `/`, an argument of joinpath, or
    the last part of a tuple naming a skill's scripts folder"""
    found: list[ast.expr] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            found += [node.left, node.right]
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "joinpath":
            found += node.args
        elif isinstance(node, ast.Tuple) and any(
            isinstance(e, ast.Constant) and e.value == "scripts" for e in node.elts
        ):
            found += node.elts[-1:]
    return {n.value for n in found if isinstance(n, ast.Constant) and n.value in SCRIPT_NAMES}


def test_s148_9_no_package_module_builds_a_scripts_path_but_the_reads_s148_10_moves() -> None:
    naming = {
        path.relative_to(SRC).as_posix(): named
        for path in source_tree.files()
        if path.name != "script_commands.py" and (named := path_parts(source_tree.tree(path)))
    }
    assert naming == LEFT_FOR_S148_10
    assert path_parts(ast.parse('x = skills_dir() / "github-pr-triage" / "scripts" / "shipped.py"')) == {"shipped.py"}


def test_s148_9_fleet_runs_each_child_as_its_package_command() -> None:
    assert child(STATE, "watch") == fleet.WATCH_STATE
    assert child(SCRIPT, "metrics") == fleet.METRICS
    assert child(STATE, "triage") == fleet.TRIAGE_STATE
    assert child(STATE, "intake") == fleet.INTAKE_STATE
    assert child(SCRIPT, "chains") == fleet.CHAINS
    entry = fleet.Entry("o/r", "sev")
    assert fleet.watch_command(entry, Path("/c"))[:7] == list(child(STATE, "watch"))
    assert fleet.impact_command([entry], None)[:8] == [*child(SCRIPT, "chains"), "impact"]
    assert fleet.WS is importlib.import_module("shipmill.state.watch")
    assert fleet.PG is pr_gate


def test_s148_9_the_merge_gate_and_intake_read_their_siblings_by_import() -> None:
    assert child(SCRIPT, "specs") == pr_gate.SPECS_COMMAND
    assert pr_gate.specs_script() is importlib.import_module("shipmill.scripts.specs")
    assert pr_gate.triage_state() is importlib.import_module("shipmill.state.triage")
    assert child(STATE, "triage") == intake.TRIAGE_STATE
    assert intake.triage_module() is importlib.import_module("shipmill.state.triage")
    shipped = importlib.import_module("shipmill.scripts.shipped")
    assert shipped.TRIAGE is importlib.import_module("shipmill.state.triage")


def test_s148_9_a_child_command_prints_and_exits_as_the_cli_in_any_folder(tmp_path: Path) -> None:
    """The child imports the package it was built from, not a folder named shipmill where it runs"""
    (tmp_path / "shipmill").mkdir()
    (tmp_path / "shipmill" / "__init__.py").write_text("raise SystemExit('shadowed')\n", encoding="utf-8")
    ran = subprocess.run([*child(STATE, "triage"), "--states"], capture_output=True, text=True, cwd=tmp_path)
    cli = subprocess.run(
        [sys.executable, "-m", "shipmill", "state", "triage", "--states"], capture_output=True, text=True
    )
    assert (ran.returncode, ran.stdout, ran.stderr) == (cli.returncode, cli.stdout, cli.stderr)
    assert ran.returncode == 0 and ran.stdout
    refused = subprocess.run([*child(SCRIPT, "specs"), "no-such-command"], capture_output=True, text=True)
    assert refused.returncode == 2 and refused.stderr.startswith("usage: specs.py")


def by_path(name: str, script: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, script)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    try:
        spec.loader.exec_module(loaded)
    finally:
        sys.modules.pop(name, None)
    return loaded


def test_s148_9_fleet_loaded_by_its_path_gets_the_package_modules_names() -> None:
    loaded = by_path("shipmill_test_fleet_by_path", FLEET)
    names = [n for n in vars(fleet) if not (n.startswith("__") and n.endswith("__"))]
    assert {"main", "load", "queue", "report", "WS", "PG"} <= set(names)
    for name in names:
        assert getattr(loaded, name) is getattr(fleet, name), name
    assert loaded.__doc__ == fleet.__doc__


def test_s148_9_fleets_command_and_script_print_its_usage_and_refusal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert script_commands.run(SCRIPT, ["fleet", "--help"]) == 0
    assert capsys.readouterr().out.startswith("usage: fleet.py ")
    missing = tmp_path / "absent.toml"
    assert script_commands.run(SCRIPT, ["fleet", "report", "--fleet", str(missing)]) == 2
    assert capsys.readouterr().err == f"error: {missing}: no such file\n"
    ran = subprocess.run(
        [sys.executable, str(FLEET), "report", "--fleet", str(missing)], capture_output=True, text=True
    )
    assert (ran.returncode, ran.stdout, ran.stderr) == (2, "", f"error: {missing}: no such file\n")


def test_s169_23_a_child_of_a_moved_command_runs_it_and_its_failure_is_read_from_its_json(tmp_path: Path) -> None:
    """`child` starts a command that moved to shipmill.commands as it does any other, in any folder,
    and `child_failure` gives the refusal such a command prints on stdout"""
    shown = subprocess.run([*child(SCRIPT, "metrics"), "--help"], capture_output=True, text=True, cwd=tmp_path)
    assert shown.returncode == 0, shown.stderr
    assert shown.stdout.startswith("usage: shipmill script metrics ")
    refused = subprocess.run([*child(SCRIPT, "trends"), "o/r"], capture_output=True, text=True, cwd=tmp_path)
    assert (refused.returncode, refused.stderr) == (2, "")
    assert child_failure(refused).startswith("no .github/shipmill.toml; add a [trends] section")


@pytest.mark.parametrize(
    ("stdout", "stderr", "said"),
    [
        ("", "error: gh: 502\n", "error: gh: 502"),  # a command not moved yet
        ('{"rows": []}', "error: later\n", "error: later"),  # JSON that is no refusal
        ('{"refusals": [{"message": "a", "fix": null}, {"message": "b", "fix": "c"}]}', "", "a; b; c"),
    ],
)
def test_s169_23_a_childs_failure_is_its_refusals_or_its_stderr(stdout: str, stderr: str, said: str) -> None:
    assert child_failure(subprocess.CompletedProcess([], 2, stdout, stderr)) == said
