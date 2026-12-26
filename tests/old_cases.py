"""Which old whole-tick cases v2's lasting tests hold (spec 173, S-173-21, S-173-23). `holds` names them on the test
that does, each as `<file>::<the start of its name>`, so a name no old test has fails the import. Slice 22 writes the
table of `docs/v2-cases/gate.md` from it and deletes it with the golden files"""

import functools
from collections.abc import Callable

from . import tick_reads
from .tick_cases import again_by_v2

HELD_BY: dict[str, list[str]] = {}
"""The lasting tests by the prefix each gave"""


@functools.cache
def cases() -> frozenset[str]:
    """Every old test with a whole tick, without its parameters"""
    return frozenset(test.partition("[")[0] for test in tick_reads.load() if again_by_v2(as_node(test)))


def as_node(test: str) -> str:
    """The test as pytest names it, from its name in the golden files"""
    file, _, name = test.partition("::")
    return f"tests/{file}.py::{name}"


def holds[**P](*prefixes: str) -> Callable[[Callable[P, None]], Callable[P, None]]:
    """The old cases whose names start so are held by the test below"""
    for prefix in prefixes:
        if not any(case.startswith(prefix) for case in cases()):
            raise ValueError(f"no old case starts with {prefix}")

    def held(test: Callable[P, None]) -> Callable[P, None]:
        for prefix in prefixes:
            HELD_BY.setdefault(prefix, []).append(f"{test.__module__.rpartition('.')[2]}::{test.__name__}")
        return test

    return held


def unheld() -> frozenset[str]:
    """The old cases no lasting test names"""
    return frozenset(c for c in cases() if not any(c.startswith(prefix) for prefix in HELD_BY))


ELSEWHERE: dict[str, tuple[str, ...]] = {
    # what a module the tick reaches through a port does by itself, held by that module's own tests
    "tests/test_s173_credential.py": (
        "test_gate_api_key_pause::test_s100_12_an_auth",
        "test_gate_api_key_pause::test_s100_13",
        "test_gate_api_key_pause::test_s100_14",
        "test_gate_outside_ends::test_s095_5",
        "test_gate_pause::test_2487",
        "test_gate_pause::test_s089_5_a_limit",
        "test_gate_pause::test_s089_5_an_auth",
        "test_gate_pause::test_s089_8",
        "test_gate_pause::test_s089_9",
        "test_gate_probe::",
        "test_gate_host_preflight::test_a_claude_auth",
    ),
    "tests/test_s173_host_pauses.py": (
        "test_gate_host_preflight::test_a_dry_run_writes",
        "test_gate_host_preflight::test_a_github_outage",
        "test_gate_host_preflight::test_a_malformed_pause",
        "test_gate_host_preflight::test_an_app_refused",
        "test_gate_outside_ends::test_s095_6",
        "test_gate_uncovered::test_a_dry_run_names",
        "test_session_network_end::test_2668_a_probe",
        "test_session_network_end::test_2668_a_refused",
    ),
    "tests/test_launch_preflight.py": (
        "test_gate_host_preflight::test_a_gate_on",
        "test_gate_host_preflight::test_a_hooks_pause",
        "test_gate_host_preflight::test_a_self_test",
        "test_gate_uncovered::test_a_hooks_failure",
    ),
    "tests/test_s173_precheck.py": (
        "test_gate_precheck::test_s103_2",
        "test_gate_precheck::test_s103_3",
        "test_gate_precheck::test_s103_5",
        "test_gate_precheck::test_s103_8_a_deleted",
        "test_gate_precheck::test_s103_8_a_failed",
        "test_gate_precheck::test_s103_8_a_precheck",
        "test_gate_precheck_move::test_s138_13_a_change",
        "test_gate_precheck_move::test_s138_14_no",
        "test_gate_uncovered::test_the_pre_check",
    ),
    "tests/test_s173_session_logs.py": (
        "test_gate_outside_ends::test_s095_7_a_denial",
        "test_gate_outside_ends::test_s095_9_a_rate",
        "test_gate_in_flight::test_s048_24_an_interactive",
    ),
    "tests/test_s173_launch.py": (
        "test_gate_stalled::test_s048_19",
        "test_gate_stalled::test_s048_20_a_group",
        "test_gate_stalled::test_s048_20_a_start",
    ),
    "tests/test_session_stop.py": (
        "test_gate_waiting::test_s003_13",
        "test_gate_waiting::test_s003_14",
        "test_gate_waiting::test_s003_3",
    ),
    "tests/test_s173_state_files.py": (
        "test_gate::test_a_malformed_record",
        "test_gate_decisions::test_s005_13_a_malformed",
        "test_gate_in_flight::test_s048_24_a_malformed",
        "test_gate_precheck::test_s103_8_a_malformed",
        "test_gate_precheck_move::test_s138_14_a_precheck",
        "test_gate_precheck_move::test_s138_14_precheck",
        "test_gate_quiet_handed::test_s138_10_a_malformed",
        "test_gate_waiting::test_s003_9_a_malformed",
        "test_gate_walk::test_s112_14_a_malformed",
        "test_questions_limit::test_s120_7_a_malformed",
        "test_gate_not_taken::test_a_malformed",
        "test_gate_not_taken::test_a_reading",
    ),
    "tests/test_s173_listing.py": ("test_s149_record_chain::",),
    "tests/test_s173_listing_read.py": (
        "test_s158_tick_keeps_listing::test_s158_38_a_cache",
        "test_s158_tick_keeps_listing::test_s158_38_a_dry_run",
        "test_s158_tick_keeps_listing::test_s158_38_after",
    ),
    # the launch loop and the run around the tick: the catch-up, the prune, the journal and tick.json
    "slice 17": (
        "test_gate_api_key_pause::test_s100_15",
        "test_gate_catch_up::",
        "test_gate_claims::test_s102_3",
        "test_gate_claims::test_s102_8",
        "test_gate_fetch_once::test_2502_a_clean",
        "test_gate_fetch_once::test_2502_a_failed",
        "test_gate_fetch_once::test_2502_a_refreshed",
        "test_gate_fetch_once::test_2502_a_release",
        "test_gate_fetch_once::test_2502_with_no",
        "test_gate_hands::test_s061_13",
        "test_gate_journal_why::",
        "test_gate_live_pauses::test_s116_14_a_paused",
        "test_gate_live_record::",
        "test_gate_max_sessions::test_s116_8_a_tick_that",
        "test_gate_not_taken::test_a_not_taken",
        "test_gate_not_taken::test_the_journal",
        "test_gate_not_taken::test_ticks_jsonl",
        "test_gate_outside_ends::test_s095_2",
        "test_gate_plugin::test_s031_17_the_gates",
        "test_gate_plugin::test_s031_21",
        "test_gate_precheck::test_s103_11_tick",
        "test_gate_precheck_move::test_s138_14_tick",
        "test_gate_precheck_move::test_s138_16",
        "test_gate_prune::test_a_dry",
        "test_gate_prune::test_s002",
        "test_gate_prune::test_s045_1",
        "test_gate_prune::test_s045_3",
        "test_gate_prune::test_s045_4",
        "test_gate_prune::test_s045_6",
        "test_gate_prune::test_s045_9",
        "test_gate_reads_as::test_s093_1",
        "test_gate_reads_as::test_s093_8",
        "test_gate_reads_as::test_s093_9",
        "test_gate_real_ticks::test_a_claim_that",
        "test_gate_refused::test_s052_10_an_error",
        "test_gate_session_worktrees::test_s116_12",
        "test_gate_snapshot::test_s103_12_a_tick",
        "test_gate_stalled::test_s048_20_a_stalled",
        "test_gate_tick::",
        "test_gate_token::test_s035_14",
        "test_gate_uncovered::test_2502",
        "test_gate_verify::",
        "test_gate_waits::test_s136_1",
        "test_history::",
        "test_history_pauses::",
        "test_history_session_did::",
        "test_s148_gate_reads_in_process::",
        "test_sandbox_grant_labels::",
        "test_sandbox_preflight::",
        "test_sandbox_refusals::",
    ),
    # a tick that starts a session, whatever its test is about (S-173-23)
    "slice 17, launches": (
        "test_app::test_s004_2",
        "test_app::test_with",
        "test_contributors::",
        "test_gate::test_3490",
        "test_gate::test_s040",
        "test_gate_api_key::test_s100_1_a",
        "test_gate_api_key::test_s100_3",
        "test_gate_api_key_pause::test_s100_12_a_dead",
        "test_gate_api_key_sandbox::",
        "test_gate_app::test_s004_7",
        "test_gate_auth::",
        "test_gate_claims::test_s102_6",
        "test_gate_decisions::test_s005_12",
        "test_gate_ends::",
        "test_gate_hands::test_s061_1_a",
        "test_gate_hands::test_s061_2",
        "test_gate_hands::test_s061_6",
        "test_gate_headless::test_246",
        "test_gate_headless::test_329",
        "test_gate_headless::test_d21",
        "test_gate_headless::test_d82",
        "test_gate_headless::test_s005_3",
        "test_gate_headless::test_s062",
        "test_gate_journal_gaps::",
        "test_gate_launch_gaps::",
        "test_gate_live_launches::",
        "test_gate_live_pauses::test_s116_13",
        "test_gate_max_sessions::test_s116_6",
        "test_gate_max_sessions::test_s116_7",
        "test_gate_max_sessions::test_s116_8_a_launch",
        "test_gate_max_sessions::test_s116_8_one",
        "test_gate_max_sessions::test_s116_8_the",
        "test_gate_max_sessions::test_s116_8_with",
        "test_gate_max_sessions::test_s116_9",
        "test_gate_patch::",
        "test_gate_pause::test_s089_5_a_gate",
        "test_gate_pause::test_s089_6",
        "test_gate_prune::test_a_refresh",
        "test_gate_prune::test_s045_2",
        "test_gate_reads_as::test_s093_3",
        "test_gate_real_ticks::test_a_switch",
        "test_gate_real_ticks::test_each",
        "test_gate_running::",
        "test_gate_session_worktrees::test_s116_10",
        "test_gate_session_worktrees::test_s116_11",
        "test_gate_snapshot::test_s103_12_a_later",
        "test_gate_snapshot::test_s103_12_a_launch",
        "test_gate_snapshot::test_s103_12_the",
        "test_gate_snapshot::test_s103_13",
        "test_gate_switch::",
        "test_gate_token::test_s035_13",
        "test_gate_token::test_s035_18",
        "test_gate_token::test_s035_1_without",
        "test_gate_token::test_s035_2",
        "test_gate_token::test_s035_3",
        "test_gate_uncovered::test_an",
        "test_gate_waiting::test_s003_10",
        "test_gate_waits::test_s136_2",
        "test_gate_waits::test_s136_3",
        "test_gate_waits::test_s136_4",
        "test_gate_waits::test_s136_5",
        "test_gate_walk::test_s046",
        "test_hooks_selftest::",
        "test_idle_wake::",
        "test_pr_waits_wake::",
        "test_questions_limit::test_s120_2",
        "test_questions_limit::test_s120_3",
        "test_questions_limit::test_s120_5",
        "test_questions_limit::test_s120_8",
        "test_roles_wiring::test_s036_5_the",
        "test_sandbox_config::",
        "test_sandbox_grant::",
    ),
    # `gate --json`, the printed lines, and the ports as the command makes them, a dry run's writing nothing: on main
    # with the switch or before it, never after
    "slice 18": (
        "test_gate_api_key::test_s100_10",
        "test_gate_api_key::test_s100_2",
        "test_gate_api_key_pause::test_s100_16",
        "test_gate_app::test_s093",
        "test_gate_config_once::test_2502_a_dry_run",
        "test_gate_decisions::test_s005_14",
        "test_gate_decisions::test_s005_15_interactive",
        "test_gate_headless::test_s005_5",
        "test_gate_held::test_s130_14_gate_json",
        "test_gate_held::test_s130_14_start",
        "test_gate_host_preflight::test_status",
        "test_gate_in_flight::test_2131",
        "test_gate_in_flight::test_853",
        "test_gate_in_flight::test_914",
        "test_gate_in_flight::test_s048_24_a_dry_run",
        "test_gate_not_taken::test_a_quiet",
        "test_gate_not_taken::test_a_tick",
        "test_gate_not_taken::test_a_walk",
        "test_gate_not_taken::test_the_holder",
        "test_gate_not_taken::test_the_printed",
        "test_gate_plugin::test_s031_17_a_dry_run",
        "test_gate_precheck::test_2200_a_dry_run",
        "test_gate_precheck::test_s103_8_a_dry_run",
        "test_gate_prompt_paths::",
        "test_gate_prune::test_s045_7",
        "test_gate_real_ticks::test_a_quiet",
        "test_gate_real_ticks::test_every_state",
        "test_gate_real_ticks::test_with",
        "test_gate_refused::test_s052_10_a_",
        "test_gate_snapshot::test_s103_12_a_dry_run",
        "test_gate_snapshot::test_s103_23",
        "test_gate_snapshot::test_s103_24",
        "test_gate_stalled::test_s048_16_json_prints",
        "test_gate_stalled::test_s048_20_a_dry_run",
        "test_gate_stalled::test_s048_20_a_real",
        "test_gate_token::test_s035_11",
        "test_questions_limit::test_s120_6",
        "test_sandbox_launch::",
    ),
    # another module's behaviour that so far only a whole tick shows: its tests come in a pull request of their own,
    # on main before the one that deletes the old tests
    "slice 22": (
        "test_app::test_s004_4",
        "test_gate_app::test_1034",
        "test_gate_app::test_s004_6",
        "test_gate_github_auth::test_s048_4",
        "test_gate_plugin::test_2487",
        "test_gate_plugin::test_2497",
        "test_gate_plugin::test_597",
        "test_gate_plugin::test_a",
        "test_gate_plugin::test_s031_13",
        "test_gate_plugin::test_s031_16",
        "test_gate_plugin::test_s031_19",
        "test_gate_plugin::test_with",
        "test_gate_real_ticks::test_a_checkout",
        "test_gate_real_ticks::test_a_fetch",
        "test_gate_upgrades::",
        "test_optional_permissions::",
        "test_permission_notice::test_s060_14",
        "test_permission_notice::test_s060_15",
        "test_permission_notice::test_s060_16_a_dry_run",
        "test_permission_notice::test_s060_16_a_gate",
        "test_permission_notice::test_s060_16_a_tick",
        "test_permission_notice::test_s060_2",
        "test_permission_notice::test_s060_4",
        "test_product_token::test_s038_7",
        "test_proposed_on_change::test_s047_21_a_proposal",
        "test_proposed_on_change::test_s047_21_s060_16_a_config",
        "test_proposed_on_change::test_s047_21_s060_16_a_dry_run",
        "test_proposed_on_change::test_s047_21_s060_16_a_failed",
        "test_proposed_on_change::test_s047_21_s060_16_a_gates",
        "test_proposed_on_change::test_s047_21_s060_16_an",
        "test_proposed_on_change::test_s047_21_s060_16_ticks",
        "test_proposed_on_change::test_s047_21_the",
        "test_remove_state_labels::",
        "test_retire_key_upgrades::",
        "test_roles_wiring::test_s036_5_a_listed",
        "test_roles_wiring::test_s036_5_an",
        "test_s169_upgrades::",
        "test_user_scope_plugin::",
    ),
}
"""The old cases slice 16's tests don't hold, by the start of their names, and whose they are: a test file that holds
them today, or the slice of spec 173 that writes their tests"""


def elsewhere(owner: str) -> frozenset[str]:
    """The owner's cases: those its prefixes start that no lasting test here names"""
    return frozenset(c for c in unheld() if any(c.startswith(prefix) for prefix in ELSEWHERE[owner]))
