"""Spec 169 slice 4a (S-169-37): the nine modules that read shipmill's marks are declared in `domain/`,
and each old module imports its names back; `readings.py` alone keeps code, the two commands that
record and show a reading. What each reader answers is held by the tests written before the lift,
which reach it by its old name"""

import ast
import importlib
import json
import subprocess
import sys
from collections.abc import Callable
from types import ModuleType

import pytest

from shipmill import question_family
from shipmill.domain import grammar
from shipmill.domain.errors import ShipmillError

from .test_v2_imports import ALLOWED, SRC, imports, under

LIFTED = (
    "agent_marker",
    "command_marks",
    "item_marks",
    "plan_marks",
    "plan_rule",
    "question_family",
    "readings",
    "thread_marks",
    "verdicts",
)
AREA = {
    name: "items" if name in ("command_marks", "item_marks", "plan_rule", "readings") else "marks" for name in LIFTED
}
"""Each lifted module's area of `domain` (spec 170 section 1)"""
RECORDS_AND_SHOWS = {
    "LIMIT",
    "_BOUND",
    "ReadingsHub",
    "RecordRequest",
    "Owed",
    "_stamp",
    "_said",
    "_one",
    "_key",
    "_logins",
    "show",
    "_reading",
    "bodies",
    "_readings_comments",
    "record",
    "as_json",
}
"""What `readings.py` keeps until phase 4.2: `shipmill readings record` and `readings show`"""

# Each a text no marker reader may take for its kind: no text, a marker line cut short, with no
# visible line, under another kind's line, with a key twice, quoted, or with no agent marker
AGENT = "\n\nWritten by shipmill.\n<!-- shipmill:agent -->"
BROKEN = (
    "",
    "\n\n",
    "<!-- shipmill:",
    "<!-- shipmill: -->",
    "<!-- shipmill:nothing -->" + AGENT,
    "<!-- shipmill:verdict word=implement" + AGENT,
    "<!-- shipmill:verdict word=implement word=feature -->" + AGENT,
    "Says something.\n<!-- shipmill:verdict word=implement -->" + AGENT,
    "> <!-- shipmill:check state=after -->" + AGENT,
    "Triage verdict: implement.\n<!-- shipmill:verdict word=implement -->",
    "\x00\u2028<!-- shipmill:relay by=@@ -->" + AGENT,
)
READS: dict[str, Callable[[ModuleType, str], bool]] = {
    "agent_marker": lambda m, body: not m.carries(body) or body.endswith(AGENT),
    "command_marks": lambda m, body: m.opening(body, "o/r") is None and not m.is_status(body),
    "item_marks": lambda m, body: m.read(body, "o/r") is None and m.depends(body, "o/r") == (),
    "plan_marks": lambda m, body: m.plan(body) is None and m.revised(body) is None,
    "question_family": lambda m, body: not (m.is_question(body) or m.is_decided(body) or m.is_relay(body)),
    "readings": lambda m, body: not m.readings_comment(body),
    "thread_marks": lambda m, body: m.opening(body) is None and m.check(body) is None,
    "verdicts": lambda m, body: m.read(body, "o/r") is None and not m.is_verdict(body),
}


def declared(path: str) -> set[str]:
    """Each name a module's top level declares with a class, a function or an assignment, and each
    other statement but its docstring and its imports as its own source"""
    found: set[str] = set()
    for node in ast.parse((SRC / path).read_text(encoding="utf-8")).body[1:]:
        if isinstance(node, ast.ClassDef | ast.FunctionDef):
            found.add(node.name)
        elif isinstance(node, ast.Assign):
            found |= {name.id for target in node.targets for name in ast.walk(target) if isinstance(name, ast.Name)}
        elif not isinstance(node, ast.Import | ast.ImportFrom):
            found.add(ast.unparse(node))
    return found


@pytest.mark.parametrize("name", LIFTED)
def test_s169_37_the_old_module_holds_import_lines_alone(name: str) -> None:
    """S-169-37: the old module declares nothing, save the part of `readings.py` that records and
    shows, and takes its names from `domain`"""
    if name == "readings":
        assert declared("readings.py") == RECORDS_AND_SHOWS
        return
    assert declared(f"{name}.py") == set()
    targets = {imp.target for imp in imports(SRC, SRC / f"{name}.py")}
    assert targets and all(under(target, ("shipmill.domain",)) for target in targets), targets


@pytest.mark.parametrize("name", LIFTED)
def test_s169_37_the_reader_is_the_domains_and_imported_back(name: str) -> None:
    """S-169-37: every public name the module declares in `domain` is the old module's as the same
    object, and the module imports nothing of shipmill's outside `domain`, through no `ALLOWED`
    entry"""
    old = importlib.import_module(f"shipmill.{name}")
    new = importlib.import_module(f"shipmill.domain.{AREA[name]}.{name}")
    names = {
        one for one in declared(f"domain/{AREA[name]}/{name}.py") if one.isidentifier() and not one.startswith("_")
    }
    assert names and not names & RECORDS_AND_SHOWS
    for one in names:
        assert getattr(old, one) is getattr(new, one), one
    ours = {
        i.target for i in imports(SRC, SRC / "domain" / AREA[name] / f"{name}.py") if under(i.target, ("shipmill",))
    }
    assert ours and all(under(target, ("shipmill.domain",)) for target in ours), ours
    assert f"shipmill.domain.{AREA[name]}.{name}" not in {module for module, *_ in ALLOWED}


@pytest.mark.parametrize("name", sorted(READS))
@pytest.mark.parametrize("body", BROKEN)
def test_s169_37_a_broken_text_says_nothing(name: str, body: str) -> None:
    """S-169-37: a broken marker is none of a reader's, by the reader's old name and its new one"""
    for where in ("shipmill", f"shipmill.domain.{AREA[name]}"):
        assert READS[name](importlib.import_module(f"{where}.{name}"), body)


def test_s169_37_the_legacy_relays_line_is_the_grammars() -> None:
    """S-169-37, S-166-9: the write guard's pattern moved beside the login it is built from, since
    of `domain` a reader of marks imports no `re`"""
    assert question_family.DECISION_BY_NAMED is grammar.DECISION_BY_NAMED
    assert grammar.DECISION_BY_NAMED.match("Decision by `@amy`: 1")
    assert not grammar.DECISION_BY_NAMED.match("Decision by amy: 1")


@pytest.mark.parametrize("name", LIFTED)
def test_s169_37_each_reader_imports_alone(name: str) -> None:
    """S-169-37: the moved module loads first in a fresh process, with no import cycle and with none
    of the old tree behind it"""
    code = (
        f"import json, sys, shipmill.domain.{AREA[name]}.{name}; "
        "print(json.dumps(sorted(m for m in sys.modules if m.startswith('shipmill.'))))"
    )
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    loaded = json.loads(ran.stdout)
    assert f"shipmill.domain.{AREA[name]}.{name}" in loaded
    assert [module for module in loaded if not under(module, ("shipmill.domain",))] == []


def test_s169_37_a_refusal_is_the_error_it_was() -> None:
    """S-169-37: a reader's refusal is the one error base, so each `except ReleaseError` still
    catches it"""
    with pytest.raises(ShipmillError, match="is no thread kind"):
        importlib.import_module("shipmill.thread_marks").pair("nothing")
