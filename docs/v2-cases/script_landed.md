# `script landed`

Moved in spec 171's slice 10 (S-171-22) to `commands/script_landed.py`. Off a terminal it prints one JSON
object with `ok`, `command`, `onto`, `landed`, `commits` (each its full `commit`, `subject`, `fate` and `copy`)
and `notes`; on one, or with `--text`, the lines it printed. It exits 0 when every commit landed and 1 when one
didn't, as before. Three cases changed: a git failure, such as a ref git doesn't have, exits 2 with a refusal,
where it exited 1 as if a commit hadn't landed; the note that git is older than 2.40 stands among the lines, not on
stderr; and a run in a subfolder leaves CHANGELOG.md out of the whole commit's patch id, not of that folder's.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_landed.py::test_a_reindent_only_commit_did_not_land` | `tests/test_landed.py::test_a_reindent_only_commit_did_not_land` |
| `tests/test_landed.py::test_a_byte_identical_rebased_copy_landed` | `tests/test_landed.py::test_a_byte_identical_rebased_copy_landed` |
| `tests/test_landed.py::test_on_old_git_no_commit_lands_by_patch_id` | `tests/test_landed.py::test_on_old_git_no_commit_lands_by_patch_id` |
| `tests/test_landed.py::test_on_old_git_ancestry_still_lands` | `tests/test_landed.py::test_on_old_git_ancestry_still_lands` |
| `tests/test_landed.py::test_on_old_git_a_changelog_only_commit_is_compared_by_hand` | `tests/test_landed.py::test_on_old_git_a_changelog_only_commit_is_compared_by_hand` |
| `tests/test_pr_triage_scripts_in_package.py::test_s148_9_a_script_loaded_by_its_path_gets_the_package_modules_names` | struck: the script holds no names once its command moved (spec 169) |

## Lost fixes

| Fix | Held by |
|---|---|
| #1215, a commit that only re-indents a landed one did not land (D-92) | `tests/test_landed.py::test_a_reindent_only_commit_did_not_land` |
| #1215, a git without `patch-id --verbatim` matches by ancestry alone | `tests/test_landed.py::test_on_old_git_no_commit_lands_by_patch_id` |
| A patch that is not UTF-8 | `tests/test_landed.py::test_a_patch_that_is_not_utf_8_is_read` |
| #2765, the script guarded to run with the package | `tests/test_landed.py::test_s171_22_the_skills_script_runs_the_command` |
