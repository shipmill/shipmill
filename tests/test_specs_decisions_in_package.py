"""Spec 148, slice 6 (S-148-8), as spec 175 left it: `script specs` and `script decisions` are commands of the
package, and no module of it loads a script by its path to read a spec or the decisions log"""

import inspect
from pathlib import Path, PurePosixPath

import pytest

from shipmill.commands.script_decisions_add import policy
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.same_spec import TEMPLATE
from shipmill.host import spec_tree
from shipmill.policy import decide
from shipmill.policy.decide import ZONES, Level, Part, Zone

ROOT = Path(__file__).resolve().parents[1]


def test_s148_8_decide_and_spec_tree_import_the_package_loading_no_script() -> None:
    for module in (decide, spec_tree):
        source = inspect.getsource(module)
        assert "spec_from_file_location" not in source and "skills_dir" not in source, module.__name__


def test_s148_8_spec_tree_reads_a_spec_through_the_package(tmp_path: Path) -> None:
    spec = tmp_path / "docs" / "specs" / "007-a-thing.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(TEMPLATE.replace("S-NNN", "S-007").replace("<title>", "A thing"), encoding="utf-8")
    found = spec_tree.SpecTree(tmp_path).head(PurePosixPath("docs/specs/007-a-thing.md"))
    assert (found.title, found.status) == ("A thing", "draft")


def test_s148_8_a_repos_own_module_shadows_nothing_spec_tree_runs(tmp_path: Path) -> None:
    (tmp_path / "argparse.py").write_text("raise SystemExit('the repo shadowed argparse')\n", encoding="utf-8")
    assert spec_tree.SpecTree(tmp_path).problems() is None


@pytest.mark.parametrize(
    ("name", "criterion"), [("057-decision-level-by-path", "S-057-10"), ("083-earned-landing-level", "S-083-2")]
)
def test_s148_8_each_310_clause_is_marked_replaced(name: str, criterion: str) -> None:
    """S-057-10's and S-083-2's Python 3.10 clauses went with the 3.10 reader; each spec says so"""
    text = (ROOT / "docs" / "specs" / f"{name}.md").read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if line.startswith(f"- {criterion}: "))
    assert "Its Python 3.10 part is replaced by S-148-8" in line


def test_s148_8_the_311_half_of_s057_10_holds(tmp_path: Path) -> None:
    """policy() reads valid [decisions.paths] parts with every zone's level unchanged and refuses a
    malformed one, as S-057-10's 3.11+ half says"""
    path = tmp_path / "shipmill.toml"
    path.write_text('[decisions.paths.security]\n".github/workflows/**" = "notify"\n', encoding="utf-8")
    found = policy(path, path)
    assert {zone: found.level(zone) for zone in Zone} == {zone: rule.default for zone, rule in ZONES.items()}
    assert found.parts_of(Zone.SECURITY) == (Part(Zone.SECURITY, ".github/workflows/**", Level.NOTIFY),)
    path.write_text('[decisions.paths.security]\n"src/**" = "notify"\n', encoding="utf-8")
    with pytest.raises(ShipmillError, match="a security glob starts .github/"):
        policy(path, path)
