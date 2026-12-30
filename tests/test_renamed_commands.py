"""A command group's old name (#3825 to #3827): refused with the name it has now, and prescribed nowhere"""

import io
import json
import re
from pathlib import Path

import pytest

from shipmill.commands import MOVED, Words, entry

ROOT = Path(__file__).resolve().parents[1]
VERBS = [
    (old, new, words[len(new) :])
    for old, new in entry.RENAMED.items()
    for words in MOVED
    if words[: len(new)] == new and len(words) == len(new) + 1
]
CURRENT = ("src", "skills", "hooks", "agents", ".github", ".claude-plugin", "site", "docs")
RECORDS = ("docs/specs", "docs/decisions", "docs/decisions.md", "docs/postmortems")
"""What records the past, and stays as it was written"""


def answered(*argv: str) -> tuple[int, dict[str, object], str]:
    out, err = io.StringIO(), io.StringIO()
    code = entry.answered(argv, out=out, err=err)
    return code, json.loads(out.getvalue()), err.getvalue()


@pytest.mark.parametrize(("old", "new", "verb"), VERBS, ids=lambda words: " ".join(words))
def test_3825_an_old_name_is_refused_with_the_new_one_and_writes_nothing(
    tmp_path: Path, old: Words, new: Words, verb: Words
) -> None:
    code, answer, err = answered("--repo", str(tmp_path), *old, *verb, "x", "--text")
    assert (code, answer["ok"], err) == (2, False, "")
    refusals = answer["refusals"]
    assert isinstance(refusals, list) and len(refusals) == 1
    now = " ".join((*new, *verb))
    assert refusals[0]["message"] == f"`shipmill {' '.join((*old, *verb))}` is now `shipmill {now}`"
    assert refusals[0]["fix"].endswith(f" {now}, with the same arguments")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("old", entry.RENAMED, ids=" ".join)
@pytest.mark.parametrize("after", [(), ("--help",), ("no-such-verb",)], ids=str)
def test_3825_an_old_name_without_a_verb_leads_to_the_groups_help(old: Words, after: Words) -> None:
    code, answer, _ = answered(*old, *after)
    refusals = answer["refusals"]
    assert code == 2 and isinstance(refusals, list)
    new = " ".join(entry.RENAMED[old])
    assert refusals[0]["message"] == f"the commands of `shipmill {' '.join(old)}` are now under `shipmill {new}`"
    assert refusals[0]["fix"].endswith(f" {new} --help")


def test_3825_no_command_has_an_old_name() -> None:
    assert not [words for words in MOVED for old in entry.RENAMED if words[: len(old)] == old]


def test_3825_spec_lists_its_ten_commands() -> None:
    out = io.StringIO()
    assert entry.answered(["spec", "--help"], out=out) == 0
    verbs = re.findall(r"^  spec (\S+)", out.getvalue(), re.MULTILINE)
    assert verbs == sorted(
        ["adopt", "check", "contradictions", "coverage", "criteria", "find", "new", "open", "same-approval", "split"]
    )


def test_3826_adr_lists_the_logs_commands_and_says_what_else_the_log_holds() -> None:
    out = io.StringIO()
    assert entry.answered(["adr", "--help"], out=out) == 0
    assert re.findall(r"^  adr (\S+)", out.getvalue(), re.MULTILINE) == ["add", "check", "find", "split"]
    assert "rules of process" in out.getvalue() and "the group `decision`" in out.getvalue()


def test_3826_a_decision_on_an_item_keeps_its_group() -> None:
    assert ("decision", "note") in MOVED and ("decision",) not in entry.RENAMED


def test_3827_zone_lists_its_three_commands_and_decide_is_no_group() -> None:
    out = io.StringIO()
    assert entry.answered(["zone", "--help"], out=out) == 0
    assert re.findall(r"^  zone (\S+)", out.getvalue(), re.MULTILINE) == ["classify", "levels", "record"]
    out = io.StringIO()
    assert entry.answered(["--help"], out=out) == 0
    assert not re.search(r"^  decide ", out.getvalue(), re.MULTILINE)
    assert ("decision", "decide") in MOVED


def test_3827_a_gate_older_than_the_shipmill_it_runs_is_refused_with_the_new_name(tmp_path: Path) -> None:
    """A gate from before the rename with a newer --tool runs `decide classify`: exit 2 stops it, so it merges
    nothing, and it prints this refusal"""
    code, answer, _ = answered("--repo", str(tmp_path), "decide", "classify", "--pr", "7", "--ref", "x", "--json")
    refusals = answer["refusals"]
    assert code == 2 and "zones" not in answer and isinstance(refusals, list)
    assert refusals[0]["message"] == "`shipmill decide classify` is now `shipmill zone classify`"


def test_3825_nothing_current_prescribes_an_old_name() -> None:
    old = "|".join(re.escape(" ".join(words)) for words in entry.RENAMED if len(words) > 1)
    bare = "|".join(re.escape(" ".join(words)) for words in entry.RENAMED if len(words) == 1)
    verbs = "|".join(re.escape(" ".join((*was, *verb))) for was, _, verb in VERBS)
    named = re.compile(
        rf"(?<![\w-])(?:{old})(?![\w-])|shipmill(?:==\S+)? (?:{bare})(?![\w-])|[`\"](?:{verbs})(?![\w-])"
    )
    files = [ROOT / name for name in ("CLAUDE.md", "README.md", "REVIEW.md")]
    files += [path for folder in CURRENT for path in (ROOT / folder).rglob("*")]
    found = []
    for path in files:
        name = path.relative_to(ROOT).as_posix()
        if path.suffix not in {".md", ".py", ".yml", ".json", ".toml", ".html"} or not path.is_file():
            continue
        if name.startswith(RECORDS):
            continue
        found += [
            f"{name}: {line.strip()[:120]}"
            for line in path.read_text(encoding="utf-8").splitlines()
            if named.search(line)
        ]
    assert found == []
