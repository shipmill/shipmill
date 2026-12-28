"""Spec 171 section 4: a command that writes, against what the last release wrote on the same
recording. `RUNS` holds each recorded run; `CHANGED` names the runs whose outcome a rule changed"""

import os
import re
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands.decide_classify import Reads
from shipmill.forge.pull_gh import PullGh
from shipmill.forge.record_gh import RecordGh

from .replay import Replay, differences
from .replay_runs import FOLDER, args_of, kept, pushed, replays, world_of
from .script_gh import script_read
from .write_world import BOT, REPO, World, comment, item

HELD = {path.stem: kept(path.stem) for path in FOLDER.glob("*.json")}
NAMES = sorted(name for name, one in HELD.items() if "recording" in one and not {"text", "clock"} & set(one))
CLI = re.compile(r"shipmill==[\w.]+")
# a decided comment's window, which starts when its command runs
WINDOW = re.compile(r"(shipmill:decided zone=\S+ until=|a veto until |with `veto` before )[\d-]+[T ][\d:]+Z?")
CLOCK = re.compile(r"^Updated \d{4}-\d\d-\d\d \d\d:\d\d UTC$", re.MULTILINE)  # a status comment's

# what section 5 changes in every operation's object, and what the result gained: a new field here
# is a change its callers see
LINKING = {"other", "error", "lines"}
GAINED = {
    **{name: {"already", "lines"} for name in NAMES},
    "readings_show": set[str](),
    **dict.fromkeys(("link", "link_refused", "unlink"), LINKING),
}
# the keys a result lost, each always null or false in the release's (S-147-9)
DROPPED = dict.fromkeys(("link", "link_refused", "unlink"), {"comment", "dry_run", "label_removed"})

RULED = "S-171-2: the message says the rule alone, and `fix` what to run"
PARTIAL = "S-171-3: `written` is a list of what landed, and `fix` says a rerun finishes"
UNLABELLED = "S-173-34, D-242: no command writes the label the release wrote beside a wait's record"
CODED = "#3238: the refusal has a code of its own"
NOTE_FIRST = "S-126-8: the note goes before the records, so a failure after it leaves them for a rerun to remove"
NOTED = ("own pair", "one of two", "person's issue", "pull request")
REWORDED = ("turn of an issue", "closed", "on a closed one", "itself", "arguments", "no why")

# the runs that end otherwise than the release's did, by name, each with the rule that says so
CHANGED = {
    **{
        (name, run): why
        for name in ("decision_ask", "decision_decide", "triage_verdict")
        for run, why in (
            ("twice", "S-171-3: the same record again is `already`, where the release posted a second"),
            ("refused", "S-171-2: the advice is in `fix`, and the message names no command's own refusal"),
            ("label fails", "S-171-3: `written` is a list, and `fix` says a rerun finishes"),
            ("retry", "S-171-3: a retry adds the label alone, where the release posted a second record"),
        )
    },
    ("decision_ask", "new issue"): "`item` is the issue filed, where the release wrote `#new`",
    ("decision_ask", "still open"): "S-171-30, #3225: a question still open is not asked over",
    ("decision_ask", "a cancelled run rerun"): "#2968: the newest run of each check alone counts",
    ("decision_ask", "a skipped check"): "#2815: the line counts as green what passed, and names the rest",
    ("decision_ask", "an option cited"): "#3309: no text cites by its number an option the command moves",
    ("decision_decide", "a stage's zone"): "S-171-2: the message names the level and its way",
    ("decision_answer", "twice"): "#3226: the same answer again is `already`, where the release found no open question",
    ("decision_answer", "refused"): "S-171-2: every broken rule, where the release stopped at the first",
    ("decision_answer", "label fails"): "S-171-3: `written` is a list, and `fix` says a rerun finishes",
    ("decision_answer", "retry"): "S-171-3: a retry finishes, where the release found no open question",
    ("pr_open", "twice"): "S-171-3: a rerun finds the pull request, where GitHub refused a second one",
    ("pr_open", "write fails"): "S-171-3: the message says what GitHub answered",
    ("progress", "refused"): "S-171-2: the advice is in `fix`, and the message names no `gh` call",
    ("progress", "write fails"): "S-171-3: the message says what GitHub answered, and `fix` that a rerun finishes",
    ("readings_record", "first again"): "the comment already says it, where the release wrote it once more",
    ("readings_record", "the body"): "an edit is written as the comment was, with no blank line above its last",
    ("readings_record", "another reading"): "an edit is written as the comment was, with no blank line above its last",
    ("readings_record", "the body again"): "the comment already says it, where the release wrote it once more",
    ("readings_record", "edited since"): "`fix` names the command in the form this shipmill runs as",
    ("readings_record", "the write fails"): "`message` says what GitHub answered",
    **{
        (name, "refused"): "S-171-2: every broken rule, a fix in `fix`, and the rule that stands now (#3242)"
        for name in ("decision_note", "decision_veto", "goal__plan_answer", "opportunity_moves", "project_moves")
    },
    **{
        (name, "twice"): "S-171-3, #3226: the same words again are `already`, and nothing is written twice"
        for name in ("decision_note", "decision_veto", "goal__plan_answer", "opportunity_moves", "project_moves")
    },
    **{
        (name, step): "S-171-3: `written` is a list, the message says what GitHub answered, `fix` that a rerun finishes"
        for name, step in (
            ("decision_note", "write fails"),
            ("decision_veto", "write fails"),
            ("goal__plan_answer", "label fails"),
            ("opportunity_moves", "close fails"),
            ("project_moves", "label fails"),
        )
    },
    **{
        (name, "retry"): "S-171-3: a retry makes the step that is left, where the release posted a second relay"
        for name in ("goal__plan_answer", "opportunity_moves", "project_moves")
    },
    ("link", "person's pull request"): RULED,
    ("link", "child of a pull request"): RULED,
    ("link", "itself"): RULED,
    ("link", "text-wait dropped"): UNLABELLED,
    ("link", "label fails"): UNLABELLED,
    ("link_refused", "child"): CODED,
    ("link_refused", "relation alone"): CODED,
    ("link_refused", "goal plan"): CODED,
    **{
        ("link_refused", name): UNLABELLED
        for name in (
            "own issue",
            "person's issue",
            "other repo",
            "label fails",
            "label retry",
            "comment's label fails",
            "comment's label retry",
        )
    },
    **{("unlink", name): NOTE_FIRST for name in NOTED},
    ("unlink", "on a pull request"): RULED,
    ("unlink", "second write fails"): PARTIAL,
    ("unlink", "retry"): "S-171-3: a retry finishes what the failed run left",
    **{("wait", name): RULED for name in REWORDED},
    ("wait", "comment fails"): "S-171-28: the link that landed is in `written`",
    ("wait_refused", "own issue"): UNLABELLED,
    ("wait_refused", "person's issue"): UNLABELLED,
    ("wait_refused", "goal plan"): CODED,
}

# the runs of `review record`, which printed text alone, that say otherwise than the release did
SAID = {
    "pair of another command": "the pair is refused before any read, at its line of the report",
    "malformed pair": "the pair is refused before any read, at its line of the report",
    "write fails": "the message says what GitHub answered",
    "answer lost": "S-171-3: the write may have gone through, and `fix` says a rerun finds it",
    "retry": "S-171-3: the rerun finds the review the lost answer left, where the release posted a second",
}

REWORDED_RULE = "S-171-2: the message says the rule alone, `fix` what to run, and the item is named whole"
FINISHES = "S-171-3: a rerun finishes what the failed run left, where the release refused the branch it had pushed"

# the runs of `spec open` and `spec adopt`, which printed text alone too, by command and name
SPECS = {
    "spec_open": {
        "twice": "S-171-3: a rerun is `already`, where the release refused the branch it had pushed",
        "no issue": REWORDED_RULE,
        "no session": REWORDED_RULE,
        "closed issue": REWORDED_RULE,
        "pull request": REWORDED_RULE,
        "no spec file": REWORDED_RULE,
        "create fails": "S-171-3: the message says what GitHub answered",
        "create retry": FINISHES,
        "verdict fails": "S-171-3: the message says what GitHub answered, and `written` names the pull request",
        "verdict retry": FINISHES,
    },
    "spec_adopt": {
        "a person's pull request": REWORDED_RULE,
        "a person's body": REWORDED_RULE,
        "no line": REWORDED_RULE,
        "closed issue": REWORDED_RULE,
        "no spec": REWORDED_RULE,
        "closed": REWORDED_RULE,
        "write fails": "S-171-3: the message says what GitHub answered",
    },
}


def flat(answer: Mapping[str, Any]) -> dict[str, Any]:
    """A release's object as section 5 has it: flat, under `command`; a refusal names no item"""
    if "operation" not in answer:  # `readings show --json` gave its item and texts alone
        return {"ok": True, "command": "readings show", **answer}
    found = {"ok": answer["ok"], "command": answer["operation"]}
    if answer["ok"]:
        return {**found, "item": answer["item"], **answer["result"]}
    return found | {name: value for name, value in answer.items() if name in ("refusals", "written")}


def unversioned(value: Any) -> Any:
    """value with no version in the CLI's form, which each release writes with its own, nor a time"""
    if isinstance(value, str):
        return WINDOW.sub(r"\1then", CLOCK.sub("Updated", CLI.sub("shipmill", value)))
    if isinstance(value, list):
        return [unversioned(one) for one in value]
    if not isinstance(value, dict):
        return value
    return {name: "then" if name == "until" else unversioned(one) for name, one in value.items()}


# proves: S-171-8, S-017-7, S-017-9, S-041-6, S-041-18, S-041-19, S-147-4, S-147-5, S-147-8, S-147-9, S-147-13
@pytest.mark.parametrize("name", NAMES)
def test_s171_8_a_command_writes_what_the_release_wrote(tmp_path: Path, name: str) -> None:
    held, changed = kept(name), set()
    for run, replay in replays(held):
        world = world_of(held, tmp_path, replay)
        done = world.run(*args_of(run, tmp_path))
        assert replay.state["unknown"] == [], run["name"]
        was = unversioned(flat(run["answer"]))
        for lost in DROPPED.get(name, set()) & set(was):
            assert not was.pop(lost), (run["name"], lost)
        gained = GAINED[name] - set(was) if done.json["ok"] else set()
        assert gained <= set(done.json), run["name"]
        now = {key: value for key, value in done.json.items() if key not in gained}
        same = (
            not differences(unversioned(run["writes"]), unversioned(replay.sent()))
            and done.code == run["code"]
            and unversioned(now) == was
        )
        if not same:
            changed.add((name, run["name"]))
            assert (name, run["name"]) in CHANGED, (run["name"], differences(run["writes"], replay.sent()), now)
    assert changed == {key for key in CHANGED if key[0] == name}  # a named change that is none is stale


# proves: S-171-31, S-171-8
def test_s171_31_review_record_writes_the_bytes_the_release_wrote(tmp_path: Path) -> None:
    held, changed = kept("review_record"), set()
    for at, (run, replay) in enumerate(replays(held)):
        world = world_of(held, tmp_path, replay)
        path = f"{replay.install(tmp_path / str(at))}:{os.environ['PATH']}"
        read = script_read(world.root, Path(shutil.which("gh", path=path) or "gh"))
        world.given["review_record"] = {"reads": lambda root, read=read: Reads(PullGh(read), RecordGh(read), None)}
        done = world.run(*args_of(run, tmp_path), "--text")
        assert replay.state["unknown"] == [], run["name"]
        # `writes`, not `sent()`: a review is sent once, so it must hold no call pair either
        written = [{name: write[name] for name in ("method", "target", "body")} for write in replay.writes]
        said = run["answer"].get("refused") or run["answer"]["lines"][-1]
        same = written == run["writes"] and said in done.out
        assert done.code == run["code"], (run["name"], done.out)
        if not same:
            changed.add(run["name"])
            assert run["name"] in SAID, (run["name"], differences(run["writes"], written), done.out)
        assert written == run["writes"] or run["name"] == "retry"
    assert changed == set(SAID)


# proves: S-171-34, S-171-8, S-156-9
@pytest.mark.parametrize("name", sorted(SPECS))
def test_s171_34_a_spec_command_writes_and_pushes_what_the_release_did(tmp_path: Path, name: str) -> None:
    held, changed = kept(name), set()
    for run, replay in replays(held):
        world = world_of(held, tmp_path, replay)
        done = world.run(*args_of(run, tmp_path), "--text")
        assert replay.state["unknown"] == [], run["name"]
        assert pushed(world.root) == run["pushed"], run["name"]  # the branch, its tree and its subject
        lines = [run["answer"].get("refused")] if run["code"] else run["answer"]["lines"]
        differs = differences(unversioned(run["writes"]), unversioned(replay.sent()))
        if differs or done.code != run["code"] or any(line not in done.out for line in lines):
            changed.add(run["name"])
            assert run["name"] in SPECS[name], (run["name"], differs, done.out)
            assert not differs or run.get("then"), (run["name"], differs)  # a rerun alone writes otherwise
    assert changed == set(SPECS[name])


def world(tmp_path: Path) -> World:
    return World.at(tmp_path, comments=(comment(101, BOT, "a question"),))


def test_s171_8_a_read_the_recording_lacks_stops_the_run_and_is_named(tmp_path: Path) -> None:
    held = world(tmp_path)
    done = held.run("decision", "answer", "8", "1", "--by", "amy")
    assert done.code == 2
    assert f"repos/{REPO}/issues/8" in done.json["refusals"][0]["message"]
    assert held.steps == [] and any(f"repos/{REPO}/issues/8" in key for key in held.replay.state["unknown"])


def test_s171_8_a_write_out_of_order_elsewhere_or_with_another_body_differs() -> None:
    post = {"method": "POST", "target": "a/comments", "body": {"body": "x"}}
    edit = {"method": "EDIT", "target": "issue 7", "body": {"--remove-label": "l"}}
    assert differences([post, edit], [dict(post), dict(edit)]) == []
    assert differences([post, edit], [edit, post])[0] == "write 0: method is 'EDIT', was 'POST'"
    assert differences([post], [{**post, "target": "b"}]) == ["write 0: target is 'b', was 'a/comments'"]
    assert differences([post], [{**post, "body": {"body": "y"}}]) == [
        "write 0: body is {'body': 'y'}, was {'body': 'x'}"
    ]
    assert differences([post, edit], [post]) == ["1 writes, were 2"]


def test_s171_8_a_later_read_answers_as_if_the_write_landed() -> None:
    held = {"7": {"issue": item(("l",)), "comments": []}}
    replay = Replay({"repo": REPO, "viewer": BOT, "items": held, "fail": {"0": {"stderr": "HTTP 502", "landed": True}}})
    route = f"repos/{REPO}/issues/7/comments"
    assert replay.answer(["api", route, "-f", "body=x"])[0] == 1
    assert replay.answer(["api", route, "--jq", ".[].body"]) == (0, "x\n", "")
    assert replay.answer(["issue", "edit", "7", "-R", REPO, "--remove-label", "l"])[0] == 0
    assert replay.answer(["api", f"repos/{REPO}/issues/7", "--jq", ".labels"]) == (0, "[]\n", "")
    assert [write["landed"] for write in replay.writes] == [False, True]
