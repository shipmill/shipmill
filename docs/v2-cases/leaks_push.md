# `leaks push`

Moved in spec 169's slice 25 (S-169-36); what a push sends is `forge.push`, the check itself `forge.vet`.
Each old test runs on the moved command, or on `outgoing`, under its old name. What a finding or a
refusal prints changed in one way: a secret in the place it names, or in a ref it quotes, reads `…`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_leak_push.py::test_s081_9_a_term_in_an_added_line_is_refused_naming_the_commit_path_and_line` | `tests/test_leak_push.py::test_s081_9_a_term_in_an_added_line_is_refused_naming_the_commit_path_and_line` |
| `tests/test_leak_push.py::test_s081_9_a_term_in_a_path_it_adds_or_renames_to_is_refused` | `tests/test_leak_push.py::test_s081_9_a_term_in_a_path_it_adds_or_renames_to_is_refused` |
| `tests/test_leak_push.py::test_s081_9_a_term_in_a_message_is_refused` | `tests/test_leak_push.py::test_s081_9_a_term_in_a_message_is_refused` |
| `tests/test_leak_push.py::test_s081_9_a_term_in_the_destination_ref_is_refused` | `tests/test_leak_push.py::test_s081_9_a_term_in_the_destination_ref_is_refused` |
| `tests/test_leak_push.py::test_s081_9_a_term_only_in_a_line_the_push_doesnt_add_passes` | `tests/test_leak_push.py::test_s081_9_a_term_only_in_a_line_the_push_doesnt_add_passes` |
| `tests/test_leak_push.py::test_s081_9_a_term_in_a_commit_the_remote_has_passes` | `tests/test_leak_push.py::test_s081_9_a_term_in_a_commit_the_remote_has_passes` |
| `tests/test_leak_push.py::test_s081_9_with_no_refspec_the_current_branch_is_read` | `tests/test_leak_push.py::test_s081_9_with_no_refspec_the_current_branch_is_read` |
| `tests/test_leak_push.py::test_s081_9_every_branch_and_tag_with_their_flags` | `tests/test_leak_push.py::test_s081_9_every_branch_and_tag_with_their_flags` |
| `tests/test_leak_push.py::test_s081_11_the_hooks_arguments_parse` | `tests/test_leak_push.py::test_s081_11_the_hooks_arguments_parse` |
| `tests/test_leak_push.py::test_s081_9_a_refspec_that_only_deletes_sends_nothing` | `tests/test_leak_push.py::test_s081_9_a_refspec_that_only_deletes_sends_nothing` |
| `tests/test_leak_push.py::test_s081_9_a_binary_file_is_left_out` | `tests/test_leak_push.py::test_s081_9_a_binary_file_is_left_out` |
| `tests/test_leak_push.py::test_s081_9_no_gitattributes_line_hides_a_text_files_added_lines` | `tests/test_leak_push.py::test_s081_9_no_gitattributes_line_hides_a_text_files_added_lines` |
| `tests/test_leak_push.py::test_s081_9_the_visibility_is_read_once_and_only_with_a_term` | `tests/test_leak_push.py::test_s081_9_the_visibility_is_read_once_and_only_with_a_term` |
| `tests/test_leak_push.py::test_s081_9_a_remote_off_github_is_public` | `tests/test_leak_push.py::test_s081_9_a_remote_off_github_is_public` |
| `tests/test_leak_push.py::test_s081_9_a_merge_is_read_against_its_first_parent` | `tests/test_leak_push.py::test_s081_9_a_merge_is_read_against_its_first_parent` |
| `tests/test_leak_push.py::test_a_source_that_names_no_commit_is_refused_naming_it_and_claims_no_leak` | `tests/test_leak_push.py::test_a_source_that_names_no_commit_is_refused_naming_it_and_claims_no_leak` |
| `tests/test_leak_push.py::test_a_tag_on_a_tree_or_blob_still_lets_tags_and_mirror_pass` | `tests/test_leak_push.py::test_a_tag_on_a_tree_or_blob_still_lets_tags_and_mirror_pass` |
| `tests/test_leak_push.py::test_every_source_form_that_names_a_commit_is_still_read` | `tests/test_leak_push.py::test_every_source_form_that_names_a_commit_is_still_read` |
| `tests/test_leak_push.py::test_s081_10_a_secret_value_is_refused_in_a_private_repo_though_a_later_commit_removes_it` | `tests/test_leak_push.py::test_s081_10_a_secret_value_is_refused_in_a_private_repo_though_a_later_commit_removes_it` |
| `tests/test_leak_push.py::test_s081_10_a_known_format_is_refused_though_a_later_commit_removes_it` | `tests/test_leak_push.py::test_s081_10_a_known_format_is_refused_though_a_later_commit_removes_it` |
| `tests/test_leak_push.py::test_s081_10_a_term_in_a_private_repo_passes` | `tests/test_leak_push.py::test_s081_10_a_term_in_a_private_repo_passes` |
| `tests/test_leak_push.py::test_s081_10_a_malformed_private_file_refuses_every_push` | `tests/test_leak_push.py::test_s081_10_a_malformed_private_file_refuses_every_push` |
| `tests/test_leak_push.py::test_s081_8_a_high_entropy_line_warns_and_the_push_goes_on` | `tests/test_leak_push.py::test_s081_8_a_high_entropy_line_warns_and_the_push_goes_on` |
| `tests/test_leak_push.py::test_outgoing_reads_each_commit_by_itself` | `tests/test_leak_push.py::test_outgoing_reads_each_commit_by_itself` |
| `tests/test_leak_push.py::test_1931_a_url_push_to_a_configured_remotes_repo_reads_only_what_it_lacks` | `tests/test_leak_push.py::test_1931_a_url_push_to_a_configured_remotes_repo_reads_only_what_it_lacks` |
| `tests/test_leak_push.py::test_1931_a_url_push_to_a_remotes_push_url_reads_only_what_it_lacks` | `tests/test_leak_push.py::test_1931_a_url_push_to_a_remotes_push_url_reads_only_what_it_lacks` |
| `tests/test_leak_push.py::test_1931_a_url_push_reads_every_new_commit_and_a_named_remote_is_unchanged` | `tests/test_leak_push.py::test_1931_a_url_push_reads_every_new_commit_and_a_named_remote_is_unchanged` |
| `tests/test_leak_push.py::test_1931_a_url_no_remote_names_is_read_against_the_destinations_refs` | `tests/test_leak_push.py::test_1931_a_url_no_remote_names_is_read_against_the_destinations_refs` |
| `tests/test_leak_push.py::test_1931_a_url_whose_refs_cant_be_read_refuses_without_its_credentials` | `tests/test_leak_push.py::test_1931_a_url_whose_refs_cant_be_read_refuses_without_its_credentials` |
| `tests/test_leak_push.py::test_1931_a_url_of_another_repo_with_nothing_there_reads_every_commit` | `tests/test_leak_push.py::test_1931_a_url_of_another_repo_with_nothing_there_reads_every_commit` |
| `tests/test_leak_push.py::test_1931_destination_tips_reach_rev_list_as_negated_lines` | `tests/test_leak_push.py::test_1931_destination_tips_reach_rev_list_as_negated_lines` |
| `tests/test_leaks_hook.py::test_a_push_of_a_branch_the_same_command_creates_claims_no_leak` | `tests/test_leaks_hook.py::test_a_push_of_a_branch_the_same_command_creates_claims_no_leak` |
| `tests/test_leaks_hook.py::test_a_push_of_an_existing_ref_with_a_finding_still_says_to_rewrite_it` | `tests/test_leaks_hook.py::test_a_push_of_an_existing_ref_with_a_finding_still_says_to_rewrite_it` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1542, a ref that doesn't exist yet told from a finding | `tests/test_leak_push.py::test_a_source_that_names_no_commit_is_refused_naming_it_and_claims_no_leak`, `tests/test_leaks_hook.py::test_a_push_of_a_branch_the_same_command_creates_claims_no_leak` |
| #1542, a tag on a tree or a blob lets `--tags` and `--mirror` pass | `tests/test_leak_push.py::test_a_tag_on_a_tree_or_blob_still_lets_tags_and_mirror_pass` |
| #1931, a push to a URL reads only what the destination lacks | `tests/test_leak_push.py::test_1931_a_url_push_to_a_configured_remotes_repo_reads_only_what_it_lacks`, `tests/test_leak_push.py::test_1931_destination_tips_reach_rev_list_as_negated_lines` |
| #1931, a URL's credentials aren't repeated | `tests/test_leak_push.py::test_1931_a_url_whose_refs_cant_be_read_refuses_without_its_credentials` |
| #1407, a private file that isn't TOML refused by its line and column, never its text | `tests/test_leaks.py::test_s081_4_a_private_file_that_doesnt_parse_names_where_never_its_text` |
| #1416, its unknown key named by its line, never its text | `tests/test_leaks.py::test_s081_4_an_unknown_key_names_its_line_never_the_key` |
| #1595, a listed private repo's entry named by its place, never its text | `tests/test_leaks.py::test_s081_20_a_malformed_repos_entry_fails_naming_the_file_and_key_never_the_entry` |
| #1673, a uid the password database doesn't resolve refused in one line, never a fall back to `$HOME` | `tests/test_leaks.py::test_s081_16_an_account_the_password_database_does_not_resolve_is_one_line` |
| #1940, a placeholder password in a URL passes | `tests/test_leaks.py::test_s081_6_a_placeholder_url_password_passes` |
| #3352, no test reads the host's own private file | `src/shipmill/commands/leaks_check.py` `Here`, the host a test gives `run` |
