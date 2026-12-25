"""Spec 150: `shipmill gh` refuses a question, a decided comment and an allowing verdict written by hand,
and names the operation that writes each. The operations' own tests are `test_decision_ask.py`,
`test_decision_decide.py` and `test_triage_verdict.py`"""

import io
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import question_family
from shipmill.agent_marker import marked
from shipmill.app_gh import ComposedPairs
from shipmill.cli import main
from shipmill.operations import Code, Refused

from .conftest import guarded_home
from .test_app import REPO, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, checkout
from .test_app_token import FAKE_GH, MintApi, executable
from .test_shipmill_link import ROOT
from .text_rules import checked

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


def codes(refused: pytest.ExceptionInfo[Refused]) -> list[Code]:
    return [refusal.code for refusal in refused.value.refusals]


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
    route = ComposedPairs(frozenset({"needs-decision", "decided"}))
    for body in (QUESTION, DECIDED, VERDICT):
        checked(["issue", "comment", "5", "--body", body], route, record=True)
    with pytest.raises(Refused):
        checked(["issue", "comment", "5", "--body", QUESTION])
    checked(["issue", "comment", "5", "--body", "Triage: **feature**. A new flag."])


def test_s160_7_a_legacy_question_or_decided_line_by_hand_is_no_record() -> None:
    # the legacy lines are malformed under spec 160's grammar: no reader counts them, so routing
    # them to an operation would guard nothing
    for body in (LEGACY_QUESTION, LEGACY_DECIDED):
        with pytest.raises(Refused) as refused:
            checked(["issue", "comment", "5", "--body", body])
        assert codes(refused) == [Code.MARKER_MALFORMED]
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
    from shipmill import app_gh, cli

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
    for module in (app_gh, cli):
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
    assert all(code.rule is not None for code in added)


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
