"""S-171-38 and S-171-39: what a plain text write may say and close, over a GitHub held in memory, and
the fixes the slice brings: #3310, #3229 and #3316"""

import json

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Created
from shipmill.domain.items.origin import Origin
from shipmill.domain.items.text_write import Act
from shipmill.domain.marks import verdicts
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.mention import bare_mention
from shipmill.forge.gh_text import text_call
from shipmill.forge.text_hub import TextHub
from shipmill.ops.refusal import Code, Refused
from shipmill.ops.text_write import Sent, text_write

from .text_rules import checked, edit, unread
from .text_runs import IMPLEMENT, QUESTION, WAIT, WONT_FIX, pair
from .write_world import BOT, REPO, comment, item

POSTPONED = f"{pair('verdict', word='postponed')}\n\nTriage: **postponed**. Later."
STEP = json.dumps([f"https://github.com/{REPO}/issues/13", ["role:infra"]])


class GitHub:
    """Item 7 with its comments, answering gh's reads and keeping the words of each write"""

    def __init__(
        self, *said: str | tuple[str, str, str], labels: tuple[str, ...] = (), pull: bool = False, steps: str = ""
    ) -> None:
        """Each comment said is the App's text, or a (login, association, text) of its author's"""
        self.item = item(labels, pull=pull, body=marked("The bug."))
        rows = [(BOT, "NONE", text) if isinstance(text, str) else text for text in said]
        self.said = [
            comment(101 + n, login, marked(text), f"2026-12-20T10:0{n}:00Z", association)
            for n, (login, association, text) in enumerate(rows)
        ]
        self.steps = steps
        self.sent: list[list[str]] = []

    def read(self, *args: str) -> str:
        path = next(word for word in args[1:] if not word.startswith("-"))
        if path.endswith("/sub_issues"):
            return self.steps
        if path.endswith("/comments"):
            fields = ("author_association", "body", "created_at", "id", "updated_at")
            return "".join(
                f"{json.dumps([row['user']['login'], *(str(row[field]) for field in fields)])}\n" for row in self.said
            )
        if "/comments/" in path:
            return json.dumps(next(row for row in self.said if path.endswith(f"/{row['id']}")))
        return json.dumps(self.item)

    def send(self, words: list[str]) -> tuple[int, str]:
        self.sent.append(words)
        return 0, f"https://github.com/{REPO}/issues/8\n"

    def write(self, *args: str, app: bool = False) -> Sent:
        call = text_call(args, REPO, unread)
        assert call is not None and call.write.operated
        hub = TextHub(call, self.read, self.send, lambda _: None, lambda: BOT, app)
        return text_write(hub, call.write, Origin.STEERED).result

    def refuses(self, *args: str, app: bool = False) -> Refused:
        with pytest.raises(Refused) as raised:
            self.write(*args, app=app)
        assert self.sent == []
        return raised.value


# -- the fixes -------------------------------------------------------------------------------------


# proves: S-171-38
@pytest.mark.parametrize("text", ["Which way, again?", f"{QUESTION} Or neither?", QUESTION])
def test_3310_a_question_edited_by_hand_is_refused_naming_decision_ask(text: str) -> None:
    refused = GitHub(QUESTION).refuses(*edit(text, "issues/comments/101"))
    assert refused.refusals[0].code is Code.QUESTION_BY_OPERATION
    assert "decision ask" in (refused.refusals[0].fix or "")


# proves: S-171-38
@pytest.mark.parametrize(
    ("was", "text", "code"),
    [
        (WAIT, "Never mind", Code.WRITER_BY_OPERATION),
        (WONT_FIX, "Not ours", Code.VERDICT_BY_OPERATION),
        (IMPLEMENT, WONT_FIX, Code.VERDICT_BY_OPERATION),
        (pair("item", spec_for="#7"), "The spec", Code.SPEC_FOR_BY_OPERATION),
    ],
    ids=["a wait dropped", "a verdict dropped", "an implement verdict changed", "a spec_for dropped"],
)
def test_3316_an_edit_keeps_the_pairs_its_text_opens_with(was: str, text: str, code: Code) -> None:
    with pytest.raises(Refused) as raised:
        checked(edit(text), was=marked(was))
    assert raised.value.refusals[0].code is code
    assert was.splitlines()[1] in raised.value.refusals[0].message  # the line to keep


# proves: S-171-38
def test_3316_a_persons_text_and_a_pair_quoted_lower_down_hold_no_edit() -> None:
    checked(edit("Never mind"), was=WAIT)  # no agent marker: a person's words
    checked(edit(POSTPONED), was=marked(WONT_FIX))  # a session's own verdict, its word changed
    checked(edit("Shorter"), was=marked(f"It said:\n\n{WONT_FIX}"))


# proves: S-171-39
@pytest.mark.parametrize("verdict", [WONT_FIX, POSTPONED])
@pytest.mark.parametrize("app", [False, True])
@pytest.mark.parametrize(
    "args",
    [
        ("issue", "close", "7"),
        ("issue", "close", "7", "-r", "completed", "-c", "Done"),
        ("api", "-X", "PATCH", f"repos/{REPO}/issues/7", "-f", "state=closed"),
    ],
    ids=["no reason", "completed", "api"],
)
def test_3229_a_refused_issue_closes_as_not_planned_alone(verdict: str, app: bool, args: tuple[str, ...]) -> None:
    refused = GitHub(verdict).refuses(*args, app=app)
    assert refused.refusals[0].code is Code.VERDICT_BY_OPERATION
    assert '--reason "not planned"' in (refused.refusals[0].fix or "")


# proves: S-171-39
def test_3229_the_newest_verdict_decides_and_not_planned_or_a_duplicate_closes() -> None:
    clarify = pair("verdict", word="clarify")
    GitHub(WONT_FIX, clarify).write("issue", "close", "7")
    GitHub(WONT_FIX).write("issue", "close", "7", "-r", "not planned")
    GitHub(WONT_FIX).write("issue", "close", "7", "--duplicate-of", "5")
    GitHub(WONT_FIX, pull=True).write("pr", "close", "7")


VERIFIED = f"{pair('verified')}\n\nBuilt on main: the check held."
COMPLETED = ("issue", "close", "7", "--reason", "completed")


# proves: S-171-39
@pytest.mark.parametrize("app", [False, True])
def test_3751_a_postponed_issue_the_app_verified_after_closes_as_completed(app: bool) -> None:
    held = GitHub(POSTPONED, VERIFIED)
    held.write(*COMPLETED, app=app)
    assert held.sent == [list(COMPLETED)]


# proves: S-171-39
@pytest.mark.parametrize(
    "said",
    [
        (VERIFIED, POSTPONED),
        (POSTPONED, ("amy", "OWNER", VERIFIED)),
        (WONT_FIX, VERIFIED),
    ],
    ids=["verified before the postpone", "verified by a person", "wont-fix verified"],
)
def test_3751_a_verified_comment_lets_only_a_postponed_issue_it_follows_close_as_completed(
    said: tuple[str | tuple[str, str, str], ...],
) -> None:
    refused = GitHub(*said).refuses(*COMPLETED)
    assert refused.refusals[0].code is Code.VERDICT_BY_OPERATION
    assert '--reason "not planned"' in (refused.refusals[0].fix or "")


# proves: S-171-39
def test_3751_a_postponed_refusal_names_the_verified_comment_and_a_wont_fix_one_does_not() -> None:
    postponed = GitHub(POSTPONED).refuses(*COMPLETED).refusals[0].message
    assert "marker render verified" in postponed
    assert "marker render verified" not in GitHub(WONT_FIX).refuses(*COMPLETED).refusals[0].message


# -- the App's own checks --------------------------------------------------------------------------


# proves: S-171-39
def test_1313_a_close_by_api_over_a_persons_step_is_refused_as_the_app() -> None:
    close = ("api", "-X", "PATCH", f"repos/{REPO}/issues/7", "-f", "state=closed", "-f", "state_reason=not_planned")
    with pytest.raises(ShipmillError, match=r"romamo/demo#13 \(role:infra\)"):
        GitHub(steps=STEP).write(*close, app=True)
    GitHub(steps=STEP).write(*close)


ITEM = f"repos/{REPO}/issues/7"
LABELS = f"{ITEM}/labels"


# proves: S-171-39
@pytest.mark.parametrize("method", [(), ("-X", "POST"), ("-X", "PATCH")], ids=["fields alone", "POST", "PATCH"])
def test_3229_a_close_by_api_is_held_whatever_its_method(method: tuple[str, ...]) -> None:
    close = ("api", *method, ITEM, "-f", "state=closed")
    assert GitHub(WONT_FIX).refuses(*close).refusals[0].code is Code.VERDICT_BY_OPERATION
    with pytest.raises(ShipmillError, match=r"romamo/demo#13 \(role:infra\)"):
        GitHub(steps=STEP).write(*close, "-f", "state_reason=not_planned", app=True)


# proves: S-171-38
def test_an_edit_by_post_keeps_what_an_edit_by_patch_keeps() -> None:
    call = text_call(["api", ITEM, "-f", "body=x"], REPO, unread)
    assert call is not None and (call.write.act, call.write.record) == (Act.EDIT, ITEM)


# proves: S-171-39
@pytest.mark.parametrize(
    "args",
    [
        (ITEM, "-F", "state=@file"),
        ("-X", "PATCH", ITEM, "-f", "state=closed", "-F", "state_reason=@file"),
        ("-X", "PATCH", ITEM, "-F", "labels[]=@file"),
        ("-X", "PATCH", ITEM, "-F", "labels[][id]=5"),
        ("-X", "PATCH", f"{ITEM}?state=closed"),
        ("-X", "PATCH", f"{ITEM}?labels%5B%5D=needs-decision"),
        (LABELS, "-F", "labels[]=@file"),
        ("-X", "POST", f"{ITEM}/comments?body=x"),
        ("-X", "PATCH", "repositories/12/issues/7", "-f", "state=closed"),
    ],
)
def test_a_state_a_label_or_a_body_no_one_reads_is_refused(args: tuple[str, ...]) -> None:
    with pytest.raises(ShipmillError, match="is refused: shipmill gh"):
        text_call(["api", *args], REPO, unread)


def test_a_file_value_that_is_only_text_and_a_reads_query_pass() -> None:
    held = GitHub()
    held.write("api", "-X", "PATCH", ITEM, "-f", "title=@amy")
    assert text_call(["api", f"repos/{REPO}/issues?state=closed"], REPO, unread) is None


# proves: S-171-39
@pytest.mark.parametrize(
    ("args", "why"),
    [
        (("api", LABELS, "-f", "labels[]=Needs-Decision"), "carries no needs-decision question"),
        (("api", LABELS, "-f", "labels[][name]=needs-decision"), "carries no needs-decision question"),
        (("api", "-X", "DELETE", f"{LABELS}/needs-decision"), "labelled it by hand"),
        (("api", "-X", "PUT", LABELS, "-f", "labels[]=bug"), "labelled it by hand"),
        (("api", LABELS, "--input", "labels.json"), "can't tell the labels from --input"),
        (("issue", "edit", "7", "--add-label", "Needs-Decision"), "carries no needs-decision question"),
    ],
    ids=["post", "object", "delete", "put", "input", "edit"],
)
def test_2830_the_label_moves_only_with_its_question_however_the_write_is_spelled(
    args: tuple[str, ...], why: str
) -> None:
    held = GitHub(labels=("needs-decision",))
    with pytest.raises(ShipmillError, match=why):
        held.write(*args, app=True)
    assert held.sent == []
    held.write(*args)  # as the host no login tells its questions, so nothing is checked
    assert held.sent == [list(args)]


# proves: S-171-38
@pytest.mark.parametrize("tail", ["?per_page=1", "#x", "/"])
def test_1121_an_endpoint_is_read_up_to_its_query_and_fragment(tail: str) -> None:
    with pytest.raises(Refused) as raised:
        checked(edit(WAIT, f"issues/comments/9{tail}"))
    assert raised.value.refusals[0].code is Code.WAIT_BY_OPERATION


# -- the write -------------------------------------------------------------------------------------


# proves: S-171-39
def test_s171_39_a_flag_no_argument_holds_is_passed_on() -> None:
    held = GitHub()
    held.write("issue", "create", "-t", "T", "--project", "Roadmap", "--body", "Why", "--milestone=v2")
    assert held.sent[0][:7] == ["issue", "create", "-t", "T", "--project", "Roadmap", "--milestone=v2"]


# proves: S-171-39
def test_s171_39_a_create_names_the_issue_gh_printed() -> None:
    held = GitHub()
    call = text_call(["issue", "create", "-t", "T", "-b", "Why"], REPO, unread)
    assert call is not None
    effect = text_write(
        TextHub(call, held.read, held.send, lambda _: None, lambda: BOT, False), call.write, Origin.STEERED
    )
    (made,) = effect.done.wrote
    assert isinstance(made, Created) and made.url == f"https://github.com/{REPO}/issues/8"


# proves: S-171-38
def test_c_6_a_marker_mentions_nobody() -> None:
    assert bare_mention(verdicts.pair(REPO, "clarify") + "\n<!-- @amy -->\n`@bob`") is None
    assert bare_mention(f"{WAIT}\n@amy, look") == "amy"
