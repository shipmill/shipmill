# The rules' repo reads: what `forge`, `store` and `RuleReads` keep

Spec 169 slice 5 (#3360) gives `domain.RepoReads` its two implementations and derives the triage rules'
repo reads from them. It moves no command, so there is no old test to strike. `items show` reads through
them; the triage read's own run keeps its readers, which make the same `forge` reads, until slice 7

## Cases

| Case | Held by |
|---|---|
| One protocol has the name `RepoReads`, and both readers fit it | `tests/test_s169_repo_reads.py::test_s169_15_one_protocol_has_the_name_and_both_readers_fit_it` |
| `forge` reads each answer live, whatever its `max_age` | `tests/test_s169_repo_reads.py::test_s169_15_forge_reads_each_answer_live` |
| `store` serves an answer within its `max_age`, reads an older one again, takes any age under `AS_IS`, and none at 0 | `tests/test_s169_repo_reads.py::test_s169_15_store_keeps_an_answer_for_the_max_age_asked_for` |
| A refused read keeps nothing | `tests/test_s169_repo_reads.py::test_s169_15_a_read_github_refuses_keeps_nothing` |
| "GitHub can't list every file" is kept as an answer | `tests/test_s169_repo_reads.py::test_s169_15_a_compare_past_githubs_cap_is_kept_as_none` |
| Two Apps' logins are kept apart | `tests/test_s169_repo_reads.py::test_s169_15_each_apps_login_is_kept_apart` |
| The direction is read from the checkout each time | `tests/test_s169_repo_reads.py::test_s169_15_the_direction_is_read_from_the_checkout_each_time` |
| A kept row of another shape is refused | `tests/test_s169_repo_reads.py::test_s169_15_a_kept_answer_of_another_shape_is_refused` |
| The rules' answers are the same with the store and without it | `tests/test_s169_repo_reads.py::test_s169_15_rule_reads_answer_alike_with_the_store_and_without_it` |
| Each read is made once, and only when an issue needs it | `tests/test_s169_repo_reads.py::test_s169_15_rule_reads_ask_each_read_once_and_only_when_needed` |
| A checkout with no direction reads none | `tests/test_s169_repo_reads.py::test_s169_15_a_checkout_without_the_direction_reads_none` |
| A kept pull request leaves the veto window as time passes | `tests/test_s169_repo_reads.py::test_s169_15_a_kept_decided_pull_request_leaves_with_its_window` |
| A refused read ends the command as a rule's refusal does | `tests/test_s169_repo_reads.py::test_s169_15_a_refused_read_is_a_rules_refusal` |

## Changed cases

No issue and no pull request reads differently. Two reads change:

| Change | Held by |
|---|---|
| An answer is kept under the read's name, not its query's text, so the first `items show` after the upgrade reads the repo's answers from GitHub once more; the two logins keep their keys | `tests/test_s158_items_show.py::test_s158_11_the_host_and_app_logins_are_kept_answers` |
| The files past a pull request's first 100 are read when any comment opens a veto window, since `forge` judges no author; the rules still count a trusted comment alone | `tests/test_s169_repo_reads.py::test_s169_15_every_file_is_read_of_a_pull_request_that_opens_a_window`, `tests/test_triage_veto_window.py::test_s067_9_only_a_trusted_accepted_spec_decided_comment_holds` |

Before the merge the rules read this repository's 243 open items on the code before the slice and after
it, from one recording of GitHub's answers: live, on an empty store, on a warm one, 59 and 61 minutes
later with a `max_age` of an hour, and under `--fresh`. The 243 readings and 20 repo reads were the same
in all six, and so were the calls to GitHub: 9 for the readings live, on an empty store and past the
hour, none on a warm one. The live triage read printed the same 237 lines with 42 calls before and after

#3167 changes one reading: a postponed issue's revisit paths are read against the checkout's own tags first,
and against GitHub's compare only when the checkout can't list the files

| Change | Held by |
|---|---|
| Past GitHub's 300 files, a path that did not change reads POSTPONED, and one that did is named | `tests/test_revisit_on.py::test_3167_past_300_files_the_checkouts_tags_say_the_paths_did_not_change`, `tests/test_revisit_on.py::test_3167_past_300_files_a_changed_path_is_still_named` |
| Another repo's checkout, or one without a tag or its files, asks the compare as before | `tests/test_revisit_on.py::test_3167_a_tag_whose_files_the_checkout_lacks_leaves_the_answer_to_the_compare`, `tests/test_revisit_on.py::test_3167_another_repos_checkout_leaves_the_answer_to_the_compare`, `tests/test_revisit_on.py::test_3167_a_tag_the_checkout_lacks_leaves_the_answer_to_the_compare` |
| The checkout's answer is never kept (D-196), and `items show` reads it too | `tests/test_s169_repo_reads.py::test_3167_the_checkouts_answer_comes_first_and_is_never_kept`, `tests/test_s161_items_show.py::test_3167_items_show_reads_the_checkouts_tags_before_the_compare` |

## Lost fixes

The fixes in `git log` over `store/answers.py` and over the reads lifted from `state/triage.py`

| Fix | Held by |
|---|---|
| #1172, a `Revisit on:` line holds a postponed issue until its paths change | `tests/test_revisit_on.py::test_s061_14_a_postpone_whose_paths_did_not_change_waits`, `tests/test_s169_repo_reads.py::test_s169_15_rule_reads_answer_alike_with_the_store_and_without_it` |
| #1198, a notify-approved spec's build issues wait out its veto window | `tests/test_triage_veto_window.py::test_s067_9_a_build_issue_waits_out_the_window_then_reads_as_without_it` |
| #1469 and #2287, the run's follow-up calls start ahead and fail in the run's order | `tests/test_triage_state_ahead.py::test_1469_compares_started_ahead_fail_in_the_order_the_run_reads_them`, `tests/test_parallel_gh_reads.py::test_2287_triage_pages_older_tags_and_their_compare_ahead` |
| #1897, a verdict's goal and non-goal ids are read against today's direction | `tests/test_direction_ids_revisit.py::test_s111_4_a_direction_out_of_shape_exits_2` |
| #2913, the host's and the App's logins are kept answers | `tests/test_s158_items_show.py::test_s158_11_the_host_and_app_logins_are_kept_answers` |
| #2939, a warm `items show` reads no GitHub for the rules | `tests/test_s158_pull_rows.py::test_s158_11_a_warm_items_show_reads_no_github_on_the_production_rules`, `tests/test_s169_repo_reads.py::test_s169_15_rule_reads_answer_alike_with_the_store_and_without_it` |
| #3096, the direction is read in the `--repo` checkout | `tests/test_s161_items_show.py::test_3096_the_rules_read_the_repo_checkouts_direction_at_origin_head_from_another_folder` |
| #3133, the rules' setup is built from typed values | `tests/test_3114_rules_setup.py::test_a_setup_takes_what_the_flags_took` |
