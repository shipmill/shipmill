# The headless sandbox and its grants

Spec 173's slice 4 (S-173-6): `host.sandbox`, `host.sandbox_grant`, `host.session_sandbox` and
`domain.gate.sandbox_refusal`, from
`sandbox.py`, `sandbox_grant.py` and the sandbox part of `gate.py`. Nothing reads differently: the
answers of the last release's published wheel to `tests/sandbox_cases.py` are kept in
`tests/fixtures/sandbox/` and compared. The old tests keep their files and names, and call the moved
functions

## Cases

| Compared with the last release | Test |
|---|---|
| The settings, environment, tools and `srt` rules of a launch: each key of `[agents.sandbox]`, each kind granted and all of them, on macOS and Linux, with and without an App, in a linked worktree, with the ledger | `tests/test_s173_sandbox.py::test_s173_6_each_case_answers_as_the_last_release` |
| The grant of a label by each kind of actor and permission, removed, added again, unread, undeclared or unknown | `tests/test_s173_sandbox.py::test_s173_6_each_case_answers_as_the_last_release` |
| `[agents.sandbox]` read at origin, and the paths of a checkout, its worktree and a session's own | `tests/test_s173_sandbox.py::test_s173_6_each_case_answers_as_the_last_release` |
| A settings file that would widen the sandbox, a host that can't confine, the text of a refusal | `tests/test_s173_sandbox.py::test_s173_6_each_case_answers_as_the_last_release` |
| The state files a session may not write | `tests/test_s173_sandbox.py::test_s173_6_a_session_is_denied_every_state_file_the_last_release_denied` |

The scan that holds the list of state files to the code read the modules directly under
`src/shipmill/` alone, so a file whose reader had moved to a v2 package went unchecked. It now reads
every module

## Lost fixes

| Fix | Held by |
|---|---|
| #2029, a session could write a state file the gate had not written yet | `tests/test_sandbox_launch.py::test_s087_6_state_files_names_every_entry_the_code_keeps_in_the_state_dir` |
| #2028, a `permissions.defaultMode` that widens passed the check | `tests/test_sandbox_preflight.py::test_s087_13_a_bypassing_default_mode_fails_the_tick_and_starts_no_session` |
| #2108, a session could read its gate's API key file | `tests/test_gate_api_key_sandbox.py::test_s100_20_a_sandboxed_key_gates_session_has_the_key_file_denied_whatever_read_names` |
| #2082, the flag did not say it is experimental | `tests/test_sandbox_preflight.py::test_2082_the_sandbox_flag_says_it_is_experimental_once_on_stderr` |
| #1534, a host or a settings file was not checked before a launch | `tests/test_sandbox_preflight.py::test_s087_17_a_host_that_cant_confine_fails_the_tick_and_starts_no_session` |
| #1650, a label renamed onto an item after a trusted removal | `tests/test_sandbox_grant_labels.py::test_s087_23_a_label_renamed_onto_the_item_after_a_trusted_removal_grants_nothing` |
| #2844, a grant label in another case was not read | `tests/test_s173_sandbox.py::test_s173_6_each_case_answers_as_the_last_release` |
