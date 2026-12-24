# The triage read: what the lift into `domain` and `forge` keeps

Spec 169 slice 7 (#3362) moves the triage read's rules to `domain` (`triage_text`, `closed_rules`,
`triage_context`, `triage_patch`, `triage_rows`) and its reads of GitHub to `forge` (`triage_queries`,
`triage_answers`, `triage_ahead`, `triage_reads`, `triage_facts`). `state/triage.py` keeps the command,
so there is no old test to strike: slice 8 moves it to `commands/` and writes its case list

## Cases

| Case | Held by |
|---|---|
| Each lifted name is the same object under its old name | `tests/test_s169_triage_read.py::test_s169_18_the_rules_are_domains_and_the_reads_forges` |
| A read `forge` refuses raises, and the command prints its line and exits 2 | `tests/test_s169_triage_read.py::test_s169_18_forge_raises_and_the_read_exits_2` |
| The first query's tags are not asked again | `tests/test_s169_triage_read.py::test_s169_18_the_first_querys_tags_are_asked_once` |
| The calls started early are the ones the run asks for | `tests/test_parallel_gh_reads.py::test_2287_triage_pages_older_tags_and_their_compare_ahead`, `tests/test_parallel_gh_reads.py::test_2287_triage_reads_the_direction_history_ahead` |

Before the merge the old and the new code read this repository at the same moment, live. The lines were
the same, and so was the number of `gh` calls: 38 for a full read, 41 with `--open-by-number`, 44 with
`--self-found-since`, 39 for the first `--patch` read and 5 for the next. The `snapshot.json` each
`--patch` read wrote was the same but for its two times. Then both read one recording of GitHub's
answers, whole and in 160 copies with random parts changed (a time, a state, a login, a label, a text
cut or doubled, an item lost): of 20,235 lines only those of the first two changed cases below differ,
and each exit code and error is the same

## Changed cases

An issue an App's `waits-on` comment holds, with no `text-wait` label, reads as it did with the label
(D-149, S-160-23). None of this repository's open issues
reads differently with the `--bot-login`; without it the notes of three name the comment's wait

| Today | New | Test |
|---|---|---|
| `HOLD_UNLINKED` on an issue such a comment holds | `BLOCKED`. The rule and its row in the state table stay for a hold nothing records, and no comment gives one today: a comment that holds an issue is the record of its hold | `tests/test_s169_triage_read.py::test_s169_18_the_apps_waits_on_comment_holds_its_issue_with_and_without_the_label`, `tests/test_s169_triage_read.py::test_s169_18_a_hold_no_pair_records_still_asks_for_its_link`, `tests/test_shipmill_link.py::test_s041_23_an_agents_hold_comment_with_no_link_reads_blocked` |
| `NEEDS_PR` or `NEW` on such an issue in a read without `--bot-login` | `BLOCKED`, or `UNBLOCKED` once the item closed | `tests/test_s169_triage_read.py::test_s169_18_the_apps_waits_on_comment_holds_its_issue_with_and_without_the_label` |
| A project's check issue such a comment holds reads `BLOCKED` on `#5:?` even once #5 closed, since the read never asked its state | `BLOCKED` on `#5:open`, then as its `## Check` says: `VERIFY_DUE`, `CHECK_FAILED` or `WITH_PERSON` | `tests/test_s169_triage_read.py::test_s169_18_the_read_asks_the_state_of_an_item_a_comment_alone_names`, `tests/test_s158_triage_context.py::test_3388_a_project_checks_wait_holds_it_with_and_without_the_label` |
| `SUSPECT_CLOSE` on an issue 9 closed by a commit whose line starts `Fixes #09` | No line: the commit closes it, as the gate reads it | `tests/test_s169_triage_read.py::test_s169_18_a_commit_closes_by_the_line_reading_of_domain_closing` |
| A comment whose `databaseId` the model refuses ends the read (#3108) | Its issue alone reads `UNREAD` | `tests/test_s169_triage_read.py::test_3108_a_comment_whose_id_is_refused_holds_its_issue_unread` |

Section 7's other rows read this way already: #3388 gave the loop, the project's check and the upstream
report the comment without the label. An issue's facts keep `waits_on` as they were, since the item
store and its writers read the label until 4.2 and 4.3

## Lost fixes

The fixes in `git log` over `state/triage.py` and the script it came from. Those of the rules slice 4
lifted are in [item-rules.md](item-rules.md), those of the repo reads in [repo-reads.md](repo-reads.md);
the command's own (its flags, exit codes and output) go with slice 8

| Fix | Held by |
|---|---|
| #309, an answered question reads `DECIDED` | `tests/test_needs_decision.py::test_309_an_answer_linking_an_open_issue_reads_decided_not_blocked` |
| #332, a confirmed close ends `SUSPECT_CLOSE` | `tests/test_needs_decision.py::test_332_a_confirmed_close_starts_no_session` |
| #350, the forge's relations past 50 are paged | `tests/test_triage_native.py::test_s017_1_blocked_by_past_50_is_paged`, `tests/test_triage_native.py::test_s017_2_sub_issues_past_50_are_paged` |
| #416, a quoted closing keyword links nothing | `tests/test_triage_state.py::test_416_a_quoted_closing_keyword_links_nothing` |
| #425, a build issue outside its feature's milestone reads `OFF_MILESTONE` | `tests/test_triage_off_milestone.py::test_s022_12_a_build_issue_outside_its_parents_milestone_reads_off_milestone` |
| #618, a veto reads `VETOED` | `tests/test_vetoed.py::test_s030_14_a_collaborators_veto_after_the_bots_decided_marker_reads_vetoed` |
| #728, a parent's `## Check` is read before it closes | `tests/test_parent_check.py::test_s042_1_a_parent_with_a_check_whose_children_closed_reads_verify_due` |
| #739, a dependency cycle reads `CYCLE` | `tests/test_cycle_states.py::test_s041_12_an_issue_on_a_cycle_of_the_repos_open_issues_reads_cycle` |
| #984, a leaf with a `## Check` closed by a pull request reads `VERIFY_CLOSED` | `tests/test_parent_check.py::test_965_a_leaf_with_a_check_closed_by_a_pr_or_a_commit_reads_verify_closed` |
| #1304, a refused relay with the label off reads `RELAY_REFUSED` | `tests/test_relayed_answer.py::test_1302_a_question_asked_again_after_a_refused_relay_reads_needs_decision` |
| #1405, an expedite outcome's issues go first | `tests/test_expedite_order.py::test_s070_3_the_outcome_is_the_expedite_opportunity_and_its_sub_issues` |
| #1463, open issues past a page of 20 are all read | `tests/test_triage_state.py::test_1459_open_issues_past_a_page_of_20_are_all_read` |
| #1475, the follow-up calls start on threads and are read in the run's order | `tests/test_triage_state_ahead.py::test_1469_the_full_output_is_the_same_whichever_call_answers_first` |
| #1494, a merged closer is done only once no hold is open | `tests/test_triage_state.py::test_1492_a_merged_closer_leaves_an_issue_with_an_open_child_blocked` |
| #1498, a newer triage comment takes up a closed hold | `tests/test_triage_state.py::test_1493_a_hold_closed_before_the_newest_triage_comment_holds_nothing` |
| #1819, a started project's check waits on its work | `tests/test_triage_state_projects.py::test_s106_29_the_check_is_due_once_the_heads_part_of_prs_merged` |
| #1970, a parked issue returns to triage | `tests/test_parked_due.py::test_s092_11_triaged_7_days_ago_or_more_reads_parked_due_and_6_days_triaged` |
| #1997, a `--patch` read reads the issues that changed | `tests/test_triage_patch.py::test_s103_17_an_updated_issue_reads_it_and_the_issues_whose_links_name_it` |
| #2060, a request whose opportunity closed reads `OPPORTUNITY_CLOSED` | `tests/test_opportunity_closed.py::test_2054_the_newest_trusted_opportunity_verdict_names_the_opportunity` |
| #2164, a head is never held on its own check | `tests/test_triage_state_projects.py::test_s106_29_an_agents_hold_sentence_on_the_heads_check_asks_for_no_link` |
| #2280, a merged spec pull request is no build | `tests/test_triage_state.py::test_2248_a_merged_spec_pr_is_no_build_of_an_issue_with_a_check` |
| #2456, a closed issue labelled `needs-decision` is read | `tests/test_closed_needs_decision.py::test_2455_a_closed_issue_whose_question_waits_reads_needs_decision` |
| #2524, a hold counts only from a trusted author | `tests/test_triage_state.py::test_2478_an_outsider_s_spec_pr_holds_nothing` |
| #2528, one holder rule | `tests/test_one_holder_rule.py::test_2485_the_script_s_line_carries_s094_4_s_holder` |
| #2619, a check-after time is the kept reading's due | `tests/test_triage_patch.py::test_s103_19_an_issue_past_its_due_is_read_again_though_nothing_updated_it` |
| #2715, an opportunity kept open on a condition is noted so | `tests/test_kept_open_until.py::test_2266_triage_state_notes_the_condition_of_a_kept_opportunity` |
| #2682, each candidate has a start record | `tests/test_triage_state.py::test_s130_11_a_veto_window_and_a_veto_are_held_on_the_spec_pull_request` |
| #3090, an issue whose facts are refused reads `UNREAD` | `tests/test_s158_triage_facts.py::test_an_issue_whose_facts_are_refused_is_held_unread` |
| #3104, a refused comment author holds its issue alone | `tests/test_s158_triage_facts.py::test_a_comment_whose_author_is_refused_holds_its_issue_unread` |
| #3162, a refused issue author holds its issue alone | `tests/test_s158_triage_facts.py::test_an_issue_whose_author_is_refused_past_the_gate_holds_it_unread` |
