"""S-169-30: `state watch` runs from `commands/state_watch.py`: how its answer is read by the callers that
start it as a process, its host sections, and what is left of the watch's old module"""

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill import script_commands
from shipmill.commands import state_watch
from shipmill.commands.state_watch import gate_read
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.watch_row import GateReadFailed
from shipmill.forge import product_gh

from .conftest import at_origin_head
from .test_app_token import executable

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

ROOT = Path(__file__).resolve().parents[1]
ROW = {"state": "PRS_OPEN", "subject": "o/r", "detail": "#3", "agent": False, "fix": None}


def ended(code: int, out: str, err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["watch"], code, out, err)


def result(**changed: object) -> str:
    whole = {"ok": True, "command": "state watch", "action": False, "rows": [ROW], "notes": ["a note"]}
    return json.dumps({**whole, **changed})


# -- what a caller takes for an answer --------------------------------------------------------------


@pytest.mark.parametrize("code", [0, 1])
def test_s169_30_a_result_reads_as_its_rows_and_its_notes(code: int) -> None:
    found = script_commands.watched(ended(code, result(), "warned\n"))
    assert (found.returncode, found.stdout, found.stderr) == (code, f"{json.dumps(ROW)}\n", "a note\nwarned\n")


REFUSAL = json.dumps({"ok": False, "code": "REFUSED", "refusals": [{"message": "no config", "fix": "write one"}]})


@pytest.mark.parametrize(
    ("code", "out"),
    [
        (0, ""),
        (1, ""),  # a crash exits 1, as a report with an action row does
        (0, "not json"),
        (0, json.dumps(ROW)),  # the line an older release printed for a row
        (0, "[]"),
        (0, result(ok=False)),
        (0, result(rows=None)),
        (0, result(rows=[{"state": "PRS_OPEN"}])),
        (0, result(notes="n")),
        (3, result()),
        (2, REFUSAL),
        (1, REFUSAL),
    ],
)
def test_s169_30_no_other_output_is_read_as_nothing_found(code: int, out: str) -> None:
    found = script_commands.watched(ended(code, out))
    assert found.returncode >= 2 and found.stdout == ""
    assert found.stderr.startswith("error: ")


def test_s169_30_a_refusal_says_its_message_to_the_caller() -> None:
    assert "no config" in script_commands.watched(ended(2, REFUSAL)).stderr


# -- the host's sections ----------------------------------------------------------------------------


CLAUDE = """#!/bin/sh
case "$1" in
  agents) [ -f "$HOME/no-agents" ] && { echo "no agents" >&2; exit 1; }; echo '[]' ;;
  plugin) [ -f "$HOME/no-plugins" ] && { echo "no plugins" >&2; exit 1; }; echo '[]' ;;
esac
"""
MARKET = {"name": "shipmill", "source": {"source": "github", "repo": "shipmill/shipmill", "ref": "v0.1.0"}}
GH = f"""#!/bin/sh
echo '{json.dumps({"plugins": [MARKET]})}'
"""


@pytest.fixture
def host(tmp_path: Path) -> dict[str, str]:
    fakes, home = tmp_path / "fakes", tmp_path / "home"
    fakes.mkdir()
    home.mkdir()
    executable(fakes / "claude", CLAUDE)
    executable(fakes / "gh", GH)
    return {**os.environ, "HOME": str(home), "PATH": f"{fakes}{os.pathsep}/usr/bin{os.pathsep}/bin"}


def section(name: str, env: dict[str, str], cwd: Path, *words: str) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "shipmill", "state", "watch", "o/r", "--host", name, *words, "--json"]
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, check=False)


@pytest.mark.parametrize(
    ("broken", "failing", "reading"), [("no-agents", "sessions", "shipmill"), ("no-plugins", "shipmill", "sessions")]
)
def test_s169_30_a_host_section_reads_alone_while_the_other_fails(
    tmp_path: Path, host: dict[str, str], broken: str, failing: str, reading: str
) -> None:
    (Path(host["HOME"]) / broken).touch()
    refused = section(failing, host, tmp_path)
    assert refused.returncode == 2 and json.loads(refused.stdout)["ok"] is False
    assert "rows" not in json.loads(refused.stdout)  # a read that failed never reads as nothing found
    found = section(reading, host, tmp_path)
    assert found.returncode in (0, 1) and json.loads(found.stdout)["ok"] is True, found.stdout


@pytest.mark.parametrize("width", [[], ["--host-wide"]], ids=["the repo's", "the whole host's"])
def test_s169_30_the_shipmill_section_reads_at_both_widths(
    tmp_path: Path, host: dict[str, str], width: list[str]
) -> None:
    found = section("shipmill", host, tmp_path, *width)
    assert found.returncode in (0, 1), found.stdout
    assert json.loads(found.stdout)["command"] == state_watch.NAME


# -- the gate's read, and the module it left ----------------------------------------------------------


def test_s169_30_a_gate_read_of_a_bad_config_fails_before_any_github_call(tmp_path: Path) -> None:
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "shipmill.toml").write_text('mode = "off"\ncolour = "red"\n', encoding="utf-8")
    at_origin_head(tmp_path)
    env = {"PATH": str(tmp_path)}  # no gh to run
    with pytest.raises(GateReadFailed, match="colour") as failed:
        gate_read(["o/r", "--repo", str(tmp_path), "--tier", "3"], env)
    assert failed.value.code == 2


def test_s169_30_the_old_module_holds_only_imports() -> None:
    tree = ast.parse((ROOT / "src" / "shipmill" / "state" / "watch.py").read_text(encoding="utf-8"))
    rest = [n for n in tree.body if not isinstance(n, ast.Import | ast.ImportFrom)]
    assert [type(n) for n in rest] == [ast.Expr, ast.Assign]  # its docstring and __all__


def test_s169_30_no_moved_read_is_started_as_a_child() -> None:
    """A process starts only through `spawn` and the reads of `forge` and `store`; none is given a moved
    command's words or Python's own path"""
    source = (ROOT / "src" / "shipmill" / "commands" / "state_watch.py").read_text(encoding="utf-8")
    assert "sys.executable" not in source and "python -m" not in source
    lists = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.List)]
    words = [[e.value for e in n.elts if isinstance(e, ast.Constant)] for n in lists]
    assert not [w for w in words if w[:2] in (["state", "triage"], ["state", "intake"], ["state", "upstream"])]
    assert not [w for w in words if w[:1] == ["script"]]


@pytest.mark.parametrize("text", [None, "{", '{"version": "next"}'])
def test_s148_11_a_plugin_that_names_no_version_fails_the_read_and_never_ends_the_gates_process(
    tmp_path: Path, text: str | None
) -> None:
    """The read of a product's other repo (spec 065) runs the CLI the plugin pins. The plugin's own refusal is a
    SystemExit, which gate_read lets through: the read raises ShipmillError, which it takes for GateReadFailed"""
    plugin = tmp_path / "plugin.json"
    if text is not None:
        plugin.write_text(text, encoding="utf-8")
    with pytest.raises(ShipmillError, match=re.escape(str(plugin))) as caught:
        product_gh.command(tmp_path, plugin)
    assert not str(caught.value).startswith("error: ")
