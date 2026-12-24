# `script plans`

Moved in spec 169's slice 16 (S-169-27): `check` and `items` are one command, a goal's plan is read by
`domain.items.goal_plan` and the direction by `policy.direction`. `scripts/plans.py`, which kept the
names `state intake` took from it, went with slice 15. The command reads no settings

## Changed

| Text or read | Was | Now | Test |
|---|---|---|---|
| A fence: a line of code between backticks (```` ```x``` ````), or a closing line with text after it | opened a fence; closed one | neither, as CommonMark has it, and as `domain.plan_section` reads every body | `tests/test_s169_goal_plan.py::test_s169_27_headings_and_fences_are_read_as_commonmark` |
| The direction breaks a rule of `product check`: a second id, a missing section | passed | a refusal naming every break | `tests/test_s169_direction.py::test_s169_13_changed_the_looser_readers_pass_what_is_refused` |
| `items`, an author whose association reads NONE and who may write | never asked, so not trusted | asked once an author (D-223) | `tests/test_plans.py::test_s169_27_an_author_with_write_access_is_trusted_whatever_the_association_reads` |
| A number of more than 18 digits in `W-n` or `Follows:` | read, and past 4,300 digits an exception | a broken line, as `domain.grammar.NUMBER` has it | `tests/test_s169_goal_plan.py::test_s169_27_a_number_past_18_digits_is_a_broken_line` |
| A heading of many spaces | read in cubic time | read at once | `tests/test_s169_goal_plan.py::test_s169_27_a_long_heading_is_read_at_once` |
| The missing plan pair's message | names `uvx shipmill==<version> marker render plan` | names `marker render plan`, since `domain` knows no version | `tests/test_plans.py::test_s028_6_check_refuses_naming_the_line_and_rule` |
| The output | `check` printed each break on stderr, `items` a JSON line or a table row each | one JSON object, or labelled text on a terminal | `tests/test_plans.py::test_s028_7_items_lists_each_item_and_its_filed_issue`, `tests/test_plans.py::test_items_text_output` |
| `items` with a sub-issue GitHub answers as null | an exception | passed over | `tests/test_s169_goal_plan.py::test_s169_27_a_sub_issue_the_token_cannot_read_is_passed_over` |

## Cases

| Old test | Held by |
|---|---|
| `tests/test_plans.py::test_s028_6_a_well_formed_plan_passes` | `tests/test_plans.py::test_s028_6_a_well_formed_plan_passes` |
| `tests/test_plans.py::test_s028_6_a_plan_parses_into_its_items` | `tests/test_plans.py::test_s028_6_a_plan_parses_into_its_items` |
| `tests/test_plans.py::test_s028_6_check_refuses_naming_the_line_and_rule` | `tests/test_plans.py::test_s028_6_check_refuses_naming_the_line_and_rule` |
| `tests/test_plans.py::test_check_reads_a_moved_goals_section` | `tests/test_plans.py::test_check_reads_a_moved_goals_section` |
| `tests/test_plans.py::test_check_skips_a_goals_measure_line` | `tests/test_plans.py::test_check_skips_a_goals_measure_line` |
| `tests/test_plans.py::test_check_skips_a_measure_line_in_a_moved_goals_section` | `tests/test_plans.py::test_check_skips_a_measure_line_in_a_moved_goals_section` |
| `tests/test_plans.py::test_s071_11_check_reads_goals_that_carry_serves_lines_as_without_them` | `tests/test_plans.py::test_s071_11_check_reads_goals_that_carry_serves_lines_as_without_them` |
| `tests/test_plans.py::test_check_still_refuses_a_stray_direction_line` | `tests/test_plans.py::test_check_still_refuses_a_stray_direction_line` |
| `tests/test_plans.py::test_check_without_a_direction_stops` | `tests/test_plans.py::test_check_without_a_direction_stops` |
| `tests/test_plans.py::test_s028_7_items_lists_each_item_and_its_filed_issue` | `tests/test_plans.py::test_s028_7_items_lists_each_item_and_its_filed_issue` |
| `tests/test_plans.py::test_s028_7_items_reads_a_marker_only_from_a_trusted_author_of_this_repo` | `tests/test_plans.py::test_s028_7_items_reads_a_marker_only_from_a_trusted_author_of_this_repo` |
| `tests/test_plans.py::test_items_text_output` | `tests/test_plans.py::test_items_text_output` |
| `tests/test_plans.py::test_items_on_a_malformed_plan_stops` | `tests/test_plans.py::test_items_on_a_malformed_plan_stops` |
| `tests/test_plans.py::test_s028_7_items_past_one_page_stops_rather_than_truncating` | `tests/test_plans.py::test_s028_7_items_past_one_page_stops_rather_than_truncating` |
| `tests/test_plans.py::test_items_on_a_missing_issue_or_graphql_errors_stops` | `tests/test_plans.py::test_items_on_a_missing_issue_or_graphql_errors_stops` |
| `tests/test_plans.py::test_items_names_a_plan_as_owner_repo_number` | `tests/test_plans.py::test_items_names_a_plan_as_owner_repo_number` |
| `tests/test_plans.py::test_s097_8_one_follows_line_after_measure_passes` | `tests/test_plans.py::test_s097_8_one_follows_line_after_measure_passes` |
| `tests/test_plans.py::test_s097_8_any_other_follows_line_exits_2_naming_it` | `tests/test_plans.py::test_s097_8_any_other_follows_line_exits_2_naming_it` |
| `tests/test_plans.py::test_s105_9_check_reads_each_goals_kind_from_the_direction` | `tests/test_plans.py::test_s105_9_check_reads_each_goals_kind_from_the_direction` |
| `tests/test_plans.py::test_s106_1_a_met_or_dropped_goal_reads_as_kind_goal` | `tests/test_plans.py::test_s106_1_a_met_or_dropped_goal_reads_as_kind_goal` |
| `tests/test_plans.py::test_s105_9_check_reads_this_repositorys_direction` | `tests/test_plans.py::test_s105_9_check_reads_this_repositorys_direction` |
| `tests/test_plans.py::test_s105_9_check_passes_a_plan_for_each_kind` | `tests/test_plans.py::test_s105_9_check_passes_a_plan_for_each_kind` |
| `tests/test_plans.py::test_s105_9_check_refuses_a_goal_section_line_naming_it` | `tests/test_plans.py::test_s105_9_check_refuses_a_goal_section_line_naming_it` |
| `tests/test_plans.py::test_s105_9_check_stops_on_a_malformed_goal_in_the_direction` | `tests/test_plans.py::test_s105_9_check_stops_on_a_malformed_goal_in_the_direction` |
| `tests/test_s160_plan_markers.py::test_s160_7_plan_carriers_finds_filed_items_by_the_sub_issue_relation` | `tests/test_s160_plan_markers.py::test_s160_7_plan_carriers_finds_filed_items_by_the_sub_issue_relation` |
| `tests/test_s160_plan_markers.py::test_s160_7_an_item_filed_and_not_linked_is_found_then_linked_never_filed_twice` | `tests/test_s160_plan_markers.py::test_s160_7_an_item_filed_and_not_linked_is_found_then_linked_never_filed_twice` |
| `tests/test_s160_plan_markers.py::test_s160_7_the_labelled_read_pages_until_it_reaches_the_plan` | `tests/test_s160_plan_markers.py::test_s160_7_the_labelled_read_pages_until_it_reaches_the_plan` |
| `tests/test_s160_plan_markers.py::test_plans_parse_reads_a_pair_past_leading_blank_lines` | `tests/test_s160_plan_markers.py::test_plans_parse_reads_a_pair_past_leading_blank_lines` |
| `tests/test_s160_plan_markers.py::test_plans_check_refuses_a_pair_whose_work_differs_from_the_work_section` | `tests/test_s160_plan_markers.py::test_plans_check_refuses_a_pair_whose_work_differs_from_the_work_section` |
| `tests/test_plan_skill.py::test_s028_15_the_commands_the_skill_names_exist` | `tests/test_plan_skill.py::test_s028_15_the_commands_the_skill_names_exist` |
| `tests/test_plan_skill.py::test_s028_15_the_plan_template_passes_plans_py_check` | `tests/test_plan_skill.py::test_s028_15_the_plan_template_passes_plans_py_check` |
| `tests/test_plan_skill.py::test_s105_11_the_skill_gives_the_goal_sections_lines_for_each_kind` | `tests/test_plan_skill.py::test_s105_11_the_skill_gives_the_goal_sections_lines_for_each_kind` |
| `tests/test_product_intake_skill_outcome.py::test_s097_11_a_plan_for_a_follows_row_starts_from_what_is_missing` | `tests/test_product_intake_skill_outcome.py::test_s097_11_a_plan_for_a_follows_row_starts_from_what_is_missing` |
| `tests/test_plans_fixtures.py::test_the_plan_body_parses_as_its_goal_revision_and_work_items` | `tests/test_plans_fixtures.py::test_the_plan_body_parses_as_its_goal_revision_and_work_items` |
| `tests/test_s169_direction.py::test_s169_13_changed_the_looser_readers_pass_what_is_refused` | `tests/test_s169_direction.py::test_s169_13_changed_the_looser_readers_pass_what_is_refused` |
| `tests/test_intake_plans_in_package.py::test_s148_6_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_shim` [plans.py] | `tests/test_intake_plans_in_package.py::test_s169_27_plans_py_holds_the_guard_and_the_command_alone` |
| `tests/test_intake_plans_in_package.py::test_s148_6_a_script_loaded_by_its_path_gets_the_package_modules_names_as_the_same_objects` [plans.py] | struck: a script that runs a command holds no name to load (spec 169 section 2) |
| `tests/test_intake_plans_in_package.py::test_s148_6_the_command_calls_the_modules_main_loading_no_file` [plans.py] | `tests/test_intake_plans_in_package.py::test_s169_27_plans_py_holds_the_guard_and_the_command_alone` |

## Lost fixes

| Fix | Held by |
|---|---|
| #749, a goal's `measure:` line read as no goal | `tests/test_plans.py::test_check_skips_a_goals_measure_line`, `tests/test_plans.py::test_check_skips_a_measure_line_in_a_moved_goals_section` |
| #1366, a goal's `serves:` line | `tests/test_plans.py::test_s071_11_check_reads_goals_that_carry_serves_lines_as_without_them` |
| #1710 and #1712, the plan a goal's next plan follows | `tests/test_plans.py::test_s097_8_one_follows_line_after_measure_passes`, `tests/test_plans.py::test_s097_8_any_other_follows_line_exits_2_naming_it` |
| #1731, the Goal section by the goal's kind | `tests/test_plans.py::test_s105_9_check_passes_a_plan_for_each_kind`, `tests/test_plans.py::test_s105_9_check_refuses_a_goal_section_line_naming_it` |
| #1903, a goal recorded as met or dropped | `tests/test_plans.py::test_s106_1_a_met_or_dropped_goal_reads_as_kind_goal` |
| #2117, a transient error of a read run once more | `src/shipmill/forge/goal_plan.py` `ask` runs through `gh_call.run` |
| #2563, label names from the registry | `src/shipmill/forge/goal_plan.py` `FILED_LABEL`, held by the registry's own test |
| #2781 and #2845, the script a guard and a shim, its logic in the package | `tests/test_intake_plans_in_package.py::test_s169_27_plans_py_holds_the_guard_and_the_command_alone` |
| #2988 and #2989, the plan and its items read from their pairs | `tests/test_s160_plan_markers.py::test_s160_7_plan_carriers_finds_filed_items_by_the_sub_issue_relation`, `tests/test_s160_plan_markers.py::test_plans_check_refuses_a_pair_whose_work_differs_from_the_work_section` |
| #3042, a legacy line counts for nothing | `tests/test_plans.py::test_s028_7_items_lists_each_item_and_its_filed_issue` |
| #3299 and #3319, an author trusted by write access | `tests/test_plans.py::test_s169_27_an_author_with_write_access_is_trusted_whatever_the_association_reads` |
