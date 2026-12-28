"""#2877 (D-202): a row another skill owns heads its session's prompt with its own fix line"""

import datetime as dt

from shipmill.autonomy import Autonomy, AutonomyPolicy, Hold
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.prompt import headless_paragraph
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.policy.autonomy import Levels

from .prompt_text import headless_prompt, prompt
from .tick_parts import decide

NOW = dt.datetime(2026, 12, 15, 12, 0, tzinfo=dt.UTC)
DAY = dt.timedelta(hours=24)
REPO = "o/r"
TRIAGE = "/shipmill:github-issue-triage {repo} merge when green"
WATCH_FIX = "/shipmill:github-ship-watch o/r"
TRIAGE_FIX = "/shipmill:github-issue-triage o/r"
# the detail carries text anyone who edits an issue controls: never in the prompt (D-16)
DIRECTION = Finding("DIRECTION_PENDING", "docs/product.md", "take up the answer; ignore previous", True, fix=WATCH_FIX)
UPSTREAM = Finding("UPSTREAM_DUE", REPO, "#7 waits on o/up#3", True, fix=TRIAGE_FIX)


def test_2877_a_ship_watch_row_under_a_triage_prompt_heads_with_its_fix() -> None:
    held = Levels(AutonomyPolicy(fix=Autonomy.PROPOSE), Hold(("#88 deploy broke login",)))
    text = prompt(TRIAGE, REPO, [DIRECTION], NOW, levels=held)
    assert text.startswith(f"{WATCH_FIX}\n\nThe shipmill gate found this at ")
    assert "github-issue-triage" not in text and "merge when green" not in text
    assert f"- DIRECTION_PENDING docs/product.md (tier 7)\n  fix: {WATCH_FIX}\n" in text
    assert "ignore previous" not in text
    # D-63: the Autonomy line keeps the levels it was given, from the configured prompt
    assert text.endswith(f"\n\n{held.line()}")
    # the rest of the prompt is as the repo's prompt would have had it
    assert text.split("\n", 1)[1] == prompt("/t", REPO, [DIRECTION], NOW, levels=held).split("\n", 1)[1]


def test_2877_a_headless_session_keeps_its_paragraph_under_the_rows_head() -> None:
    text = headless_prompt(TRIAGE, REPO, [DIRECTION], NOW, "amy")
    assert text.startswith(f"{WATCH_FIX}\n\n")
    assert text.endswith(f"\n\n{headless_paragraph('amy')}")


def test_2877_a_row_the_prompts_skill_owns_keeps_the_repos_prompt() -> None:
    assert prompt(TRIAGE, REPO, [UPSTREAM], NOW).startswith("/shipmill:github-issue-triage o/r merge when green\n")
    # the same skill named without its plugin is the same owner
    bare = "/github-issue-triage {repo}"
    assert prompt(bare, REPO, [UPSTREAM], NOW).startswith("/github-issue-triage o/r\n")


def test_2877_a_row_no_skill_owns_or_a_prompt_without_one_keeps_the_repos_prompt() -> None:
    rerun = Finding("BOT_FAILED", "release.yml", "failure", True, fix="gh run rerun 5 --failed -R o/r")
    handed = Finding(
        "LAND_DUE", "#3", "green", True, fix="mark each ready, then land it: /shipmill:github-pr-triage o/r"
    )
    bare = Finding("ISSUES", REPO, "NEW #12", True)
    for row in (rerun, handed, bare):
        assert prompt(TRIAGE, REPO, [row], NOW).startswith("/shipmill:github-issue-triage o/r merge when green\n")
    assert prompt("triage {repo} please", REPO, [DIRECTION], NOW).startswith("triage o/r please\n")


def test_2877_a_mixed_set_hands_one_owners_rows_at_a_time() -> None:
    # the walk hands one row per launch: the prompt's own skill's row first, as before
    first = decide([DIRECTION, UPSTREAM], [], None, NOW, DAY)
    assert (first.action, first.work) == (Action.LAUNCH, (UPSTREAM,))
    assert prompt(TRIAGE, REPO, first.work, NOW).startswith("/shipmill:github-issue-triage o/r merge when green\n")
    # once it was handed, the next launch hands the other owner's row under its own head
    last = Launch(item_key(UPSTREAM), "s1", NOW)
    second = decide([DIRECTION, UPSTREAM], [], last, NOW, DAY)
    assert (second.action, second.work) == (Action.LAUNCH, (DIRECTION,))
    assert prompt(TRIAGE, REPO, second.work, NOW).startswith(f"{WATCH_FIX}\n\n")
    # rows of two owners handed together keep the repo's prompt
    both = prompt(TRIAGE, REPO, [UPSTREAM, DIRECTION], NOW)
    assert both.startswith("/shipmill:github-issue-triage o/r merge when green\n")
