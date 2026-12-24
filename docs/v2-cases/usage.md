# `usage`

Spec 169's slice 23 (S-169-34). The old tests keep their files and names, and run the moved command.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_usage_fanout.py::test_s157_8_a_window_at_the_threshold_says_no_fanout` | `tests/test_usage_fanout.py::test_s157_8_a_window_at_the_threshold_says_no_fanout` |
| `tests/test_usage_fanout.py::test_s157_8_every_window_below_the_threshold_fans_out` | `tests/test_usage_fanout.py::test_s157_8_every_window_below_the_threshold_fans_out` |
| `tests/test_usage_fanout.py::test_s157_8_without_fanout_usage_there_is_no_threshold_and_it_fans_out` | `tests/test_usage_fanout.py::test_s157_8_without_fanout_usage_there_is_no_threshold_and_it_fans_out` |
| `tests/test_usage_fanout.py::test_s157_8_the_text_prints_a_line_per_window_then_fanout` | `tests/test_usage_fanout.py::test_s157_8_the_text_prints_a_line_per_window_then_fanout` |
| `tests/test_usage_fanout.py::test_s157_9_no_window_read_fans_out_and_exits_0` | `tests/test_usage_fanout.py::test_s157_9_no_window_read_fans_out_and_exits_0` |
| `tests/test_usage_fanout.py::test_s157_9_no_claude_on_path_exits_2` | `tests/test_usage_fanout.py::test_s157_9_no_claude_on_path_exits_2` |
| `tests/test_usage_fanout.py::test_s157_10_shipmill_gh_and_usage_read_the_key_and_a_bad_one_stops_usage` | `tests/test_usage_fanout.py::test_s157_10_shipmill_gh_and_usage_read_the_key_and_a_bad_one_stops_usage` |
| `tests/test_usage_fanout.py::test_the_windows_parser_is_the_gates_probe_parser` | `tests/test_usage_fanout.py::test_the_windows_parser_is_the_gates_probe_parser` |
| `tests/test_usage_fanout.py::test_usage_is_a_subcommand_in_the_help` | `tests/test_usage_fanout.py::test_usage_is_a_moved_command` |

## Lost fixes

None: no commit after the command's own (#2943) changed what it answers
