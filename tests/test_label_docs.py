"""Spec 128, "The docs' label table is generated from it": the docs' label blocks"""

from pathlib import Path

import pytest

from shipmill.label_docs import COMMAND, DOC_FILES, BlockError, BlockKind, main, render, rewrite, stale
from shipmill.label_registry import REGISTRY, Registry

ROOT = Path(__file__).resolve().parent.parent
START = "<!-- shipmill:labels {} -->"
END = "<!-- shipmill:labels end -->"


def _copy_docs(root: Path) -> None:
    for name in DOC_FILES:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text((ROOT / name).read_text(encoding="utf-8"), encoding="utf-8")


def test_s128_9_docs_blocks_equal_generated() -> None:
    assert stale(ROOT) == []


@pytest.mark.parametrize(
    ("name", "kinds"),
    # spec 131: the state labels' block went with them
    [("docs/state-model.md", (BlockKind.WORKFLOW,)), ("docs/install.md", (BlockKind.SETUP,))],
)
def test_s128_9_docs_hold_their_blocks(name: str, kinds: tuple[BlockKind, ...]) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    for kind in kinds:
        assert START.format(kind) in text, f"{name} lost its {kind} label block"


def test_s128_9_stale_block_names_file_and_command(tmp_path: Path) -> None:
    _copy_docs(tmp_path)
    path = tmp_path / "docs/install.md"
    path.write_text(path.read_text(encoding="utf-8").replace("- `blocked`", "- `blocked-by-hand`"), encoding="utf-8")
    assert stale(tmp_path) == [f"docs/install.md: its shipmill:labels blocks differ from the registry; run `{COMMAND}`"]
    assert "python -m shipmill.label_registry docs" in COMMAND


def test_s128_9_command_rewrites_a_stale_block(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _copy_docs(tmp_path)
    path = tmp_path / "docs/state-model.md"
    path.write_text(path.read_text(encoding="utf-8").replace("| `revert` |", "| `revert-old` |"), encoding="utf-8")
    assert main(["docs", "--root", str(tmp_path)]) == 0
    assert capsys.readouterr().out == "docs/state-model.md: rewritten\ndocs/install.md: current\n"
    assert stale(tmp_path) == []


def test_s128_9_rows_sorted_and_deterministic() -> None:
    reversed_registry = Registry(tuple(reversed(REGISTRY.labels)))
    for kind in BlockKind:
        assert render(kind) == render(kind, reversed_registry)
    names = [row.split("`")[1] for row in render(BlockKind.WORKFLOW)[2:]]
    stems = [name.split(" ")[-1] if name.startswith("[") else name for name in names]
    assert stems == sorted(stems, key=str.lower)
    assert stems[:4] == ["blocked", "bug", "bypass_labels", "decided"]


def test_s128_9_every_record_is_in_a_state_model_table() -> None:
    rows = "\n".join(render(BlockKind.WORKFLOW))
    for label in REGISTRY:
        assert f"| `{label.names[0] if label.names else label.identity}`" in rows


def test_s128_9_block_keeps_indentation_and_rewrites_body() -> None:
    text = f"1. Item:\n\n   {START.format('setup')}\n   stale line\n   {END}\nafter"
    out = rewrite(text, "x.md")
    lines = out.split("\n")
    assert lines[2] == "   " + START.format("setup")
    assert "stale line" not in out
    assert lines[4] == "   " + render(BlockKind.SETUP)[0]
    assert lines[-2:] == ["   " + END, "after"]
    assert rewrite(out, "x.md") == out


@pytest.mark.parametrize(
    ("text", "error"),
    [
        (f"{START.format('nope')}\n{END}", "x.md:1: no label block kind 'nope'"),
        (f"a\n{START.format('workflow')}\nb", "x.md:2: the workflow block has no shipmill:labels end"),
        (f"{END}", "x.md:1: a shipmill:labels end with no block started"),
        (f"{START.format('workflow')}\n{START.format('setup')}\n{END}", "x.md:2: a shipmill:labels marker inside"),
        ("<!-- shipmill:labels workflow-->", "x.md:1: a shipmill:labels marker with no block"),
        # spec 131: the state labels' block went with them
        (f"{START.format('state')}\n{END}", "x.md:1: no label block kind 'state'"),
    ],
)
def test_s128_9_malformed_block_fails_naming_file_and_line(text: str, error: str) -> None:
    with pytest.raises(BlockError, match=error.replace("(", r"\(")):
        rewrite(text, "x.md")


def test_s128_9_command_refuses_a_root_without_the_docs(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["docs", "--root", str(tmp_path)])
    assert exit_info.value.code == 2
