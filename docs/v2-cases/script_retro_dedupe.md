# `script retro dedupe`

Moved in spec 169's slice 14 (S-169-25), beside [script_retro_findings.md](script_retro_findings.md). Its JSON is
one object with `ok`, `command`, `outcome` (`new` or `filed or declined`) and `verdicts`, each with the
`title`, `duplicate`, `existing` and `declined` one JSON line held before; `--text` prints the lines it
printed. It exits 1 when a title is a duplicate or was declined, as before; an empty or repeated title is the
refusal `BAD_ARGUMENTS`, exit 2, now before any read

## Cases

| Old test | Held by |
|---|---|
| `tests/test_retro.py::test_proposals_matching_an_open_issue_are_duplicates` | `tests/test_retro_findings.py::test_proposals_matching_an_open_issue_are_duplicates` |
| `tests/test_retro.py::test_an_empty_proposal_title_is_refused` | `tests/test_retro_findings.py::test_an_empty_or_repeated_title_is_refused_before_any_read` |
| `tests/test_retro.py::test_two_proposals_with_one_title_are_refused` | `tests/test_retro_findings.py::test_an_empty_or_repeated_title_is_refused_before_any_read` |
| `tests/test_retro.py::test_a_proposal_closed_as_not_planned_reads_declined` | `tests/test_retro_findings.py::test_a_proposal_closed_as_not_planned_reads_declined` |
| `tests/test_retro.py::test_a_declined_proposal_has_its_field_in_json` | `tests/test_retro_findings.py::test_s169_25_dedupes_json_is_one_object_with_its_verdicts` |
| `tests/test_retro.py::test_an_open_match_reads_duplicate_without_a_closed_search` | `tests/test_retro_findings.py::test_an_open_match_reads_duplicate_without_a_closed_search` |
| `tests/test_retro.py::test_every_title_new_exits_zero` | `tests/test_retro_findings.py::test_every_title_new_exits_zero` |
| `tests/test_retro.py::test_a_closed_search_at_the_limit_is_refused` | `tests/test_retro_findings.py::test_a_closed_search_at_the_limit_is_refused` |
| `tests/test_direction_proposal_docs.py::test_s110_9_the_step_dedupes_both_titles_the_watch_reads_before_opening` | `tests/test_direction_proposal_docs.py::test_s110_9_the_step_dedupes_both_titles_the_watch_reads_before_opening` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1803, a title closed as not planned read as declined, so the retro never reopens it (D-10) | `tests/test_retro_findings.py::test_a_proposal_closed_as_not_planned_reads_declined` |
| #2117, a read that met a transient error run once more | `tests/test_retro_findings.py::test_s112_11_a_retro_read_refused_by_a_limit_is_not_retried_by_retro` |
| f0830df21, the retro's dedupe itself | `tests/test_retro_findings.py::test_proposals_matching_an_open_issue_are_duplicates`, `tests/test_retro_findings.py::test_every_title_new_exits_zero` |
