# The watch's tiers 1 to 3: what the lift keeps

Spec 169 slice 18 (#3372) moves the rules of tiers 1 to 3 out of `state/watch.py`: to
`domain/gate/watch_tiers.py` (incidents, a failed operate, the red default branch, the release bot, the work
branches, PyPI), `domain/gate/watch_landing.py` (the land window's queue and the open pull requests),
`domain/gate/watch_expedite.py` and `domain/gate/watch_facts.py`, and their reads to `forge/watch_reads.py`. The three tiers read
the config once, whole, through `policy.load`. It moves no command, so there is no old test to strike

## Changed cases

The rows are the same: for a config `policy.load` accepts, every tier prints what it printed and runs
the same commands in the same order. Before the merge both codes ran on the same inputs:

- 2,500 calls the existing tests make of a lifted function, and 20,000 copies of them with a random part
  broken (a text cut or doubled, a key lost, a value of another type): the same answers and refusals
- 18,000 whole reads of tiers 1 to 3 over made-up repositories, configs and answers of GitHub, git and
  PyPI, about 1 in 18 of them ending in a refusal: the same rows, exit codes, messages and commands
- a live read of this repository, with and without `--trusted-only` and `--bot-login`: the same rows

What changes is which configs are read (S-169-29):

| Case | Before | Now | Test |
|---|---|---|---|
| A key no parser declares, `[agents] notify` and `remind_hours` among them | the tier read past it | refused, exit 2, naming the key and its fix | `tests/test_s169_watch_tiers.py::test_s169_29_a_config_policy_load_refuses_ends_the_read_with_exit_2` |
| A required key missing (`name`, or a releasing config's `[changelog]`), or a bad value in a section the tier doesn't use | read past | refused, exit 2 | `tests/test_s169_watch_tiers.py::test_s169_29_a_config_policy_load_refuses_ends_the_read_with_exit_2` |
| A config that isn't UTF-8 | a traceback | refused, exit 2 | `tests/test_s169_watch_tiers.py::test_s169_29_a_config_that_is_not_utf_8_is_refused` |

Tiers 4 to 7, the sweep and the full report read it the same way since slice 19 (`state_watch.md`)

## Lost fixes

The fixes in `git log` over `state/watch.py` and the script before it that the lifted code carries, each
with the test that holds it. Those of the other tiers and the full report are slice 19's

| Fix | Held by |
|---|---|
| #175, a work branch is stale only when no unfinished run may own it | `tests/test_ship_watch.py::test_a_work_branch_no_run_owns_is_stale`, `tests/test_ship_watch.py::test_an_owner_older_than_the_newest_runs_keeps_its_work_branch` |
| #228, a tag cut before the first PyPI upload is no missing release | `tests/test_ship_watch.py::test_a_tag_cut_before_the_first_pypi_upload_reads_predates_publish` |
| #691, the fix of PRS_OPEN follows `[autonomy] land` | `tests/test_ship_watch.py::test_s011_7_open_prs_carry_a_fix_by_the_land_level` |
| #694, the tags are read at the config's branch, not GitHub's default | `tests/test_ship_watch.py::test_694_the_watch_reads_the_policys_branch_not_githubs_default`, `tests/test_s169_watch_tiers.py::test_s169_29_tier_2_fetches_the_branch_as_set_else_githubs_default` |
| #852, no release bot is asked for under `mode = "off"` | `tests/test_ship_watch.py::test_852_a_missing_release_workflow_still_stops_a_watch_with_releases_on` |
| #853, a person's assigned pull request waits on them | `tests/test_watch_tiers.py::test_853_a_persons_assigned_pull_request_is_no_tier_3_item` |
| #914, the App's own draft goes back to a session, unless something holds it | `tests/test_watch_tiers.py::test_914_an_answered_app_draft_is_a_tier_3_item`, `tests/test_watch_tiers.py::test_914_an_app_draft_waiting_on_its_question_is_held` |
| #2089, the queue's head is due on the watch's own clock | `tests/test_watch_tiers.py::test_s056_9_the_head_is_land_due_on_the_watchs_clock_not_the_windows` |
| #2534, only a trusted author's hold keeps an App draft | `tests/test_watch_tiers.py::test_2534_only_a_trusted_hold_sentence_holds_an_app_draft` |
| #3382, a relayed veto on a pull request reads as a typed one | `tests/test_vetoed.py::test_3382_the_watch_reads_an_open_pull_requests_relayed_veto` |
| #3384, an unread answer on a pull request goes to a session | `tests/test_s158_pull_rows.py::test_3384_an_unread_answer_leaves_the_maintainers_row_for_a_session` |
| #3386, a withdrawn question asks nothing | `tests/test_s158_pull_rows.py::test_3386_a_withdrawn_question_is_gone_for_the_watch` |
| #3417, a ready pull request in the land queue stays with the person who merges it | `tests/test_watch_tiers.py::test_3417_tier_3_hands_no_session_a_ready_pull_request_in_the_queue` |
