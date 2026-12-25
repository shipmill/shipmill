# The plain text writes of `shipmill gh`

Spec 171's slice 23 (S-171-38, S-171-39): `issue|pr create`, `comment`, `edit`, `close` and `reopen`, and
their `gh api` forms, run as `ops.text_write` over `forge.gh_text`. A review has its text checked there and
goes on through `gh`; a pull request's opening is refused there ([its page](gh-pr-create.md)). What 0.409.0 printed and wrote for each of the
recorded calls is in `tests/fixtures/replay/gh_texts.json`, refusals and their codes included, and
`tests/test_s171_texts.py` holds the branch to it

## Changed cases

| Text or state | Before | Now | Test |
|---|---|---|---|
| An edit of a comment that is a question, or that would make one (#3310) | Written, so the options an answer picks from could change under it | `QUESTION_BY_OPERATION`, naming `decision ask` | `tests/test_s171_text_rules.py::test_3310_a_question_edited_by_hand_is_refused_naming_decision_ask` |
| An edit that drops or changes a pair the signed text opens with (#3316) | Written; the pair was gone and its item read as if never held | Refused by the pair's operation, with the two lines to keep. A session may still change its own verdict's word | `tests/test_s171_text_rules.py::test_3316_an_edit_keeps_the_pairs_its_text_opens_with`, `tests/test_s171_text_rules.py::test_3316_a_persons_text_and_a_pair_quoted_lower_down_hold_no_edit` |
| An edit that moves an owned pair out of the opening lines | Written: lower down it counts for nothing | Refused as a pair dropped | `tests/test_s160_status_holds.py::test_s160_3_an_edit_that_moves_a_quoted_pair_into_the_opening_run_is_refused` |
| A close as completed, or with no reason, of an issue whose newest verdict is wont-fix or postponed (#3229) | Closed as completed | `VERDICT_BY_OPERATION`, naming `--reason "not planned"`, by `gh` and by `api`, as the host and as the App | `tests/test_s171_text_rules.py::test_3229_a_refused_issue_closes_as_not_planned_alone`, `tests/test_s171_text_rules.py::test_3229_the_newest_verdict_decides_and_not_planned_or_a_duplicate_closes` |
| A close by `gh api` over a person's open step, as the App | Closed: only `gh issue close` was checked | Refused as `gh issue close` is | `tests/test_s171_text_rules.py::test_1313_a_close_by_api_over_a_persons_step_is_refused_as_the_app` |
| `needs-decision` moved by `gh api`'s label routes, as the App | Moved unread | Held to the question as `gh issue edit` is; labels in `--input` are refused | `tests/test_s171_text_rules.py::test_2830_the_label_moves_only_with_its_question_however_the_write_is_spelled` |
| `gh api` by POST on an item's or a comment's own path | Not read as an edit, so only a body's text was checked | Read as the PATCH it stands for | `tests/test_s171_text_rules.py::test_3229_a_close_by_api_is_held_whatever_its_method`, `tests/test_s171_text_rules.py::test_an_edit_by_post_keeps_what_an_edit_by_patch_keeps` |
| A state or a label from a file, a label by its id, a checked field in the endpoint's query, or a repo by its numeric id, in `gh api` | Sent unread | Refused before any read, naming the form to use | `tests/test_s171_text_rules.py::test_a_state_a_label_or_a_body_no_one_reads_is_refused` |
| A comment, label or close by `gh api` | The item cache kept its rows | The cache follows it as the `gh issue` form | `tests/test_s158_gh_routes.py::test_s171_39_a_comment_through_gh_api_drops_its_row_as_gh_issue_comment_does`, `tests/test_s158_gh_routes.py::test_s158_37_a_text_write_names_its_changes` |
| An edit of two bodies at once, and a text with a token | Refused | Refused before the write as before, in other words | `tests/test_s171_texts.py::test_s171_39_a_text_write_does_what_the_release_did` |
| A record or thread gh can't read before a write | Refused, each reader in its own words | Refused in one form: the path, gh's exit code, and that the write didn't run | `tests/test_agent_marker.py::test_s050_3_a_current_body_that_cant_be_read_exits_2` |

## Lost fixes

| Fix | Held by |
|---|---|
| #797, #798, the agent marker on each new text and kept by an edit | `tests/test_agent_marker.py::test_s050_1_a_create_hands_gh_one_marked_body`, `tests/test_agent_marker.py::test_s050_3_an_edit_never_marks_a_persons_record_nor_unmarks_an_agents` |
| #866, `--decided-in` and the write as the decider | `tests/test_decider_token.py::test_s051_7_issue_create_runs_as_the_decider_decided_in_names_and_the_flag_never_reaches_gh` |
| #1121, an endpoint read up to its query and fragment | `tests/test_s171_text_rules.py::test_1121_an_endpoint_is_read_up_to_its_query_and_fragment` |
| #1312, `needs-decision` goes on under a question alone, and comes off once it is settled | `tests/test_decision_label.py::test_1312_adding_the_label_without_a_question_exits_2`, `tests/test_decision_label.py::test_1312_removing_the_label_with_nothing_settling_the_question_exits_2` |
| #1331, the label under a question already answered | `tests/test_decision_label.py::test_1331_adding_the_label_after_its_question_was_answered_exits_2` |
| #1340, a person asked after the App | `tests/test_decision_label.py::test_1331_adding_the_label_after_its_question_was_answered_exits_2` |
| #1484, a pull request's question names its head | `tests/test_app_gh.py::test_1484_adding_the_label_under_a_question_not_naming_the_head_exits_2` |
| #1313, a close over a person's open sub-issue | `tests/test_stale_handoff.py::test_1313_closing_a_parent_with_an_open_persons_sub_issue_exits_2` |
| #1491, a relay that names its person bare | `tests/test_app_gh.py::test_1491_a_relay_naming_its_person_bare_exits_2_before_github` |
| #1947, #1962, #2729, a relay by hand, an edit and a close's comment included | `tests/test_app_gh_relay_question.py::test_s143_9_a_relay_by_hand_that_is_no_veto_never_reaches_the_question_hold`, `tests/test_s171_texts.py::test_s171_39_a_text_write_does_what_the_release_did` |
| F-1 of #2982, the relay's header with no marker | `tests/test_app_gh_relay_question.py::test_s143_9_a_bare_login_header_is_refused_by_relay_by_operation` |
| #1922, #2731, a question, a decision and an implement verdict by hand | `tests/test_s150_ask_decide.py::test_s150_12_a_record_by_hand_is_refused_before_any_read` |
| #1483, #2744, a pull request's origin lines kept, the issues path in any case included | `tests/test_pr_origin_lines.py::test_s119_6_an_issues_path_edit_of_a_pull_request_gets_the_current_lines_back`, `tests/test_pr_origin_lines.py::test_s119_6_the_edit_path_is_read_without_case` |
| #2202, #2830, a label's name read without case | `tests/test_s171_text_rules.py::test_2830_the_label_moves_only_with_its_question_however_the_write_is_spelled` |
| #2934, #3194, the cache follows a hand-run write, and none is made for it | `tests/test_s158_gh_routes.py::test_s158_37_a_route_in_a_checkout_with_no_item_cache_makes_none`, `tests/test_s158_gh_routes.py::test_s158_37_a_failed_write_drops_its_rows_and_the_listing_it_may_have_moved` |
| #2960, a pair no session writes, a pending review's submission included | `tests/test_s160_writer_guard.py::test_s160_3_a_hand_pair_of_each_kind_no_session_writes_is_refused_on_create`, `tests/test_s160_writer_guard.py::test_s160_3_a_pending_reviews_submission_with_a_hand_pair_is_refused` |
| #2986, #2988, `implement` and `spec_for` in an edit, against the text it replaces | `tests/test_s160_item_markers.py::test_s150_12_an_edit_that_writes_an_implement_verdict_into_a_comment_is_refused`, `tests/test_s160_item_markers.py::test_s160_3_an_edit_that_adds_or_changes_a_spec_for_pair_is_refused` |
| #3322, the `filed` pair of a new issue | `tests/test_s165_filed_pair.py::test_s165_2_shipmill_gh_issue_create_hands_gh_the_body_with_the_pair`, `tests/test_s165_filed_pair.py::test_s165_2_a_body_file_that_holds_a_filed_pair_is_refused` |
| #1372, #2067, the leak check reads the repo a write goes to, quietly | `tests/test_leaks.py::test_2067_a_write_naming_paths_prints_no_not_found_line` |
| #2490, #2681, a write is sent once and says when it may have gone through | `tests/test_app_gh_retry.py::test_2681_a_write_with_no_helper_still_gets_shipmill_ghs_own_line` |

Struck: `test_1313_the_close_names_its_issue` and
`test_s160_3_edited_args_reads_the_current_body_before_it_checks_the_pair`, which tested helpers that are
gone. The operation's own tests hold what they held
