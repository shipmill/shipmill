# A sweep's two writes: what the lift keeps

Spec 173 slice 13 (#3628) moves the config upgrades' issues to `ops/upgrade_issue.py` and the App
permission issue to `ops/permission_issue.py`. It moves no command. The tests of the old functions call
the operations now, so none is struck

## Cases against the last release

`tests/sweep_write_cases.py` runs each case on a hub that keeps every call. Release 0.415.1's published
wheel ran them first, and `tests/fixtures/sweep_writes/release.json` is what it did

| Case | Test |
|---|---|
| Each title, body, label, assignee, comment and result, call for call | `tests/test_s173_18_sweep_writes.py::test_s173_18_an_operation_makes_the_releases_calls` |
| The record holds each kind of write, so no case is empty by mistake | `tests/test_s173_18_sweep_writes.py::test_s173_18_the_record_holds_each_kind_of_write` |
| An upgrade issue is opened, updated in place, and closed once decided | `tests/test_upgrade_proposals.py::test_s014_5_the_next_run_updates_the_same_issue_in_place` |
| A failed upgrade write is the line's and `sweep.json`'s, never the tick's | `tests/test_s173_tick_due_writes.py::test_a_refused_proposal_is_its_own_error_which_the_gates_check_shows_with_the_fix` |
| A refused permission write is the line's, and the tick goes on | `tests/test_s173_tick_walking.py::test_the_two_due_writes_are_kept_in_the_last_sweeps_record` |
| Each write runs once per version, and a failed one at the next sweep | `tests/test_s173_tick_due_writes.py::test_a_failed_run_waits_for_the_next_sweep` |
| A damaged `proposed.json` runs both again | `tests/test_s173_tick_due_writes.py::test_an_unreadable_record_reads_as_neither_ran_and_is_written_again` |
