# The headless sandbox and its grants

Spec 173's slice 4 (S-173-6): `host.sandbox`, `host.sandbox_grant`, `host.session_sandbox` and
`domain.gate.sandbox_refusal`, from `sandbox.py`, `sandbox_grant.py` and the sandbox part of
`gate.py`. Nothing reads differently: the answers of the last release's published wheel to
`tests/sandbox_cases.py` are kept in `tests/fixtures/sandbox/` and compared. The old tests keep their
files and names, and call the moved functions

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
| #2028, a `permissions.defaultMode` that widens passed the check | `tests/test_s173_tick_launching.py::test_s173_23_a_sandbox_that_cant_be_built_ends_the_tick_before_any_session_is_stopped_or_started` |
| #2108, a session could read its gate's API key file | `tests/test_s173_gate_given.py::test_a_key_file_is_read_alone_and_only_in_the_sandbox`, `tests/test_s173_sandbox.py::test_s173_6_each_case_answers_as_the_last_release` |
