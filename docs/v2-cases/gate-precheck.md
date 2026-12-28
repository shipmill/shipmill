# The pre-check and the tick's reads: what the lift out of the old gate keeps

Spec 173 slice 12 (#3627) moves the tick's pre-check, its read token and what was left of the item cache's old
module, and the old gate runs on them. The reads are `forge/precheck.py`'s, made through `script precheck`'s
`read`; `precheck.json` is `store/precheck.py`'s; why a change check runs is `reconcile/precheck.py`'s, which asks
what is due on the gate's side through its port `Side`; the token is `forge/tick_read.py`'s

## Changed cases

None. 74 ticks and 16 mints of the read token were run through the published 0.415.1 wheel and are kept in
`tests/fixtures/precheck/0.415.1.json`: every path read with the ETag it sent, what the tick decided and kept, and
every request of a mint, whole and in order. `tests/precheck_cases.py` says how to record them again;
`tests/test_s173_precheck.py::test_s173_16_the_tick_reads_and_decides_as_0_415_1_did` and
`tests/test_s173_precheck.py::test_s173_16_the_ticks_read_token_is_minted_as_0_415_1_minted_it` run them on this checkout

A tick that finds a session running reads nothing but its claims at `max_sessions` 1, as D-157 has it. Above 1 a
running session leaves room for another, so that tick still makes its pre-check, as before

`item_cache.py` goes, each name read from where it stands. The store's cache extracts a text by
`domain/items/item_text.extracted` unless its caller passes another, so no cache is left that can't follow a write

## Struck

A test this section leaves out stays as it was, but for its import lines

- `test_d196_the_direction_is_read_each_time_and_never_kept`: `item_cache.StoredReads.execute` had no caller but
  tests since spec 169's slice 5. `tests/test_s169_repo_reads.py` holds that the direction is never kept
- `test_s166_the_old_cache_reads_texts_as_the_triage_read_does` is now
  `tests/test_s166_store.py::test_s166_the_cache_reads_texts_as_the_triage_read_does`: a cache given no extraction can't be made

## Lost fixes

The fixes in `git log -L` over the lines that moved, each with what holds it after the lift

| Fix | Held by |
|---|---|
| #2019, a tick starts on no token that may expire under it | `tests/test_gate_reads_as.py::test_2482_a_tick_reuses_a_cached_token_past_its_margin_and_mints_within_it` |
| #2539, a refused cached token is minted anew and the read answered | `tests/test_gate_reads_as.py::test_2482_a_refused_cached_token_mints_anew_and_the_read_is_answered` |
| #2539, the pre-check's reads run at once | `tests/test_gate_reads_as.py::test_2482_the_prechecks_reads_run_concurrently` |
| #2461, a launch a preflight stopped leaves the change unread | `tests/test_s173_tick_deciding.py::test_a_check_that_fails_stops_the_launch_pauses_the_host_and_leaves_the_change_unread` |
| #2520, a quiet gate checks on no elapsed time but a wait on another repo's item | `tests/test_gate_precheck.py::test_s103_5_a_quiet_gate_runs_no_change_check_on_elapsed_time_alone`, `tests/test_gate_precheck.py::test_s103_5_a_wait_on_another_repos_item_keeps_the_60_minute_floor` |
| #2522, a head that didn't move is fetched by nothing | `tests/test_gate_fetch_once.py::test_2502_a_quiet_tick_whose_head_did_not_move_runs_no_fetch`, `tests/test_gate_fetch_once.py::test_2502_a_release_that_moved_fetches_the_tags_though_the_head_did_not` |
| #2525, a running session is decided before the pre-check | `tests/test_gate_running_reads.py::test_s103_31_a_running_tick_at_max_sessions_1_makes_no_github_request_and_mints_no_token`, `tests/test_gate_running_reads.py::test_s103_33_the_tick_after_the_session_ended_runs_the_change_check` |
| #2544, a tick says why it checked | `tests/test_gate_journal_why.py::test_s113_1_the_first_tick_and_a_forced_one_name_their_reasons` |
| #2630, a new version is due on the gate's side | `tests/test_proposed_on_change.py::test_s047_21_the_pre_check_runs_the_change_check_at_a_new_version` |
| #2640, a quiet line names the hands | `tests/test_gate_quiet_handed.py::test_s138_10_a_pre_checks_quiet_names_the_hands_and_reads_nothing_more` |
| #2671, a move runs the change check on its own tick, and stays until one went through | `tests/test_gate_precheck_move.py::test_s138_12_a_move_runs_the_change_check_on_that_tick_whatever_checked_says`, `tests/test_gate_precheck_move.py::test_s138_13_a_change_check_whose_reads_failed_leaves_the_move_for_the_next_tick` |
| #1956, a failed sweep's back-off wants no change check | `tests/test_gate_precheck.py::test_s112_14_a_sweep_backing_off_is_wanted_only_once_the_back_off_passed` |
| #2223, an unchanged tick repeats the questions limit | `tests/test_questions_limit.py::test_s120_7_an_unchanged_pre_check_repeats_it_too` |
| #3009, a run from a source checkout keeps no verdict | `tests/test_s159_verdict_store.py::test_s159_3_a_source_checkout_is_an_editable_install_or_a_dev_or_local_version` |
| #2970, the logins are kept answers | `tests/test_s158_items_show.py::test_s158_11_the_host_and_app_logins_are_kept_answers` |
