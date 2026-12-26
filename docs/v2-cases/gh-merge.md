# The merge of `shipmill gh`

Spec 171's slice 24 (S-171-40): `shipmill gh pr merge` as the App runs `ops.merge` over `forge.gh_merge`,
and `src/shipmill/merge_gate.py` is gone. The operation asks `script pr-gate`'s `read` for the verdict in its
own process, where the release ran the command in a child and read its JSON back; the gate's tick still
runs it in a child, by `script_commands.gates_command`, until phase 4.3. The holds (S-030-13, S-030-23,
S-030-24, S-072-6), the queued label (S-056-8) and the body's credit and origin (specs 049, 051, 119)
moved unchanged, each refusal with its code. A merge by the API stays refused by the route before any
token (S-049-10, S-119-9), and a merge as the host runs no gate, as before.

The tests of the merge stand where they stood. The ones that read the child's command line now read the
read's own arguments; the one case a read in this process can't meet, a command that printed something
other than its JSON object, is struck. Each row names the test that holds it.

## Cases

| Case | Held by |
|---|---|
| As the App and under `--product`, a merge in any form but `gh pr merge` is refused before any token, naming it (#3589) | `tests/test_3589_gh_landing.py::test_3589_a_merge_in_any_other_form_is_refused_naming_gh_pr_merge`, `tests/test_3589_gh_landing.py::test_3589_as_the_app_it_is_refused_before_any_token`, `tests/test_product_token.py::test_3589_gh_product_lands_nothing` |
| A direct write to the default branch or a `release/` one is refused; any other branch is written (#3589) | `tests/test_3589_gh_landing.py::test_3589_a_direct_write_to_a_branch_that_takes_merges_is_refused`, `tests/test_3589_gh_landing.py::test_3589_a_moved_ref_is_held_by_its_branch` |
| A write to a pull request's head is refused where that head takes changes only by a merge, after one read as the App (#3589) | `tests/test_3589_gh_landing.py::test_3589_a_protected_head_is_not_written`, `tests/test_3589_gh_landing.py::test_3589_any_other_head_is_written_after_one_read_as_the_app` |
| Naming another default branch is refused (#3589) | `tests/test_3589_gh_landing.py::test_3589_another_default_branch_is_refused` |
| A repository whose merges aren't judged sees no new refusal (#3589) | `tests/test_3589_gh_landing.py::test_3589_a_repo_whose_merges_are_not_held_sees_no_new_refusal` |
| A call that can't be read for certain is refused (#3589) | `tests/test_3589_gh_landing.py::test_3589_what_cant_be_read_for_certain_is_refused` |
| Reads, GraphQL ones too, and other writes reach gh as given (#3589) | `tests/test_3589_gh_landing.py::test_3589_a_read_and_any_other_write_is_not_held`, `tests/test_3589_gh_landing.py::test_3589_as_the_app_every_other_call_reaches_gh_as_given` |
| Every spelling of a merge asks the gate, with the App's token | `tests/test_merge_gate.py::test_s055_1_every_spelling_of_a_merge_runs_the_wheels_pr_gate_with_the_apps_token`, `tests/test_s171_merge.py::test_s171_40_the_merge_asks_pr_gate_in_its_own_process_and_merges_the_head_it_judged` |
| A branch, an auto-merge and a pinned merge ask it too | `tests/test_merge_gate.py::test_s055_1_a_branch_auto_and_a_pinned_merge_run_the_gate_too` |
| Any verdict but READY refuses with the gate's lines | `tests/test_merge_gate.py::test_s055_1_any_verdict_but_ready_exits_2_printing_the_gates_lines` |
| The never zone and the label refuse before the gate | `tests/test_merge_gate.py::test_s055_1_the_never_zone_and_label_holds_refuse_before_the_gate_runs` |
| `gate_command` names a script the wheel ships, struck: the merge builds no command line, and the tick's went with spec 173's slice 15 (#3630) | `tests/test_s171_merge.py::test_s171_40_no_module_of_the_merge_starts_pr_gate_in_a_child`, `tests/test_pr_triage_scripts_in_package.py::test_s148_9_a_child_of_the_package_runs_the_package_module` |
| A merge as the host asks no gate | `tests/test_merge_gate.py::test_s055_1_a_merge_as_the_host_runs_no_gate` |
| An unpinned merge is pinned to the READY head; one pinned there runs as given | `tests/test_merge_gate.py::test_s055_2_an_unpinned_merge_runs_gh_pinned_to_the_ready_head`, `tests/test_merge_gate.py::test_s055_2_a_merge_pinned_to_the_ready_head_runs_as_given` |
| A pin to another head refuses, naming both | `tests/test_merge_gate.py::test_s055_2_a_merge_pinned_to_another_head_exits_2_naming_both`, `tests/test_s171_merge.py::test_s171_40_a_pin_to_another_head_than_the_judged_one_merges_nothing` |
| A READY that names no full head fails closed | `tests/test_merge_gate.py::test_s055_2_a_ready_line_without_a_full_head_fails_closed` |
| A gate that judges nothing, can't run, or breaks fails closed | `tests/test_merge_gate.py::test_s055_3_a_gate_that_exits_2_refuses_the_merge`, `tests/test_merge_gate.py::test_s055_3_a_gate_that_cant_start_refuses_the_merge`, `tests/test_s171_merge.py::test_s171_40_a_gate_that_breaks_fails_closed` |
| No verdict for the pull request refuses | `tests/test_merge_gate.py::test_s055_3_exit_0_without_a_verdict_line_for_the_pr_refuses_the_merge`, `tests/test_pr_gate_json.py::test_s154_4_an_object_with_no_entry_for_the_pull_request_is_gate_no_verdict` |
| A command that printed lines and no object, struck: a read in this process gives its verdicts or a refusal, never text | `tests/test_pr_gate_json.py::test_s154_4_an_object_with_no_entry_for_the_pull_request_is_gate_no_verdict` |
| Without the App's bot login the merge is refused | `tests/test_merge_gate.py::test_s055_3_without_the_apps_bot_login_the_merge_is_refused` |
| The merge API's PUT is refused before any token | `tests/test_merge_gate.py::test_s055_2_a_merge_api_put_with_input_is_refused_before_the_gate`, `tests/test_s171_merge.py::test_s171_40_the_merge_apis_put_is_refused_before_any_token_naming_shipmill_gh_pr_merge` |
| Every refusal of the release keeps its code | `tests/test_s171_merge.py::test_s171_40_every_merge_the_release_refused_is_refused_with_the_same_code`, `tests/test_coded_gh_refusals.py::test_s154_1_each_merge_hold_is_a_code_with_its_rule_source` |
| QUEUED labels the pull request and still refuses; a merge takes the label off | `tests/test_merge_land_queue.py::test_s056_8_a_queued_pr_is_labelled_as_the_app_and_never_merged`, `tests/test_merge_land_queue.py::test_s056_8_a_merge_that_exits_0_removes_the_queued_label_as_the_app` |
| The holds of spec 030 and the method check | `tests/test_app_gh_merge.py::test_s030_13_a_merge_of_a_never_zone_pr_exits_2_without_running_gh`, `tests/test_app_gh_merge.py::test_s030_23_a_merge_of_a_pr_labelled_needs_decision_exits_2_without_running_gh`, `tests/test_app_gh_merge.py::test_s030_24_a_merge_with_a_short_head_sha_exits_2_before_any_token`, `tests/test_merge_method.py::test_s072_6_any_named_method_the_repo_doesnt_allow_exits_2_naming_its_setting` |
| The body's credit, its author and its origin | `tests/test_credit.py::test_s049_8_the_default_body_follows_the_repos_squash_setting`, `tests/test_person_write.py::test_s051_11_a_merge_as_a_person_of_a_pull_request_a_person_opened_names_the_decider_and_the_apps_bot_last`, `tests/test_merge_origin.py::test_s119_7_a_merge_carries_exactly_one_of_each_line_after_any_credit` |
| A stored READY never stands in for the gate's read | `tests/test_s159_verdict_store.py::test_s159_12_the_merge_runs_pr_gate_fresh_with_a_stored_ready_present` |

## Lost fixes

| Fix | Held by |
|---|---|
| #3166, #3258, a fork's approved pull request first: FORK_FIRST, and no queued label | `tests/test_merge_land_queue.py::test_3166_a_fork_first_hold_is_refused_without_the_land_windows_label` |
| #3260, QUEUED that names no land window hold is no verdict | `tests/test_merge_land_queue.py::test_3260_a_queued_that_names_no_window_hold_stops_unlabelled` |
| #2285, the App named on an assisted merge commit whoever opened the pull request | `tests/test_person_write.py::test_s051_11_a_merge_commit_as_a_person_names_the_apps_bot_whoever_opened_it` |
| #2250, the decider named on every assisted merge, the App only when it didn't open it | `tests/test_person_write.py::test_s051_11_a_merge_as_a_person_of_a_pull_request_the_app_opened_names_the_decider_and_not_the_app` |
| #957, `--author-email` dropped from a merge written as a person | `tests/test_person_write.py::test_s051_11_an_author_email_given_is_dropped` |
| #960, a needs-decision pull request and a short head refused | `tests/test_app_gh_merge.py::test_s030_23_a_merge_of_a_pr_labelled_needs_decision_exits_2_without_running_gh`, `tests/test_app_gh_merge.py::test_s030_24_a_short_head_sha_is_refused_as_the_host_too` |
| #2623, the pull request's origin in every merge commit as the App | `tests/test_merge_origin.py::test_s119_7_the_auto_merge_of_a_squash_gets_its_origin` |
| #3550, a stray config key holds no merge the gate reads READY | `tests/test_3550_tolerant_config.py::test_3550_the_merge_names_the_key_and_runs`, `tests/test_3550_tolerant_config.py::test_3550_the_merge_is_refused_for_a_typo_in_a_protective_setting` |
