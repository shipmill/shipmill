"""Spec 164 section 2: test selection, tests/selection.py. Each case is a git repository in its own
folder with a hand-built map at its first commit; the selection runs on that checkout, passed in
(D-208). The plugin's cases are nested pytest runs over such a repository, whose conftest passes
its folder in as the checkout"""

import gzip
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from . import selection, testmap
from .selection import Checkout, Layout, select
from .shards import Shard

REPO = Path(__file__).resolve().parent.parent

A = '''\
"""Module a"""

X = 1


def f():
    return X


def g():
    a = 1
    b = 2
    return a + b
'''

B = """\
from pkg.a import X

Y = X + 1


def h():
    return X


def k():
    return 0


class Base:
    LIMIT = X

    def m(self):
        return 1


class Sub(Base):
    def n(self):
        return 2


def deco(fn):
    return fn


@deco
def decorated():
    return 3


def defaults(v=Y):
    return v
"""

C = """\
from pkg.b import X


def r():
    return X
"""

D = """\
import pkg.b


def s():
    return pkg.b.Y
"""

E = """\
from pkg import a


def t():
    return a.X
"""

LONE = """\
REGISTRY = []
REGISTRY.append(1)


def u():
    return REGISTRY
"""

USER = """\
import pkg.lone


def w():
    return 0
"""

SOURCES = {
    "src/pkg/__init__.py": "",
    "src/pkg/a.py": A,
    "src/pkg/b.py": B,
    "src/pkg/c.py": C,
    "src/pkg/d.py": D,
    "src/pkg/e.py": E,
    "src/pkg/lone.py": LONE,
    "src/pkg/user.py": USER,
    "tests/__init__.py": "",
    "tests/conftest.py": "from . import plug\n",
    "tests/plug.py": "PLUG = 1\n",
    "tests/helper.py": "from .deeper import VALUE\n",
    "tests/deeper.py": "from pkg.a import X\n\nVALUE = X\n",
    "tests/test_one.py": "def test_f():\n    pass\n\n\ndef test_g():\n    pass\n",
    "tests/test_two.py": "def test_h():\n    pass\n",
    "tests/test_helped.py": "from .helper import VALUE\n\n\ndef test_helped():\n    assert VALUE\n",
    "tests/test_direct.py": "from pkg.a import X\n\n\ndef test_direct():\n    assert X\n",
    "tests/test_lone.py": "import pkg.user\n\n\ndef test_lone():\n    pass\n",
    "tests/test_docs.py": "def test_doc():\n    pass\n",
    "docs/guide.md": "# guide\n",
    "data/fixture.txt": "x\n",
}

# each test by its key, and what it ran in the map's run: the functions, by file
TESTS: dict[str, str] = {
    "f": "tests/test_one.py::test_f",
    "g": "tests/test_one.py::test_g",
    "h": "tests/test_two.py::test_h",
    "k": "tests/test_two.py::test_k",
    "m": "tests/test_two.py::test_m",
    "n": "tests/test_two.py::test_n",
    "dec": "tests/test_two.py::test_dec",
    "dflt": "tests/test_two.py::test_dflt",
    "r": "tests/test_two.py::test_r",
    "s": "tests/test_two.py::test_s",
    "t": "tests/test_two.py::test_t",
    "u": "tests/test_two.py::test_u",
    "w": "tests/test_two.py::test_w",
    "helped": "tests/test_helped.py::test_helped",
    "direct": "tests/test_direct.py::test_direct",
    "lone": "tests/test_lone.py::test_lone",
    "doc": "tests/test_docs.py::test_doc",
    "lister": "tests/test_docs.py::test_list",
    "fixture": "tests/test_docs.py::test_fixture",
    "spawn": "tests/test_docs.py::test_spawn",
    "gitter": "tests/test_docs.py::test_git",
    "failed": "tests/test_docs.py::test_failed",
    "nodata": "tests/test_docs.py::test_nodata",
}
RAN = {
    "src/pkg/a.py": {"f": ["f"], "g": ["g"]},
    "src/pkg/b.py": {
        "h": ["h"],
        "k": ["k"],
        "Base.m": ["m"],
        "Sub.n": ["n"],
        "decorated": ["dec"],
        "deco": [],
        "defaults": ["dflt"],
    },
    "src/pkg/c.py": {"r": ["r"]},
    "src/pkg/d.py": {"s": ["s"]},
    "src/pkg/e.py": {"t": ["t"]},
    "src/pkg/lone.py": {"u": ["u"]},
    "src/pkg/user.py": {"w": ["w"]},
}
NEW = "tests/test_docs.py::test_added_since"  # collected, not in the map
ALWAYS = {TESTS["spawn"], TESTS["gitter"], TESTS["failed"], TESTS["nodata"], NEW}
COLLECTED = [*TESTS.values(), NEW]


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def commit(root: Path, files: dict[str, str | None], message: str = "change") -> str:
    """Write files (None deletes one), commit them, and return the commit"""
    for path, text in files.items():
        target = root / path
        if text is None:
            target.unlink()
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", message)
    return git(root, "rev-parse", "HEAD")


def entry(path: str, ids: list[str]) -> dict[str, Any]:
    ran = {name: [ids.index(TESTS[k]) for k in keys] for name, keys in RAN[path].items()}
    found = testmap.functions(SOURCES[path])
    return {
        "tests": sorted({i for tests in ran.values() for i in tests}),
        "functions": [
            {"name": f.name, "first": f.first, "last": f.last, "tests": sorted(ran.get(f.name, []))} for f in found
        ],
    }


def made_map(sha: str, **changes: Any) -> dict[str, Any]:
    """The map tests/testmap.py's build would write at sha for TESTS and RAN"""
    ids = sorted(TESTS.values())
    found: dict[str, Any] = {
        "format": testmap.FORMAT,
        "commit": sha,
        "coverage": "7.18",
        "python": "3.14.7",
        "parts": ["main"],
        "tests": ids,
        "files": {path: entry(path, ids) for path in RAN},
        "reads": {
            "docs/guide.md": {"r": [ids.index(TESTS["doc"])]},
            "data/fixture.txt": {"rb": [ids.index(TESTS["fixture"])]},
            "tests/test_lone.py": {"r": [ids.index(TESTS["lone"])]},
            "tests/test_helped.py": {"r": [ids.index(TESTS["helped"])]},
            "tests/test_direct.py": {"r": [ids.index(TESTS["direct"])]},
        },
        "listed": {"docs": [ids.index(TESTS["lister"])]},
        "spawning": [ids.index(TESTS["spawn"])],
        "git": [ids.index(TESTS["gitter"])],
        "failed": [ids.index(TESTS["failed"])],
        "audit_errors": 0,
    }
    found.update(changes)
    return found


def write_map(path: Path, found: dict[str, Any]) -> Path:
    path.write_bytes(gzip.compress(json.dumps(found).encode()))
    return path


def make_repo(root: Path, sources: dict[str, str] = SOURCES) -> str:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    return commit(root, dict(sources), "the map's commit")


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, Path, str]:
    """A checkout, the map built at its first commit, and that commit"""
    root = tmp_path / "repo"
    sha = make_repo(root)
    return root, write_map(tmp_path / "test-map.json.gz", made_map(sha)), sha


def kept(found: selection.Selection) -> set[str]:
    assert found.cause is None, found.cause
    return set(found.kept)


def keys(*names: str) -> set[str]:
    return {TESTS[n] for n in names}


def run_select(repo: tuple[Path, Path, str], files: dict[str, str | None]) -> selection.Selection:
    root, map_path, _ = repo
    commit(root, files)
    return select(map_path, COLLECTED, Checkout(root))


def test_s164_5_a_change_in_a_function_body_keeps_its_tests_and_no_other(repo: tuple[Path, Path, str]) -> None:
    found = run_select(repo, {"src/pkg/a.py": A.replace("b = 2", "b = 3")})
    assert kept(found) == keys("g") | ALWAYS
    assert found.kept[TESTS["g"]] == ("function", "src/pkg/a.py::g")


def test_s164_5_a_line_inserted_inside_a_body_is_a_change_to_that_function(repo: tuple[Path, Path, str]) -> None:
    found = run_select(repo, {"src/pkg/a.py": A.replace("    b = 2\n", "    c = 0\n    b = 2\n")})
    assert kept(found) == keys("g") | ALWAYS


def test_s164_6_a_changed_constant_keeps_the_tests_of_every_function_loading_it(repo: tuple[Path, Path, str]) -> None:
    found = run_select(repo, {"src/pkg/a.py": A.replace("X = 1", "X = 2")})
    # a.f reads X; b.h through `from pkg.a import X`; c.r through b's re-export; e.t as a.X; b.Y = X + 1
    # is derived, so d.s (pkg.b.Y) and b.defaults (v=Y) are kept; Base's body loads X and Sub's
    # bases load Base, so their methods' tests are kept; a test module loading X, and one importing
    # a helper that loads it through another, keep their tests. a.g and b.k load none of them
    assert kept(found) == keys("f", "h", "r", "t", "s", "dflt", "m", "n", "direct", "helped") | ALWAYS
    assert TESTS["g"] not in found.kept
    assert found.kept[TESTS["h"]][0] == "name"


def test_s164_6_a_changed_def_line_keeps_the_tests_of_the_functions_it_decorates(
    repo: tuple[Path, Path, str],
) -> None:
    found = run_select(repo, {"src/pkg/b.py": B.replace("def deco(fn):", "def deco(fn, *rest):")})
    assert kept(found) == keys("dec") | ALWAYS


def test_s164_6_the_example_from_a_import_x(tmp_path: Path) -> None:
    """The criterion's own example: b does `from a import X` and b.f reads X"""
    sources = {
        "src/a.py": "X = 1\n\n\ndef g():\n    return 0\n",
        "src/b.py": "from a import X\n\n\ndef f():\n    return X\n",
    }
    root = tmp_path / "repo"
    sha = make_repo(root, sources)
    ids = ["tests/test_x.py::test_bf", "tests/test_x.py::test_ag"]

    def functions(path: str, ran: dict[str, list[int]]) -> dict[str, Any]:
        found = testmap.functions(sources[path])
        every = sorted({i for t in ran.values() for i in t})
        return {
            "tests": every,
            "functions": [
                {"name": x.name, "first": x.first, "last": x.last, "tests": ran.get(x.name, [])} for x in found
            ],
        }

    files = {"src/b.py": functions("src/b.py", {"f": [0]}), "src/a.py": functions("src/a.py", {"g": [1]})}
    map_path = write_map(
        tmp_path / "map.json.gz",
        made_map(sha, tests=ids, files=files, reads={}, listed={}, spawning=[], git=[], failed=[]),
    )
    commit(root, {"src/a.py": sources["src/a.py"].replace("X = 1", "X = 2")})
    found = select(map_path, ids, Checkout(root))
    assert kept(found) == {"tests/test_x.py::test_bf"}


def test_s164_6_a_conftest_fixture_loading_a_changed_name_keeps_the_tests_below_it(tmp_path: Path) -> None:
    """A fixture is a tests/ function the test runs, and the test module that asks for it by
    name never imports the conftest defining it"""
    sources = {
        "src/pkg/__init__.py": "",
        "src/pkg/a.py": "X = 1\n\n\ndef f(v):\n    return v\n",
        "tests/__init__.py": "",
        "tests/conftest.py": "import pytest\n\nfrom pkg.a import X\n\n\n@pytest.fixture\ndef x():\n    return X\n",
        "tests/test_uses.py": "from pkg.a import f\n\n\ndef test_uses(x):\n    assert f(x) == 1\n",
    }
    root = tmp_path / "repo"
    sha = make_repo(root, sources)
    ids = ["tests/test_uses.py::test_uses"]
    functions = [
        {"name": x.name, "first": x.first, "last": x.last, "tests": [0]}
        for x in testmap.functions(sources["src/pkg/a.py"])
    ]
    files = {"src/pkg/a.py": {"tests": [0], "functions": functions}}
    found = made_map(sha, tests=ids, files=files, reads={}, listed={}, spawning=[], git=[], failed=[])
    map_path = write_map(tmp_path / "map.json.gz", found)
    commit(root, {"src/pkg/a.py": sources["src/pkg/a.py"].replace("X = 1", "X = 2")})
    assert kept(select(map_path, ids, Checkout(root))) == set(ids)  # f doesn't load X; the fixture does


@pytest.mark.parametrize(
    "files",
    [
        {"src/pkg/lone.py": LONE.replace("append(1)", "append(2)")},
        {"src/pkg/lone.py": None},
        {"src/pkg/lone.py": None, "src/pkg/alone.py": LONE},
    ],
    ids=["binds-no-name", "deleted", "renamed"],
)
def test_s164_7_a_deleted_renamed_or_nameless_change_keeps_every_test_depending_on_the_file(
    repo: tuple[Path, Path, str], files: dict[str, str | None]
) -> None:
    found = run_select(repo, files)
    # u ran lone; w ran user, which imports lone; test_lone imports user
    assert kept(found) == keys("u", "w", "lone") | ALWAYS


def test_s164_7_a_bare_call_loading_a_changed_name_keeps_every_test_depending_on_its_file(tmp_path: Path) -> None:
    """register(NAME, hello) runs at import and binds no name: a change to NAME changes what it
    registers, so every test that ran a line of plugins.py is kept, not only those of the functions
    loading NAME (none here)"""
    sources = {
        "src/pkg/__init__.py": "",
        "src/pkg/registry.py": (
            "HANDLERS = {}\n\n\ndef register(name, fn):\n    HANDLERS[name] = fn\n\n\n"
            "def lookup(name):\n    return HANDLERS[name]()\n"
        ),
        "src/pkg/plugins.py": (
            'from pkg.registry import register\n\nNAME = "hello"\n\n\ndef hello():\n    return 1\n\n\n'
            "register(NAME, hello)\n"
        ),
        "tests/__init__.py": "",
        "tests/test_lookup.py": (
            "import pkg.plugins\nfrom pkg.registry import lookup\n\n\n"
            'def test_lookup():\n    assert lookup("hello") == 1\n'
        ),
    }
    root = tmp_path / "repo"
    sha = make_repo(root, sources)
    ids = ["tests/test_lookup.py::test_lookup"]

    def ran(path: str) -> dict[str, Any]:
        found = testmap.functions(sources[path])
        return {
            "tests": [0],
            "functions": [{"name": x.name, "first": x.first, "last": x.last, "tests": [0]} for x in found],
        }

    files = {path: ran(path) for path in ("src/pkg/registry.py", "src/pkg/plugins.py")}
    map_path = write_map(
        tmp_path / "map.json.gz",
        made_map(sha, tests=ids, files=files, reads={}, listed={}, spawning=[], git=[], failed=[]),
    )
    commit(root, {"src/pkg/plugins.py": sources["src/pkg/plugins.py"].replace('"hello"', '"hi"')})
    assert kept(select(map_path, ids, Checkout(root))) == set(ids)


def test_s164_8_a_changed_test_module_keeps_all_its_tests(repo: tuple[Path, Path, str]) -> None:
    found = run_select(repo, {"tests/test_one.py": SOURCES["tests/test_one.py"] + "\n\ndef test_more():\n    pass\n"})
    assert kept(found) == keys("f", "g") | ALWAYS
    assert found.kept[TESTS["f"]] == ("test module", "tests/test_one.py")


def test_s164_8_a_changed_helper_keeps_the_tests_of_the_modules_importing_it(repo: tuple[Path, Path, str]) -> None:
    found = run_select(repo, {"tests/deeper.py": "from pkg.a import X\n\nVALUE = X + 1\n"})
    assert kept(found) == keys("helped") | ALWAYS  # test_helped imports helper, which imports deeper
    assert found.kept[TESTS["helped"]] == ("helper", "tests/deeper.py")


IMPORTED = {
    "src/pkg/__init__.py": "",
    "src/pkg/a.py": "X = 1\n\n\ndef f():\n    return X\n",
    "tests/__init__.py": "",
    "tests/conftest.py": "",
    "tests/test_base.py": "def fake():\n    return 1\n\n\ndef test_base():\n    assert fake()\n",
    "tests/test_user.py": "from .test_base import fake\n\n\ndef test_user():\n    assert fake()\n",
    "tests/helper.py": "VALUE = 1\n",
    "tests/test_mid.py": "from .helper import VALUE\n\n\ndef test_mid():\n    assert VALUE\n",
    "tests/test_top.py": "from .test_mid import VALUE\n\n\ndef test_top():\n    assert VALUE\n",
    "tests/test_named.py": (
        "from pkg.a import X\n\n\ndef make():\n    return X\n\n\ndef test_named():\n    assert make()\n"
    ),
    "tests/test_caller.py": "from .test_named import make\n\n\ndef test_caller():\n    assert make()\n",
}


@pytest.mark.parametrize(
    ("files", "importer"),
    [
        ({"tests/test_base.py": IMPORTED["tests/test_base.py"].replace("return 1", "return 2")}, "test_user"),
        ({"tests/helper.py": "VALUE = 2\n"}, "test_top"),
        ({"src/pkg/a.py": IMPORTED["src/pkg/a.py"].replace("X = 1", "X = 2")}, "test_caller"),
    ],
    ids=["test-module-changed", "helper-through-a-test-module", "name-through-a-test-module"],
)
def test_s164_8_a_test_module_another_imports_is_followed_as_a_helper(
    tmp_path: Path, files: dict[str, str | None], importer: str
) -> None:
    """Test modules import fixtures and fakes from each other (from .test_app import REPO): a change
    reaching the imported one keeps the tests of the modules importing it"""
    root = tmp_path / "repo"
    sha = make_repo(root, IMPORTED)
    ids = sorted(f"{path}::{path.removeprefix('tests/').removesuffix('.py')}" for path in IMPORTED if "/test_" in path)
    files_entry = {"src/pkg/a.py": {"tests": list(range(len(ids))), "functions": []}}
    found = made_map(sha, tests=ids, files=files_entry, reads={}, listed={}, spawning=[], git=[], failed=[])
    map_path = write_map(tmp_path / "map.json.gz", found)
    commit(root, files)
    assert f"tests/{importer}.py::{importer}" in kept(select(map_path, ids, Checkout(root)))


def test_s164_9_a_changed_path_keeps_the_tests_that_opened_it(repo: tuple[Path, Path, str]) -> None:
    found = run_select(repo, {"data/fixture.txt": "y\n"})
    assert kept(found) == keys("fixture") | ALWAYS
    assert found.kept[TESTS["fixture"]] == ("read", "data/fixture.txt")


def test_s164_9_an_added_path_keeps_the_tests_that_listed_or_read_in_its_folder(repo: tuple[Path, Path, str]) -> None:
    found = run_select(repo, {"docs/new.md": "# new\n"})
    assert kept(found) == keys("doc", "lister") | ALWAYS


@pytest.mark.parametrize("path", ["docs/new/page.md", "docs/new/deeper/page.md"])
def test_s164_9_an_added_path_in_a_new_folder_keeps_the_tests_that_listed_the_folder_it_joins(
    repo: tuple[Path, Path, str], path: str
) -> None:
    """A test that listed docs (a glob of docs/*/page.md) sees docs/new appear: adding
    skills/<new>/SKILL.md must keep a test that globs skills/*/SKILL.md"""
    found = run_select(repo, {path: "# new\n"})
    assert kept(found) == keys("lister") | ALWAYS  # docs/guide.md's reader: no listing of its changed


def test_s164_9_a_deleted_folder_keeps_the_tests_that_listed_its_parent(repo: tuple[Path, Path, str]) -> None:
    root, map_path, _ = repo
    commit(root, {"docs/old/page.md": "# old\n"})
    write_map(map_path, made_map(git(root, "rev-parse", "HEAD")))
    found = run_select(repo, {"docs/old/page.md": None})
    assert TESTS["lister"] in kept(found)


PATHS = {
    "src/shipmill/__init__.py": "",
    "src/shipmill/old.py": "def f():\n    return 1\n",
    "docs/decisions.md": "# decisions\n",
    "docs/other.md": "# other\n",
    "tests/__init__.py": "",
    "tests/test_s176_applies_to.py": "def test_paths():\n    pass\n",
    "tests/test_other.py": "def test_other():\n    pass\n",
}
EXISTS = "tests/test_s176_applies_to.py::test_paths"
OTHER = "tests/test_other.py::test_other"


@pytest.mark.parametrize(
    ("files", "status"),
    [
        ({"src/shipmill/old.py": None, "src/shipmill/new.py": PATHS["src/shipmill/old.py"]}, "R"),
        ({"src/shipmill/added.py": "X = 1\n"}, "A"),
        ({"src/shipmill/old.py": None}, "D"),
        ({"src/shipmill/old.py": "def f():\n    return 2\n"}, None),
    ],
    ids=["renamed", "added", "deleted", "modified"],
)
def test_s164_9_an_added_deleted_or_renamed_path_keeps_the_tests_that_check_paths_exist(
    tmp_path: Path, files: dict[str, str | None], status: str | None
) -> None:
    """#3904: a test that checks a repository path with Path.exists() raises no audit event, so the
    map never links it to the path; a diff that adds, deletes or renames a file keeps it all the same,
    and a diff that only modifies one doesn't"""
    root = tmp_path / "repo"
    sha = make_repo(root, PATHS)
    ids = sorted([EXISTS, OTHER])
    reads = {"docs/decisions.md": {"r": [ids.index(EXISTS)]}, "docs/other.md": {"r": [ids.index(OTHER)]}}
    map_path = write_map(
        tmp_path / "map.json.gz",
        made_map(sha, tests=ids, files={}, reads=reads, listed={}, spawning=[], git=[], failed=[]),
    )
    commit(root, files)
    found = select(map_path, ids, Checkout(root))
    if status is None:
        assert kept(found) == set()
        return
    assert kept(found) == {EXISTS}
    rule, why = found.kept[EXISTS]
    assert rule == "read"
    assert f" {status}" in why and "tests/test_s176_applies_to.py" in why


def test_s164_10_the_always_run_set_is_kept_for_an_empty_diff(repo: tuple[Path, Path, str]) -> None:
    root, map_path, _ = repo
    found = select(map_path, COLLECTED, Checkout(root))
    assert kept(found) == ALWAYS
    assert found.kept[TESTS["spawn"]][0] == "always"
    assert found.kept[NEW] == ("always", "not in the map")
    assert found.kept[TESTS["nodata"]] == ("always", "no data in the map")


@pytest.mark.parametrize(
    "path",
    [
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        "tests/conftest.py",
        "tests/plug.py",
        "tests/shards.py",
        "tests/selection.py",
        "tests/testmap.py",
        ".github/workflows/ci.yml",
        ".github/workflows/test-map.yml",
        "tools/build.py",
    ],
)
def test_s164_11_the_harness_dependencies_and_ci_run_the_full_suite(repo: tuple[Path, Path, str], path: str) -> None:
    found = run_select(repo, {path: "# changed\n"})
    assert set(found.kept) == set(COLLECTED)
    assert found.cause is not None and path in found.cause
    assert found.summary().startswith("test selection: full suite: the diff touches " + path)
    if path == "tests/plug.py":
        assert "which tests/conftest.py imports" in found.cause


def test_s164_12_an_unusable_map_runs_the_full_suite_naming_why(repo: tuple[Path, Path, str], tmp_path: Path) -> None:
    root, _, sha = repo
    checkout = Checkout(root)

    def cause(map_path: Path | None) -> str:
        found = select(map_path, COLLECTED, checkout)
        assert set(found.kept) == set(COLLECTED)
        assert found.cause is not None
        assert found.summary() == f"test selection: full suite: {found.cause}"
        return found.cause

    assert cause(None) == "no map restored"
    assert cause(tmp_path / "absent.json.gz").startswith("no map restored")
    assert cause(write_map(tmp_path / "v.json.gz", made_map(sha, format=99))) == (
        f"the map's format is 99, the selector reads {testmap.FORMAT}"
    )
    garbage = tmp_path / "garbage.json.gz"
    garbage.write_bytes(b"not a gzip")
    assert cause(garbage).startswith("the map doesn't parse")
    listed = tmp_path / "list.json.gz"
    listed.write_bytes(gzip.compress(b"[]"))
    assert cause(listed).startswith("the map doesn't parse")
    assert cause(write_map(tmp_path / "f.json.gz", {"format": testmap.FORMAT})).startswith("the map doesn't parse")

    git(root, "switch", "-q", "-c", "elsewhere")
    aside = commit(root, {"docs/aside.md": "aside\n"})
    git(root, "switch", "-q", "main")
    assert cause(write_map(tmp_path / "a.json.gz", made_map(aside))) == (
        f"the map's commit {aside[:12]} is not an ancestor of the checked-out commit"
    )
    assert "is not an ancestor" in cause(write_map(tmp_path / "u.json.gz", made_map("0" * 40)))

    commit(root, {"src/pkg/a.py": A.replace("b = 2", "b = 3")})
    broken = made_map(sha, files={"src/pkg/a.py": {"tests": [], "functions": [{"name": "g"}]}})
    assert cause(write_map(tmp_path / "b.json.gz", broken)).startswith("the map doesn't parse")


def test_s164_13_the_diff_runs_from_the_maps_commit_not_the_merge_base(repo: tuple[Path, Path, str]) -> None:
    root, map_path, _ = repo
    commit(root, {"src/pkg/a.py": A.replace("b = 2", "b = 3")}, "main changes g after the map")
    base = git(root, "rev-parse", "HEAD")
    git(root, "switch", "-q", "-c", "pr")
    commit(root, {"docs/guide.md": "# guide, edited\n"}, "the pull request touches only the guide")
    assert git(root, "merge-base", "pr", "main") == base
    found = select(map_path, COLLECTED, Checkout(root))
    assert kept(found) == keys("g", "doc") | ALWAYS
    assert found.kept[NEW][0] == "always"  # added since the map: kept


def test_s164_15_the_summary_names_the_map_the_changes_the_rules_and_the_share(repo: tuple[Path, Path, str]) -> None:
    root, map_path, sha = repo
    commit(root, {"docs/guide.md": "# guide, edited\n"})
    commit(root, {"src/pkg/a.py": A.replace("b = 2", "b = 3")})
    found = select(map_path, COLLECTED, Checkout(root))
    assert found.summary() == (
        f"test selection: map {sha[:12]}, 2 commits behind; changed: docs/guide.md, src/pkg/a.py; "
        f"kept 7 of {len(COLLECTED)} tests (29%): function 1, name 0, test module 0, helper 0, read 1; always-run 5"
    )
    assert f"kept {TESTS['g']}: function, src/pkg/a.py::g" in found.details()
    assert f"kept {TESTS['doc']}: read, docs/guide.md" in found.details()


# --- the plugin, in nested pytest runs

PROJECT_A = "def f():\n    return 1\n\n\ndef g():\n    return 2\n"
CHECKS_CONFTEST = """\
from pathlib import Path

from tests import selection
from tests.shards import Shard

ROOT = Path(__file__).resolve().parent.parent


def pytest_addoption(parser):
    parser.addoption("--shard", default=None)
    selection.add_option(parser)


def pytest_configure(config):
    selection.configure(config, ROOT, selection.Layout(tests="checks"))


def pytest_collection_modifyitems(config, items):  # as tests/conftest.py splits a shard
    text = config.getoption("--shard")
    if text is None:
        return
    shard = Shard.parse(text)
    dropped = [item for item in items if not shard.holds(item.nodeid)]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
    items[:] = [item for item in items if shard.holds(item.nodeid)]
"""
NAMES = [f"test_{n}" for n in range(8)]
RAN_F = {"test_0", "test_3", "test_5"}  # the tests that ran f; the others ran g


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """A checkout whose map was built at its first commit, and whose second commit changes f"""
    root = tmp_path_factory.mktemp("s164-select")
    tests = "".join(f"def {n}():\n    pass\n\n\n" for n in NAMES)
    sha = make_repo(
        root,
        {
            "src/pkg/__init__.py": "",
            "src/pkg/a.py": PROJECT_A,
            "checks/__init__.py": "",
            "checks/conftest.py": CHECKS_CONFTEST,
            "checks/test_x.py": tests,
        },
    )
    ids = sorted(f"checks/test_x.py::{n}" for n in NAMES)
    by_name = {f.name: f for f in testmap.functions(PROJECT_A)}
    ran = {
        "f": [ids.index(f"checks/test_x.py::{n}") for n in sorted(RAN_F)],
        "g": [ids.index(f"checks/test_x.py::{n}") for n in NAMES if n not in RAN_F],
    }
    files = {
        "src/pkg/a.py": {
            "tests": list(range(len(ids))),
            "functions": [
                {"name": name, "first": by_name[name].first, "last": by_name[name].last, "tests": sorted(t)}
                for name, t in ran.items()
            ],
        }
    }
    found = made_map(sha, tests=ids, files=files, reads={}, listed={}, spawning=[], git=[], failed=[])
    map_path = write_map(root.parent / f"{root.name}-map.json.gz", found)
    commit(root, {"src/pkg/a.py": PROJECT_A.replace("return 1", "return 10")})
    return root, map_path


def nested(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "COVERAGE_"))}
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "--rootdir", str(root), *args, "checks"],
        cwd=root,
        env=env | {"PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        check=False,
    )


def passed(output: str) -> set[str]:
    return set(re.findall(r"checks/test_x\.py::(test_\d+) PASSED", output)) | set(
        re.findall(r"PASSED checks/test_x\.py::(test_\d+)", output)
    )


def test_s164_15_the_plugin_prints_the_summary_before_the_tests_and_each_rule_under_v(
    project: tuple[Path, Path],
) -> None:
    root, map_path = project
    done = nested(root, "-v", "--test-map-select", str(map_path))
    assert done.returncode == 0, done.stdout + done.stderr
    summary = next(line for line in done.stdout.splitlines() if line.startswith("test selection: "))
    assert "1 commit behind; changed: src/pkg/a.py; kept 3 of 8 tests (38%): function 3," in summary
    assert done.stdout.index(summary) < done.stdout.index(" PASSED")
    assert "kept checks/test_x.py::test_0: function, src/pkg/a.py::f" in done.stdout
    assert passed(done.stdout) == RAN_F


def test_s164_16_a_shard_splits_the_kept_tests_by_crc32_and_an_empty_one_passes(project: tuple[Path, Path]) -> None:
    root, map_path = project
    empty = 0
    for index in range(1, 5):
        done = nested(root, "-v", "--test-map-select", str(map_path), "--shard", f"{index}/4")
        assert done.returncode == 0, done.stdout + done.stderr
        mine = {n for n in RAN_F if Shard(index, 4).holds(f"checks/test_x.py::{n}")}
        assert passed(done.stdout) == mine
        assert f"; shard {index}/4 runs {len(mine)}" in done.stdout
        if not mine:
            empty += 1
            assert selection.EMPTY_SHARD in done.stdout
    assert empty >= 1  # 3 kept tests over 4 shards


def test_s164_16_under_xdist_the_summary_prints_once_and_an_empty_shard_passes(project: tuple[Path, Path]) -> None:
    root, map_path = project
    empty = next(i for i in range(1, 5) if not any(Shard(i, 4).holds(f"checks/test_x.py::{n}") for n in RAN_F))
    done = nested(root, "-n", "2", "--test-map-select", str(map_path), "--shard", f"{empty}/4")
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.count("test selection: ") == 1
    assert selection.EMPTY_SHARD in done.stdout
    whole = nested(root, "-n", "2", "--test-map-select", str(map_path))
    assert whole.returncode == 0, whole.stdout + whole.stderr
    assert whole.stdout.count("test selection: ") == 1
    assert "3 passed" in whole.stdout


def test_without_the_option_nothing_is_selected(project: tuple[Path, Path]) -> None:
    root, _ = project
    done = nested(root, "-q")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "test selection" not in done.stdout
    assert f"{len(NAMES)} passed" in done.stdout


def test_a_layout_names_modules_below_its_import_roots() -> None:
    layout = Layout()
    assert layout.module_name("src/shipmill/commands/entry.py") == "shipmill.commands.entry"
    assert layout.module_name("src/shipmill/__init__.py") == "shipmill"
    assert layout.module_name("tests/helper.py") == "tests.helper"
    assert layout.module_name("skills/_shipmill_guard.py") == "skills._shipmill_guard"
