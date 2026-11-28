"""#1895: `status --item` names what moves a postpone on the direction (spec 111, #1889)"""

import dataclasses
from pathlib import Path

import pytest

from shipmill import item_status
from shipmill.item_status import Ref, explain
from shipmill.status import Issue
from tests.test_status_item import NONE, triage_state
from tests.test_status_picture import facts

DIRECTION = "a commit to the direction on the default branch that changes"


def clears(note: str, checkout: Path) -> list[str]:
    found = dataclasses.replace(facts(issues=[Issue(4, "POSTPONED", note)]), checkout=checkout)
    return [
        c.clears for c in explain(found, Ref("4", 4, None), lambda _: NONE, None).conditions if c.reason == "postponed"
    ]


@pytest.fixture
def directed(tmp_path: Path) -> Path:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "product.md").write_text("# Product\n", encoding="utf-8")
    return tmp_path


def test_1895_a_postpone_on_the_direction_waits_on_a_direction_commit(directed: Path) -> None:
    found = clears("waits on docs/product.md, docs/product/**", directed)
    assert found == [f"{DIRECTION} docs/product.md, docs/product/**"]


def test_1895_a_mixed_line_names_both_what_moves_it(directed: Path) -> None:
    found = clears("waits on docs/product.md, src/a/**", directed)
    assert found == [f"{DIRECTION} docs/product.md, or a stable release that changes src/a/**"]


def test_1895_other_paths_read_as_before(directed: Path) -> None:
    assert clears("waits on src/a/**, docs/x.md", directed) == ["a stable release that changes src/a/**, docs/x.md"]
    assert clears("", directed) == ["the next stable release, when triage revisits it"]


def test_1895_without_docs_product_md_the_tags_read_the_direction_paths(tmp_path: Path) -> None:
    # triage_state.py reads them by the stable tags there, so the text is as before
    found = clears("waits on docs/product.md, docs/product/**", tmp_path)
    assert found == ["a stable release that changes docs/product.md, docs/product/**"]


def test_1895_the_linked_pull_requests_after_the_paths_are_no_path(directed: Path) -> None:
    # triage_state.py's POSTPONED note is "waits on <paths> <its linked pull requests>"
    found = clears("waits on src/a/**, docs/product/** #843:merged(part) #850:open", directed)
    assert found == [f"{DIRECTION} docs/product/**, or a stable release that changes src/a/**"]


def test_1895_the_direction_paths_are_triage_states() -> None:
    assert item_status.DIRECTION_PATHS == triage_state().DIRECTION_PATHS
