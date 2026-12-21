"""Spec 164 section 1: the test map's recording plugin, tests/testmap.py. Each nested run is a pytest
process over a small project in its own folder, whose conftest passes that folder in as the
checkout's root and its package as the measured folder"""

import ast
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from . import testmap
from .testmap import Scopes, globbed, spawn_kinds

REPO = Path(__file__).resolve().parent.parent

MOD = '''\
"""The measured module"""

import functools


def f():
    return 1


def g():
    return 2


@functools.cache
def cached():
    return 3


def at_collection():
    return 4


def in_fixture():
    return 5


def at_teardown():
    return 6


class Box:
    @staticmethod
    @functools.lru_cache(maxsize=None)
    def boxed():
        return 7
'''

LATE = '''\
"""Imported by a test, never read as a file"""


def late():
    return 8
'''

CONFTEST = """\
import os
from pathlib import Path

import pytest

from pkg import mod
from tests import testmap

ROOT = Path(__file__).resolve().parent.parent


def pytest_addoption(parser):
    testmap.add_option(parser)


def pytest_configure(config):
    testmap.configure(config, ROOT, ("pkg",))


@pytest.fixture(scope="module")
def shared():
    mod.in_fixture()
    (ROOT / "data" / "shared.txt").read_text()
    yield
    mod.at_teardown()
    os.listdir(ROOT / "data" / "sub")
"""

TEST_A = """\
import glob
import os
import subprocess
import sys
from pathlib import Path

from pkg import mod

ROOT = Path(__file__).resolve().parent.parent
NOTES = (ROOT / "data" / "notes.txt").read_text()
VALUE = mod.at_collection()


def test_f():
    assert mod.f() == 1


def test_g():
    assert mod.g() == 2


def test_cached_first():
    assert mod.cached() == 3
    assert mod.Box.boxed() == 7


def test_cached_again():
    assert mod.cached() == 3
    assert mod.Box.boxed() == 7


def test_shared(shared):
    pass


def test_spawns_python():
    subprocess.run([sys.executable, "-c", "pass"], check=True)


def test_git_on_checkout():
    subprocess.run(["git", "-C", str(ROOT), "status"], capture_output=True, check=False)


def test_git_init_inside():
    subprocess.run(["git", "init", "-q", str(ROOT / "made")], capture_output=True, check=False)


def test_git_elsewhere(tmp_path):
    subprocess.run(["git", "-C", str(tmp_path), "status"], capture_output=True, check=False)


def test_reads_and_lists():
    (ROOT / "data" / "notes.txt").read_text()
    (ROOT / "data" / "out.txt").write_text("x")
    os.listdir(ROOT / "data")
    list(os.scandir(ROOT / "data" / "sub"))
    glob.glob(str(ROOT / "pkg" / "*.py"))


def test_reads_a_py_as_text():
    (ROOT / "pkg" / "mod.py").read_text()


def test_imports():
    import pkg.late

    assert pkg.late.late() == 8


def test_fails():
    assert mod.f() == 2
"""

TEST_B = """\
from pkg import mod


def test_other():
    assert mod.g() == 2


def test_shared_too(shared):
    pass
"""

A = "checks/test_a.py::"
B = "checks/test_b.py::"
ALL_A = {
    A + name
    for name in (
        "test_f",
        "test_g",
        "test_cached_first",
        "test_cached_again",
        "test_shared",
        "test_spawns_python",
        "test_git_on_checkout",
        "test_git_init_inside",
        "test_git_elsewhere",
        "test_reads_and_lists",
        "test_reads_a_py_as_text",
        "test_imports",
        "test_fails",
    )
}
ALL = ALL_A | {B + "test_other", B + "test_shared_too"}
SHARED = {A + "test_shared", B + "test_shared_too"}


def project(root: Path) -> Path:
    for path, text in {
        "pkg/__init__.py": "",
        "pkg/mod.py": MOD,
        "pkg/late.py": LATE,
        "data/notes.txt": "notes\n",
        "data/shared.txt": "shared\n",
        "data/sub/x.txt": "x\n",
        "checks/conftest.py": CONFTEST,
        "checks/test_a.py": TEST_A,
        "checks/test_b.py": TEST_B,
    }.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    return root


def nested_env() -> dict[str, str]:
    """The outer run's environment for a nested pytest: tests.testmap importable from this checkout,
    no bytecode written, so an import reads the .py itself, and none of the outer run's pytest
    settings"""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "COVERAGE_"))}
    return env | {"PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}


def build(root: Path, out: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            *extra,
            "--test-map-build",
            str(out),
            "checks",
        ],
        cwd=root,
        env=nested_env(),
        capture_output=True,
        text=True,
        check=False,
    )


def parts(out: Path) -> list[dict[str, Any]]:
    return [json.loads(gzip.decompress(p.read_bytes())) for p in sorted(out.glob("part-*.json.gz"))]


def ids(part: dict[str, Any], indexes: list[int]) -> set[str]:
    return {part["tests"][i] for i in indexes}


def function(part: dict[str, Any], name: str) -> dict[str, Any]:
    found: list[dict[str, Any]] = [f for f in part["files"]["pkg/mod.py"]["functions"] if f["name"] == name]
    assert len(found) == 1, found
    return found[0]


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = project(tmp_path_factory.mktemp("s164"))
    done = build(root, root / "map")
    assert done.returncode == 1, done.stdout + done.stderr  # test_fails fails, and the map is built
    (part,) = parts(root / "map")
    return part


def test_s164_1_a_test_is_listed_under_the_functions_it_ran_and_not_the_others(built: dict[str, Any]) -> None:
    assert set(built["tests"]) == ALL
    assert built["format"] == testmap.FORMAT
    f = function(built, "f")
    assert (f["first"], f["last"]) == (MOD.splitlines().index("def f():") + 1, MOD.splitlines().index("def f():") + 2)
    assert ids(built, f["tests"]) == {A + "test_f", A + "test_fails"}
    assert ids(built, function(built, "g")["tests"]) == {A + "test_g", B + "test_other"}
    assert ids(built, built["files"]["pkg/mod.py"]["tests"]) >= {A + "test_f", B + "test_other"}


def test_s164_1_a_cached_function_is_listed_for_every_test_that_calls_it(built: dict[str, Any]) -> None:
    both = {A + "test_cached_first", A + "test_cached_again"}
    cached = function(built, "cached")
    assert cached["first"] == MOD.splitlines().index("@functools.cache") + 1  # its decorator is its first line
    assert ids(built, cached["tests"]) == both
    assert ids(built, function(built, "Box.boxed")["tests"]) == both


def test_s164_1_collection_and_shared_fixtures_go_to_the_tests_they_serve(built: dict[str, Any]) -> None:
    assert ids(built, function(built, "at_collection")["tests"]) == ALL_A
    assert ids(built, function(built, "in_fixture")["tests"]) == SHARED
    assert ids(built, function(built, "at_teardown")["tests"]) == SHARED


def test_s164_2_reads_listings_spawns_and_git_are_recorded(built: dict[str, Any]) -> None:
    reads = {path: {mode: ids(built, t) for mode, t in modes.items()} for path, modes in built["reads"].items()}
    assert reads["data/notes.txt"] == {"r": ALL_A}  # read while test_a.py was collected
    assert reads["data/out.txt"] == {"w": {A + "test_reads_and_lists"}}
    assert reads["data/shared.txt"] == {"r": SHARED}
    assert reads["pkg/mod.py"] == {"r": {A + "test_reads_a_py_as_text"}}
    assert "pkg/late.py" not in reads  # an import's read
    listed = {path: ids(built, t) for path, t in built["listed"].items()}
    assert listed["data"] == {A + "test_reads_and_lists"}
    assert listed["data/sub"] == {A + "test_reads_and_lists"} | SHARED  # the fixture's teardown listed it
    assert listed["pkg"] == {A + "test_reads_and_lists"}  # through glob.glob
    assert ids(built, built["spawning"]) == {A + "test_spawns_python"}
    assert ids(built, built["git"]) == {A + "test_git_on_checkout"}
    assert ids(built, built["failed"]) == {A + "test_fails"}
    assert built["audit_errors"] == 0


def test_s164_1_each_xdist_worker_writes_its_own_part(tmp_path: Path) -> None:
    root = project(tmp_path)
    done = build(root, root / "map", "-n", "2")
    assert done.returncode == 1, done.stdout + done.stderr
    found = parts(root / "map")
    assert sorted(p["part"].split("-")[0] for p in found) == ["gw0", "gw1"]
    assert set().union(*(set(p["tests"]) for p in found)) == ALL
    assert sum(len(p["tests"]) for p in found) == len(ALL)
    for part in found:
        if A + "test_f" in part["tests"]:
            assert ids(part, function(part, "f")["tests"]) == {A + "test_f"} | ({A + "test_fails"} & set(part["tests"]))


def test_s164_1_a_function_owns_its_body_and_not_its_def_line() -> None:
    source = (
        "import x\n\n\n@dec\ndef f(a):\n    def g():\n        return a\n    return g\n\n\n"
        "class C:\n    def m(self): return 1\n"
    )
    scopes = Scopes.of(source)
    assert [(f.name, f.first, f.last) for f in scopes.functions] == [
        ("f", 4, 8),
        ("f.<locals>.g", 6, 7),
        ("C.m", 12, 12),
    ]
    assert scopes.arc(1, 4) is None  # the module runs the decorator and def lines
    assert scopes.arc(-1, 1) is None
    assert scopes.arc(-4, 6) == 0  # f's entry
    assert scopes.arc(6, 8) == 0  # f defines g
    assert scopes.arc(-6, 7) == 1  # g's entry
    assert scopes.arc(7, -6) == 1
    assert scopes.arc(-12, 12) == 2  # a one-line method


def test_s164_2_a_spawn_is_a_python_one_or_git_on_the_checkout() -> None:
    root = "/w/repo"
    assert spawn_kinds([sys.executable, "-c", "pass"], None, root) == {"python"}
    for program in ("python3", "python3.14", "/usr/bin/python", "shipmill", "uv", "/x/uvx", "skills/a/scripts/b.py"):
        assert spawn_kinds([program, "x"], None, root) == {"python"}, program
    assert spawn_kinds(["/bin/sh", "-c", "uv run pytest"], None, root) == {"python"}
    assert spawn_kinds(["git", "status"], root, root) == {"git"}
    assert spawn_kinds(["git", "-C", "/w/repo/sub", "log"], "/tmp", root) == {"git"}
    assert spawn_kinds(["git", "-c", "a=b", "-C", "sub", "log"], root, root) == {"git"}
    assert spawn_kinds(["git", "-C", "/tmp/r", "status"], root, root) == frozenset()
    assert spawn_kinds(["git", "init", "/w/repo/new"], root, root) == frozenset()
    assert spawn_kinds(["git", "clone", "a", "b"], root, root) == frozenset()
    assert spawn_kinds(["gh", "pr", "list"], root, root) == frozenset()


def test_s164_2_a_shell_script_is_read_for_every_command_it_runs() -> None:
    """A shell's -c script spawns what any of its commands names, after the shell's own options
    too, as tests/test_delivery_hooks.py's hook command and a workflow step's bash run them"""
    root = "/w/repo"
    hook = 'd="$R/hooks/delivery.py"; if p=$(uv python find 2>/dev/null) && [ -x "$p" ]; then exec "$p" "$d"; fi'
    assert spawn_kinds(["/bin/sh", "-c", hook], root, root) == {"python"}
    step = 'if [ -z "$KEY" ]; then\n  exit 1\nfi\nuvx shipmill land'
    assert spawn_kinds(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step], root, root) == {"python"}
    assert spawn_kinds(["bash", "-e", "-c", "set -e\ncurrent=$(git rev-parse HEAD)"], root, root) == {"git"}
    assert spawn_kinds(["bash", "-e", "-c", "echo 'uv is missing' && git -C /tmp/r log"], root, root) == frozenset()


def test_s164_2_a_glob_lists_the_folder_before_its_wildcards() -> None:
    assert globbed("/w/repo/docs/*.md") == "/w/repo/docs"
    assert globbed("/w/repo/**/x/*.py") == "/w/repo"
    assert globbed("*.py") == ""
    assert globbed("/w/repo/docs/a.md") == "/w/repo/docs"


def test_s164_3_a_run_without_the_option_imports_no_coverage(tmp_path: Path) -> None:
    probe = (
        "import json, sys, pytest\n"
        "class Probe:\n"
        "    loaded = []\n"
        "    def pytest_unconfigure(self, config):\n"
        "        Probe.loaded = sorted(m for m in sys.modules if m.partition('.')[0] == 'coverage')\n"
        "code = pytest.main(sys.argv[1:], plugins=[Probe()])\n"
        "print(json.dumps([int(code), Probe.loaded]))\n"
    )
    args = ["-q", "-p", "no:cacheprovider", "tests/test_shards.py::test_a_shard_parses_n_of_m"]

    def loaded(*extra: str) -> list[str]:
        done = subprocess.run(
            [sys.executable, "-c", probe, *args, *extra],
            cwd=REPO,
            env=nested_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        code, modules = json.loads(done.stdout.splitlines()[-1])
        assert code == 0, done.stdout + done.stderr
        return list(modules)

    assert loaded() == []
    assert "coverage" in loaded("--test-map-build", str(tmp_path / "map"))  # the probe sees it when it is there


def test_s164_3_the_plugin_assigns_no_attribute_but_its_own_and_no_environment() -> None:
    source = Path(testmap.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        targets = (
            node.targets
            if isinstance(node, ast.Assign)
            else [node.target]
            if isinstance(node, ast.AugAssign | ast.AnnAssign)
            else []
        )
        for target in targets:
            if isinstance(target, ast.Attribute):  # only its own state: an instance's attribute
                assert isinstance(target.value, ast.Name) and target.value.id == "self", ast.unparse(target)
    assert "setattr" not in source and "environ" not in source and "putenv" not in source
