# Credit and origin: changed cases and lost fixes

Spec 171 slice 3 (#3512) moves who decided a pull request, with the trailers that name them, from
`credit.py` to `domain/items/credit.py`, GitHub's records of it from `github.py` to
`forge/credit_reads.py`, and a change's origin from `credit.py` and `app_gh.py` to
`domain/items/origin.py`. It moves no command. Every test written before the move stays, on the new
names, but for one that held two copies of three constants equal, which are now one

## Changed cases

On every other text the credit reads what it read before
(`tests/test_s171_credit_origin.py::test_s171_11_the_fourth_reading_is_the_credits_own_of_before`), and
the origin's lines are the same bytes
(`tests/test_s171_credit_origin.py::test_s171_11_the_origin_lines_are_written_byte_for_byte`)

| Text | Before | Now | Test |
|---|---|---|---|
| `Fixes #` and more than 18 digits in the body of a pull request about to be opened | The number, and past 4,300 digits a `ValueError` | Names nothing, as in the other three readings | `tests/test_s171_credit_origin.py::test_s171_11_changed_a_number_past_18_digits_names_nothing` |
| `ſhipmill-Session:`, a key written with the long s | `shipmill gh` raises `KeyError` | Not an origin line | `tests/test_s171_credit_origin.py::test_s171_11_changed_a_key_with_a_folded_letter_is_no_origin_line` |

## Lost fixes

The fixes in `git log` over `credit.py` and over the origin part of `app_gh.py`, each with the test
that holds it after the move, and #2631, which this slice fixes

| Fix | Held by |
|---|---|
| #785, a comment after an approval keeps the approval | `tests/test_credit.py::test_s049_3_a_comment_after_an_approval_keeps_it_as_github_reads_it` |
| #790, the answerer, the issue's author and the accepter are credited too | `tests/test_credit.py::test_s049_7_the_sources_run_in_the_specs_order_and_the_first_names_a_person` |
| #801, a record with the agent marker credits nobody | `tests/test_credit.py::test_s050_12_only_the_unmarked_records_get_the_trailer_on_the_merge` |
| #416, a keyword quoted mid-line or in code closes nothing in a body to be sent | `tests/test_decider_token.py::test_s051_7_a_keyword_in_code_or_mid_line_closes_nothing` |
| #1491, a relay names its person by its marker alone | `tests/test_credit.py::test_s049_4_a_legacy_relay_header_names_nobody` |
| #1817, an accept the App labelled credits the maintainer its relay names | `tests/test_credit.py::test_s108_10_a_relayed_accept_the_app_labelled_credits_the_maintainer_it_names` |
| #2250, an assisted merge names its decider whoever opened the pull request, and the App only when it didn't | `tests/test_person_write.py::test_s051_11_a_pull_request_its_decider_opened_merges_as_them_naming_them_and_the_apps_bot` |
| #2623, a merge carries its pull request's origin once, after any credit | `tests/test_merge_origin.py::test_s119_7_a_merge_carries_exactly_one_of_each_line_after_any_credit` |
| #2631, the maintainer's hand merge of a `never` zone's pull request read as `unknown` | `tests/test_skills_merge_origin.py::test_2631_the_never_zones_hand_merge_carries_its_origin` |
| #2744, an edit at the issues path keeps a pull request's origin | `tests/test_pr_origin_lines.py::test_s119_6_an_issues_path_edit_of_a_pull_request_gets_the_current_lines_back` |
| #2844, a label's name is compared without case | `tests/test_label_name.py::test_s151_6_credit_keeps_the_spelling_and_holds_the_lowercase_names` |
| #3299, an author with write access is trusted where the association reads NONE | `tests/test_s171_credit_origin.py::test_3299_the_credit_trusts_an_author_by_write_access` |
