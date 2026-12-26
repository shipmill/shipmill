"""#3617: a Markdown table's rows are blocks of their own in a spec's comparison (D-81), so a row
another pull request adds to the table leaves an answer on an edit of a different row standing"""

from shipmill.domain.gate.same_spec import PREAMBLE, TEMPLATE, SpecTexts, blocks, compared

ROW_1 = "| 1 | one |\n"
BASE = (
    "# S-200: Tables\n\nstatus: approved\n\n## Problem\n\nA problem.\n\n## Behaviour\n\n"
    "The table:\n\n| n | name |\n|---|------|\n" + ROW_1 + "| 2 | two |\n"
)
ROW_3 = BASE + "| 3 | three |\n"  # another merged pull request adds row 3


def judged(answered_base: str, answered: str, head_base: str, head: str) -> bool:
    return compared(200, SpecTexts(answered_base, answered, head_base, head), TEMPLATE, {}).same


def test_3617_an_answered_row_edit_reads_the_same_when_the_base_adds_another_row() -> None:
    edit = ROW_1, "| 1 | uno |\n"
    assert judged(BASE, BASE.replace(*edit), ROW_3, ROW_3.replace(*edit))


def test_3617_a_change_to_the_same_row_still_reads_changed() -> None:
    head_base = ROW_3.replace(ROW_1, "| 1 | eins |\n")
    assert not judged(BASE, BASE.replace(ROW_1, "| 1 | uno |\n"), head_base, head_base.replace("eins", "uno"))


def test_3617_each_row_is_a_block_and_a_pipe_mid_line_or_in_a_fence_is_not() -> None:
    text = (
        "## Behaviour\n\nA paragraph a | b\nwrapped here.\nRight above:\n|  a | b |\n| - | - |\n  | 1 |  2 |\n"
        "After.\n\n```\n| fenced |\n```\n"
    )
    assert blocks(text) == {
        PREAMBLE: [],
        "Behaviour": [
            "A paragraph a | b wrapped here. Right above:",
            "| a | b |",
            "| - | - |",
            "  | 1 | 2 |",
            "After.",
            "```",
            "| fenced |",
            "```",
        ],
    }
