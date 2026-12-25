# `shipmill gh`

Spec 171's slice 25b (S-171-41, S-171-43, S-171-49), the command's own move: `commands/gh.py` over
`forge.writer`, with `forge.gh_run` (how gh is started), `forge.gh_product` (a product's repos),
`forge.gh_status` and `forge.gh_route`. `src/shipmill/app_gh.py` is gone, and so are `_gh`, `_through_gh`
and the 13 hubs of `cli.py`. What it checks of a text, an edit, a label and a close is on
[the plain writes' page](gh-texts.md), a merge on [its own](gh-merge.md) and a pull request's opening on
[its own](gh-pr-create.md)

What a caller sees is as it was: gh's stdout and stderr byte for byte, its exit code, a refusal as
`shipmill: ...` on stderr with exit 2, and no JSON object, since stdout is gh's. The tests of the last
release run on the new command through `tests/gh_main.py`, their expected values unchanged

## Cases

| Old test | Held by |
|---|---|
| `tests/test_app_gh.py`, the arguments, the token, the exit code and the host's login | `tests/test_app_gh.py::test_s012_2_gh_runs_with_exactly_its_arguments_and_origins_token`, `tests/test_app_gh.py::test_s012_4_without_app_id_gh_runs_as_the_host_with_no_gh_token_and_no_mint`, `tests/test_s171_gh.py::test_s171_41_a_read_prints_ghs_bytes_and_exits_with_its_code` |
| `tests/test_app_gh.py::test_only_repo_may_come_before_gh`, whose refusal had words of its own | `tests/test_app_gh.py::test_only_repo_may_come_before_gh`: still exit 2, in the parser's words |
| `shipmill --repo PATH gh ...` and gh's own `--repo` after `gh` | `tests/test_app_gh.py::test_s171_41_a_repo_flag_after_gh_is_ghs_and_names_no_checkout`, `tests/test_s171_gh.py::test_s171_41_a_word_of_shipmills_own_after_gh_is_ghs` |
| `tests/test_gh_refuses_without_app.py`, a write with no identity chosen, and `--as-host` | `tests/test_gh_refuses_without_app.py::test_s037_1_the_refusal_exits_2_and_never_starts_gh`, `tests/test_gh_refuses_without_app.py::test_s037_9_as_host_allows_one_write_and_the_next_is_refused` |
| `tests/test_product_token.py`, `--product` in the coordinator | `tests/test_product_token.py::test_s038_9_gh_product_runs_gh_with_the_product_token`, `tests/test_product_token.py::test_s038_9_gh_product_refuses_the_commands_that_write_code_or_pull_requests` |
| `tests/test_component_read.py`, `--product` in a component | `tests/test_component_read.py::test_s065_7_gh_product_refuses_every_command_that_writes_before_gh_runs`, `tests/test_component_read.py::test_s065_7_a_read_runs_with_the_read_token` |
| `tests/test_product_config.py`, a component kept to its own repo | `tests/test_product_config.py::test_s065_7_a_components_gh_naming_another_repo_exits_2_naming_d84_before_a_token`, `tests/test_s171_gh.py::test_s171_41_a_component_is_refused_before_gh_runs` |
| `tests/test_3589_gh_landing.py`, every form of a merge, in every mode, before any token | `tests/test_product_token.py::test_3589_gh_product_lands_nothing`; the file's cases are unchanged |
| `tests/test_leaks.py`, the leak check of what a write sends | `tests/test_leaks.py::test_s081_1_binary_stdin_reaches_gh_byte_for_byte`, `tests/test_leaks.py::test_s081_3_a_write_its_repo_cant_be_placed_is_public` |
| `tests/test_app_gh_retry.py`, a read run again and a write that may have gone through | `tests/test_app_gh_retry.py::test_2490_a_read_meeting_one_transient_error_succeeds_on_its_rerun_and_prints_once` |
| `tests/test_v2_routing.py`, a moved command loads no old module | `tests/test_v2_routing.py::test_s171_41_gh_loads_neither_cli_nor_gate_and_its_help_is_ghs` |
| `tests/test_s160_writer_guard.py`, a route composes only kinds no session writes, and each route passes its own kinds | struck: an operation writes through `forge.writer` and passes no text by `shipmill gh`, so there is no route to test |
| `tests/test_s160_status_holds.py`, `tests/test_s160_item_markers.py`, `tests/test_s160_verdict_markers.py` and `tests/test_s150_ask_decide.py`, the same texts passing on their operation's route | struck: the same reason; each file still tests the refusal by hand |
| `tests/test_s165_filed_pair.py::test_s165_2_an_operation_s_own_record_route_writes_no_pair_and_still_refuses_a_hand_one` | struck: the same reason; `tests/test_s165_filed_pair.py::test_s165_2_a_body_file_that_holds_a_filed_pair_is_refused` tests the hand |
| `tests/test_s171_text_rules.py::test_an_operations_own_api_label_write_is_its_to_check` | struck: the same reason |
| `tests/test_s166_forge_call.py::test_s166_26_app_gh_imports_is_read_and_api_endpoint_from_forge` | struck: the module is gone, and `tests/test_v2_imports.py` keeps `forge` from the old ones |
| An issue in a repository or of an owner whose name starts with `pulls`, by `gh api`, refused since #3601 as a pull request's opening | `tests/test_s156_pull_by_operation.py::test_s156_8_every_other_call_on_pull_requests_still_reaches_gh` |
| Under `author = "decider"`, an issue opened by `gh api` goes as the App and says nothing, as before slice 23 | `tests/test_decider_token.py::test_s051_12_every_other_command_runs_with_the_apps_installation_token` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1002, gh missing from the host is a line with its fix, not a traceback | `tests/test_v2_routing.py::test_s171_41_gh_loads_neither_cli_nor_gate_and_its_help_is_ghs` |
| #729, a write in a repo with no App is refused | `tests/test_gh_refuses_without_app.py::test_s037_1_no_config_refuses_a_write_naming_the_repo_and_both_fixes` |
| #592, a component kept to its own repo, a bundled `-R` included | `tests/test_product_config.py::test_s065_7_a_components_gh_with_r_bundled_after_another_flag_exits_2_naming_d84` |
| #593, the coordinator's token over the product's repos | `tests/test_product_token.py::test_s038_6_gh_product_runs_no_gh_with_a_token_broader_than_asked` |
| #1115, a component's read token | `tests/test_component_read.py::test_s065_5_the_session_token_and_its_helpers_stay_one_repos` |
| #1368, #1579, a private term, a secret or a private repo in a write | `tests/test_leaks.py::test_s081_18_a_private_repo_named_in_a_public_write_is_refused`, `tests/test_leaks.py::test_s081_5_an_untracked_env_value_is_refused_by_name_never_by_value` |
| #1380, a write it can't place on a repo is checked as public | `tests/test_leaks.py::test_s081_3_a_write_its_repo_cant_be_placed_is_public` |
| #2071, an expected 404 kept off stderr | `tests/test_leaks.py::test_2067_a_write_naming_paths_prints_no_not_found_line`, `tests/test_leaks.py::test_2067_an_unexpected_failure_still_prints_and_fails_closed` |
| #2662, a transient read run again, a write never | `tests/test_app_gh_retry.py::test_2490_a_write_meeting_a_transient_error_runs_once_and_says_it_may_have_gone_through` |
| #2685, the session's helper and the command say it once | `tests/test_app_gh_retry.py::test_2681_a_write_through_the_session_helper_says_it_may_have_gone_through_once` |
| #1593, #3551, `gh issue comment --status` is `progress` | `tests/test_progress.py::test_s171_24_both_commands_write_one_status_comment`, `tests/test_progress.py::test_s090_4_status_is_refused_with_no_write` |
| #3208, a hand-run write followed in the item cache | `tests/test_writers_follow.py::test_s158_23_no_row_shows_what_an_item_was_before_a_commands_write` |
