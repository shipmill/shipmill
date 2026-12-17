"""Spec 126's The `blocked` label and Readers: the prose marks a hold with `shipmill link`, not
the `blocked` label, and the spec gate hold's source is the spec PR's `item spec_for=` pair, its `Spec
for #N` line under it for people (S-126-17, spec 160)"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def folded(*parts: str) -> str:
    """A file's text with its whitespace folded to single spaces, so a wrapped line still matches"""
    return " ".join(ROOT.joinpath(*parts).read_text(encoding="utf-8").split())


def held_marking(text: str) -> str:
    """The sentences from "Mark a held issue" to the end of its paragraph or list item"""
    start = text.index("Mark a held issue")
    end = text.find("\n\n", start)
    item = text.find("\n- ", start)
    stops = [s for s in (end, item) if s != -1]
    return " ".join(text[start : min(stops) if stops else len(text)].split())


def test_s126_17_no_prose_offers_the_blocked_label_to_mark_a_hold() -> None:
    for parts in (("skills", "github-issue-triage", "SKILL.md"), ("docs", "flow.md")):
        marking = held_marking(ROOT.joinpath(*parts).read_text(encoding="utf-8"))
        assert "`blocked`" not in marking, parts
        assert "shipmill link #N --blocked-by" in marking, parts
        assert "`Spec for #N`" in marking, parts


def test_s126_17_the_feature_note_names_the_spec_for_line_as_the_hold_s_source() -> None:
    comments = folded("skills", "github-issue-triage", "references", "comments.md")
    feature = re.search(r"## Feature (.*?) ## ", comments)
    assert feature is not None
    note = feature.group(1)
    assert "This hold stays a sentence alone" not in note
    # spec 160: the pair, not the `Spec for #N` line, is the hold's source
    assert "This hold's source is the `item spec_for=#N` pair opening the spec pull request's body" in note
