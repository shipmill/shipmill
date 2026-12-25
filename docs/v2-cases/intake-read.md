# The intake read: what the lift into `domain` and `forge` keeps

Spec 169 slice 15 (#3370), part 1, moves the intake read's rules to `domain/marks/` (`intake_marks`) and
`domain/items/` (`intake_text`, `intake_answers`, `intake_rows`, `plan_answers`, `plan_rows`, `project_rows`,
`goal_state_rows`), and its reads of GitHub to `forge` (`intake_queries`, `intake_runs`, `intake_reads`, `plan_reads`, `plan_filing`,
`project_reads`, `product_counts`, `goal_reads`). Part 2 moves the command to
`commands/`: its case list is `state_intake.md`. #3585 deleted `state/intake.py`, whose `past_marker` let a
caller still pass the `--marker` prefix nothing reads since spec 160: no caller passes it, so that case went
with it, and its wrappers' exit 2 is the command's

## Cases

| Case | Held by |
|---|---|
| A rule or a read that refuses raises, and the line it says is `error: <message>` | `tests/test_s169_intake_rules.py::test_s169_a_rule_that_refuses_raises_and_the_command_prints_its_line` |
| A `gh` run that failed says what `gh` said, with no line of ours | `tests/test_s169_intake_rules.py::test_s169_a_gh_run_that_failed_prints_what_gh_said_alone`, `tests/test_s169_intake_rules.py::test_s169_gh_failing_under_a_plans_filing_read_prints_what_gh_said_alone` |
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
