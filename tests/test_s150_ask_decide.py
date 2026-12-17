"""Spec 150: asking, deciding, and the allowing verdict as operations (`decision ask`, `decision
decide`, `triage verdict`), and `shipmill gh` refusing those records written by hand. The
operations run against a Hub that answers the reads and records the writes; the routing runs
through `shipmill gh` with gh stood in for, so no test reaches the network"""

import datetime as dt
import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import asking, decision_label, operations, question_family
from shipmill.agent_marker import BODY_LIMIT, marked
from shipmill.asking import AskRequest, Checks, DecideRequest, Facts, RelayRefused, Row, Verdict, VerdictRequest
from shipmill.cli import main
from shipmill.decide import Level
from shipmill.errors import ReleaseError
from shipmill.item_marks import HOME
from shipmill.model import CommentRef, Kind
from shipmill.operations import Code, Refusal, Refused, Written
from shipmill.pr_plan import _gate
from shipmill.state import triage

from . import threads
from .conftest import guarded_home
from .test_app import BOT, REPO, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, checkout
from .test_app_token import FAKE_GH, MintApi, executable
from .test_shipmill_link import ROOT

HEAD = "a" * 40
NOW = dt.datetime(2026, 12, 13, 12, 0, tzinfo=dt.UTC)
ZONES = frozenset({"scope", "unknown", "security", "interpretation", "accepted-spec", "fix", "triage"})


@dataclass
class Hub:
    """The operations' reads and writes: item 5 (an issue unless pull), its comments, the
    levels, and every write in order; label_fails makes a label edit fail"""

    pull: bool = False
    checks: Checks = field(default_factory=lambda: Checks(3, 0, 0))
    body: str = ""
    comments: list[Row] = field(default_factory=list)
    agents_on: bool = True
    levels: dict[str, Level | None] = field(default_factory=lambda: {"interpretation": Level.NOTIFY})
    leak: bool = False
    label_fails: bool = False
    writes: list[tuple[str, ...]] = field(default_factory=list)
    repo: str = REPO

    def facts(self, number: int) -> Facts:
        if self.pull:
            return Facts(number, Kind.PULL, True, self.body, HEAD, self.checks)
        return Facts(number, Kind.ISSUE, True, self.body)

    def rows(self, number: int) -> Sequence[Row]:
        return self.comments

    def bot_login(self) -> str | None:
        return BOT

    def agents(self) -> bool:
        return self.agents_on

    def zones(self) -> frozenset[str]:
        return ZONES

    def level(self, zone: str) -> Level | None:
        return self.levels.get(zone, Level.ASK)

    def veto_hours(self) -> int:
        return 24

    def goals(self) -> frozenset[str]:
        return frozenset({"G-23"})

    def vet(self, number: int, pull: bool, body: str) -> list[Refusal]:
        return (
            [Refusal(Code.LEAK, "the leak check found a private term in the comment it would write")]
            if self.leak
            else []
        )

    def comment(self, number: int, pull: bool, body: str) -> str:
        self.writes.append(("comment", str(number), body))
        return f"https://github.com/{REPO}/issues/{number}#issuecomment-{100 + len(self.writes)}"

    def create_issue(self, title: str, body: str, labels: Sequence[str]) -> str:
        self.writes.append(("issue", title, body, *labels))
        return f"https://github.com/{REPO}/issues/77"

    def add_label(self, number: int, pull: bool, label: str) -> None:
        if self.label_fails:
            raise ReleaseError("gh issue edit exited 1")
        self.writes.append(("label", str(number), label))


def ask_request(**given: object) -> AskRequest:
    fields: dict[str, object] = {
        "number": 5,
        "to": "amy",
        "question": "should the parser keep the old flag?",
        "options": ("Keep it: nothing breaks", "Drop it: one flag less"),
        "zone": "scope",
    }
    fields.update(given)
    return AskRequest(**fields)  # type: ignore[arg-type]


def codes(refused: pytest.ExceptionInfo[Refused]) -> list[Code]:
    return [r.code for r in refused.value.refusals]


def said() -> tuple[list[str], object]:
    lines: list[str] = []
    return lines, lines.append


# -- S-150-1 to S-150-5: decision ask --------------------------------------------------------


def test_s150_1_a_question_on_an_issue_is_composed_and_labelled() -> None:
    hub = Hub()
    done = asking.ask(ask_request(), hub, lambda _line: None)
    [comment, label] = hub.writes
    body = comment[2]
    lines = body.splitlines()
    assert lines[:3] == [
        "Asks @amy to decide in zone scope.",
        "<!-- shipmill:needs-decision zone=scope to=amy -->",
        "@amy Decision needed: should the parser keep the old flag?",
    ]
    assert "1. Keep it (recommended): nothing breaks" in lines and "2. Drop it: one flag less" in lines
    assert lines[-1] == asking.CLOSING
    assert label == ("label", "5", "needs-decision")
    assert done.as_dict() == {
        "comment": f"https://github.com/{REPO}/issues/5#issuecomment-101",
        "dry_run": False,
        "label_removed": False,
        "label_added": True,
        "head": None,
    }
    # every reader reads it as the open question, once shipmill gh marks it
    assert question_family.zone(marked(body)) == "scope"
    assert question_family.is_question(marked(body))
    assert asking.numbered("Keep it") is None


def test_s150_1_the_recommended_option_is_listed_first_and_json_prints_one_object(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hub = Hub()
    done = asking.ask(ask_request(recommended=2), hub, lambda _line: None)
    lines = hub.writes[0][2].splitlines()
    assert "1. Drop it (recommended): one flag less" in lines and "2. Keep it: nothing breaks" in lines
    found = json.loads(operations.as_json("decision ask", f"{REPO}#5", done))
    assert (found["ok"], found["operation"], set(found["result"])) == (
        True,
        "decision ask",
        {"comment", "dry_run", "label_removed", "label_added", "head"},
    )


def test_s150_2_a_question_on_a_pull_request_names_the_head_and_ci_it_read() -> None:
    hub = Hub(pull=True)
    done = asking.ask(ask_request(), hub, lambda _line: None)
    body = hub.writes[0][2]
    assert f"CI on {HEAD[:7]}: 3 checks green" in body.splitlines()
    assert _gate().asked_at(marked(body)) == HEAD
    assert done.as_dict()["head"] == HEAD


@pytest.mark.parametrize(
    ("checks", "code"),
    [(Checks(3, 1, 0), Code.CHECKS_PENDING), (Checks(3, 0, 1), Code.CHECKS_FAILED)],
    ids=["pending", "failed"],
)
def test_s150_2_a_pull_request_with_checks_running_or_failed_refuses(checks: Checks, code: Code) -> None:
    hub = Hub(pull=True, checks=checks)
    with pytest.raises(Refused) as refused:
        asking.ask(ask_request(), hub, lambda _line: None)
    assert codes(refused) == [code]
    assert hub.writes == []


@pytest.mark.parametrize(
    ("given", "agents_on", "code"),
    [
        ({"zone": None}, True, Code.UNKNOWN_ZONE),
        ({"zone": "nowhere"}, True, Code.UNKNOWN_ZONE),
        ({"options": ("only one",)}, True, Code.BAD_ARGUMENTS),
        ({"zone": "scope"}, False, Code.BAD_ARGUMENTS),
        ({"recommended": 3}, True, Code.BAD_ARGUMENTS),
        ({"details": "Some context\n3. a numbered line"}, True, Code.BAD_ARGUMENTS),
        ({"number": None}, True, Code.BAD_ARGUMENTS),
    ],
    ids=["no-zone", "unknown-zone", "one-option", "zone-without-agents", "recommended-past", "numbered", "no-item"],
)
def test_s150_3_each_rule_refuses_before_any_write(given: dict[str, object], agents_on: bool, code: Code) -> None:
    hub = Hub(agents_on=agents_on)
    with pytest.raises(Refused) as refused:
        asking.ask(ask_request(**given), hub, lambda _line: None)
    assert code in codes(refused)
    assert hub.writes == []


def test_s150_3_independent_rules_are_reported_together() -> None:
    hub = Hub(pull=True, checks=Checks(2, 1, 0))
    with pytest.raises(Refused) as refused:
        asking.ask(ask_request(zone="nowhere", details="thanks @bob"), hub, lambda _line: None)
    assert codes(refused) == [Code.UNKNOWN_ZONE, Code.MENTION, Code.CHECKS_PENDING]


def test_s150_3_a_repeat_of_an_answered_question_refuses_naming_it() -> None:
    hub = Hub()
    first = asking.ask_body(ask_request(asked_for=("keep the flag",)), None, True)
    url = f"https://github.com/{REPO}/issues/5#issuecomment-1"
    at = "2026-11-01T10:00:00Z"
    reply = Row("amy", "OWNER", "1", f"{url}0", 10, at, at)
    # the App's reading of amy's reply as taking option 1 (spec 160 section 3): it answers by it alone
    read = threads.reading(10, at, repo=HOME, question=CommentRef(1), option=1)
    hub.comments = [Row(BOT, "NONE", marked(first), url), reply, Row(BOT, "NONE", read, f"{url}1", 11, at, at)]
    with pytest.raises(Refused) as refused:
        asking.ask(ask_request(asked_for=("keep the flag",)), hub, lambda _line: None)
    [refusal] = refused.value.refusals
    assert refusal.code is Code.ASKED_BEFORE and url in refusal.message
    assert hub.writes == []


def test_s150_4_a_new_issue_carries_the_question_and_the_label() -> None:
    hub = Hub()
    done = asking.ask(ask_request(number=None, new="Turn on the upgrade?", labels=("upgrade",)), hub, print)
    [(kind, title, body, *labels)] = hub.writes
    assert (kind, title, labels) == ("issue", "Turn on the upgrade?", ["needs-decision", "upgrade"])
    assert body.startswith("Asks @amy to decide in zone scope.\n<!-- shipmill:needs-decision zone=scope to=amy -->\n")
    assert done.comment == f"https://github.com/{REPO}/issues/77"


def test_s150_5_a_label_that_fails_after_the_question_names_it_as_written() -> None:
    hub = Hub(label_fails=True)
    with pytest.raises(Written) as written:
        asking.ask(ask_request(), hub, lambda _line: None)
    found = json.loads(operations.as_json("decision ask", f"{REPO}#5", written.value))
    assert found["refusals"][0]["code"] == "FAILED"
    assert found["written"] == f"https://github.com/{REPO}/issues/5#issuecomment-101"


def test_s150_1_the_skills_other_question_shapes_compose_from_flags() -> None:
    body = asking.ask_body(ask_request(recheck="G-4", relay_refused=RelayRefused.FORMAT), None, True)
    assert body.splitlines()[:5] == [
        "Asks @amy to decide in zone scope, rechecking G-4.",
        "<!-- shipmill:needs-decision zone=scope to=amy recheck=G-4 -->",
        "Relay refused: format.",
        "<!-- shipmill:relay-refused reason=format -->",
        "Relay not counted: format",
    ]
    assert question_family.recheck(marked(body)) == "G-4"
    assert question_family.refused(marked(body)) == "format"
    proposal = "Proposed verdict: **implement**. The parser drops the flag."
    hub = Hub()
    asking.ask(ask_request(question=None, options=(), zone="triage", proposal=proposal), hub, lambda _line: None)
    lines = hub.writes[0][2].splitlines()
    assert lines[:3] == [
        "Asks @amy to decide in zone triage.",
        "<!-- shipmill:needs-decision zone=triage to=amy -->",
        proposal,
    ]
    assert lines[-1] == "@amy Reply `apply` to apply this verdict as written, or reply with your own."


def test_s150_1_a_dry_run_prints_the_question_and_writes_nothing() -> None:
    hub = Hub()
    printed: list[str] = []
    done = asking.ask(ask_request(dry_run=True), hub, printed.append)
    assert hub.writes == [] and printed[0].startswith("Asks @amy to decide in zone scope.\n")
    assert (done.comment, done.dry_run) == (None, True)


# -- S-150-6 to S-150-8: decision decide -----------------------------------------------------


def decide_request(**given: object) -> DecideRequest:
    fields: dict[str, object] = {
        "number": 5,
        "to": "amy",
        "zone": "interpretation",
        "text": "the parser reads `--old` as `--new`",
        "why": "S-012-3 names both",
        "not_taken": "refuse `--old`, which breaks two scripts",
    }
    fields.update(given)
    return DecideRequest(**fields)  # type: ignore[arg-type]


def test_s150_6_the_decided_comment_reads_as_every_reader_reads_it() -> None:
    hub = Hub()
    done = asking.decide(decide_request(), hub, lambda _line: None, lambda: NOW)
    [comment, label] = hub.writes
    body = comment[2]
    assert body.splitlines()[:3] == [
        "Decided in zone interpretation, open to a veto until 2026-12-14 12:00.",
        "<!-- shipmill:decided zone=interpretation until=2026-12-14T12:00:00Z -->",
        "@amy Decided without waiting: the parser reads `--old` as `--new`",
    ]
    assert question_family.decided(marked(body)) == question_family.Decided(
        "interpretation", dt.datetime(2026, 12, 14, 12, 0, tzinfo=dt.UTC), None
    )
    assert triage.retro_module().marker(marked(body)) == ("decided", "interpretation", False)
    assert label == ("label", "5", "decided")
    assert done.as_dict()["until"] == "2026-12-14T12:00:00Z"


def test_s150_7_an_accepted_spec_decision_on_a_pull_request_names_its_head() -> None:
    hub = Hub(pull=True, levels={"accepted-spec": Level.NOTIFY})
    done = asking.decide(decide_request(zone="accepted-spec"), hub, lambda _line: None, lambda: NOW)
    lines = hub.writes[0][2].splitlines()
    assert lines[1] == f"<!-- shipmill:decided zone=accepted-spec until=2026-12-14T12:00:00Z head={HEAD} -->"
    decided = question_family.decided(marked(hub.writes[0][2]))
    assert decided is not None and decided.head == HEAD
    assert done.as_dict()["head"] == HEAD


@pytest.mark.parametrize("level", [Level.ACT, Level.ASK, Level.NEVER, None], ids=["act", "ask", "never", "observe"])
def test_s150_8_a_zone_not_at_notify_refuses_naming_its_level(level: Level | None) -> None:
    hub = Hub(levels={"interpretation": level})
    with pytest.raises(Refused) as refused:
        asking.decide(decide_request(), hub, lambda _line: None, lambda: NOW)
    [refusal] = refused.value.refusals
    assert refusal.code is Code.NOT_NOTIFY and f"`{level or 'observe'}`" in refusal.message
    assert hub.writes == []


def test_s150_8_an_advisory_and_an_unknown_zone_refuse_together() -> None:
    hub = Hub(body="Fixes CVE-2026-12345 in the parser")
    with pytest.raises(Refused) as refused:
        asking.decide(decide_request(zone="nowhere"), hub, lambda _line: None, lambda: NOW)
    assert codes(refused) == [Code.UNKNOWN_ZONE, Code.ADVISORY]
    advisory = refused.value.refusals[1]
    assert advisory.fix is not None and "decision ask" in advisory.fix
    assert hub.writes == []


def test_s150_8_an_advisory_in_a_comment_refuses_too() -> None:
    hub = Hub(comments=[Row("amy", "OWNER", "see GHSA-2c3f-4g5h-6j7m", "u")])
    with pytest.raises(Refused) as refused:
        asking.decide(decide_request(), hub, lambda _line: None, lambda: NOW)
    assert codes(refused) == [Code.ADVISORY]


def test_s150_6_pool_take_composes_its_decided_comment_with_the_same_composer() -> None:
    body = asking.decided_body("scope", NOW, None, "closed #4 as a duplicate of #3 (P-1)", "w", "x")
    assert body.splitlines()[2] == "Decided without waiting: closed #4 as a duplicate of #3 (P-1)"


# -- S-150-9, S-150-10: triage verdict -------------------------------------------------------


def verdict_request(**given: object) -> VerdictRequest:
    fields: dict[str, object] = {
        "number": 5,
        "verdict": Verdict.IMPLEMENT,
        "plan": "The plan:\n\n- read the flag",
        "files": ("src/a.py", "tests/test_a*.py"),
    }
    fields.update(given)
    return VerdictRequest(**fields)  # type: ignore[arg-type]


def test_s150_9_an_implement_verdict_names_files_pr_gate_reads() -> None:
    hub = Hub()
    done = asking.verdict(verdict_request(serves=("G-23",)), hub, lambda _line: None)
    [(_, _, body)] = hub.writes
    assert body.splitlines()[:3] == [  # spec 160: the verdict pair opens it, its prose under it
        "Triage verdict: implement; serves G-23.",
        "<!-- shipmill:verdict word=implement serves=G-23 -->",
        "Triage: **implement**. Serves: G-23.",
    ]
    gate = _gate()
    assert gate.allowing_line(body).startswith(gate.ALLOWING)
    assert gate.files_lines(body) == (("src/a.py", "tests/test_a*.py"), "")
    assert done.as_dict() == {
        "comment": f"https://github.com/{REPO}/issues/5#issuecomment-101",
        "dry_run": False,
        "label_removed": False,
        "label_added": False,
        "files": ["src/a.py", "tests/test_a*.py"],
    }


def test_s150_9_a_proposed_plan_waits_on_its_person_with_the_label() -> None:
    hub = Hub()
    asking.verdict(verdict_request(verdict=Verdict.PLAN, to="amy"), hub, lambda _line: None)
    [(_, _, body), label] = hub.writes
    lines = body.splitlines()
    assert lines[:3] == [
        "Asks @amy to decide in zone fix.",
        "<!-- shipmill:needs-decision zone=fix to=amy -->",
        "Proposed plan:",
    ]
    assert lines[-1] == "@amy Reply `apply` to build it, or reply with your own."
    gate = _gate()
    assert gate.allowing_line(body).startswith("Proposed plan:")
    assert label == ("label", "5", "needs-decision")


@pytest.mark.parametrize(
    ("given", "code"),
    [
        ({"files": ("/etc/passwd",)}, Code.FILES_UNREADABLE),
        ({"files": ("../up.py",)}, Code.FILES_UNREADABLE),
        ({"files": ("",)}, Code.FILES_UNREADABLE),
        ({"plan": "x\n<!-- shipmill:zone fix -->"}, Code.RECORD_MARKER),
        ({"plan": "x\n- Files: `a.py`"}, Code.RECORD_MARKER),
        ({"plan": "  "}, Code.BAD_ARGUMENTS),
        ({"verdict": Verdict.PLAN, "to": "amy", "waits": True}, Code.BAD_ARGUMENTS),
        ({"verdict": Verdict.PLAN}, Code.BAD_ARGUMENTS),
        ({"serves": ("G-99",)}, Code.BAD_ARGUMENTS),
    ],
    ids=["absolute", "dotdot", "empty", "marker", "files-line", "empty-plan", "waits-plan", "plan-no-to", "goal"],
)
def test_s150_10_each_rule_refuses_before_any_write(given: dict[str, object], code: Code) -> None:
    hub = Hub()
    with pytest.raises(Refused) as refused:
        asking.verdict(verdict_request(**given), hub, lambda _line: None)
    assert code in codes(refused)
    assert hub.writes == []


# -- S-150-11: the free-text checks ----------------------------------------------------------


@pytest.mark.parametrize("operation", ["ask", "decide", "verdict"])
def test_s150_11_mention_marker_too_long_and_leak_refuse_before_any_write(operation: str) -> None:
    def run(hub: Hub, text: str) -> None:
        if operation == "ask":
            asking.ask(ask_request(details=text), hub, lambda _line: None)
        elif operation == "decide":
            asking.decide(decide_request(why=text), hub, lambda _line: None, lambda: NOW)
        else:
            asking.verdict(verdict_request(plan=text), hub, lambda _line: None)

    for text, code in (
        ("thanks @bob", Code.MENTION),
        ("x\n<!-- shipmill:waits-on o/r#1 -->", Code.RECORD_MARKER),
        ("x" * BODY_LIMIT, Code.TOO_LONG),
    ):
        hub = Hub()
        with pytest.raises(Refused) as refused:
            run(hub, text)
        assert code in codes(refused), text[:20]
        assert hub.writes == []
    hub = Hub(leak=True)
    with pytest.raises(Refused) as refused:
        run(hub, "fine words")
    assert codes(refused) == [Code.LEAK]
    assert "private term" in refused.value.refusals[0].message and hub.writes == []


def test_s150_11_a_mention_in_a_code_span_passes() -> None:
    hub = Hub()
    asking.ask(ask_request(details="as `@bob` asked"), hub, lambda _line: None)
    assert len(hub.writes) == 2


# -- S-150-12, S-150-13: shipmill gh routes these records to their operations ----------------


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


@dataclass
class Gh:
    """Stands in for gh: records every call"""

    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        self.calls.append(list(argv[1:]))
        return 0, "{}"


def gh(root: Path, host: Host, fake: Gh, args: list[str], key: Path | None) -> int:
    lead = ["--app-key", str(key)] if key is not None else []
    return main(
        ["--repo", str(root), "gh", *lead, *args],
        api=MintApi(),
        signer=FakeSigner(),
        environ={**host.env(), **({"SHIPMILL_APP_KEY": str(key)} if key is not None else {})},
        home=host.home,
        gh_runner=lambda argv, env: fake(argv, env)[0],
        gh_feed=lambda argv, env, fed: fake(argv, env)[0],
        gh_capture=fake,
        stdin=io.StringIO(""),
    )


# the records as a session would write them by hand, each pair rendered as the operations render it
QUESTION = f"{question_family.pair('needs-decision', zone='scope', to='amy')}\n@amy Decision needed: keep it?"
DECIDED = (
    f"{question_family.pair('decided', zone='scope', until='2026-12-14T12:00:00Z')}\n@amy Decided without waiting: kept"
)
VERDICT = "Triage: **implement**.\n\nThe plan:\n\n- Files: `a.py`"
PLAN = f"{question_family.pair('needs-decision', zone='fix', to='amy')}\nProposed plan:\n\n- Files: `a.py`"
# spec 160: a legacy spelling is no marker, so a body holding one is no record the operations own
LEGACY_QUESTION = "<!-- shipmill:needs-decision -->\n<!-- shipmill:zone scope -->\n@amy Decision needed: keep it?"
LEGACY_DECIDED = "<!-- shipmill:decided zone=scope until=2026-12-14T12:00:00Z -->\n@amy Decided without waiting: kept"
COMMENTS = f"repos/{REPO}/issues/5/comments"
HOST_CONFIG = '[agents]\nprompt = "/t"\nidentity = "host"\n'


def routes(body: str) -> list[list[str]]:
    return [
        ["issue", "comment", "5", "--body", body],
        ["pr", "comment", "5", "--body", body],
        ["issue", "close", "5", "--comment", body],
        ["pr", "close", "5", "--comment", body],
        ["api", COMMENTS, "-f", f"body={body}"],
        ["issue", "create", "--title", "t", "--body", body],
        ["pr", "create", "--title", "t", "--body", body, "--head", "b"],
        ["pr", "review", "5", "--comment", "--body", body],
    ]


ROUTE_IDS = ["issue", "pr", "issue-close", "pr-close", "api", "issue-create", "pr-create", "review"]


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (QUESTION, Code.QUESTION_BY_OPERATION),
        (DECIDED, Code.DECIDED_BY_OPERATION),
        (VERDICT, Code.VERDICT_BY_OPERATION),
    ],
    ids=["question", "decided", "verdict"],
)
@pytest.mark.parametrize("route", range(8), ids=ROUTE_IDS)
@pytest.mark.parametrize("as_the_app", [True, False], ids=["app", "host"])
def test_s150_12_a_record_by_hand_is_refused_before_any_read(
    tmp_path: Path, host: Host, body: str, code: Code, route: int, as_the_app: bool
) -> None:
    root = checkout(tmp_path, WITH_APP if as_the_app else HOST_CONFIG)
    key = key_file(tmp_path) if as_the_app else None
    fake = Gh()
    with pytest.raises(Refused) as refused:
        gh(root, host, fake, routes(body)[route], key)
    [refusal] = refused.value.refusals
    assert refusal.code is code and refusal.source == "S-150-12"
    name = {
        Code.QUESTION_BY_OPERATION: "decision ask",
        Code.DECIDED_BY_OPERATION: "decision decide",
        Code.VERDICT_BY_OPERATION: "triage verdict",
    }[code]
    assert name in refusal.message and refusal.fix is not None and name in refusal.fix
    assert fake.calls == []


def test_s150_12_a_proposed_plan_by_hand_is_a_question_and_refused(tmp_path: Path, host: Host) -> None:
    root, key = checkout(tmp_path, WITH_APP), key_file(tmp_path)
    fake = Gh()
    with pytest.raises(Refused) as refused:
        gh(root, host, fake, ["issue", "comment", "5", "--body", PLAN], key)
    assert codes(refused) == [Code.QUESTION_BY_OPERATION]
    assert "triage verdict" in refused.value.refusals[0].message and fake.calls == []


def test_s150_12_an_edit_writing_a_decided_marker_is_refused(tmp_path: Path, host: Host) -> None:
    root, key = checkout(tmp_path, WITH_APP), key_file(tmp_path)
    fake = Gh()
    edit = ["api", "-X", "PATCH", f"repos/{REPO}/issues/comments/9", "-f", f"body={DECIDED}"]
    with pytest.raises(Refused) as refused:
        gh(root, host, fake, edit, key)
    assert codes(refused) == [Code.DECIDED_BY_OPERATION] and fake.calls == []


def test_s150_12_the_records_the_operations_compose_pass_their_route() -> None:
    from shipmill.app_gh import hold_record_by_operation

    for body in (QUESTION, DECIDED, VERDICT):
        hold_record_by_operation(["issue", "comment", "5", "--body", body], True)
    with pytest.raises(Refused):
        hold_record_by_operation(["issue", "comment", "5", "--body", QUESTION], False)
    hold_record_by_operation(["issue", "comment", "5", "--body", "Triage: **feature**. A new flag."], False)


def test_s160_7_a_legacy_question_or_decided_line_by_hand_is_no_record() -> None:
    from shipmill.app_gh import hold_record_by_operation

    # the legacy lines are malformed under spec 160's grammar: no reader counts them, so routing
    # them to an operation would guard nothing
    for body in (LEGACY_QUESTION, LEGACY_DECIDED):
        hold_record_by_operation(["issue", "comment", "5", "--body", body], False)
        assert not question_family.is_question(marked(body)) and not question_family.is_decided(marked(body))


VETO = (
    f"{question_family.relay_pair('o/r', by='amy', own=True, veto=True)}\n\nRelayed by Claude Code.\nInstead: keep it"
)
LEGACY_RELAYS = (
    "Decision by `@amy`, relayed by Claude Code\n\nAnswered in the session: own: veto keep it",
    "Decision by `@amy`, relayed by Claude Code",
    "Decision by @amy, relayed by Claude Code",
)


@pytest.mark.parametrize(
    "body",
    [
        VETO,
        question_family.relay_pair("o/r", by="amy", option=1),
        f"{question_family.relay_pair('o/r', by='amy', own=True)}\n\nRelayed by Claude Code.\nTheir own answer: x",
        *LEGACY_RELAYS,  # S-143-9: the wording relays had before spec 160 is refused as written by hand
    ],
    ids=["veto", "pair-alone", "own", "legacy-veto", "legacy-header-alone", "legacy-bare-login"],
)
@pytest.mark.parametrize("as_the_app", [True, False], ids=["app", "host"])
def test_s150_13_every_relay_header_by_hand_is_refused(tmp_path: Path, host: Host, body: str, as_the_app: bool) -> None:
    root = checkout(tmp_path, WITH_APP if as_the_app else HOST_CONFIG)
    key = key_file(tmp_path) if as_the_app else None
    fake = Gh()
    with pytest.raises(Refused) as refused:
        gh(root, host, fake, ["issue", "comment", "5", "--body", body], key)
    assert codes(refused) == [Code.RELAY_BY_OPERATION]
    assert "decision veto" in refused.value.refusals[0].message and fake.calls == []


def test_2960_a_legacy_relay_header_is_no_relay_a_reader_counts() -> None:
    # spec 160 section 6: the legacy header is prose no reader counts; posting one by hand is
    # still refused (S-150-13 above), since it would read as a recorded answer and count for nothing
    for body in LEGACY_RELAYS:
        assert not question_family.is_relay(marked(body))


# -- S-150-14, S-150-15, S-150-16 ------------------------------------------------------------


def test_s150_14_the_body_holds_are_gone() -> None:
    from shipmill import app_gh, cli, decision_label

    gone = (
        "hold_question",
        "hold_zone",
        "hold_repeat_question",
        "hold_files_line",
        "hold_decided",
        "hold_relay_question",
        "hold_relay_grammar",
        "hold_relay_mention",
    )
    for module in (app_gh, decision_label, cli):
        assert not [name for name in gone if hasattr(module, name)], module.__name__
    text = (ROOT / "src" / "shipmill" / "cli.py").read_text(encoding="utf-8")
    assert not [name for name in gone if f"{name}(" in text]


def test_s150_15_every_code_this_spec_adds_has_a_rule_source() -> None:
    added = [
        Code.QUESTION_BY_OPERATION,
        Code.DECIDED_BY_OPERATION,
        Code.VERDICT_BY_OPERATION,
        Code.UNKNOWN_ZONE,
        Code.ASKED_BEFORE,
        Code.CHECKS_PENDING,
        Code.CHECKS_FAILED,
        Code.ADVISORY,
        Code.NOT_NOTIFY,
        Code.FILES_UNREADABLE,
        Code.RECORD_MARKER,
    ]
    assert all(operations.RULES[code] is not None for code in added)


def test_s150_16_the_skills_name_the_operations() -> None:
    refs = ROOT / "skills" / "github-issue-triage" / "references"
    needs = (refs / "needs-decision.md").read_text(encoding="utf-8")
    comments = (refs / "comments.md").read_text(encoding="utf-8")
    autonomy = (refs / "autonomy.md").read_text(encoding="utf-8")
    spec_gate = (refs / "spec-gate.md").read_text(encoding="utf-8")
    for name in ("decision ask", "decision decide", "decision veto"):
        assert name in needs
    assert "triage verdict" in comments and "decision ask" in comments
    assert "triage verdict" in autonomy and "decision ask" in autonomy
    assert "decision decide" in spec_gate
    for path in (ROOT / "skills").rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        for line in text.splitlines():
            hand = ("gh issue comment" in line or "gh pr comment" in line) and (
                "needs-decision question" in line or "decided comment" in line
            )
            assert not (
                hand and "never" not in line and "decision ask" not in line and "decision decide" not in line
            ), f"{path}: {line[:120]}"


def test_s150_17_d187_refines_the_rules_the_operations_now_check() -> None:
    text = (ROOT / "docs" / "decisions.md").read_text(encoding="utf-8")
    entry = text[text.index("## D-187:") :]
    entry = entry[: entry.index("\n## ", 1)] if "\n## " in entry[1:] else entry
    rule = next(line for line in entry.splitlines() if line.startswith("- Rule:"))
    refines = rule[rule.index("This refines") :]
    assert all(f"D-{n}" in refines for n in (104, 120, 130, 177, 182))
    assert "- Supersedes:" not in entry


def test_s150_3_an_argument_refusal_and_the_rules_are_reported_together() -> None:
    hub = Hub(pull=True, checks=Checks(2, 0, 1))
    with pytest.raises(Refused) as refused:
        asking.ask(ask_request(options=("only one",), zone="nowhere", details="thanks @bob"), hub, lambda _line: None)
    assert codes(refused) == [Code.BAD_ARGUMENTS, Code.UNKNOWN_ZONE, Code.MENTION, Code.CHECKS_FAILED]
    assert refused.value.refusals[-1].fix is not None and "ci-failures.md" in refused.value.refusals[-1].fix
    assert hub.writes == []


def test_s150_3_an_option_carrying_the_recommended_mark_is_refused() -> None:
    hub = Hub()
    with pytest.raises(Refused) as refused:
        asking.ask(ask_request(options=("Keep it (recommended): no churn", "Drop it")), hub, lambda _line: None)
    assert codes(refused) == [Code.BAD_ARGUMENTS] and hub.writes == []


def test_s150_8_an_argument_refusal_and_the_rules_are_reported_together() -> None:
    hub = Hub(body="Fixes CVE-2026-12345")
    with pytest.raises(Refused) as refused:
        asking.decide(decide_request(why="  ", zone="nowhere"), hub, lambda _line: None, lambda: NOW)
    assert codes(refused) == [Code.BAD_ARGUMENTS, Code.UNKNOWN_ZONE, Code.ADVISORY]


def test_s160_8_each_writer_parses_back_to_the_keys_it_was_given() -> None:
    pull = Facts(5, Kind.PULL, True, "", HEAD, Checks(3, 0, 0))
    request = ask_request(recheck="N-2", relay_refused=RelayRefused.ZONE)
    asked = marked(asking.ask_body(request, pull, True))
    found = question_family.question(asked)
    assert found is not None
    assert {k: str(v) for k, v in found.values.items()} == {
        "zone": "scope",
        "to": "amy",
        "head": HEAD,
        "recheck": "N-2",
    }
    assert question_family.refused(asked) == "zone"
    # without [agents] no zone is written
    assert question_family.zone(marked(asking.ask_body(ask_request(), None, False))) is None
    decided = marked(asking.decided_body("accepted-spec", NOW, "amy", "t", "w", "x", HEAD))
    assert question_family.decided(decided) == question_family.Decided("accepted-spec", NOW, HEAD)
    plan = marked(asking.verdict_body(verdict_request(verdict=Verdict.PLAN, to="amy"), REPO))
    found = question_family.question(plan)
    assert found is not None and {k: str(v) for k, v in found.values.items()} == {"zone": "fix", "to": "amy"}
    withdrawn = marked(f"{decision_label.WITHDRAWN}\nThe ask moved.")
    assert question_family.withdrawn(withdrawn) and not question_family.is_question(withdrawn)


def test_s150_10_independent_rules_are_reported_together() -> None:
    hub = Hub(leak=True)
    with pytest.raises(Refused) as refused:
        asking.verdict(verdict_request(plan="thanks @bob", files=("/abs.py",), serves=("G-99",)), hub, print)
    assert codes(refused) == [Code.BAD_ARGUMENTS, Code.FILES_UNREADABLE, Code.MENTION, Code.LEAK]
    assert hub.writes == []


@dataclass
class RollupGh:
    """Stands in for gh during `decision ask` on PR #2963 with a chosen statusCheckRollup"""

    rollup: Sequence[Mapping[str, object]]
    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        self.calls.append(args)
        if args[:2] == ["api", f"repos/{REPO}/issues/2963"]:
            return 0, json.dumps({"state": "open", "pull_request": {}, "body": "PR body"})
        if args[:2] == ["pr", "view"]:
            return 0, json.dumps({"headRefOid": HEAD, "statusCheckRollup": list(self.rollup)})
        if args[:2] == ["api", "--paginate"] and args[2].endswith("/comments"):
            return 0, ""
        if args[:2] == ["api", f"repos/{REPO}"] and ".visibility" in args:
            return 0, "public\n"
        return 0, "{}"


def _ask_pr(root: Path, host: Host, fake: RollupGh) -> int:
    return main(
        [
            "--repo",
            str(root),
            "decision",
            "ask",
            "2963",
            "--to",
            "amy",
            "--zone",
            "scope",
            "--question",
            "should the parser keep the old flag?",
            "--option",
            "Keep it: nothing breaks",
            "--option",
            "Drop it: one flag less",
            "--dry-run",
        ],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=lambda argv, env: fake(argv, env)[0],
        gh_feed=lambda argv, env, fed: fake(argv, env)[0],
        gh_capture=fake,
        stdin=io.StringIO(""),
    )


def test_2968_superseded_cancelled_run_on_head_does_not_fail_checks(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only the newest run of each check name counts on a PR head (#2968)."""
    root = checkout(tmp_path, HOST_CONFIG)
    rollup = [
        # Earlier run cancelled by concurrency
        *[
            {
                "__typename": "CheckRun",
                "workflowName": "CI",
                "name": job,
                "status": "COMPLETED",
                "conclusion": "CANCELLED",
                "startedAt": "2026-12-15T10:00:00Z",
            }
            for job in ("lint", "typecheck", "unit", "docs")
        ],
        # Newer run on the same head, all four jobs green
        *[
            {
                "__typename": "CheckRun",
                "workflowName": "CI",
                "name": job,
                "status": "COMPLETED",
                "conclusion": "SUCCESS",
                "startedAt": "2026-12-15T10:05:00Z",
            }
            for job in ("lint", "typecheck", "unit", "docs")
        ],
    ]
    assert _ask_pr(root, host, RollupGh(rollup)) == 0
    assert f"CI on {HEAD[:7]}: 4 checks green" in capsys.readouterr().out.splitlines()


def test_2968_newest_cancelled_run_still_refuses_checks_failed(tmp_path: Path, host: Host) -> None:
    """When the newest run of a check failed/cancelled, decision ask still refuses (#2968)."""
    root = checkout(tmp_path, HOST_CONFIG)
    rollup = [
        {
            "__typename": "CheckRun",
            "workflowName": "CI",
            "name": "unit",
            "status": "COMPLETED",
            "conclusion": "SUCCESS",
            "startedAt": "2026-12-15T10:00:00Z",
        },
        {
            "__typename": "CheckRun",
            "workflowName": "CI",
            "name": "unit",
            "status": "COMPLETED",
            "conclusion": "CANCELLED",
            "startedAt": "2026-12-15T10:05:00Z",
        },
    ]
    with pytest.raises(Refused) as refused:
        _ask_pr(root, host, RollupGh(rollup))
    assert codes(refused) == [Code.CHECKS_FAILED]
    assert "1 of 1 checks on its head failed" in refused.value.refusals[0].message
