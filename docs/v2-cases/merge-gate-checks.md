# The merge gate's checks, bases and forks

Spec 171's slice 7 (S-171-16): `domain.gate.check_entries`, `domain.gate.documentation`,
`domain.gate.fork_first`, `domain.items.pull_text`, `forge.check_reads`, `forge.gate_base`,
`forge.gate_forks` and `ops.gate_forks`. `script pr-gate` moves in slice 8, so its old tests keep their
files and names and run the gate on these modules; this list holds what reads differently, and the old
fixes over the lines that moved. `script base-red`, which reads by the same entries, has
[its own list](script_base__red.md)

Before the move the old and the new readers were run on one recording of GitHub's answers: the rollups of 60
pull requests, 776 checks on 55 commits of `main`, 25 of them red, and the gate's whole judgment of the 7 open
pull requests, one by one and together. Nothing read differently. The recording does not reach two rules: a
check rerunning after a failure, which no commit had, and a fork that lands first, since beside the one open
fork's pull request, itself behind its base, none was ready. The tests alone hold those two

## Changed cases

| Text or state | Before | Now | Test |
|---|---|---|---|
| A check whose start is no time | Refused only when compared with another run of the check | Refused when the check is read. GitHub sends none | `tests/test_s171_gate_checks.py::test_s171_16_a_time_that_is_no_time_is_refused_when_the_entry_is_read` |

## Lost fixes

| Fix | Held by |
|---|---|
| #962, a commit checked twice counted an older run | `tests/test_pr_gate.py::test_a_newer_run_in_flight_keeps_the_check_pending` |
| #963, a green pull request on a red base (D-75) | `tests/test_pr_gate.py::test_963_a_green_pr_on_a_red_base_fails` |
| #963, the repair names its own failed run alone | `tests/test_pr_gate.py::test_963_a_pr_repairing_another_run_or_none_fails` |
| #1310, a base check rerunning after a failure | `tests/test_pr_gate.py::test_1310_a_base_check_rerunning_a_failure_is_pending` |
| #1485, a release job dispatched on the base's head | `tests/test_pr_gate.py::test_1485_a_failed_dispatched_release_run_on_the_base_is_not_red` |
| #1776, a pending check beside a no-checks line | `tests/test_pr_gate.py::test_1776_a_pending_check_prints_no_no_checks_line` |
| #1944, a head that lacks the base's tip | `tests/test_pr_gate.py::test_1944_a_head_lacking_the_bases_tip_reads_blocked` |
| #2198, a deploy job dispatched on the base's head | `tests/test_pr_gate.py::test_2198_a_failed_dispatched_deploy_run_on_the_base_is_not_red` |
| #2342, a head behind by documentation alone | `tests/test_pr_gate.py::test_2342_a_head_behind_only_by_a_docs_specs_commit_reads_ready` |
| #3076, a failed release job on the base keeps the verdict | `tests/test_3076_spec_159_leftovers.py::test_3076_n1_a_failed_release_job_on_the_base_head_keeps_the_verdict` |
| #3166, a fork's approved pull request lands first | `tests/test_pr_gate.py::test_3166_a_forks_approved_pr_holds_every_other_ready_pr_and_its_branch_update` |
| #3258, a fork's runs on every page | `tests/test_pr_gate.py::test_3258_the_forks_runs_are_read_on_every_page` |
| #3260, a fork the land window holds holds nobody | `tests/test_pr_gate.py::test_3260_a_fork_the_land_window_holds_holds_nobody` |
| #3385, a fork that waits on an open item holds nothing | `tests/test_pr_gate.py::test_3385_a_fork_that_waits_on_an_open_item_holds_nothing` |
