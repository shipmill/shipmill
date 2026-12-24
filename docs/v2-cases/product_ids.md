# `product ids`

Spec 169's slice 23 (S-169-34). The old tests keep their files and names, and run the moved command.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_product.py::test_s024_1_show_and_ids_refuse_a_broken_direction` | `tests/test_product.py::test_s024_1_show_and_ids_refuse_a_broken_direction` |
| `tests/test_product.py::test_s024_1_bad_cli_input_exits_2` | `tests/test_product.py::test_s024_1_bad_cli_input_exits_2` |
| `tests/test_product.py::test_s024_3_a_moved_section_is_read_by_check_show_and_ids` | `tests/test_product.py::test_s024_3_a_moved_section_is_read_by_check_show_and_ids` |
| `tests/test_product.py::test_s024_4_ids_lists_every_id_with_its_text` | `tests/test_product.py::test_s024_4_ids_lists_every_id_with_its_text` |
| `tests/test_product.py::test_s024_4_ids_of_the_repos_own_direction` | `tests/test_product.py::test_s024_4_ids_of_the_repos_own_direction` |
| `tests/test_product_serves.py::test_s071_9_show_json_gives_each_goal_a_serves_list_and_ids_lists_only_this_repo_s` | `tests/test_product_serves.py::test_s071_9_show_json_gives_each_goal_a_serves_list_and_ids_lists_only_this_repo_s` |
| `tests/test_product_measure.py::test_s027_3_ids_stays_one_line_per_id` | `tests/test_product_measure.py::test_s027_3_ids_stays_one_line_per_id` |
| `tests/test_product_inherits.py::test_s071_8_local_reads_nothing_of_the_home_and_gives_the_prior_output` | `tests/test_product_inherits.py::test_s071_8_local_reads_nothing_of_the_home_and_gives_the_prior_output` |
| `tests/test_product_inherits.py::test_s071_8_a_repo_without_product_home_reads_no_other_repo_and_prints_as_before` | `tests/test_product_inherits.py::test_s071_8_a_repo_without_product_home_reads_no_other_repo_and_prints_as_before` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1366, a goal's serves line printed as an item | `tests/test_product_serves.py::test_s071_9_show_json_gives_each_goal_a_serves_list_and_ids_lists_only_this_repo_s` |
