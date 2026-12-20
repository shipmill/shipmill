"""#2404 (D-152, D-173): `shipmill opportunity accept <n> G-<n>` takes a standing measure the
direction lists, as intake_state.py reads an accept naming one (S-107-7, S-108-8 as amended),
while a met, dropped, no-kind, or unknown goal still exits 2 and `_open_goals` stays goal-only
for the other relays"""

from pathlib import Path

import pytest

from shipmill import answer, cli
from shipmill.agent_marker import marked
from shipmill.answer import Comment, Item
from shipmill.errors import ReleaseError
from shipmill.model import Kind as ItemKind
from shipmill.model import Labels

from . import writes as wt
from .test_answer import at, host
from .test_app_gh import Host, checkout
from .test_moves import BOT, MAINTAINERS, URL, FakeGh, relay
from .test_moves import cli as run_cli

__all__ = ["host"]

DIRECTION = (
    "# Demo\n\n## Mission\n\nShip widgets.\n\n## Users\n\n- U-1: Buyers\n\n## Goals\n\n"
    "- G-1: Held: Releases ship each week. Threshold: one a week. Source: `shipmill metrics`\n"
    "- G-2: Buyers can track a widget. Check: `track` names its van. By: 2026-10-31. Met: 2026-10-20\n"
    "- G-3: Buyers can pay. Check: `pay` takes a card. By: 2026-10-31. Dropped: 2026-10-21: no buyers\n"
    "- G-4: Widgets are fast\n"
    "- G-5: Buyers can return a widget. Check: `return` files it. By: 2026-12-31\n\n"
    "## Non-goals\n\n- N-1: Vans\n\n## Quality bar\n\n- Q-1: Tests pass\n"
)


def repo(tmp_path: Path) -> Path:
    root = checkout(tmp_path, '[agents]\nprompt = "/t"\nidentity = "host"\n')
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs" / "product.md").write_text(DIRECTION, encoding="utf-8")
    return root


def writes(gh: FakeGh) -> list[list[str]]:
    return [call for call in gh.calls if call[0] in ("issue", "pr", "label") or wt.step(call) == wt.COMMENT]


# proves: S-107-7
@pytest.mark.parametrize(
    ("labels", "added"),
    [(("opportunity",), True), (("opportunity", "planned"), False)],
)
def test_s107_7_accept_naming_a_standing_measure_writes_the_relay_intake_reads(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], labels: tuple[str, ...], added: bool
) -> None:
    root = repo(tmp_path)
    gh = FakeGh(labels=labels)
    assert run_cli(root, host, gh, "accept", "7", "G-1", "--dry-run", entity="opportunity") == 0
    said = capsys.readouterr().out
    assert relay("accept G-1") in said
    assert ("planned" in said.split(relay("accept G-1"))[1]) is added
    assert writes(gh) == []
    found = Item(
        7,
        ItemKind.ISSUE,
        True,
        Labels.of(labels),
        "",
        at(0),
        (Comment(BOT, "NONE", marked(relay("accept G-1")), at(30)),),
    )
    assert answer._intake().accept_goal(found.node(), answer.MARKER, BOT, MAINTAINERS) == "G-1"


# proves: S-108-8
def test_s108_8_accept_naming_a_standing_measure_posts_and_labels_it_planned(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo(tmp_path)
    gh = FakeGh(labels=("opportunity",))
    assert run_cli(root, host, gh, "accept", "7", "G-1", entity="opportunity") == 0
    assert capsys.readouterr().out.splitlines()[0] == URL
    done = writes(gh)
    assert wt.step(done[0]) == wt.COMMENT
    assert any("planned" in call for call in done[1:])


@pytest.mark.parametrize(
    ("goal", "said"),
    [
        ("G-2", "G-2 is no open goal"),
        ("G-3", "G-3 is no open goal"),
        ("G-4", "G-4 is no open goal"),
        ("G-9", "G-9 is no open goal"),
    ],
)
def test_s108_8_a_met_dropped_no_kind_or_unknown_goal_still_exits_2(
    tmp_path: Path, host: Host, goal: str, said: str
) -> None:
    gh = FakeGh(labels=("opportunity",))
    with pytest.raises(ReleaseError, match=said):
        run_cli(repo(tmp_path), host, gh, "accept", "7", goal, entity="opportunity")
    assert writes(gh) == []


def test_2404_the_open_goals_of_s107_7_still_leave_a_measure_out(tmp_path: Path) -> None:
    assert cli._open_goals(repo(tmp_path)) == frozenset({"G-5"})
