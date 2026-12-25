# `shipmill gh pr create`

Slice 25a of spec 171 (S-171-42, S-156-8): the command no longer opens a pull request, and `pr open`,
`spec open` and `revert open` do. `forge.gh_text` reads that a call would open one, and `ops.text_write`
refuses it, so the readers of its body went: `pr_plan.py`, `sent_origin`, and `created_body`,
`created_pull_body`, `other_body`, `person_args`, `origin_args` and `write_command` of `app_gh.py`

## Changed cases

| Text or state | Before | Now | Test |
|---|---|---|---|
| `pr create` or its `gh api` POST, whatever its body | Judged by its plan and its origin lines, as the App alone | `PULL_REQUEST_BY_OPERATION` in every mode, before any token or read | `tests/test_s156_pull_by_operation.py::test_s156_8_opening_a_pull_request_by_hand_is_refused_by_its_command`, `tests/test_s156_pull_by_operation.py::test_s156_8_the_hosts_login_opens_none_by_hand_either` |
| The POST by a repo's numeric id, encoded twice or with dot parts, and the GraphQL `createPullRequest` | Refused in other words, or sent with its body unread | The same code | `tests/test_s156_pull_by_operation.py::test_s156_8_opening_a_pull_request_by_hand_is_refused_by_its_command` |
| No identity chosen, or `identity = "none"` | Refused for that | The same, and first | `tests/test_s156_pull_by_operation.py::test_s156_8_a_checkout_with_no_identity_is_refused_for_that_first` |

## Cases

| Old test | Held by |
|---|---|
| `tests/test_pr_create_plan.py`, a body with no plan, or one whose plan breaks a rule | `tests/test_pr_open.py::test_s156_2_a_missing_line_and_an_unlisted_goal_are_named_in_one_call` |
| `tests/test_pr_create_plan.py`, a body from a file or stdin, a flag that sends another body, and each REST form | struck: the command is refused before its body is read, `tests/test_s156_pull_by_operation.py::test_s156_8_opening_a_pull_request_by_hand_is_refused_by_its_command` |
| `tests/test_pr_create_plan.py`, a spec's body needs no plan | `tests/test_spec_open.py::test_s053_1_one_commit_on_origins_default_branch_a_pull_request_and_the_verdict` |
| `tests/test_pr_create_plan.py`, a repo without a direction | `tests/test_pr_open.py::test_s156_3_without_a_direction_a_plan_is_optional_but_never_partial` |
| `tests/test_pr_create_plan.py`, the default branch with no `origin/HEAD` | `tests/test_pr_open.py::test_s156_4_without_origin_head_the_default_branch_is_asked_of_origin_and_fetched` |
| `tests/test_pr_create_plan.py`, a default branch that can't be resolved, and a direction that can't be read | `tests/test_pr_open.py::test_s156_4_a_default_branch_that_cant_be_resolved_is_failed`, `tests/test_pr_open.py::test_s156_4_an_unreadable_direction_names_product_check` |
| `tests/test_pr_create_plan.py`, every other call is not checked | `tests/test_s156_pull_by_operation.py::test_s156_8_every_other_call_on_pull_requests_still_reaches_gh` |
| `tests/test_pr_origin_lines.py`, lines that don't hold | `tests/test_pr_origin_lines.py::test_s119_1_lines_that_dont_hold_name_each_key` |
| `tests/test_pr_origin_lines.py`, the lines a gate session gets, and another origin or session than its own | `tests/test_pr_open.py::test_s156_5_the_origin_is_the_gates_or_the_one_session_names`, `tests/test_pr_open.py::test_s156_5_a_session_that_names_no_origin_is_refused` |
| `tests/test_decider_token.py` and `tests/test_person_write.py`, a pull request opened as its decider, or as the App with none | `tests/test_pr_open.py::test_s156_14_author_decider_writes_with_the_deciders_token`, `tests/test_pr_open.py::test_s156_14_author_decider_with_no_decider_writes_as_the_app` |
| `tests/test_leaks.py`, a private term in a new pull request | `tests/test_pr_open.py::test_s156_6_a_leak_in_any_field_names_the_field` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1091, a pull request opened with a plan the merge gate refuses | `tests/test_pr_open.py::test_s156_2_a_missing_line_and_an_unlisted_goal_are_named_in_one_call` |
| #2202, a pull request opened with no origin | `tests/test_pr_open.py::test_s156_5_a_session_that_names_no_origin_is_refused` |
| #3214, a byte of `gh issue create`'s output that isn't UTF-8 | `tests/test_s166_forge_spawns.py::test_s158_37_the_tee_writes_ghs_stdout_back_byte_for_byte` |
