"""Spec 171's slice 25b (S-171-41, S-171-43): `shipmill gh` through the console script, with a gh on
`PATH` that answers for GitHub. What gh prints is the command's own output, so nothing is added to it"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import shipmill

from .text_runs import CONFIG
from .write_world import REPO, scratch

ROOT = Path(__file__).resolve().parent.parent
SRC = Path(shipmill.__file__).parent
PRINTED = b'\xff\xfe{"ok": false}\r\ntab\there, no last newline'
GH = """#!{python}
import os, sys
from pathlib import Path
Path({calls!r}).open("a").write(repr(sys.argv[1:]) + chr(10))
sys.stdout.buffer.write({printed!r})
sys.stderr.buffer.write(b"gh said this\\n")
sys.exit({code})
"""


def shipmill_gh(tmp_path: Path, *argv: str, code: int = 0, config: str = CONFIG) -> tuple[int, bytes, bytes, list[str]]:
    """The exit code, stdout and stderr of `shipmill --repo <checkout> <argv>`, and each gh run it made"""
    root, bin_, calls = tmp_path / "checkout", tmp_path / "bin", tmp_path / "calls"
    if not root.exists():
        scratch(root, config)
    bin_.mkdir(exist_ok=True)
    gh = bin_ / "gh"
    gh.write_text(GH.format(python=sys.executable, calls=str(calls), printed=PRINTED, code=code), encoding="utf-8")
    gh.chmod(0o755)
    env = {"PATH": f"{bin_}:{Path(sys.executable).parent}:/usr/bin:/bin", "HOME": str(tmp_path / "home")}
    (tmp_path / "home").mkdir(exist_ok=True)
    run = [sys.executable, "-c", "from shipmill.commands.entry import run; run()", "--repo", str(root), *argv]
    ran = subprocess.run(run, env=env, cwd=ROOT, capture_output=True, stdin=subprocess.DEVNULL, check=False)
    made = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return ran.returncode, ran.stdout, ran.stderr, made


# proves: S-171-41
@pytest.mark.parametrize("code", [0, 1, 4])
def test_s171_41_a_read_prints_ghs_bytes_and_exits_with_its_code(tmp_path: Path, code: int) -> None:
    done = shipmill_gh(tmp_path, "gh", "issue", "list", "--json", "number", code=code)
    assert done == (code, PRINTED, b"gh said this\n", ["['issue', 'list', '--json', 'number']"])


# proves: S-171-41
def test_s171_41_a_word_of_shipmills_own_after_gh_is_ghs(tmp_path: Path) -> None:
    """`--json` and `--help` are flags the runner reads for every other command"""
    code, out, _, calls = shipmill_gh(tmp_path, "gh", "issue", "view", "7", "--json", "title", "--help")
    assert (code, out, calls) == (0, PRINTED, ["['issue', 'view', '7', '--json', 'title', '--help']"])


# proves: S-171-41
def test_s171_41_a_refusal_is_a_line_on_stderr_with_exit_2_and_no_json(tmp_path: Path) -> None:
    """stdout is gh's alone, so a refusal prints none of the object other commands print"""
    code, out, err, calls = shipmill_gh(tmp_path, "gh", "pr", "create", "--title", "T", "--body", "B")
    assert (code, out, calls) == (2, b"", [])
    assert err.startswith(b"shipmill: ") and b"PULL_REQUEST_BY_OPERATION" in err


# proves: S-171-41
def test_s171_41_a_component_is_refused_before_gh_runs(tmp_path: Path) -> None:
    config = f'{CONFIG}\n[product]\nhome = "{REPO.split("/")[0]}/home"\n'
    code, out, err, calls = shipmill_gh(tmp_path, "gh", "issue", "list", "-R", "romamo/other", config=config)
    assert (code, out, calls) == (2, b"", []) and b"romamo/other" in err


# proves: S-171-43
def test_s171_43_every_send_of_the_command_goes_through_the_one_writer() -> None:
    """`commands/gh.py` starts no process and makes no `forge.call` of its own"""
    tree = ast.parse((SRC / "commands" / "gh.py").read_text(encoding="utf-8"))
    taken = {
        (node.module, alias.name) for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names
    }
    plain = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    assert "subprocess" not in plain and not {name for module, name in taken if name in {"call", "run_relayed"}}
    assert any(module == "shipmill.forge.writer" for module, _ in taken)
