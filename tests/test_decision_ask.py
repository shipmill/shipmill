"""`decision ask` (specs 150 and 171 slice 16): a question composed from its parts, posted once with its
label or filed as an issue, and what refuses it before any write"""

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.items.head_hub import HeadChecks, PullHead
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import BODY_LIMIT, marked
from shipmill.ops.decision_ask import CLOSING, Ask, RelayRefused, ask_body

from . import questions
from . import test_pr_gate as pr_gate
from .write_world import BOT, CONFIG, REPO, Answered, World, comment

HEAD = "a" * 40
POST = f"POST repos/{REPO}/issues/7/comments"
LABEL = "EDIT issue 7"
CHECKS = f"pr view 7 -R {REPO} --json headRefOid,statusCheckRollup"
UPDATED = f"pr view 7 -R {REPO} --json updatedAt"
PULL_CI = {".github/workflows/ci.yml": "name: ci\non:\n  pull_request:\njobs: {}\n"}
PUSH_CI = {".github/workflows/ci.yml": "name: ci\non:\n  push:\njobs: {}\n"}
KEEP, DROP = "Keep it: nothing breaks", "Drop it: one flag less"
AGENTLESS = CONFIG[: CONFIG.index("[agents]")]
URL = f"https://github.com/{REPO}/issues/7#issuecomment-"


def argv(
    *more: str,
    item: str | None = "7",
    zone: str | None = "scope",
    options: Sequence[str] = (KEEP, DROP),
    to: str = "amy",
    question: str | None = "should the parser keep the old flag?",
) -> tuple[str, ...]:
    asked = [*([item] if item else []), "--to", to, *(w for option in options for w in ("--option", option))]
    asked += [*(["--question", question] if question is not None else []), *(["--zone", zone] if zone else [])]
    return ("decision", "ask", *asked, *more)


def run_of(name: str, end: str | None = "SUCCESS", at: str = "10:00") -> dict[str, Any]:
    """A check run as `gh pr view` gives it, one still running when end is None"""
    return {
        "__typename": "CheckRun",
        "name": name,
        "workflowName": "ci",
        "status": "IN_PROGRESS" if end is None else "COMPLETED",
        "conclusion": end or "",
        "startedAt": f"2026-12-20T{at}:00Z",
    }


def status(name: str, state: str) -> dict[str, Any]:
    return {"__typename": "StatusContext", "context": name, "state": state, "startedAt": "2026-12-20T10:00:00Z"}


def pull(tmp_path: Path, *checks: Mapping[str, Any], sha: str = HEAD, **kw: Any) -> World:
    world = World.at(tmp_path, pull=True, **kw)
    world.replay.state["reads"][CHECKS] = json.dumps({"headRefOid": sha, "statusCheckRollup": list(checks)})
    return world


def refused(done: Answered, world: World) -> list[str]:
    assert done.code == 2 and world.steps == []
    return done.codes


def message(done: Answered) -> str:
    return " ".join(f"{one['message']} {one['fix']}" for one in done.json["refusals"])


# -- the question --------------------------------------------------------------------------------


# proves: S-150-1, S-171-29
def test_s150_1_a_question_is_posted_with_its_label(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.replay.state["labels"].append("needs-decision")
    done = world.run(*argv("--recommended", "2", "--asked-for", "the flag", to="@amy"))
    assert done.json == {
        "ok": True,
        "command": "decision ask",
        "item": f"{REPO}#7",
        "comment": f"{URL}9000000000",
        "dry_run": False,
        "label_removed": False,
        "already": False,
        "lines": [],
        "label_added": True,
        "head": None,
    }
    assert (world.steps, world.labels) == ([POST, LABEL], ["needs-decision"])
    [body] = world.bodies
    assert body.splitlines()[:9] == [
        "Asks @amy to decide in zone scope.",
        "<!-- shipmill:needs-decision zone=scope to=amy -->",
        "@amy Decision needed: should the parser keep the old flag?",
        "Asked for: the flag",
        "",
        "1. Drop it (recommended): one flag less",
        "2. Keep it: nothing breaks",
        "",
        CLOSING,
    ]
    assert question_family.is_question(body) and question_family.zone(body) == "scope"


def test_s150_1_the_answer_command_reads_it_as_the_open_question(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    assert world.run(*argv()).code == 0
    assert world.run("decision", "answer", "7", "1", "--by", "amy").code == 0
    assert world.labels == []


def test_s150_1_a_recheck_a_refused_relay_and_details_are_written(tmp_path: Path) -> None:
    more = tmp_path / "more.md"
    more.write_text("The flag is read twice.\n", encoding="utf-8")
    world = World.at(tmp_path)
    flags = ("--recheck", "G-4", "--relay-refused", "format", "--details-file", str(more))
    assert world.run(*argv(*flags)).code == 0
    [body] = world.bodies
    assert body.splitlines()[:5] == [
        "Asks @amy to decide in zone scope, rechecking G-4.",
        "<!-- shipmill:needs-decision zone=scope to=amy recheck=G-4 -->",
        "Relay refused: format.",
        "<!-- shipmill:relay-refused reason=format -->",
        "Relay not counted: format",
    ]
    assert f"\n\nThe flag is read twice.\n\n{CLOSING}\n" in body
    assert question_family.recheck(body) == "G-4"


def test_s150_1_a_proposed_verdict_stands_for_the_question(tmp_path: Path) -> None:
    file = tmp_path / "verdict.md"
    file.write_text("Proposed verdict: **implement**. The parser drops the flag.\n", encoding="utf-8")
    world = World.at(tmp_path)
    given = argv("--proposal-file", str(file), zone="triage", options=(), question=None)
    assert world.run(*given).code == 0
    lines = world.bodies[0].splitlines()
    assert lines[1:5] == [
        "<!-- shipmill:needs-decision zone=triage to=amy -->",
        "Proposed verdict: **implement**. The parser drops the flag.",
        "",
        "@amy Reply `apply` to apply this verdict as written, or reply with your own.",
    ]
    file.write_text("I would build it\n", encoding="utf-8")
    other = World.at(tmp_path / "other")
    assert refused(other.run(*given), other) == ["BAD_ARGUMENTS"]
    assert refused(other.run(*given, "--question", "which?"), other) == ["BAD_ARGUMENTS"]


def test_s160_8_the_pair_reads_back_as_the_keys_given() -> None:
    given = Ask(to="amy", number=7, question="q", options=("a", "b"), zone="scope", recheck="N-2")
    found = question_family.question(marked(ask_body(given, PullHead(HEAD, HeadChecks(passed=3)))))
    assert found is not None
    assert {key: str(value) for key, value in found.values.items()} == {
        "zone": "scope",
        "to": "amy",
        "head": HEAD,
        "recheck": "N-2",
    }
    assert question_family.zone(marked(ask_body(given, zoned=False))) is None


# proves: S-150-4
def test_s150_4_a_new_issue_holds_the_question_and_its_labels(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.replay.state["labels"].append("tooling")
    given = argv("--new", "Turn on the upgrade?", "--label", "tooling", item=None)
    shown = world.run(*given, "--dry-run").json
    assert (shown["item"], shown["comment"], shown["dry_run"], world.steps) == (None, None, True, [])
    done = world.run(*given).json
    assert (done["item"], done["comment"]) == (f"{REPO}#8", f"https://github.com/{REPO}/issues/8")
    assert world.steps == ["LABEL needs-decision", f"POST repos/{REPO}/issues"]
    filed = world.replay.state["items"]["8"]["issue"]
    assert filed["title"] == "Turn on the upgrade?" and filed["body"].startswith(shown["lines"][0].rstrip())
    assert [label["name"] for label in filed["labels"]] == ["needs-decision", "tooling"]


def test_s150_4_a_label_the_repo_lacks_files_nothing(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    done = world.run(*argv("--new", "Turn it on?", "--label", "no-such", item=None))
    assert refused(done, world) == ["BAD_ARGUMENTS"] and "no-such" in message(done)


# -- a second run, and a question that waits (S-171-30, #3225) -------------------------------------


# proves: S-150-5, S-171-3
def test_s171_3_a_run_whose_label_failed_is_finished_by_the_same_command(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.replay.state["labels"].append("needs-decision")
    world.fail(1)
    done = world.run(*argv())
    assert (done.code, done.codes, done.json["written"]) == (2, ["FAILED"], [f"{URL}9000000000"])
    again = world.run(*argv()).json
    assert (again["already"], again["label_added"], again["comment"]) == (True, True, f"{URL}9000000000")
    assert (world.steps, world.labels, len(world.bodies)) == ([POST, LABEL, LABEL], ["needs-decision"], 1)
    third = world.run(*argv()).json
    assert (third["already"], third["label_added"], len(world.steps)) == (True, False, 3)


# proves: S-158-23
def test_s158_23_the_cached_item_follows_each_write_and_no_dry_run(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.replay.state["labels"].append("needs-decision")
    world.seed()
    before = world.row()
    assert world.run(*argv("--dry-run")).code == 0 and world.row() == before
    world.fail(1)
    assert world.run(*argv()).code == 2
    after = world.row()
    assert after is None or after != before


# proves: S-158-33
def test_s158_33_the_cached_item_shows_a_write_with_no_read_after_it(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.replay.state["labels"].append("needs-decision")
    world.seed()
    assert world.run(*argv()).code == 0
    row = world.row()
    assert row is not None and "needs-decision" in row.labels
    calls = world.replay.state["calls"]
    assert [c[:2] for c in calls[-2:]] == [["api", f"repos/{REPO}/issues/7/comments"], ["issue", "edit"]]


OPEN = comment(101, BOT, questions.question("which way?", ("Take it", "Keep it"), to="amy", zone="scope"))


# proves: S-171-30
@pytest.mark.parametrize("flags", [(), ("--relay-refused", "format"), ("--dry-run",)], ids=["plain", "relay", "dry"])
def test_3225_s171_30_a_question_still_open_is_not_asked_over(tmp_path: Path, flags: tuple[str, ...]) -> None:
    world = World.at(tmp_path, labels=("needs-decision",), comments=(OPEN,))
    done = world.run(*argv(*flags))
    assert refused(done, world) == ["OPEN_QUESTION"]
    assert done.json["refusals"][0]["rule"] == "S-171-30" and f"{URL}101" in message(done)
    assert "decision answer 7" in message(done)


def taken_back(done: Answered) -> str:
    """The comment the refusal prints, which takes the open question back"""
    return str(done.json["refusals"][0]["fix"]).split("again:\n\n", 1)[1]


def test_s171_30_the_refusal_prints_the_comment_that_takes_the_question_back(tmp_path: Path) -> None:
    world = World.at(tmp_path, comments=(OPEN,))
    done = world.run(*argv())
    assert question_family.withdrawn(marked(taken_back(done))) and "head" not in message(done)
    world.item["comments"].append(comment(102, BOT, marked(taken_back(done)), "2026-12-20T10:02:00Z"))
    assert world.run(*argv()).code == 0


# proves: S-171-30, S-055-5
def test_s171_30_a_question_is_asked_anew_after_a_push_and_the_merge_gate_counts_its_answer(tmp_path: Path) -> None:
    (tmp_path / "gate").mkdir()
    work = pr_gate.checkout(tmp_path / "gate", {"docs/product.md": pr_gate.DIRECTION, "REVIEW.md": pr_gate.REVIEW})
    old, new = "b" * 40, pr_gate.HEAD_SHA
    ask = argv(to="romamo", question="src/land.py pushes tags.")
    world = pull(tmp_path, run_of("lint"), sha=old, config=CONFIG.replace('"amy"', '"romamo"'))
    assert world.run(*ask).code == 0
    first = world.item["comments"][-1]

    world.replay.state["reads"][CHECKS] = json.dumps({"headRefOid": new, "statusCheckRollup": [run_of("lint")]})
    done = world.run(*ask)
    assert (done.code, done.codes, len(world.bodies)) == (2, ["OPEN_QUESTION"], 1)
    said = message(done)
    assert f"#issuecomment-{first['id']}" in said and old[:7] in said and new[:7] in said

    back = comment(first["id"] + 50, BOT, marked(taken_back(done)), first["created_at"])
    world.item["comments"].append(back)
    asked = world.run(*ask)
    assert (asked.code, asked.json["already"], asked.json["head"]) == (0, False, new), asked.out

    def judged() -> tuple[int, str]:
        """The merge gate on the pull request, which changes a protected file, with these comments"""
        nodes = [
            pr_gate.comment(
                c["body"], c["created_at"], c["user"]["login"].removesuffix("[bot]"), c["author_association"], True
            )
            | {"databaseId": c["id"], "url": c["html_url"]}
            for c in world.item["comments"]
        ]
        ran = pr_gate.protected(tmp_path / "gate", work, pr_gate.headed(files=("src/land.py",)), pr_gate.thread(*nodes))
        return ran.returncode, ran.stdout

    assert judged()[0] == 5
    assert world.run("decision", "answer", "7", "1", "--by", "romamo").code == 0
    assert judged() == (0, pr_gate.MAIN_READY)


@pytest.mark.parametrize(
    "after",
    [
        comment(102, "amy", "what does the flag do?", "2026-12-20T10:02:00Z", "OWNER"),
        comment(102, BOT, questions.withdrawn(), "2026-12-20T10:02:00Z"),
        comment(102, BOT, questions.relay(2, by="amy"), "2026-12-20T10:02:00Z"),
        comment(102, BOT, questions.relay(1, by="nobody"), "2026-12-20T10:02:00Z"),
    ],
    ids=["asked back", "withdrawn", "answered", "a relay not counted"],
)
def test_s171_30_a_question_somebody_took_up_may_be_asked_again(tmp_path: Path, after: dict[str, Any]) -> None:
    world = World.at(tmp_path, comments=(OPEN, after))
    done = world.run(*argv())
    assert (done.code, done.json.get("already"), len(world.bodies)) == (0, False, 3), done.out


@pytest.mark.parametrize("body", ["1", questions.relay(1, by="amy")], ids=["a number", "a relay's marker"])
def test_s171_30_a_passers_by_comment_takes_nothing_up(tmp_path: Path, body: str) -> None:
    world = World.at(tmp_path, comments=(OPEN, comment(102, "mallory", body, "2026-12-20T10:02:00Z")))
    assert refused(world.run(*argv()), world) == ["OPEN_QUESTION"]


# proves: S-150-3
ANSWERED = questions.relay(1, by="amy", question_id="101")


def held(zone: str = "scope", asks: Sequence[str] = ("the flag",), head: str | None = HEAD) -> dict[str, Any]:
    body = questions.question("which way?", ("Take it", "Keep it"), to="amy", zone=zone, asked_for=asks, head=head)
    return comment(101, BOT, body)


@pytest.mark.parametrize("asks", [(), ("--asked-for", "the flag")], ids=["2734: no ask named", "the same ask"])
def test_2737_a_repeat_of_an_answered_question_is_refused(tmp_path: Path, asks: tuple[str, ...]) -> None:
    world = pull(tmp_path, comments=(held(), comment(102, BOT, ANSWERED, "2026-12-20T10:02:00Z")))
    done = world.run(*argv(*asks))
    assert refused(done, world) == ["ASKED_BEFORE"]
    assert "#issuecomment-101" in message(done) and "script pr-gate 7" in message(done)


@pytest.mark.parametrize(
    ("sha", "given", "relay"),
    [
        ("b" * 40, argv(), ANSWERED),
        (HEAD, argv(zone="security"), ANSWERED),
        (HEAD, argv("--asked-for", "the flag", "--asked-for", "security: x"), ANSWERED),
        (HEAD, argv(), questions.relay(2, by="amy", question_id="101")),
        (HEAD, argv(), questions.withdrawn()),
    ],
    ids=["another head", "another zone", "a new ask", "another option", "withdrawn"],
)
def test_2737_a_question_the_gate_may_still_need_is_posted(
    tmp_path: Path, sha: str, given: tuple[str, ...], relay: str
) -> None:
    world = pull(tmp_path, sha=sha, comments=(held(), comment(102, BOT, relay, "2026-12-20T10:02:00Z")))
    done = world.run(*given)
    assert done.code == 0, done.out


# -- a pull request's head and its checks ----------------------------------------------------------


@pytest.mark.parametrize(
    ("checks", "line"),
    [
        ((), "no checks ran"),
        ((run_of("lint"),), "1 check green"),
        ((run_of("lint"), run_of("types"), status("deploy", "SUCCESS")), "3 checks green"),
        ((run_of("lint"), run_of("e2e", "SKIPPED"), run_of("bench", "NEUTRAL")), "1 check green, 1 skipped, 1 neutral"),
        ((run_of("lint", "CANCELLED", "10:00"), run_of("lint", at="10:05")), "1 check green"),
        ((run_of("lint", "FAILURE", "10:00"), run_of("lint", at="10:05")), "1 check green"),
    ],
    ids=["none", "one", "three", "2815: not all green", "2968: a cancelled run rerun", "2968: a failed run rerun"],
)
def test_s150_2_a_question_names_the_head_and_what_ran_there(
    tmp_path: Path, checks: tuple[dict[str, Any], ...], line: str
) -> None:
    world = pull(tmp_path, *checks)
    done = world.run(*argv())
    assert (done.code, done.json["head"]) == (0, HEAD)
    assert f"\nCI on {HEAD[:7]}: {line}\n" in world.bodies[0]
    assert question_family.head(world.bodies[0]) == HEAD


@pytest.mark.parametrize(
    ("check", "code"),
    [
        (run_of("lint", None), "CHECKS_PENDING"),
        (status("deploy", "PENDING"), "CHECKS_PENDING"),
        (status("deploy", "EXPECTED"), "CHECKS_PENDING"),
        (run_of("lint", "FAILURE"), "CHECKS_FAILED"),
        (run_of("lint", "CANCELLED"), "CHECKS_FAILED"),
        (run_of("lint", "STALE"), "CHECKS_FAILED"),
        (status("deploy", "ERROR"), "CHECKS_FAILED"),
    ],
    ids=["running", "pending", "expected", "failed", "cancelled last", "stale", "error"],
)
def test_1028_checks_running_or_failed_come_before_a_question(tmp_path: Path, check: dict[str, Any], code: str) -> None:
    world = pull(tmp_path, run_of("types"), check)
    done = world.run(*argv())
    assert refused(done, world) == [code]
    assert ("--wait" if code == "CHECKS_PENDING" else "ci-failures.md") in message(done)
    assert "1 of 2 checks" in message(done)


def unstarted(tmp_path: Path, updated: str, files: Mapping[str, str] = PULL_CI, **kw: Any) -> World:
    """A pull request with no check on its head, last changed at this time of 2026-12-24; the run is at 12:00:30"""
    world = pull(tmp_path, files=files, **kw)
    world.replay.state["reads"][UPDATED] = json.dumps({"updatedAt": f"2026-12-24T{updated}Z"})
    return world


def test_3693_a_head_whose_checks_have_not_started_is_not_asked_about(tmp_path: Path) -> None:
    world = unstarted(tmp_path, "12:00:10")
    done = world.run(*argv())
    assert refused(done, world) == ["CHECKS_PENDING"]
    assert "script pr-gate 7 --wait" in message(done) and "after 2026-12-24T12:05:10Z" in message(done)


@pytest.mark.parametrize(
    ("updated", "files"),
    [("12:00:10", {}), ("12:00:10", PUSH_CI), ("11:55:30", PULL_CI)],
    ids=["no workflow", "none on pull requests", "none started in five minutes"],
)
def test_3693_a_pull_request_on_which_no_ci_runs_is_asked_about(
    tmp_path: Path, updated: str, files: Mapping[str, str]
) -> None:
    world = unstarted(tmp_path, updated, files)
    assert world.run(*argv()).code == 0
    assert f"\nCI on {HEAD[:7]}: no checks ran\n" in world.bodies[0]


def test_3693_a_question_already_posted_gets_its_label_whatever_its_comment_changed(tmp_path: Path) -> None:
    world = unstarted(tmp_path, "11:00:00")
    world.replay.state["labels"].append("needs-decision")
    world.fail(1)
    assert world.run(*argv()).code == 2
    world.replay.state["reads"][UPDATED] = json.dumps({"updatedAt": "2026-12-24T12:00:20Z"})
    done = world.run(*argv())
    assert (done.code, world.labels, len(world.bodies)) == (0, ["needs-decision"], 1)


def test_3693_it_is_told_with_every_other_broken_rule(tmp_path: Path) -> None:
    world = unstarted(tmp_path, "12:00:10")
    assert refused(world.run(*argv(options=(KEEP,))), world) == ["BAD_ARGUMENTS", "CHECKS_PENDING"]


def test_s150_2_a_head_that_cant_be_read_is_refused(tmp_path: Path) -> None:
    world = pull(tmp_path, sha="abc1234")
    assert refused(world.run(*argv()), world) == ["FAILED"]


# -- what a question may not say -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "config", "code"),
    [
        (argv(zone=None), CONFIG, "UNKNOWN_ZONE"),
        (argv(zone="nowhere"), CONFIG, "UNKNOWN_ZONE"),
        (argv(), AGENTLESS, "BAD_ARGUMENTS"),
        (argv(options=(KEEP,)), CONFIG, "BAD_ARGUMENTS"),
        (argv(options=(KEEP, "two\nlines")), CONFIG, "BAD_ARGUMENTS"),
        (argv(options=(f"{KEEP} (recommended)", DROP)), CONFIG, "BAD_ARGUMENTS"),
        (argv("--recommended", "3"), CONFIG, "BAD_ARGUMENTS"),
        (argv("--recommended", "0"), CONFIG, "BAD_ARGUMENTS"),
        (argv(question=" "), CONFIG, "BAD_ARGUMENTS"),
        (argv("--asked-for", "3. a numbered line"), CONFIG, "BAD_ARGUMENTS"),
        (argv("--recheck", "D-3"), CONFIG, "BAD_ARGUMENTS"),
        (argv("--new", "A title"), CONFIG, "BAD_ARGUMENTS"),
        (argv("--new", " ", item=None), CONFIG, "BAD_ARGUMENTS"),
        (argv(item=None), CONFIG, "BAD_ARGUMENTS"),
        (argv("--label", "held"), CONFIG, "BAD_ARGUMENTS"),
        (argv(to="amy b"), CONFIG, "BAD_ARGUMENTS"),
        (argv("--asked-for", "thanks @bob"), CONFIG, "MENTION"),
        (argv("--asked-for", "<!-- shipmill:waits-on o/r#1 -->"), CONFIG, "RECORD_MARKER"),
        (argv("--asked-for", "x" * BODY_LIMIT), CONFIG, "TOO_LONG"),
    ],
)
def test_s150_3_each_rule_refuses_before_any_write(
    tmp_path: Path, given: tuple[str, ...], config: str, code: str
) -> None:
    world = World.at(tmp_path, config=config)
    # without [agents] no identity is chosen, and a dry run needs none
    done = world.run(*given, *(("--dry-run",) if config == AGENTLESS else ()))
    assert refused(done, world) == [code], done.out


# proves: S-150-11, S-171-2
def test_s150_3_every_broken_rule_is_told_at_once(tmp_path: Path) -> None:
    world = pull(tmp_path, run_of("lint", "FAILURE"), comments=(OPEN,))
    done = world.run(*argv("--asked-for", "thanks @bob", options=(KEEP,), zone="nowhere"))
    assert refused(done, world) == ["BAD_ARGUMENTS", "UNKNOWN_ZONE", "MENTION", "CHECKS_FAILED", "OPEN_QUESTION"]


def test_s150_11_a_mention_in_a_code_span_passes(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    assert world.run(*argv("--asked-for", "as `@bob` said")).code == 0


def test_s150_11_a_leak_is_refused_naming_no_value(tmp_path: Path) -> None:
    world, secret = World.at(tmp_path), "ghp_" + "a1B2" * 9
    done = world.run(*argv("--asked-for", f"the token {secret}"))
    assert refused(done, world) == ["LEAK"] and secret not in done.out


@pytest.mark.parametrize(
    ("text", "first", "passes"),
    [
        ("Option 2 needs a release", 2, False),
        ("as options 1 and 3 do", 2, False),
        ("see option #2", 2, False),
        ("Option 2 needs a release", 1, True),
        ("dropping it needs a release", 2, True),
        ("the 2 options differ", 2, True),
    ],
)
def test_3309_a_text_that_cites_an_option_by_number_needs_the_order_kept(
    tmp_path: Path, text: str, first: int, passes: bool
) -> None:
    """The recommended option is listed first, so a number in the caller's own text would name another"""
    world = World.at(tmp_path)
    done = world.run(*argv("--asked-for", text, "--recommended", str(first)))
    if passes:
        assert done.code == 0, done.out
        return
    assert refused(done, world) == ["BAD_ARGUMENTS"] and "recommended option first" in message(done)


def test_a_details_file_that_cant_be_read_is_named_by_its_flag(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    done = world.run(*argv("--details-file", str(tmp_path / "none.md")))
    assert refused(done, world) == ["BAD_ARGUMENTS"] and "--details-file" in message(done)


def test_a_relay_not_counted_for_its_zone_names_the_zone() -> None:
    given = Ask(to="amy", number=7, question="q", options=("a", "b"), relay_refused=RelayRefused.ZONE, zone="land")
    assert "\nRelay not counted: zone land needs your own reply\n" in ask_body(given)
