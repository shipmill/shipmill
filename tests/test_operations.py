"""Spec 143: the relay family as domain operations with coded refusals, `--json`, `decision
veto`, and `shipmill gh`'s RELAY_BY_OPERATION. No test reaches the network: GitHub is a fake
hub, MintApi, or a fake gh"""

import datetime as dt
import io
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill import answer, decision_note, moves
from shipmill.agent_marker import marked
from shipmill.answer import Comment, Item, Kind, Request, VetoRequest
from shipmill.cli import main, run
from shipmill.decision_label import _triage
from shipmill.errors import ReleaseError
from shipmill.operations import RULES, Code, Done, Next, Refusal, Refused, as_json

from .test_answer import BOT, MAINTAINERS, QUESTION, FakeHub, asked, at, item
from .test_app import REPO, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, ItemReads, Runner, checkout, host
from .test_app_token import MintApi
from .test_moves import URL, FakeGh, ItemState, intake
from .test_moves import FakeHub as MoveHub
from .test_moves import heads as projects_of
from .test_plans import PLAN

__all__ = ["host"]  # the fixture, shared with test_app_gh

ROOT = Path(__file__).resolve().parents[1]
HOST_CONFIG = '[agents]\nprompt = "/t"\nidentity = "host"\n'
DECIDED = "<!-- shipmill:decided zone=scope until=2026-12-02T14:00:00Z -->\n@amy Decided without waiting: rename it"
HEADER = "Decision by `@amy`, relayed by Claude Code"
HAND_RELAY = f"{HEADER}\n\n1. Take every recommendation"
VETO_RELAY = f"{HEADER}\n\nown: veto keep the flag"
PRODUCT = (
    "# Demo\n\n## Mission\n\nShip widgets.\n\n## Users\n\n- U-1: Buyers\n\n## Goals\n\n"
    "- G-6: Buyers can track a widget. Check: `track` names its van. By: 2026-12-31\n\n"
    "## Non-goals\n\n- N-1: Vans\n\n## Quality bar\n\n- Q-1: Tests pass\n"
)


def decided(by: str = BOT, association: str = "NONE") -> Comment:
    return Comment(by, association, marked(DECIDED) if by == BOT else DECIDED, at(1))


def refused_by(call: Callable[[], object]) -> Refused:
    with pytest.raises(Refused) as raised:
        call()
    return raised.value


# -- S-143-1 ---------------------------------------------------------------------------------


def test_s143_1_every_code_has_a_rule_source_and_only_failed_has_none() -> None:
    assert set(RULES) == set(Code)  # a member without its entry fails here
    assert [code for code in Code if code.rule is None] == [Code.FAILED]
    assert all(
        re.fullmatch(r"(S-[0-9]{3}-[0-9]+|D-[0-9]+)", str(code.rule)) for code in Code if code is not Code.FAILED
    )


def test_s143_1_refused_is_a_release_error_whose_fix_is_its_first_refusals() -> None:
    first = Refusal(Code.NO_OPEN_QUESTION, "no question", "shipmill decision note 7 --by <login>")
    second = Refusal(Code.NOT_MAINTAINER, "not the maintainer", None, Next.MAINTAINER)
    found = Refused(first, second)
    assert isinstance(found, ReleaseError)
    assert found.fix == first.fix and found.codes == [Code.NO_OPEN_QUESTION, Code.NOT_MAINTAINER]
    assert Refused(second, first).fix is None
    assert str(found) == "no question\nnot the maintainer"  # the messages, as a ReleaseError's
    with pytest.raises(ValueError):
        Refused()


def test_s143_1_as_json_renders_a_done_and_a_refusal() -> None:
    done = Done("https://github.com/o/r/issues/7#issuecomment-1", False, True, "body", ("url",))
    assert json.loads(as_json("decision answer", "o/r#7", done)) == {
        "ok": True,
        "operation": "decision answer",
        "item": "o/r#7",
        "result": {"comment": done.comment, "dry_run": False, "label_removed": True, "body": "body"},
    }
    refusal = Refused(Refusal(Code.NO_OPEN_QUESTION, "none", "fix"))
    assert json.loads(as_json("decision answer", "o/r#7", refusal))["refusals"] == [
        {"code": "NO_OPEN_QUESTION", "rule": "S-055-5", "message": "none", "fix": "fix", "next": "you"}
    ]


# -- S-143-2 and S-143-3: --json through the CLI ---------------------------------------------


@dataclass
class ThreadGh(FakeGh):
    """FakeGh with the item's comments, as the answer hub's jq prints them, and its body"""

    thread: list[tuple[str, str, str]] = field(default_factory=list)
    body: str = ""

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        if args[:2] == ["api", "--paginate"] and args[2].endswith("/comments"):
            self.calls.append(args)
            rows = [
                [login, association, text, at(1 + i), str(100 + i)]
                for i, (login, association, text) in enumerate(self.thread)
            ]
            return 0, "".join(json.dumps(row) + "\n" for row in rows)
        if args[0] == "api" and args[1].startswith("repos/") and not args[1].endswith("/labels") and len(args) == 2:
            self.calls.append(args)
            data = {
                "state": "open",
                "title": "Head",
                "labels": [{"name": n} for n in self.labels],
                "body": self.body,
                "created_at": at(0),
            }
            return 0, json.dumps(data)
        return super().__call__(argv, env)


def relay_cli(root: Path, host: Host, gh: FakeGh, *argv: str) -> int:
    return main(
        ["--repo", str(root), *argv, "--by", "amy"],
        api=MintApi(expires_from=dt.datetime.now(dt.UTC)),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        login=lambda: "amy",
        state=intake(),
        item_state=ItemState(),
    )


QUESTION_ROW = (BOT, "NONE", marked(QUESTION))
CASES = {
    "decision answer": (("decision", "answer", "7", "1"), ("needs-decision",), [QUESTION_ROW], "", True),
    "decision note": (("decision", "note", "7", "--text", "keep it"), (), [], "", False),
    "decision veto": (("decision", "veto", "7", "--text", "keep it"), (), [(BOT, "NONE", marked(DECIDED))], "", False),
    "goal-plan answer": (("goal-plan", "answer", "7", "accept"), ("goal-plan",), [], PLAN, False),
    "project continue": (("project", "continue", "7"), ("project",), [], "", False),
    "project hold": (("project", "hold", "7"), ("project",), [], "", False),
    "project stop": (("project", "stop", "7", "--reason", "done"), ("project",), [], "", False),
    "opportunity accept": (("opportunity", "accept", "7", "G-6"), ("opportunity",), [], "", False),
}


# proves: S-143-2
@pytest.mark.parametrize("operation", sorted(CASES))
def test_s143_2_each_relay_operation_prints_one_json_object_on_success(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], operation: str
) -> None:
    argv, labels, thread, body, unlabels = CASES[operation]
    root = checkout(tmp_path, HOST_CONFIG)
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs" / "product.md").write_text(PRODUCT, encoding="utf-8")
    gh = ThreadGh(labels=labels, thread=thread, body=body)
    assert relay_cli(root, host, gh, *argv, "--json") == 0
    said = capsys.readouterr()
    [line] = said.out.splitlines()  # one object, and no state line after it
    found = json.loads(line)
    assert (found["ok"], found["operation"], found["item"]) == (True, operation, f"{REPO}#7")
    assert found["result"]["comment"] == URL and found["result"]["dry_run"] is False
    assert found["result"]["label_removed"] is unlabels
    assert any(call[1] == "comment" for call in gh.calls)


def test_s143_2_a_dry_run_reports_dry_run_and_writes_nothing(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    gh = ThreadGh(labels=(), thread=[(BOT, "NONE", marked(DECIDED))])
    assert relay_cli(root, host, gh, "decision", "veto", "7", "--json", "--dry-run") == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert (result["comment"], result["dry_run"], result["body"]) == (None, True, f"{HEADER}\n\nown: veto")
    assert not any(call[0] in ("issue", "pr") for call in gh.calls)


# proves: S-143-3
def test_s143_3_a_refusal_with_json_prints_one_object_writes_nothing_and_exits_2(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    gh = ThreadGh(labels=())
    assert relay_cli(root, host, gh, "decision", "answer", "7", "1", "--json") == 2
    said = capsys.readouterr()
    assert said.err == ""
    found = json.loads(said.out)
    assert (found["ok"], found["operation"], found["item"]) == (False, "decision answer", f"{REPO}#7")
    [refusal] = found["refusals"]
    assert set(refusal) == {"code", "rule", "message", "fix", "next"}
    assert (refusal["code"], refusal["rule"], refusal["next"]) == ("NO_OPEN_QUESTION", "S-055-5", "you")
    assert refusal["fix"].endswith('decision note 7 --by <login> --text "<choice>"')
    assert not any(call[0] in ("issue", "pr") for call in gh.calls)  # nothing written


def test_s143_3_without_json_a_refusal_prints_its_code_on_stderr_and_exits_2(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    with pytest.raises(Refused) as raised:
        relay_cli(root, host, ThreadGh(labels=()), "decision", "answer", "7", "1")
    assert raised.value.lines() == [
        "shipmill: NO_OPEN_QUESTION: #7 carries no open needs-decision question, so `decision answer` answers nothing"
    ]
    # the console entry point prints those lines: a refusal of shipmill gh, which reads nothing first
    with pytest.raises(SystemExit) as exited:
        run(["--repo", str(root), "gh", "issue", "comment", "7", "--body", HAND_RELAY])
    assert exited.value.code == 2
    [line] = capsys.readouterr().err.splitlines()
    assert line.startswith("shipmill: RELAY_BY_OPERATION: gh issue comment is refused")


# -- S-143-4 ---------------------------------------------------------------------------------


# proves: S-143-4
def test_s143_4_every_independent_rule_that_fails_is_reported_in_one_refusal(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    hub = FakeHub(item())
    found = refused_by(lambda: answer.operate(Request(Kind.QUESTION, 7, "1", "eve"), hub, MAINTAINERS, frozenset))
    assert found.codes == [Code.NOT_MAINTAINER, Code.NO_OPEN_QUESTION]
    assert [refusal.next for refusal in found.refusals] == [Next.MAINTAINER, Next.YOU]
    assert hub.written == []
    root = checkout(tmp_path, HOST_CONFIG)
    gh = ThreadGh(labels=())
    code = main(
        ["--repo", str(root), "decision", "answer", "7", "1", "--by", "eve", "--json"],
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        login=lambda: "amy",
    )
    assert code == 2
    codes = [refusal["code"] for refusal in json.loads(capsys.readouterr().out)["refusals"]]
    assert codes == ["NOT_MAINTAINER", "NO_OPEN_QUESTION"]


# -- S-143-5 ---------------------------------------------------------------------------------


@dataclass
class FailingHub(FakeHub):
    def item(self, number: int) -> Item:
        raise ReleaseError("gh api repos/o/r/issues/7 exited 1, so #7 can't be read")


# proves: S-143-5
@pytest.mark.parametrize(
    "operate",
    [
        lambda hub: answer.operate(Request(Kind.QUESTION, 7, "1", "amy"), hub, MAINTAINERS, frozenset),
        lambda hub: answer.operate_veto(VetoRequest(7, "amy"), hub, MAINTAINERS),
        lambda hub: decision_note.operate(decision_note.NoteRequest(7, "amy", "keep it"), hub, MAINTAINERS),
    ],
    ids=["decision-answer", "decision-veto", "decision-note"],
)
def test_s143_5_a_github_read_that_fails_is_refused_as_failed(operate: Callable[[FakeHub], Done]) -> None:
    hub = FailingHub(item())
    found = refused_by(lambda: operate(hub))
    [refusal] = found.refusals
    assert (refusal.code, refusal.rule, refusal.fix, refusal.next) == (Code.FAILED, None, None, Next.YOU)
    assert "can't be read" in refusal.message
    assert hub.written == []


def test_s143_5_a_failed_move_read_is_failed_too() -> None:
    @dataclass
    class NoHeads(MoveHub):
        def projects(self, bot_login: str) -> moves.Projects:
            raise ReleaseError("intake_state.py --projects exited 2, so the heads can't be read")

    hub = NoHeads(moves_issue())
    found = refused_by(lambda: moves.operate(moves.Request(moves.Verb.HOLD, 7, "amy"), hub, MAINTAINERS))
    assert found.codes == [Code.FAILED]


# -- S-143-6: each code, triggered ------------------------------------------------------------


def moves_issue(labels: Sequence[str] = ("project",), comments: Sequence[Comment] = (), open_: bool = True) -> Item:
    return Item(7, False, open_, frozenset(labels), "", at(0), tuple(comments), "Ship the plan page")


def _question(**flags: Any) -> Callable[[], object]:
    req = Request(Kind.QUESTION, 7, flags.pop("option", "1"), flags.pop("by", "amy"), **flags)
    found = item(["needs-decision"], [asked()])
    return lambda: answer.operate(req, FakeHub(found), MAINTAINERS, frozenset)


def _answer(
    kind: Kind, verb: str, found: Item, goals: frozenset[str] = frozenset(), **flags: str
) -> Callable[[], object]:
    req = Request(kind, 7, verb, "amy", **flags)  # type: ignore[arg-type]
    return lambda: answer.operate(req, FakeHub(found), MAINTAINERS, lambda: goals)


def _hold(found: Item, read: moves.Projects | None = None) -> Callable[[], object]:
    hub = MoveHub(found, read or projects_of())
    return lambda: moves.operate(moves.Request(moves.Verb.HOLD, 7, "amy"), hub, MAINTAINERS)


def _unread() -> None:
    found = item(["goal-plan"], body=PLAN)
    req = Request(Kind.PLAN, 7, "accept", "amy")
    composed = answer.compose(found, req, BOT, MAINTAINERS, frozenset)
    answer.read_back(found, composed, "accept W-9", req, BOT, MAINTAINERS)  # a line the reader won't read


def _by_hand(tmp_path: Path, host: Host) -> object:
    root = checkout(tmp_path, HOST_CONFIG)
    return main(
        ["--repo", str(root), "gh", "issue", "comment", "7", "--body", HAND_RELAY],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=Runner(),
        gh_capture=ItemReads([], kind="Issue"),
    )


def triggers(tmp_path: Path, host: Host) -> dict[Code, Callable[[], object]]:
    opportunity = Item(7, False, True, frozenset({"opportunity", "needs-decision"}), "", at(0), (asked(),), "Plans")
    planned = Item(7, False, True, frozenset({"opportunity", "planned"}), "", at(0), (), "Plans")
    return {
        Code.FAILED: lambda: answer.operate(
            Request(Kind.QUESTION, 7, "1", "amy"), FailingHub(item()), MAINTAINERS, frozenset
        ),
        Code.NOT_MAINTAINER: _question(by="eve"),
        Code.NO_OPEN_QUESTION: lambda: answer.operate(
            Request(Kind.QUESTION, 7, "1", "amy"), FakeHub(item()), MAINTAINERS, frozenset
        ),
        Code.OPEN_QUESTION: lambda: decision_note.operate(
            decision_note.NoteRequest(7, "amy", "keep it"), FakeHub(item(["needs-decision"], [asked()])), MAINTAINERS
        ),
        Code.QUESTION_WAITS: lambda: moves.operate_opportunity(
            moves.OpportunityRequest("accept", 7, "amy", goal="G-2"),
            MoveHub(opportunity),
            MAINTAINERS,
            lambda: frozenset({"G-2"}),
        ),
        Code.NO_DECIDED_COMMENT: lambda: answer.operate_veto(VetoRequest(7, "amy"), FakeHub(item()), MAINTAINERS),
        Code.OPTION_UNLISTED: _question(option="3"),
        Code.BAD_ANSWER: _question(own="keep it"),
        Code.MISSING_FLAG: _answer(Kind.PROJECT, "stop", item(["project"])),
        Code.BAD_LINE: _question(option=None, own="  "),
        Code.WRONG_KIND: _answer(Kind.PLAN, "accept", item()),
        Code.ITEM_CLOSED: _answer(Kind.PROJECT, "continue", item(["project"], open_=False)),
        Code.PLAN_UNCLEAR: _answer(Kind.PLAN, "hold", item(["goal-plan"], body=PLAN), until="someday"),
        Code.GOAL_NOT_OPEN: lambda: moves.operate_opportunity(
            moves.OpportunityRequest("accept", 7, "amy", goal="G-9"),
            MoveHub(planned),
            MAINTAINERS,
            lambda: frozenset({"G-2"}),
        ),
        Code.NOT_A_HEAD: _hold(moves_issue(), moves.Projects({})),
        Code.LABELLED_ALREADY: _hold(moves_issue(("project", "held"))),
        Code.UNREAD: _unread,
        Code.RELAY_BY_OPERATION: lambda: _by_hand(tmp_path, host),
    }


def test_s143_6_every_code_has_a_trigger(tmp_path: Path, host: Host) -> None:
    assert set(triggers(tmp_path, host)) == set(Code)


# proves: S-143-6
@pytest.mark.parametrize("code", list(Code))
def test_s143_6_each_code_is_raised_by_its_rule(tmp_path: Path, host: Host, code: Code) -> None:
    found = refused_by(triggers(tmp_path, host)[code])
    assert code in found.codes


# -- S-143-7 ---------------------------------------------------------------------------------


# proves: S-143-7
def test_s143_7_decision_veto_writes_own_veto_read_as_d103s_veto() -> None:
    found = item(comments=[decided()])
    hub = FakeHub(found)
    done = answer.operate_veto(VetoRequest(7, "amy", "keep the flag"), hub, MAINTAINERS)
    [(kind, body)] = hub.written
    assert kind == "comment" and body == VETO_RELAY
    assert done.comment == "https://github.com/o/r/issues/7#issuecomment-1" and not done.label_removed
    relay = _triage().retro_module().parse_relay(marked(body))
    assert (relay.refused, relay.own, relay.answer) == (None, True, "veto keep the flag")
    ts = _triage()
    comments = [*found.triage_comments(), (BOT, "NONE", marked(body))]
    assert ts.relayed_veto(comments[-1], BOT, MAINTAINERS) == "amy"
    assert ts.vetoed(comments, BOT, MAINTAINERS) == "amy"  # triage_state.py reads it VETOED


def test_s143_7_a_bare_veto_and_a_trusted_persons_decided_marker() -> None:
    hub = FakeHub(item(comments=[decided("amy", "OWNER")]))
    answer.operate_veto(VetoRequest(7, "amy"), hub, MAINTAINERS)
    assert hub.written == [("comment", f"{HEADER}\n\nown: veto")]


@pytest.mark.parametrize(
    ("comments", "fix", "next_step"),
    [
        ([], "decision note 7", Next.YOU),
        ([Comment("stranger", "NONE", DECIDED, at(1))], "decision note 7", Next.YOU),  # an outsider's marker
        ([decided(), Comment(BOT, "NONE", marked(VETO_RELAY), at(2))], None, Next.GATE),  # vetoed already
    ],
    ids=["no-marker", "outsiders-marker", "vetoed-already"],
)
def test_s143_7_without_an_unanswered_decided_marker_it_refuses_no_decided_comment(
    comments: list[Comment], fix: str | None, next_step: Next
) -> None:
    hub = FakeHub(item(comments=comments))
    found = refused_by(lambda: answer.operate_veto(VetoRequest(7, "amy", "keep it"), hub, MAINTAINERS))
    [refusal] = found.refusals
    assert (refusal.code, refusal.next) == (Code.NO_DECIDED_COMMENT, next_step)
    assert (refusal.fix is None) if fix is None else (fix in str(refusal.fix))
    assert hub.written == []


def test_s143_7_under_an_open_question_the_fix_is_decision_answer() -> None:
    hub = FakeHub(item(["needs-decision"], [asked()]))
    found = refused_by(lambda: answer.operate_veto(VetoRequest(7, "amy"), hub, MAINTAINERS))
    assert "decision answer 7 --own" in str(found.refusals[0].fix)


# -- S-143-8 ---------------------------------------------------------------------------------


def _routes(tmp_path: Path, body: str) -> dict[str, list[str]]:
    edit = tmp_path / "edit.md"
    edit.write_text(body, encoding="utf-8")
    return {
        "issue-comment": ["issue", "comment", "41", "--body", body],
        "pr-comment": ["pr", "comment", "41", "--body", body],
        "issue-close": ["issue", "close", "41", "--comment", body],
        "pr-close": ["pr", "close", "41", "--comment", body],
        "api": ["api", f"repos/{REPO}/issues/41/comments", "-f", f"body={body}"],
        "edit": ["api", "-X", "PATCH", f"repos/{REPO}/issues/comments/9", "-F", f"body=@{edit}"],
    }


ROUTES = ["issue-comment", "pr-comment", "issue-close", "pr-close", "api", "edit"]


def as_app(tmp_path: Path, host: Host, args: list[str], reads: ItemReads, runner: Runner, api: MintApi) -> int:
    root = checkout(tmp_path, WITH_APP)
    return main(
        ["--repo", str(root), "gh", "--app-key", str(key_file(tmp_path)), *args],
        api=api,
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=runner,
        gh_feed=lambda argv, env, fed: runner(argv, env),
        gh_capture=reads,
        stdin=io.StringIO(""),
    )


# proves: S-143-8
@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize(
    "body",
    [HAND_RELAY, f"{HEADER}\n\nown: keep it", f"{HEADER}\n\n1\n\nThanks!", f"{HEADER}\n\naccept G-6"],
    ids=["option", "own", "out-of-grammar", "opportunity"],
)
def test_s143_8_a_relay_by_hand_is_refused_before_any_token_or_read(
    tmp_path: Path, host: Host, route: str, body: str
) -> None:
    reads, runner, api = ItemReads([(BOT, "NONE", QUESTION)], kind="Issue"), Runner(), MintApi()
    with pytest.raises(Refused) as raised:
        as_app(tmp_path, host, _routes(tmp_path, body)[route], reads, runner, api)
    assert raised.value.codes == [Code.RELAY_BY_OPERATION]
    assert (api.posts, reads.calls, runner.calls) == ([], [], [])  # no token, no read, gh never ran
    n = "<n>" if route == "edit" else "41"  # an edit names its comment, not its item
    assert f"decision answer {n}" in str(raised.value) and f"decision veto {n}" in str(raised.value)


@pytest.mark.parametrize("route", ROUTES[:2])
def test_s143_8_as_the_host_too(tmp_path: Path, host: Host, route: str) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    reads, runner = ItemReads([], kind="Issue"), Runner()
    with pytest.raises(Refused, match="relay composed by hand"):
        main(
            ["--repo", str(root), "gh", *_routes(tmp_path, HAND_RELAY)[route]],
            api=MintApi(),
            signer=FakeSigner(),
            environ=host.env(),
            home=host.home,
            gh_runner=runner,
            gh_capture=reads,
        )
    assert (reads.calls, runner.calls) == ([], [])


def test_s143_8_the_fix_names_the_operation_the_answer_line_belongs_to(tmp_path: Path, host: Host) -> None:
    fixes = {}
    for line in ("2", "accept G-6", "continue", "accept", "decline: no"):
        (tmp_path / line.replace(" ", "-").replace(":", "")).mkdir()
        with pytest.raises(Refused) as raised:
            as_app(
                tmp_path / line.replace(" ", "-").replace(":", ""),
                host,
                ["issue", "comment", "41", "--body", f"{HEADER}\n\n{line}"],
                ItemReads([], kind="Issue"),
                Runner(),
                MintApi(),
            )
        fixes[line] = str(raised.value.fix).split(" ", 2)[-1]
    assert fixes == {
        "2": "decision answer 41 <option> --by <login>",
        "accept G-6": "opportunity accept 41 <G-n|new> --by <login>",
        "continue": "project <move> 41 --by <login>",
        "accept": "goal-plan answer 41 accept|decline|hold|send-back --by <login>",
        "decline: no": "goal-plan answer 41 accept|decline|hold|send-back --by <login>",
    }


def test_s143_8_a_relay_an_operation_composed_still_posts(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    gh = ThreadGh(labels=("needs-decision",), thread=[QUESTION_ROW])
    assert relay_cli(root, host, gh, "decision", "answer", "7", "1") == 0
    [posted] = [call for call in gh.calls if call[:2] == ["issue", "comment"]]
    assert posted[posted.index("--body") + 1].startswith(f"{HEADER}\n\n1. Take every recommendation")


@pytest.mark.parametrize("route", ["issue-comment", "pr-comment", "pr-close", "api"])
def test_s143_8_a_veto_relay_after_a_decided_marker_still_posts(tmp_path: Path, host: Host, route: str) -> None:
    reads, runner = ItemReads([("amy", "OWNER", DECIDED)], kind="Issue"), Runner(code=0)
    as_app(tmp_path, host, _routes(tmp_path, VETO_RELAY)[route], reads, runner, MintApi())
    assert len(runner.calls) == 1  # D-120


# -- S-143-9 ---------------------------------------------------------------------------------


def _thread_reads(reads: ItemReads) -> list[list[str]]:
    return [argv for argv in reads.calls if argv[1:3] == ["api", "--paginate"] and argv[3].endswith("/comments")]


# proves: S-143-9
def test_s143_9_only_a_veto_relay_reaches_the_question_read(tmp_path: Path, host: Host) -> None:
    (tmp_path / "hand").mkdir()
    reads = ItemReads([], kind="Issue")
    with pytest.raises(Refused) as raised:
        as_app(tmp_path / "hand", host, ["issue", "comment", "41", "--body", HAND_RELAY], reads, Runner(), MintApi())
    assert raised.value.codes == [Code.RELAY_BY_OPERATION] and _thread_reads(reads) == []
    (tmp_path / "veto").mkdir()
    reads = ItemReads([], kind="Issue")
    with pytest.raises(ReleaseError, match="no decided comment") as refused:
        as_app(tmp_path / "veto", host, ["issue", "comment", "41", "--body", VETO_RELAY], reads, Runner(), MintApi())
    assert not isinstance(refused.value, Refused)  # hold_relay_question's own refusal, after one read
    assert len(_thread_reads(reads)) == 1


@pytest.mark.parametrize(
    "body",
    ["Decision by @amy, relayed by Claude Code\n\n1", "Decision by @amy, relayed by Claude Code"],
    ids=["with-answer-line", "header-alone"],
)
def test_s143_9_a_bare_login_header_is_refused_for_the_mention_first(tmp_path: Path, host: Host, body: str) -> None:
    api = MintApi()
    with pytest.raises(ReleaseError, match="D-61") as raised:
        as_app(tmp_path, host, ["issue", "comment", "41", "--body", body], ItemReads([]), Runner(), api)
    assert not isinstance(raised.value, Refused) and api.posts == []


# -- S-143-10 --------------------------------------------------------------------------------

REFERENCES = ROOT / "skills" / "github-issue-triage" / "references"


# proves: S-143-10
@pytest.mark.parametrize("name", ["comments.md", "needs-decision.md"])
def test_s143_10_the_references_name_the_three_decision_operations(name: str) -> None:
    text = (REFERENCES / name).read_text(encoding="utf-8")
    for command in ("decision answer", "decision note", "decision veto"):
        assert f"{command} " in text, command
    assert "RELAY_BY_OPERATION" in text
    assert "never posted by hand with `gh issue comment` or `gh pr comment`" in " ".join(text.split()) or (
        "never composed by hand nor posted with `gh issue comment` or `gh pr comment`" in " ".join(text.split())
    )


def test_s143_10_no_skill_tells_a_session_to_post_a_relay_with_gh_comment() -> None:
    told = []
    for path in sorted((ROOT / "skills").rglob("*.md")):
        for sentence in re.split(r"(?<=[.:;])\s", " ".join(path.read_text(encoding="utf-8").split())):
            hand = re.search(r"gh (issue|pr) comment", sentence) is not None
            if hand and re.search(r"\brelays?\b", sentence) and not re.search(r"never|Never|refuse", sentence):
                told.append(f"{path.relative_to(ROOT)}: {sentence[:160]}")
    assert told == []
