# `opportunity decline`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_moves.py::test_s108_9_decline_posts_the_relay_then_closes_it_and_intake_reads_its_reason` | `tests/test_opportunity_moves.py::test_s108_9_decline_closes_it_and_intake_reads_its_reason` |
| `tests/test_moves.py::test_s108_9_a_decline_written_by_hand_counts_once_read` | `tests/test_opportunity_moves.py::test_s108_9_a_reason_intake_would_read_first_refuses_another` |
| `tests/test_moves.py::test_s108_9_a_decline_its_reader_wouldnt_count_is_refused` | `tests/test_opportunity_moves.py::test_s108_8_a_move_its_reader_wouldnt_count_is_refused` |
| `tests/test_moves.py::test_s108_9_a_comment_in_the_hour_before_a_decline_refuses_it_naming_why` | `tests/test_opportunity_moves.py::test_s108_9_a_reason_intake_would_read_first_refuses_another` |
| `tests/test_moves.py::test_s108_12_a_failed_close_names_it_and_the_relays_url` | `tests/test_relay_commands.py::test_s171_3_the_last_write_that_fails_is_the_one_a_retry_makes` |
| `tests/test_moves.py::test_s108_12_decline_dry_run_prints_the_relay_and_the_close` | `tests/test_relay_commands.py::test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1313, a close over a person's open step | `tests/test_opportunity_moves.py::test_1313_a_decline_never_closes_over_a_persons_open_step` |
| #3026, a reason was read from any comment of the hour before the close | `tests/test_opportunity_moves.py::test_s108_9_a_reason_intake_would_read_first_refuses_another` |
| #3226, a retry after the hour left the close with no reason | `tests/test_opportunity_moves.py::test_s108_9_a_retry_after_the_hour_posts_the_reason_again` |
| #2906, a move read the item's state again after its writes | `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |
