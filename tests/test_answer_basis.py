"""#1920: `shipmill decision answer --basis item|round|standing` writes the relay marker's `basis`
(D-93, spec 160 section 2); a plan, project, or opportunity answer, whose readers read no basis,
refuses it. The legacy relay's `Basis:` line stays `parse_relay`'s, which part 4's migration reads"""

import datetime as dt
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import answer, question_family
from shipmill.agent_marker import marked
from shipmill.answer import Basis, Kind, Request
from shipmill.cli import main
from shipmill.decision_label import _triage
from shipmill.errors import ReleaseError

from .conftest import guarded_home
from .test_answer import BOT, MAINTAINERS, QUESTION, FakeHub, asked, at, compose, item, posted, run
from .test_app import FakeSigner
from .test_app_gh import Host, checkout
from .test_app_token import FAKE_GH, MintApi, executable
from .test_plans import POSTED as PLAN
from .test_pr_gate import load as load_pr_gate

HEADER = "Decision by `@amy`, relayed by Claude Code"  # the legacy relay's header


def relayed(body: str) -> question_family.Relay:
    found = question_family.relay(marked(body), question_family.REPO)
    assert found is not None
    return found


def question(option: str | None, basis: Basis | None, own: str | None = None, note: str | None = None) -> Request:
    return Request(Kind.QUESTION, 7, option, "amy", own=own, note=note, basis=basis)


def test_1920_dry_run_prints_basis_round_right_after_the_answer_line() -> None:
    hub = FakeHub(item(["needs-decision"], [asked()]))
    said = run(hub, Request(Kind.QUESTION, 7, "1", "amy", basis=Basis.ROUND, note="seen", dry_run=True))
    assert said == [
        "Decision by `@amy`: option 1, basis round.\n<!-- shipmill:relay by=amy option=1 basis=round -->\n\n"
        "Relayed by Claude Code.\nOption 1. Take every recommendation\nNote: seen",
        "needs-decision: comes off",
    ]
    assert hub.written == []


@pytest.mark.parametrize("basis", list(Basis))
@pytest.mark.parametrize(("option", "own", "line"), [("1", None, "1"), (None, "h2", "own")])
@pytest.mark.parametrize("note", [None, "checked in the session"])
def test_1920_the_relay_marker_carries_the_basis_and_every_reader_counts_the_relay(
    basis: Basis, option: str | None, own: str | None, line: str, note: str | None
) -> None:
    found = item(["needs-decision"], [asked()])
    body = compose(found, question(option, basis, own, note)).body
    relay = relayed(body)
    assert (relay.basis, relay.refused, relay.own, relay.line) == (basis.value, None, own is not None, line)
    ts = _triage()
    comments = posted(found, body).triage_comments(BOT)
    index, _ = ts.relayed(comments, BOT)
    assert ts.relay_refused(comments, BOT, index) is None
    reply = (
        load_pr_gate()
        .retro()
        .relayed_answer({"author": {"login": BOT}, "body": marked(body)}, frozenset({BOT}), {"amy"})
    )
    assert reply == ("" if own else line)


@pytest.mark.parametrize("note", [None, "seen"])
def test_1920_without_basis_the_relay_carries_none(note: str | None) -> None:
    body = compose(item(["needs-decision"], [asked()]), question("2", None, note=note)).body
    assert body == (
        "Decision by `@amy`: option 2.\n<!-- shipmill:relay by=amy option=2 -->\n\nRelayed by Claude Code.\n"
        "Option 2. Keep it open" + ("" if note is None else "\nNote: seen")
    )
    assert relayed(body).basis is None


@pytest.mark.parametrize("basis", list(Basis))
def test_1920_parse_relay_reads_a_legacy_relays_basis(basis: Basis) -> None:
    """the legacy grammar, read by part 4's migration alone (spec 160 section 6)"""
    rt = _triage().retro_module()
    relay = rt.parse_relay(marked(f"{HEADER}\n\n1. Take every recommendation\n\nBasis: {basis}\n\nNote: seen"))
    assert (relay.answer, relay.basis, relay.refused) == ("1. Take every recommendation", basis.value, None)
    assert rt.relay_refusal(QUESTION, relay) is None


@pytest.mark.parametrize(
    ("found", "req"),
    [
        (item(["goal-plan"], body=PLAN), Request(Kind.PLAN, 7, "accept", "amy", basis=Basis.ROUND)),
        (item(["project"]), Request(Kind.PROJECT, 7, "continue", "amy", basis=Basis.ITEM)),
        (
            item(["opportunity", "planned"]),
            Request(Kind.OPPORTUNITY, 7, "accept", "amy", goal="G-1", basis=Basis.ROUND),
        ),
    ],
    ids=["plan", "project", "opportunity"],
)
def test_1920_basis_on_a_plan_project_or_opportunity_answer_is_refused(found: answer.Item, req: Request) -> None:
    hub = FakeHub(found)
    with pytest.raises(ReleaseError, match="--basis answers a needs-decision question"):
        answer.run(req, hub, MAINTAINERS, lambda: frozenset({"G-1"}), print)
    assert hub.written == []


def test_1920_a_basis_that_isnt_one_of_the_three_is_refused() -> None:
    with pytest.raises(ReleaseError, match="is not one of item, round, standing"):
        Request(Kind.QUESTION, 7, "1", "amy", basis="always")  # type: ignore[arg-type]


@dataclass
class FakeGh:
    """gh as `shipmill gh` runs it: the viewer, open #7 labelled needs-decision, its question"""

    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        self.calls.append(args)
        if args[:2] == ["api", "graphql"]:
            return 0, f"{BOT}\n"
        if args[:2] == ["api", "--paginate"]:
            return 0, json.dumps([BOT, "NONE", marked(QUESTION), at(1)]) + "\n"
        if args[0] == "api":
            issue = {"state": "open", "labels": [{"name": "needs-decision"}], "body": "", "created_at": at(0)}
            return 0, json.dumps(issue)
        raise AssertionError(f"a dry run writes nothing, got gh {args}")


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


def cli(root: Path, host: Host, gh: FakeGh, *args: str) -> int:
    return main(
        ["--repo", str(root), *args, "--by", "amy"],
        api=MintApi(expires_from=dt.datetime.now(dt.UTC)),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        login=lambda: "amy",
    )


HOST_CONFIG = '[agents]\nprompt = "/t"\nidentity = "host"\n'


def test_1920_the_cli_dry_run_with_basis_round_prints_the_basis_line(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    assert (
        cli(root, host, FakeGh(), "decision", "answer", "7", "--own", "only h2", "--basis", "round", "--dry-run") == 0
    )
    out = capsys.readouterr().out
    assert out.splitlines()[:5] == [
        "Decision by `@amy`: their own answer, basis round.",
        "<!-- shipmill:relay by=amy own=yes basis=round -->",
        "",
        "Relayed by Claude Code.",
        "Their own answer: only h2",
    ]


@pytest.mark.parametrize(
    "args",
    [
        ("decision", "answer", "7", "1", "--basis", "always"),
        ("decision", "answer", "7", "1", "--basis", "Round"),
        ("goal-plan", "answer", "7", "accept", "--basis", "round"),  # goal-plan answer has no --basis
    ],
)
def test_1920_a_bad_basis_or_one_on_goal_plan_exits_2_before_any_read(
    tmp_path: Path, host: Host, args: tuple[str, ...]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    gh = FakeGh()
    with pytest.raises(SystemExit) as exited:
        cli(root, host, gh, *args)
    assert exited.value.code == 2
    assert gh.calls == []
