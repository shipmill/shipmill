# `leaks check`

Moved in spec 169's slice 25 (S-169-36); the check itself is `forge.vet`, its rules `domain.leaks`. Each
old test runs on the moved command under its old name. What it prints changed in two ways: a secret in
the place a finding or an error names reads `…`, and a malformed `--to` or `--field` isn't quoted

## Cases

| Old test | Held by |
|---|---|
| `tests/test_leaks_check.py::test_s081_13_a_term_in_a_file_for_a_public_repo_exits_2_with_its_findings` | `tests/test_leaks_check.py::test_s081_13_a_term_in_a_file_for_a_public_repo_exits_2_with_its_findings` |
| `tests/test_leaks_check.py::test_s081_13_stdin_is_checked_and_field_names_it` | `tests/test_leaks_check.py::test_s081_13_stdin_is_checked_and_field_names_it` |
| `tests/test_leaks_check.py::test_s081_13_a_token_is_refused_in_any_repo_and_never_printed_whole` | `tests/test_leaks_check.py::test_s081_13_a_token_is_refused_in_any_repo_and_never_printed_whole` |
| `tests/test_leaks_check.py::test_s081_13_a_secret_value_names_its_variable_never_its_value` | `tests/test_leaks_check.py::test_s081_13_a_secret_value_names_its_variable_never_its_value` |
| `tests/test_leaks_check.py::test_s081_13_no_listed_term_is_printed_beyond_the_ones_found` | `tests/test_leaks_check.py::test_s081_13_no_listed_term_is_printed_beyond_the_ones_found` |
| `tests/test_leaks_check.py::test_s081_13_a_clean_text_exits_0_with_its_warnings` | `tests/test_leaks_check.py::test_s081_13_a_clean_text_exits_0_with_its_warnings` |
| `tests/test_leaks_check.py::test_s081_13_a_private_repos_text_is_not_checked_for_terms` | `tests/test_leaks_check.py::test_s081_13_a_private_repos_text_is_not_checked_for_terms` |
| `tests/test_leaks_check.py::test_s081_13_without_to_the_checkouts_origin_is_the_repo` | `tests/test_leaks_check.py::test_s081_13_without_to_the_checkouts_origin_is_the_repo` |
| `tests/test_leaks_check.py::test_s081_13_outside_a_checkout_without_to_the_text_goes_to_no_repo` | `tests/test_leaks_check.py::test_s081_13_outside_a_checkout_without_to_the_text_goes_to_no_repo` |
| `tests/test_leaks_check.py::test_s081_13_a_malformed_to_exits_2_before_anything_is_read` | `tests/test_leaks_check.py::test_s081_13_a_malformed_to_exits_2_before_anything_is_read` |
| `tests/test_leaks_check.py::test_s081_13_a_malformed_field_exits_2` | `tests/test_leaks_check.py::test_s081_13_a_malformed_field_exits_2` |
| `tests/test_leaks_check.py::test_s081_13_a_file_that_cant_be_read_exits_2_naming_it` | `tests/test_leaks_check.py::test_s081_13_a_file_that_cant_be_read_exits_2_naming_it` |
| `tests/test_leaks_check.py::test_s081_13_a_malformed_private_file_exits_2` | `tests/test_leaks_check.py::test_s081_13_a_malformed_private_file_exits_2` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1407, a private file that isn't TOML refused by its line and column, never its text | `tests/test_leaks.py::test_s081_4_a_private_file_that_doesnt_parse_names_where_never_its_text` |
| #1416, its unknown key named by its line, never its text | `tests/test_leaks.py::test_s081_4_an_unknown_key_names_its_line_never_the_key` |
| #1595, a listed private repo's entry named by its place, never its text | `tests/test_leaks.py::test_s081_20_a_malformed_repos_entry_fails_naming_the_file_and_key_never_the_entry` |
| #1673, a uid the password database doesn't resolve refused in one line, never a fall back to `$HOME` | `tests/test_leaks.py::test_s081_16_an_account_the_password_database_does_not_resolve_is_one_line` |
| #1940, a placeholder password in a URL passes | `tests/test_leaks.py::test_s081_6_a_placeholder_url_password_passes` |
| #3352, no test reads the host's own private file | `src/shipmill/commands/leaks_check.py` `Here`, the host a test gives `run` |
| #1372, #1480 and #2067, a write's own repo and the repos its text names | struck: they are `shipmill gh`'s, whose arguments this command doesn't read; `tests/test_leaks.py` keeps their tests |
