# The intake read: what the lift into `domain` and `forge` keeps

Spec 169 slice 15 (#3370), part 1, moves the intake read's rules to `domain/marks/` (`intake_marks`) and
`domain/items/` (`intake_text`, `intake_answers`, `intake_rows`, `plan_answers`, `plan_rows`, `project_rows`,
`goal_state_rows`), and its reads of GitHub to `forge` (`intake_queries`, `intake_runs`, `intake_reads`, `plan_reads`, `plan_filing`,
`project_reads`, `product_counts`, `goal_reads`). `state/intake.py` keeps the command, so there is no old
test to strike: part 2 moves it to `commands/` and writes its case list

## Cases

| Case | Held by |
|---|---|
| Each lifted name is the same object under its old name | `tests/test_s169_intake_rules.py::test_s169_intake_names_the_moved_rules_and_reads_as_the_same_objects` |
| A rule or a read that refuses raises, and the command prints its line and exits 2 | `tests/test_s169_intake_rules.py::test_s169_a_rule_that_refuses_raises_and_the_command_prints_its_line` |
| A `gh` run that failed prints what `gh` said, with no line of ours | `tests/test_s169_intake_rules.py::test_s169_a_gh_run_that_failed_prints_what_gh_said_alone`, `tests/test_s169_intake_rules.py::test_s169_gh_failing_under_a_plans_filing_read_prints_what_gh_said_alone` |
| A caller that passes the `--marker` prefix, which nothing reads since spec 160, still can | `tests/test_s169_intake_rules.py::test_s169_the_triage_prefix_a_caller_still_passes_changes_nothing` |
| `intake_marks` reads the `project-stopped` and `intake-held` pairs as `release_marks`, which stays until 4.4, does | `tests/test_s169_intake_rules.py::test_s169_intakes_two_kinds_read_as_release_marks_reads_them` |

Before the merge the old and the new code read this repository at the same moment, live, with 15 sets of
flags: the lines, the exit codes and the number of `gh` calls were the same. The four sets that read the
retro's goal report were given one recording of it. Then both read a recording of GitHub's answers in
copies with random parts changed (a time, a state, a login, a label, a text cut or doubled, a call that
failed): in 514 pairs of runs no line of 76,716, no exit code and no error differed. On the areas of spec 170
the same was done again against `main` at 80ec109a8: the 15 sets on the recording and 300 pairs of runs on
20 changed copies of it, with no difference in a line, an exit code or an error

## Changed cases

| Read | Was | Now | Test |
|---|---|---|---|
| A plan accepted in part, or with an item an accepted opportunity carries, and every other item filed | paged this repository's `project` issues for the item on each pass (#2991) | asks for none | `tests/test_intake_plans.py::test_s097_1_a_dropped_item_never_costs_the_filed_but_unlinked_read` |
