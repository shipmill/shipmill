"""#3069: a repeated `--files` collects every path instead of keeping only the last list"""

from shipmill.cli import _parser


def test_triage_verdict_collects_every_repeated_files_flag() -> None:
    argv = ["triage", "verdict", "1", "implement", "--plan-file", "p.md", "--files", "a", "b", "--files", "c"]
    assert _parser().parse_args(argv).files == ["a", "b", "c"]


def test_triage_verdict_files_defaults_to_no_paths() -> None:
    assert _parser().parse_args(["triage", "verdict", "1", "implement", "--plan-file", "p.md"]).files == []


def test_decide_classify_collects_every_repeated_files_flag() -> None:
    args = _parser().parse_args(["decide", "classify", "--files", "a", "--files", "b", "c"])
    assert args.files == ["a", "b", "c"]
