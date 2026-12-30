# S-177: Numbers are reserved on GitHub, and each decision is a file of its own

status: built
serves: G-22

## Problem

shipmill/shipmill#2296. `script decisions add` and `script specs new` take the next number from the files of the
branch they run in, so two branches cut from the same `main` take the same `D-n` or spec number. The second to land
is renumbered, in its files, its citations and its pull request, sometimes after the maintainer approved the text.
`product add` and `review add-rule` do the same with their ids.

`docs/decisions.md` is also the file agents conflict in most: 26 of the 134 merge conflicts counted in 30 days to
2026-12-09, each of them two pull requests appending to its end.

The maintainer chose on the issue, on 2026-12-29: a number is reserved on GitHub when the command runs; each decision
is a file of its own; no `D-new` placeholder numbered at the merge; the same reservation for the ids of
`docs/product.md` and `REVIEW.md`, which stay single files; no reservation for a spec's criterion ids.

## Behaviour

Adds: `src/shipmill/domain/gate/reserved.py`, `src/shipmill/ops/ids.py`, `src/shipmill/forge/id_refs.py`
Adds: `src/shipmill/commands/script_ids_reserve.py`, `src/shipmill/views/script_ids_reserve.py`, `script ids reserve`
Adds: `src/shipmill/commands/script_ids_check.py`, `src/shipmill/views/script_ids_check.py`, `script ids check`
Adds: `src/shipmill/commands/script_decisions_split.py`, `src/shipmill/views/script_decisions_split.py`
Adds: `script decisions split`, `--unreserved`, `docs/decisions/`, `docs/decisions/D-250.md`

### 1. A number is a ref only one caller can create

A reserved number is the ref `refs/shipmill/ids/<prefix>-<n>` in the repo on GitHub, `n` without leading zeros:
`refs/shipmill/ids/D-250`, `refs/shipmill/ids/S-178`, `refs/shipmill/ids/G-27`. There are seven series, one per
prefix: `D` (decisions), `S` (specs), `G`, `N`, `U`, `Q` (the direction) and `I` (the review rules, one series for all
the `REVIEW.md` files of a repo).

GitHub creates a ref once: the second create of the same name is refused with HTTP 422. The ref points at the default
branch's commit the command just fetched. Nothing reads where it points, so no commit is made for it, unlike a claim
(spec 102). No command moves or deletes one: a number is used up for good, and one whose branch was abandoned
is a gap.

`script decisions add`, `script specs new`, `product add` and `review add-rule` take their number so:

1. Everything they can refuse without a number is refused first, so a mistyped option uses none up
2. They fetch the default branch, and list the series' refs with `git ls-remote`
3. The candidate is one above the highest `n` of the series among the refs, the working tree, and the fetched
   default branch. For the direction and the review rules, the two histories count too, as S-024-15 has it, so a
   retired id isn't reused
4. They create the candidate's ref through the writer every write goes through, as the identity the config
   sets. A 422 means another caller has it: they try the next number
5. They write the file

Any other failure of the create stops the command with exit 2 and no file written, as `docs/retry-policy.md` has it for
a failed `create_ref`; the ref isn't read back. If it was created all the same, its number is a gap, and a rerun takes
the next one. A result gains `reserved`, true or false.

Tried on 2026-12-29 in this repo, as the App, under throwaway refs deleted afterwards: five callers
started at once each took a number of their own, every loser getting the 422; `git ls-remote` lists the refs without
credentials in a public repo; `git fetch` brings none of them; no workflow started; and the branch ruleset doesn't
reach them.

### 2. When no ref can be created

Offline, in a folder with no GitHub origin, or where no identity may write (no App key on the host, no `[agents]`
identity chosen, `identity = "none"`), the four commands exit 2, write no file, and name `--unreserved`. With
`--unreserved` they take the number as today, from the working tree and, for the direction and the review rules, the
current branch's history, make no call to GitHub, and answer `reserved: false`. They never fall back to it
on their own: a number that only looks reserved is how two branches get the same one.

In a fork the origin is the fork, where a reservation says nothing about this repo. A contributor uses
`--unreserved`, and a session of the repo reserves the number on review.

`script ids reserve <id>...` reserves numbers already written: a fork's, one taken offline, or one an open pull
request held before this shipped. For each it creates the ref, unless the ref is there or the fetched default branch
already uses the number; then it is `taken`, and the pull request has to renumber. It exits 0 when it reserved every
id given, and 1 when one was taken.

### 3. CI refuses a number nobody reserved

`script ids check [--base <ref>]` (default `origin/main`) lists each number of the seven series that the working tree
has and its merge-base with the base lacks (for a review rule, that the same file lacks), and exits 1 naming each one
that has no ref, with the `script ids reserve` command that settles it. It reads the refs with `git ls-remote`, so CI
needs no token beyond the checkout's, and makes no read when the change adds no number. A number that was there
before is never asked about, so no repo has to reserve its old ones.

It says that a number was reserved, not by whom. Two branches that hold one number all the same, because one was
written by hand, still meet when the second is rebased: on the same decision file, or on a repeated spec or item id,
which `script specs check`, `product check` and `review check` refuse.

`.github/workflows/ci.yml` runs `script ids check` and `script decisions check` beside `script specs check`. Another
repo adds the line to its own CI; without it nothing changes there but the four commands.

`script decisions check` no longer asks that ids run 1..n in order. It asks that no id is there twice, and a gap or
another order is no problem.

### 4. Each decision is a file

A repo's decisions log is the folder `docs/decisions/` when it holds a `D-<n>.md`, and otherwise the single file it is
today, `DECISIONS.md` or `docs/decisions.md`. `docs/decisions/D-250.md` holds that one entry as the single file holds
it, its `## D-250: <title>` heading included, so there is one grammar for both. The name is the number alone: the path
follows from the id, and two branches that hold one number conflict in git instead of landing side by side.

`docs/decisions.md` stays as the page that says what the log is and how a rule changes, with no entry in it, so
`docs/product.md`'s Q-5 and the links to it hold. `script decisions check` refuses a log that has entries in both
forms, a file whose name isn't its entry's id, and a file with more than one entry.

- `script decisions add` writes the new entry's file, and with `--supersedes D-n` adds the `Superseded by` line to that
  decision's file. In a repo with no log it starts the folder, and the page beside it. In a repo with a single-file
  log it appends to that file, as today, with a reserved number
- `script decisions split` turns a single-file log into the folder and the page: every entry byte for byte, by number.
  It refuses a log that doesn't pass `script decisions check`, and one already split. It runs only when someone runs
  it; the single-file log stays supported
- Everything that reads the log reads either form: `script decisions find` and `check`, `script specs check` and
  `contradictions`, `spec open`, `decide classify`, and the merge gate. `--file` and `--decisions` take the folder too.
  Where a line of the log is named, as in S-099-5, it is the entry's file and the line in it. The log at a commit is
  read with one git call, not one per file
- `docs/decisions/**` joins the `controls` paths of `src/shipmill/ops/earned_landing.py`, where `docs/decisions.md` is

This repo's log is split in the pull request that builds this part. An open pull request that still appends to
`docs/decisions.md` then conflicts there when it is rebased, and its entry moves to a file. A built spec that says
`docs/decisions.md` holds a `D-n` is read from then on as the log holding it, and the tests that prove it read the log.

The skills drop the rule that a pass records its decisions in one pull request because ids collide, and the search for
an open pull request that edits the log (`skills/github-issue-triage/references/design-gate.md`).

### 5. What goes of the renumbering carry-over

An approval survives today when a rebase renumbered a `D-n` the pull request claims (D-49, D-81, D-233). A reserved
number never changes, so that part goes, last, once no open pull request holds an unreserved `D-n`: `moved_ids`,
`renumbering`, `claimed` and `renumbered` of `src/shipmill/domain/gate/renumbering.py`, `only_renumbered` of
`src/shipmill/domain/gate/patch.py`, and what `src/shipmill/host/same_change.py` and
`src/shipmill/domain/gate/same_spec.py` do with them. An unreserved `D-n` that is renumbered after an approval asks
again.

These stay:

- D-140's reading of a criterion id a rebase renumbered, since criterion ids are not reserved
- the comparison of a single-file log entry by entry, for the repos that keep one
- every other format-only reading of D-81, D-136, D-209 and D-233

### 6. The slices, and the decisions they record

1. Sections 1 to 3. Once it is released, `script ids reserve` runs for each number an open pull request holds
2. Section 4, after 1
3. Section 5, after 2

Slice 1 records a new decision: numbers are reserved as refs, which are never deleted. Slice 3 records one that refines
D-49, D-81 and D-233: a renumbered `D-n` is a change like any other. Until slice 3 lands, those three stand as they are.

Files, besides the ones added: `src/shipmill/commands/script_decisions_add.py`,
`src/shipmill/commands/script_decisions_check.py`, `src/shipmill/commands/script_decisions_find.py`,
`src/shipmill/commands/script_specs_new.py`, `src/shipmill/commands/script_specs_check.py`,
`src/shipmill/commands/script_specs_contradictions.py`, `src/shipmill/commands/product_add.py`,
`src/shipmill/commands/review_add__rule.py`, `src/shipmill/commands/spec_open.py`,
`src/shipmill/ops/decision_add.py`, `src/shipmill/ops/spec_new.py`, `src/shipmill/ops/direction_edit.py`,
`src/shipmill/ops/rubric_edit.py`, `src/shipmill/ops/earned_landing.py`, `src/shipmill/host/decision_file.py`,
`src/shipmill/host/spec_folder.py`, `src/shipmill/host/line_files.py`, `src/shipmill/host/spec_code.py`,
`src/shipmill/host/change_base.py`, `src/shipmill/host/same_change.py`, `src/shipmill/domain/gate/decision_log.py`,
`src/shipmill/domain/gate/spec_format.py`, `src/shipmill/domain/gate/spec_names.py`,
`src/shipmill/domain/gate/renumbering.py`, `src/shipmill/domain/gate/same_spec.py`, `src/shipmill/domain/gate/patch.py`,
`src/shipmill/forge/claim_refs.py`, `src/shipmill/views/script_decisions_find.py`, `.github/workflows/ci.yml`,
`skills/`, `docs/`, `CLAUDE.md`, `README.md` and the tests of these.

## Acceptance criteria

- S-177-1: `script decisions add`, `script specs new`, `product add` and `review add-rule` each create `refs/shipmill/ids/<prefix>-<n>` before they write their file, `n` being one above the highest of the series among the refs, the working tree, the fetched default branch and, for the direction and the review rules, the two histories, and their result says `reserved: true`
- S-177-2: when the create of a number's ref is refused because it exists, the command takes the next number, so two callers that read the same refs and files end with two different numbers
- S-177-3: a refusal that needs no number (a missing option, a bad slug, a log or a file that fails its check) creates no ref
- S-177-4: a create that fails for any reason but the ref being there exits 2 and writes no file
- S-177-5: `product add` and `review add-rule` skip an id retired on the current branch or on the fetched default branch, reserved or not
- S-177-6: with no GitHub origin, no network, or no identity that may write, each of the four commands exits 2, writes no file and names `--unreserved`; with `--unreserved` it takes the number it takes today, calls GitHub for nothing, and says `reserved: false`
- S-177-7: `script ids reserve` creates the ref of each id given and exits 0; an id whose ref is there, or that the fetched default branch uses, reads `taken`, and the command exits 1
- S-177-8: `script ids check` exits 1 naming each number the working tree has and its merge-base with the base lacks that has no ref, with the `script ids reserve` command for it; it exits 0 when all are reserved, and lists no refs when there is no new number
- S-177-9: `.github/workflows/ci.yml` runs `script ids check` and `script decisions check` on a pull request
- S-177-10: `script decisions check` accepts a gap and ids out of order, and refuses an id that is there twice
- S-177-11: `script decisions add` in a repo whose log is the folder, or that has no log, writes `docs/decisions/D-<n>.md` with that entry alone, and with `--supersedes` adds `Superseded by` to the superseded decision's file; no other decision's file changes
- S-177-12: `script decisions add` in a repo with a single-file log appends to that file with a reserved number
- S-177-13: `script decisions split` writes each entry of a single-file log byte for byte to `docs/decisions/D-<n>.md` and leaves the single file with its text before the first entry; it exits 2 and writes nothing for a log that fails `script decisions check` or is already split
- S-177-14: `script decisions check` refuses entries in both forms, a file whose name isn't its entry's id, and a file with more than one entry
- S-177-15: `script decisions find`, `script specs check`, `script specs contradictions`, `spec open`, `decide classify` and the merge gate give the same answer for a log as one file and as the folder, save the file and line named
- S-177-16: the log at a commit is read from the folder with a number of git calls that doesn't grow with the number of decisions
- S-177-17: this repo's log is the folder, holds every decision `docs/decisions.md` held with its text unchanged, and passes `script decisions check`; `docs/decisions.md` has no entry
- S-177-18: a pull request that changes a file under `docs/decisions/` is `controls` in `src/shipmill/ops/earned_landing.py`
- S-177-19: the skills and docs name both forms of the log, and no longer ask that a pass's decisions go in one pull request because ids collide
- S-177-20: an answered pull request whose own `D-n` was renumbered since asks again, and one whose criterion id a rebase renumbered still doesn't
- S-177-21: `moved_ids`, `renumbering`, `claimed`, `renumbered` and `only_renumbered` are gone from `src/shipmill/domain/gate/renumbering.py` and `src/shipmill/domain/gate/patch.py`, and nothing in `src/shipmill/` imports them
- S-177-22: the log holds the two decisions of section 6, the second refining D-49, D-81 and D-233

## Out of scope

- Reserving criterion ids (`S-NNN-k`), and splitting `docs/product.md` or `REVIEW.md`: the maintainer's choice
- A number given at the merge, such as `D-new`: it changes the text after its approval
- Who reserved a number, and giving an abandoned one back
- Reserving the numbers in use before this ships, and removing the single-file log
- The plan items' `W-n`, which live in one issue

## Decisions relied on

- D-49, D-81, D-233: refined in slice 3, as section 6 says
- D-136, D-140, D-209: kept
- D-172: the sweep deletes claims alone, and no ref under `refs/shipmill/ids/`
- D-174: `docs/retry-policy.md` rules the fetch, the listing and the create
- D-34: only the maintainer changes the direction, so `docs/product.md` isn't edited here
- D-227: every write goes through the writer, and the spec names the files its builds may edit
- D-208: a test passes its hub in, and never monkeypatches

## Issues

- shipmill/shipmill#3803: S-177-1, S-177-2, S-177-3, S-177-4, S-177-5, S-177-6, S-177-7, S-177-8, S-177-9, S-177-10, S-177-12
- shipmill/shipmill#3804: S-177-11, S-177-13, S-177-14, S-177-15, S-177-16, S-177-17, S-177-18, S-177-19
- shipmill/shipmill#3805: S-177-20, S-177-21, S-177-22

## Verification

Checked with the pull request that adds this section: every test file named below ran and passed. Each line gives the
pull request that built it. Since then `script decisions` is named `adr` (shipmill/shipmill#3826), `script specs` is
`spec` (shipmill/shipmill#3825) and `decide` is `zone` (shipmill/shipmill#3827); the criteria keep the names they were
written with.

- S-177-1: shipmill/shipmill#3819: `tests/test_s177_reserved_numbers.py`: each of the four commands creates its
  number's ref before its file, above every number in use, holds
- S-177-2: shipmill/shipmill#3819: `tests/test_s177_reserved_numbers.py`: two callers that read the same refs take two
  numbers, holds
- S-177-3: shipmill/shipmill#3819: `tests/test_s177_reserved_numbers.py`: a refusal that needs no number creates no
  ref, holds
- S-177-4: shipmill/shipmill#3819: `tests/test_s177_reserved_numbers.py`: any other failure of the create exits 2 with
  no file, holds
- S-177-5: shipmill/shipmill#3819: `tests/test_s177_reserved_numbers.py`: an id retired on either branch is skipped,
  holds
- S-177-6: shipmill/shipmill#3819: `tests/test_s177_reserved_numbers.py`: without a way to reserve each command stops,
  and `--unreserved` counts as before, holds
- S-177-7: shipmill/shipmill#3819: `tests/test_s177_reserved_numbers.py`: `script ids reserve` creates each ref, and a
  taken id exits 1, holds
- S-177-8: shipmill/shipmill#3819: `tests/test_s177_reserved_numbers.py`: `script ids check` names each new number
  without a ref, and reads no refs without one, holds
- S-177-9: shipmill/shipmill#3819: `tests/test_s177_reserved_numbers.py`: CI runs both checks on a pull request, holds
- S-177-10: shipmill/shipmill#3819: `tests/test_s177_reserved_numbers.py`: a gap and any order pass, an id twice is
  refused, holds
- S-177-11: shipmill/shipmill#3866: `tests/test_s177_decision_files.py`: an entry is a file of its own, and no other
  decision's file changes, holds
- S-177-12: shipmill/shipmill#3819: `tests/test_s177_reserved_numbers.py`: a single-file log gets the entry with its
  reserved number, holds
- S-177-13: shipmill/shipmill#3866: `tests/test_s177_decision_files.py`: the split keeps each entry byte for byte, and
  refuses with nothing written, holds
- S-177-14: shipmill/shipmill#3866: `tests/test_s177_decision_files.py`: an entry in the wrong place is refused, holds
- S-177-15: shipmill/shipmill#3866: `tests/test_s177_decision_files.py`: every reader answers alike for both forms,
  holds
- S-177-16: shipmill/shipmill#3866: `tests/test_s177_decision_files.py`: the git calls don't grow with the log, holds
- S-177-17: the pull request that adds this section: `tests/test_s177_decision_files.py`: this repo's log is the
  folder and passes its check. Its 259 entries were compared with the single file's: each is the same text byte for
  byte, holds
- S-177-18: shipmill/shipmill#3866: `tests/test_s177_decision_files.py`: a change to the log is `controls`, holds
- S-177-19: shipmill/shipmill#3866: `tests/test_s177_decision_files.py`: the skills and docs name both forms, holds
- S-177-20: shipmill/shipmill#3874: `tests/test_specs.py`, `tests/test_pr_gate.py`, `tests/test_s171_gate_answers.py`
  and `tests/test_answer_per_ask.py`: a renumbered decision asks again, a renumbered criterion doesn't, holds
- S-177-21: shipmill/shipmill#3874: `tests/test_s177_decision_files.py`: the carry-over is gone, holds
- S-177-22: shipmill/shipmill#3874: `tests/test_s177_decision_files.py`: the log holds D-252 and D-257, holds
