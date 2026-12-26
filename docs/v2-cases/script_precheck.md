# `script precheck`

Moved in spec 173's slice 12 (S-173-16) to `commands/script_precheck.py`; its reads and their digests are
`forge/precheck.py`'s. Off a terminal it prints one JSON object with `ok`, `command`, `outcome` (`moved` or
`unchanged`), `reads` (each its `path`, `etag` and `digest`, what `--kept` takes back), `moved`, `requests` and
`not_modified`; on one, or with `--text`, the outcome, the paths that moved and the two counts. It exits 1 when a
read moved and 0 when none did, as before. Four cases changed: `ok`, `command`, `outcome` and `not_modified` are
new keys; the text no longer names the reads that stayed the same; `--kept` also takes the command's own answer;
and a `--kept` file that is missing or malformed exits 2 with a refusal naming it, where it was a traceback

## Cases

| Old test | Held by |
|---|---|
| `tests/test_watch_precheck_in_package.py::test_s148_7_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_shim` | `tests/test_watch_precheck_in_package.py::test_s148_7_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_command` |
| `tests/test_watch_precheck_in_package.py::test_s148_7_a_script_loaded_by_its_path_gets_the_package_modules_names_as_the_same_objects` | struck: the script holds no names once its command moved (spec 169) |
| `tests/test_gate_precheck.py::test_s103_3_gh_api_i_output_reads_as_its_status_etag_and_body` | `tests/test_gate_precheck.py::test_s103_3_gh_api_i_output_reads_as_its_status_etag_and_body` |
| `tests/test_s166_forge_spawns.py::test_s166_28_the_skill_scripts_calls_name_the_script_as_caller` | `tests/test_s166_forge_spawns.py::test_s166_28_the_skill_scripts_calls_name_the_script_as_caller` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1960, a new ETag over the same content is no move, and a failed read is one | `tests/test_gate_precheck.py::test_s103_3_a_new_etag_over_the_same_digest_is_no_move`, `tests/test_gate_precheck.py::test_s103_3_a_failed_pre_check_read_is_a_move` |
| #2326, the attribution read of the newest comment | struck: spec 138 (D-179) took the read out, and nothing called it |
| #2326, an issues answer whose number or time has another type is a failed read | `tests/test_s173_precheck.py::test_s173_16_the_tick_reads_and_decides_as_0_415_1_did` |
| #2863, the script guarded to run with the package | `tests/test_watch_precheck_in_package.py::test_s148_7_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_command` |
| #2828, its `gh` calls are in the ledger under the script's name | `tests/test_s166_forge_spawns.py::test_s166_28_the_skill_scripts_calls_name_the_script_as_caller` |
