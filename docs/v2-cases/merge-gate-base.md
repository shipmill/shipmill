# The merge gate's base, its types and the land window's rule

Spec 171's slice 4 (S-171-12, S-171-13): `domain.gate.merge_verdict`, `domain.gate.verdict_inputs`,
`domain.gate.protected`, `ops.gate_reason`, `forge.gate_gh`, `forge.held_merges`, `policy.merge_base`,
`policy.land_window` and `store.merge_base`. `script pr-gate` moves in slice 8, so its old tests keep
their files and names and run the gate on these modules; this list holds what reads differently, and
the old fixes over the lines that moved

## Changed cases

| Text or state | Before | Now | Test |
|---|---|---|---|
| A `docs/product.md` that `product check` refuses for more than a stray line: a missing section, an id used twice, `## Goals ##` | The gate read the ids it found | Each break stops the gate, named by its file and line, and says the maintainer merges the fix by hand ([text-readers.md](text-readers.md)) | `tests/test_pr_gate.py::test_s171_12_changed_a_direction_product_check_refuses_stops_the_gate`, `tests/test_s169_direction.py::test_s169_13_changed_the_looser_readers_pass_what_is_refused` |
| A `REVIEW.md`'s sections | A splitter of the gate's own, and that of the review commands in `decide classify` | Both read as CommonMark, by `domain.items.plan_section`; what `review.parse` refuses still stops `decide classify` | `tests/test_s171_merge_base.py::test_s171_12_changed_a_review_mds_sections_read_as_commonmark`, `tests/test_s171_merge_base.py::test_s171_12_the_gate_and_decide_classify_read_one_review_md_alike` |
| A `shipmill` run that refuses on stdout while uvx writes on stderr | The gate said uvx's lines | It says the refusal and its fix | `tests/test_s171_merge_base.py::test_s171_12_a_refusal_of_shipmill_is_read_from_stdout_before_stderr` |
| A QUEUED verdict whose refusals name no land window hold (#3260) | The merge refused and added the queued label | `GATE_NO_VERDICT`, no label | `tests/test_merge_land_queue.py::test_3260_a_queued_that_names_no_window_hold_stops_unlabelled` |
| A fork's approved pull request the land window holds (#3260) | It held every other landing | It holds nobody until the window lets it land | `tests/test_pr_gate.py::test_3260_a_fork_the_land_window_holds_holds_nobody` |
| A fork named on the command line beside another pull request (#3260) | Judged twice in one pass | Judged once | `tests/test_pr_gate.py::test_3260_a_fork_named_on_the_command_line_too_is_judged_once` |
| A fork that edits an approved spec, its head not in the checkout (#3260) | The fix was `git fetch origin`, which never brings a fork's head | The fix fetches `refs/pull/<n>/head` | `tests/test_pr_gate.py::test_3260_a_fork_editing_an_approved_spec_names_the_fetch_that_has_its_head` |
| A fork judged beside a named pull request, then as named (#3260) | Its kept verdict could miss what the first judgment read | The first judgment's reads go to the fork's own inputs | `tests/test_s159_verdict_store.py::test_3260_a_fork_judged_beside_another_keeps_the_inputs_it_keeps_alone` |

## Lost fixes

| Fix | Held by |
|---|---|
| #407, the plan and the protected areas read at the default branch, never from the pull request | `tests/test_s171_merge_base.py::test_s171_12_the_gate_reads_the_config_at_the_merge_base_through_one_policy_call` |
| #962, a check counted twice across its runs | `tests/test_pr_gate.py::test_a_newer_run_in_flight_keeps_the_check_pending` |
| #1014, a pending check that says nothing of its runs | `tests/test_pr_gate.py::test_a_pending_checks_line_says_queued_or_running_since_its_start` |
| #1120, the land window read | `tests/test_land_window.py::test_s171_13_the_window_is_read_from_policy_domain_and_forge` |
| #1363, `[autonomy] revert` read for the App's revert | `tests/test_s171_merge_base.py::test_s171_12_a_setting_the_gate_takes_that_is_malformed_stops_it` |
| #1485, a failed dispatched release run counted as a red base | `tests/test_pr_gate.py::test_2198_the_environments_deploy_workflows_join_the_lanes_release_workflows` |
| #1501, the environments and the incident label | `tests/test_s171_merge_base.py::test_s171_12_the_gate_reads_the_config_at_the_merge_base_through_one_policy_call` |
| #1559, the fragments folder of the base's config | `tests/test_allowed_files.py::test_s085_3_a_fragments_value_that_names_no_folder_covers_nothing` |
| #2198, a failed dispatched deploy run counted as a red base | `tests/test_pr_gate.py::test_2198_a_malformed_environments_table_stops_the_gate` |
| #2516, the gate run in its caller's process | `tests/test_pr_gate.py::test_2513_the_gate_in_process_reads_as_the_script_run_as_a_process` |
| #2844, a held label compared with its case | `tests/test_pr_gate.py::test_3260_a_fork_the_land_window_holds_holds_nobody` |
| #3009, the inputs a kept verdict's key names | `tests/test_s159_verdict_store.py::test_3260_a_fork_judged_beside_another_keeps_the_inputs_it_keeps_alone` |

Struck: Python 3.10's own readers of the lanes and the environments, with their tests. The package runs
on 3.14 and later, so they never ran
