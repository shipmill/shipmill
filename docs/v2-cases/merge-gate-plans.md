# The merge gate's plans, allowed files, specs and closing keywords

Spec 171's slice 5 (S-171-14): `domain.items.pull_plan`, `domain.items.allowed_files`,
`domain.items.pull_text`, `domain.gate.spec_text`, `forge.gate_files`, `ops.gate_thread`,
`ops.gate_plan`, `ops.gate_files`, `ops.gate_specs` and `ops.gate_closing`. `script pr-gate` moves in
slice 8, so its old tests keep their files and names and run the gate on these modules; this list
holds what reads differently, and the old fixes over the lines that moved

Before the move the old and the new readers were run on this repository's 5,615 comments, on 731
verdicts with a `Files:` line, on the plans of 600 pull requests and on 3,183 commits. One text reads
differently: a commit that writes `#0`, already in [text-readers.md](text-readers.md)

## Changed cases

| Text or state | Before | Now | Test |
|---|---|---|---|
| A `Files:` path that names a folder without its slash, on the gate (#3335, #2829) | The file is outside, and the line said no more | The file is still outside, and the line names the folder and how to write it | `tests/test_s171_gate_files.py::test_3335_the_hold_says_the_name_is_a_folder_and_how_to_write_it` |
| The same path in `triage verdict --files` (#3203) | Written | Refused before any write, `FILES_UNREADABLE` | `tests/test_s171_gate_files.py::test_3203_s171_14_triage_verdict_refuses_a_folder_without_its_slash` |
| A file outside the allowed files in `--json` (#3317) | `fix` was null | `fix` is the `decision ask` command that names the files | `tests/test_s171_gate_files.py::test_3317_a_held_file_names_the_question_that_lifts_it` |
| A commit that names only another repository's issue | A GraphQL read for this repository's name | No read: the pull request's thread names it | `tests/test_pr_gate.py::test_988_a_commit_naming_no_part_of_or_checked_issue_is_ready` |
| A pull request that adds a spec and closes another open issue (#3318) | READY | REFUSED, `CLOSES_OTHER_ISSUE` | `tests/test_s171_spec_closes.py::test_s053_15_a_spec_pull_request_closing_another_open_issue_is_refused` |
| `Fixes #0` in a commit | Issue 0, which no repo has | Names nothing | `tests/test_s169_closing.py::test_s169_11_changed_zero_names_nothing` |

## Lost fixes

| Fix | Held by |
|---|---|
| #407, an agent's pull request without a plan | `tests/test_pr_gate.py::test_s024_7_an_agents_pr_without_a_plan_is_refused` |
| #630, a pull request of more than 300 files | `tests/test_pr_gate.py::test_630_a_pr_of_more_than_300_files_is_read_through_the_files_api` |
| #896, a spec pull request that names no feature issue | `tests/test_pr_gate.py::test_s053_9_a_spec_pr_naming_no_issue_is_refused_whoever_opened_it` |
| #965, a commit that closes the issue the pull request is part of | `tests/test_pr_gate.py::test_965_a_commit_closing_a_part_of_issue_is_refused` |
| #987, a title that closes an issue once it is the squash commit | `tests/test_pr_gate.py::test_987_a_title_closing_a_part_of_issue_is_refused` |
| #988, a keyword anywhere in a commit's message | `tests/test_pr_gate.py::test_988_a_commit_closing_a_part_of_issue_anywhere_is_refused` |
| #993, a keyword before an issue's URL | `tests/test_pr_gate.py::test_993_a_commit_closing_a_part_of_issue_by_its_url_is_refused` |
| #1311, an approved spec changed past its format | `tests/test_pr_gate.py::test_1311_a_pr_changing_an_approved_spec_past_its_format_needs_a_decision` |
| #1321, a keyword that closes an open pull request, and an alert written as `#N` | `tests/test_pr_gate.py::test_1321_a_keyword_closing_an_open_pull_request_is_refused` |
| #1559, a file outside the issue's allowed files | `tests/test_allowed_files.py::test_s085_4_a_file_outside_the_issues_allowance_holds_the_agents_pr` |
| #1604, an issue's answer from before the pull request opened | `tests/test_allowed_files.py::test_s085_14_an_issue_answer_before_the_pr_opened_lifts_no_files_line` |
| #1767, a plan that serves none of the verdict's goals | `tests/test_serves_matches_verdict.py::test_a_plan_serving_the_quality_bar_is_refused_when_the_verdict_names_a_goal` |
| #1943, the issue the branch names | `tests/test_pr_gate.py::test_1943_a_body_dropping_its_link_keeps_the_branch_issues_allowance` |
| #2134, an answer kept for a file unchanged since | `tests/test_allowed_files.py::test_s085_14_a_commit_added_to_an_allowed_file_keeps_the_answer_on_the_unchanged_one` |
| #2265, the paths an approved spec names | `tests/test_spec_named_files.py::test_s122_7_a_path_the_approved_spec_names_is_allowed` |
| #2708, a `Files:` line the gate can't read | `tests/test_s150_ask_decide.py::test_s150_9_an_implement_verdict_names_files_pr_gate_reads` |
| #3039, the spec an issue builds, never one its prose names | `tests/test_spec_named_files.py::test_s122_7_an_issue_naming_no_spec_allows_nothing_more` |
| #3441, the fix a spec pull request's refusal prints | `tests/test_spec_adopt.py::test_3441_the_gate_prints_adopt_only_where_adopt_can_work` |
