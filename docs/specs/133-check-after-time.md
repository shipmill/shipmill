# S-133: A check that can run only after a time waits for it, and the gate reads it again then

status: built
serves: G-23

## Problem

A `## Check` (spec 042) may say when it can run: shipmill/shipmill#2173's reads "once the
first release that carries #2040's work has been out for at least 14 days". `triage_state.py`
reads such an issue VERIFY_DUE as soon as its holds close (or its own pull request merges,
#1671), so the gate hands it in tier 6 to a session that can only note the date. On
2026-12-08 07:22 UTC the gate handed #2173, whose check can't run before 2026-12-21 06:16 UTC;
the session wrote the date in its status comment (spec 090), which `triage_state.py` doesn't
read, so #2173 kept reading VERIFY_DUE and every later hand until that date finds the same
thing (shipmill/shipmill#2453).

The existing ways out don't fit. The check-waiting comment (#740) hands the check to a person,
and only on the maintainer's "leave it open" answer, so the session would ask a question the
calendar answers (against G-22). Spec 042 left "waiting a set time after a deploy before
checking" out of scope because `shipmill operate` bakes an environment; a check that names
its own time is not a bake.

This is part of the G-23 outcome, shipmill/shipmill#2363: the gate starts only what can start
and wakes a waiting hand when its cause clears. Here the cause is the clock.

## Behaviour

A session that finds a check it can't run before a time the check itself names (a release's
age, a window of days after a merge) records that time in a **check-after comment**: a comment
whose first line is `<!-- shipmill:check-after <YYYY-MM-DDTHH:MM:SSZ> -->`, a UTC time with
seconds, followed by one sentence saying what in the check names that time. It is a marker
comment, so it is a new comment, not the status comment (spec 090), posted through
`shipmill gh issue comment <n> --body-file <file>`.

`triage_state.py` (`skills/github-issue-triage/scripts/triage_state.py`) reads it in
`parent_check`, for every issue `parent_check` reads (a parent with a check whose holds all
closed, an issue with a check whose own work merged, a project's check issue), beside the
check-waiting comment of `check_waiting`:

- A check-after comment counts when it is by a trusted author (an OWNER, MEMBER, or
  COLLABORATOR or the `--bot-login`, D-16), came after the newest close among the issue's
  holds or merge among its pull requests (the `ends` `parent_check` reads today), and no
  trusted check-failed, verified, or check-waiting comment came after it; of several that
  count, the newest
- Where the issue would read VERIFY_DUE or CHECK_FAILED and a check-after comment counts
  whose time is later than now, it reads **BLOCKED** with the note
  `check waits until <YYYY-MM-DDTHH:MM:SSZ> <shown>` (`<shown>` the holds' or pull requests'
  note `parent_check` is given). BLOCKED is not a triage action, so `watch_state.py` lists no
  VERIFY_DUE row for it and the script's exit code counts it as it counts any BLOCKED issue.
  A check-waiting comment that counts still reads WITH_PERSON first, as today
- Once its time is now or earlier, the issue reads as it would without the comment
  (VERIFY_DUE, or CHECK_FAILED after a trusted check-failed comment that came after the
  check-after comment)
- A first line that starts `<!-- shipmill:check-after` but whose time isn't one UTC time in
  that exact shape counts as no check-after comment, and the issue's VERIFY_DUE note ends
  with `check-after unreadable`, so the session posts a readable one
- A child that closes, or a pull request that merges, after the comment moves `ends` past it,
  so it no longer counts, as for a check-waiting comment

The gate reads the issue again at that time with no change on GitHub: `triage_state.py
--patch`'s kept reading of the issue (spec 103) sets `due` to the check-after time while it
reads BLOCKED on it, the earliest of it, a veto window's end (`window_due`) and
`parked_at`, so the first patched read at or after that time reads the issue again and the
gate's next walk hands it VERIFY_DUE. The gate writes nothing to GitHub to wake it (D-111).

The skill says when to write one: `skills/github-issue-triage/references/triage-rubric.md`
(A parent's check) gains the outcome "the check can't run before a time it names: post the
check-after comment with that time, and nothing else", and
`skills/github-issue-triage/references/comments.md` (A parent's check) gains its template.
`skills/github-issue-triage/SKILL.md`'s VERIFY_DUE line names it. The time is the one the
check names, worked out from what the session read (a tag's date, a merge's), never a guess:
a check whose time the session can't work out yet (the release that carries the work isn't
tagged) gets no check-after comment, and reads as the rubric says today for a change that
hasn't reached production: no marker comment and no close.

Adds: `<!-- shipmill:check-after`, `check waits until`, `check-after unreadable`

## Acceptance criteria

- S-133-1: an issue with a `## Check` whose children all closed and a check-after comment by the `--bot-login` after the newest close, with a time later than now, reads BLOCKED in `triage_state.py` with the note starting `check waits until <time>` followed by the children's progress, and is not counted as an action
- S-133-2: the same issue with the comment's time now or earlier reads VERIFY_DUE as without the comment, and with a trusted check-failed comment after the check-after comment reads CHECK_FAILED
- S-133-3: a check-after comment by an outsider (a CONTRIBUTOR or NONE association that isn't the `--bot-login`), one posted before the newest close, or one followed by a trusted check-failed, verified, or check-waiting comment, leaves the issue reading as without it
- S-133-4: an issue with a `## Check` and no sub-issue whose own pull request merged, and a project's check issue whose work is done, each read BLOCKED `check waits until <time>` on a counting check-after comment with a future time, as a parent does
- S-133-5: a check-waiting comment that counts reads WITH_PERSON whether a check-after comment counts or not
- S-133-6: a check-after first line whose time isn't one `YYYY-MM-DDTHH:MM:SSZ` UTC time (a date alone, an offset, trailing text) counts as no check-after comment, and the issue's VERIFY_DUE note ends with `check-after unreadable`
- S-133-7: `triage_state.py --patch` keeps a BLOCKED `check waits until <time>` reading with `due` set to that time (the earliest of it, a veto window's end and `parked_at`), and a patched read at or after that time with no issue changed since reads the issue again, as VERIFY_DUE
- S-133-8: over one scripted forge, a parent with a check reads VERIFY_DUE when its children close, BLOCKED after the bot's check-after comment with a future time, and VERIFY_DUE again in a patched read once the time passes, with no write to the forge between the two reads
- S-133-9: `triage-rubric.md` and `comments.md` (A parent's check) and `SKILL.md`'s VERIFY_DUE line name the check-after comment and its marker, and say it is posted only for a time the check names and the session worked out

## Out of scope

- An upstream report's check in `upstream_state.py` (S-042-7): the coordinator reads it as before; a dated wait there can follow when a report needs one
- A person's item's `## Check` (spec 036): it is checked after its done report, which already comes when the person says so
- A limit on how far ahead the time may be: the time is the check's own; a wrong one is undone by a newer check-after comment or a check-failed one
- `shipmill status --item` and `queue` wording for the new note: they show the BLOCKED reading as they show any
- The outcome markers of the gate's hands (shipmill/shipmill#2353, its spec in shipmill/shipmill#2381): those say why a hand left its subject unmoved; this is a reading of the issue itself, which the gate's hand follows

## Decisions relied on

- D-16
- D-61
- D-111
- D-116

## Issues

- shipmill/shipmill#2615: S-133-1, S-133-2, S-133-3, S-133-4, S-133-5, S-133-6, S-133-9
- shipmill/shipmill#2616: S-133-7, S-133-8

## Verification

Checked on main at 3236d3cd plus the pull request closing shipmill/shipmill#2616 (#2615 closed
by #2618). The tests naming each criterion pass there (`tests/test_check_after.py`, with
`tests/test_triage_patch.py`, `tests/test_gate_patch.py` and `tests/test_spec103_docs.py`
unchanged and passing). Every run read a fake forge; nothing ran against GitHub.

- S-133-1: read `parent_check` and `check_after`, BLOCKED `check waits until <time> <shown>` while the counting comment's time is later than now, and `ACTION` without BLOCKED; `test_s133_1_*`, including the script's run exiting 0 with that note, passing; holds
- S-133-2: read `parent_check`'s `after.at <= now` branch, VERIFY_DUE with the plain note, and `check_after` ending a comment at a later check-failed one; `test_s133_2_*`, at the time itself and after, passing; holds
- S-133-3: read `check_after`'s `by_trusted` (D-16) and `newest` filter and its reset on a check-failed, verified or check-waiting first line; `test_s133_3_*`, comparing each case with the same issue without the comment, passing; holds
- S-133-4: read `classify_open`'s `parent_check` calls for an issue whose own work merged (`own_work`) and `project_check`'s, each given the time; `test_s133_4_*`, passing; holds
- S-133-5: read `parent_check`, which returns `check_waiting`'s WITH_PERSON before reading `check_after`; `test_s133_5_*`, with the comments in either order, passing; holds
- S-133-6: read `CHECK_AFTER_LINE` and `check_after_time`, a full match parsed with `strptime`; `test_s133_6_*`, each malformed line and an outsider's, passing; holds
- S-133-7: read `check_after_due`, which reads the time of a BLOCKED `check waits until <time>` note alone, and `kept_due`, the earliest of it, `window_due` and `parked_at`, in `main`'s kept reading; `plan_reread` reads again a reading whose due is now or earlier; `test_s133_7_*`, including a real `--patch` run that keeps the time as `due` and prints none, passing; holds
- S-133-8: `test_s133_8_*` runs the script three times over one fake forge: VERIFY_DUE with the children closed, BLOCKED by number after the bot's check-after comment, then, with the forge file unchanged and nothing changed since, the parent read again by number as VERIFY_DUE once the wall clock passed the time; passing; holds
- S-133-9: read `triage-rubric.md` and `comments.md` (A parent's check) and `SKILL.md`'s VERIFY_DUE line; `test_s133_9_*`, passing; holds
