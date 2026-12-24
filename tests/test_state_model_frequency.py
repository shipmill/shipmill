"""Spec 129: the frequency table `shipmill states` printed, recorded in docs/state-model.md
section 1.2 with its window, hosts and repo set, and a verdict for every row no gate handed"""

import re
from pathlib import Path

from shipmill.views import states as state_counts  # the table's rows are the text's (spec 170 section 4)

DOC = Path(__file__).resolve().parents[1] / "docs" / "state-model.md"
HEADING = "#### How often each state is read and handed (spec 129)"
REPO_NAME = re.compile(r"\b[\w.-]+/[\w.-]+\b")
VERDICT = re.compile(r"^- ([A-Z_]+): (merge into ([A-Z_]+): .+|keep: .+)$")


def section() -> list[str]:
    """Section 1.2's frequency part: from its heading to section 1.3"""
    text = DOC.read_text()
    start = text.index("### 1.2 ")
    part = text[text.index(HEADING, start) : text.index("### 1.3 ", start)]
    return part.splitlines()


def table(lines: list[str]) -> tuple[list[str], dict[str, list[str]]]:
    """The table's header cells and each row's cells by state"""
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in lines if line.startswith("| ")]
    header, *body = rows
    assert header[:2] == ["State", "Hands"]
    return header, {row[0]: row for row in body}


def public_repos(lines: list[str]) -> set[str]:
    """The public repos the repo-set lines name, read from the `- Repos:` item to the table"""
    start = next(i for i, line in enumerate(lines) if line.startswith("- Repos:"))
    end = next(i for i, line in enumerate(lines) if line.startswith("| "))
    text = " ".join(lines[start:end])
    named = text[text.index("are public and named:") : text.index(". ", text.index("are public and named:"))]
    return set(REPO_NAME.findall(named))


def test_s129_12_section_1_2_states_its_window_hosts_and_repo_set() -> None:
    lines = section()
    for label in ("- Window: ", "- Hosts: ", "- Repos: "):
        assert any(line.startswith(label) for line in lines), label
    header, _ = table(lines)
    private = header[-1]
    assert re.fullmatch(r"private repos \(\d+\)", private), private
    assert "shipmill/shipmill" in public_repos(lines)


def test_s129_12_the_table_has_a_row_for_every_triage_state_and_tier_6_kind() -> None:
    lines = section()
    _, rows = table(lines)
    expected = list(state_counts.triage_rows())
    # then each kind a hand fell to tier 6 unplaced with, such as DIRECTION_DUE (S-129-8)
    assert list(rows)[: len(expected)] == expected


def test_s129_12_the_table_names_only_the_public_repos_it_lists() -> None:
    """Private repos are summed into one column, so every repo a row names is one the repo set
    names as public"""
    lines = section()
    header, rows = table(lines)
    public = public_repos(lines)
    column = header.index("Public repos")
    for state, row in rows.items():
        named = set(REPO_NAME.findall(row[column]))
        assert named <= public, (state, named - public)
        assert not REPO_NAME.search(row[-1]), state


def test_s129_12_every_row_with_no_hand_has_a_verdict_naming_an_existing_state() -> None:
    lines = section()
    _, rows = table(lines)
    known = set(state_counts.triage_rows())
    verdicts: dict[str, re.Match[str]] = {}
    for line in lines:
        found = VERDICT.match(line)
        if found:
            assert found[1] not in verdicts, f"two verdicts for {found[1]}"
            verdicts[found[1]] = found
    zero = {state for state, row in rows.items() if row[1] == "0"}
    assert zero, "no row with zero hands"
    assert set(verdicts) == zero
    for state, found in verdicts.items():
        target = found[3]
        if target is not None:
            assert target in known and target != state, (state, target)
