# The gate's state files

Spec 173's slice 9 (S-173-12, S-173-13): `domain.gate.walk_records`, `domain.gate.session_waits`,
`domain.gate.gate_session`, `store.walk_records`, `store.session_waits` and `store.gate_snapshot`, lifted from
`walk.py`, `gate.py` and `snapshot.py`. `gate_files.py`, which only imported names back, is gone. The old gate runs on
these modules, so its whole-tick tests keep their files and names

No text or state reads differently. shipmill 0.415.1's published wheel wrote each file, in every shape it
has, from made-up values, and read them back (`tests/fixtures/gate_state/`); this tree reads them as it did and
writes the same bytes. Run on the files this tree wrote, 0.415.1 reads them the same way: its answer is `read.txt`,
line for line

## Cases

| File or rule | What holds | Test |
|---|---|---|
| Every file of the walk and of a session's waits, read | The value 0.415.1 read | `tests/test_s173_state_files.py::test_s173_12_a_file_the_last_release_wrote_reads_as_that_release_read_it` |
| The same files, written back | The same bytes | `tests/test_s173_state_files.py::test_s173_12_a_file_is_written_back_byte_for_byte` |
| `snapshot.json`, with the walk's part and with tier 6's readings alone | The values 0.415.1 read, and the same bytes over the readings it keeps | `tests/test_s173_state_files.py::test_s173_12_the_snapshot_reads_as_the_last_release_read_it`, `tests/test_s173_state_files.py::test_s173_12_the_snapshot_is_written_byte_for_byte_over_the_readings_it_keeps` |
| A missing file, and a malformed one | None, and a refusal that names the path and its fix and leaves the file | `tests/test_s173_state_files.py::test_s173_12_a_missing_file_is_none_and_a_malformed_one_fails_with_its_fix` |
| A key gained, lost or renamed | The test fails | `tests/test_s173_state_files.py::test_s173_13_no_file_gains_loses_or_renames_a_key` |
| `cursor.json` written before `base_red` or `claims_until` | Reads, and is written without them | `tests/test_base_red_row.py::test_s079_7_a_cursor_keeps_the_last_reading_and_an_old_one_still_loads`, `tests/test_gate_claims.py::test_s102_7_a_cursor_without_claims_until_loads_and_saves_as_before` |
| `sweep.json`'s proposals and permission notice | Kept through a round trip | `tests/test_gate_upgrades.py::test_s047_9_sweep_json_keeps_the_proposals_through_a_round_trip`, `tests/test_s173_tick_walking.py::test_the_two_due_writes_are_kept_in_the_last_sweeps_record` |
| A row of `sweep.json` another release kept | Stays as it wrote it | `tests/test_s169_watch_row.py::test_s169_28_a_sweep_row_another_release_kept_stays_as_it_wrote_it` |
| A sweep's phase points | The same times | `tests/test_s173_tick_walking.py::test_a_due_sweep_is_read_first_kept_and_ends_a_back_off` |
| `held.json` after a walk that skipped tier 6 | Kept | `tests/test_s173_tick_deciding.py::test_the_candidates_a_walk_held_are_kept_with_the_tiers_it_read`, `tests/test_s173_tick_files.py::test_the_held_candidates_on_record_are_the_last_walks_that_read_tier_6` |
| A reading in `snapshot.json` this release can't parse | The items are unread, never a failed tick | `tests/test_s149_walk_items.py::test_s149_10_a_snapshot_reading_this_release_cant_parse_leaves_the_items_unread` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1956, a failed sweep keeps the last good `sweep.json` and backs off | `tests/test_s173_tick_walking.py::test_a_failed_sweep_fails_the_tick_and_is_counted_with_nothing_else_written` |
| #2458, a parked issue wakes when its hold closes, by the snapshot's kept links | `tests/test_s173_state_files.py::test_s173_12_the_snapshot_reads_as_the_last_release_read_it` |
| #2486, the issues no tier hands, from `snapshot.json` alone | `tests/test_s173_gate_text.py::test_the_waiting_list_says_its_age_once_it_is_older_than_the_tick` |
| #3035, a snapshot row read back with every key it has | `tests/test_watch_snapshot.py::test_3035_the_snapshot_the_gate_writes_is_read_back_with_every_key_a_row_has` |
