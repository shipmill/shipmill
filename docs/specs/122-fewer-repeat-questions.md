# S-122: Fewer repeat questions: an answer carries per ask, accepted plans' work and the files a spec names ask nothing new

status: built
serves: G-1

## Problem

On 2026-12-06, 14 `needs-decision` questions waited on the maintainer in this repository: 8 in
`scope`, 3 in `rule-departure`, 2 in `security`, 1 a `triage-verdict` check
(shipmill/shipmill#2258). About 9 of them asked nothing the maintainer had not already decided:

- A question asked again after a rebase. #2011 asked the same `security` question three
  times (answered `1` on 2026-12-03, 2026-12-05 and 2026-12-06) about one `[[version_lines]]`
  entry that never changed (shipmill/shipmill#2257); each new head came from a
  `uvx shipmill==` pin moved after a release (0.215 to 0.232 to 0.236.1). D-131 carries an accepting answer to a new
  head only for spec 085's `files:` lines and says "Security and protected-path asks are not
  files: lines and still ask at every head the answer doesn't cover"; D-108 carries an answer
  only when the change since it is exactly main's. A spec approval or a departure from an
  approved spec is asked again the same way, as on #2113, whose new criterion's id S-091-13
  was taken on main and renumbered, and #2097 and #2126
- A pull request drifts while it waits. It carries a `uvx shipmill==` pin, releases move
  main's pins several times a day (0.232.0 to 0.236.1 within a day), and while the answered
  pull request waits for its review (D-132) and its land, a release lands and its head changes
- A spec of work the App filed while carrying out a plan the maintainer accepted reads as
  `scope`, since D-88 counts only accepted opportunities and issues the maintainer filed
  (#2240, #2242, #2246, #2126)
- A `files:` question about a file the approved spec itself names: its test file
  (#2245, `tests/test_status_records.py`) or the command-line entry point its criteria run
  through (#2243, `src/shipmill/cli.py`), which triage's `Files:` line left out

Each repeat costs another wait, about 15 h at the median (D-131's figure), and trains the
maintainer to answer without reading. This spec narrows what reaches the maintainer in five
separable points, (a) to (e), each the maintainer's to take or drop. D-48's floors stay:
`scope` and `rule-departure` never go below `ask`, `security` never below `notify`.

## Behaviour

Adds: `tests/test_answer_per_ask.py`, `tests/test_accepted_plan_work.py`, `tests/test_spec_named_files.py`, `answer carried over from <sha7>: the asked files' own change is the same`, `answer carried over from <sha7>: only main's changes and pins moved to <version> since`

### Terms

- **Answered head** (A): the head a needs-decision question names in full on its
  `<!-- shipmill:head <sha> -->` line, whose newest trusted answer takes the recommended
  option, read by spec 055's rules (`acceptance` in
  `skills/github-pr-triage/scripts/pr_gate.py`). **Judged head** (H): the pull request's
  current head
- **A file's own change at a head**: the lines `git diff` removes and adds for that file from
  the head's merge-base with the base, sorted, its mode lines kept, as `line_changes` and
  `Since.same` read it for D-131. A binary file, or a git read that fails, has no own change
  that compares equal (fail closed)
- **Pin**: the text `uvx shipmill==` and the version after it, the run of digits, letters,
  `.`, `+`, and `-` that follows. **Plugin version**: the `version` that
  `.claude-plugin/plugin.json` names at H's merge-base with the base
- **Not covered**: the answer covers neither H itself, nor a head with S-055-6's same change,
  nor a head S-055-20 (D-108) or (a) carries it to. Today every ask then stays, with
  `needs-decision: answered at <sha7>, and the change differs since`. Points (a) and (e)
  change only that case

### (a) An answer carries over main's change and pins moved to the plugin version

When neither S-055-6 nor S-055-20 covers H, an accepting answer at A also covers H when the
change between A and H is main's change, as S-055-20 compares it, plus pins moved to the
plugin version, and nothing else. It carries the whole answer, like S-055-20: every ask it
lifted at A, `security` and `protected` included, and the asks of every other zone, the
spec asks of (e), and spec 085's `files:` lines. `pr_gate.py` reads it file by file on
`git diff A H`:

- It first sets aside the lines that match main's change between the two merge-bases, as
  S-055-20 matches them
- Every line left must belong to a pin pair: in one change block of a hunk (a run of removed
  lines followed directly by a run of added lines of the same length), the removed and the
  added line at the same offset in their runs, counting every line of the block. The two
  lines are equal once each pin's version is set aside, carry the same number of pins, differ
  in at least one version, and every pin on the added line names the plugin version
- Anything else asks again, with `needs-decision: answered at <sha7>, and the change differs
  since`: a line left that is in no pin pair, a pair that differs anywhere but a pin's
  version, a pin moved to another version, a line moved within its file or to another file,
  a line kept with the same text under another TOML table or YAML job (it reads as a removed
  and an added line in different blocks), a binary file, a git read that fails, a base whose
  `.claude-plugin/plugin.json` is missing or names no `version`, and a question naming no
  head
- An approved or built spec the pull request edits must still pass `specs.py same-approval`
  between A and H, as S-055-20 requires, and a `never` zone is still MAINTAINER_ONLY
  whatever the answer (S-055-11)
- A `files:` line lifts, as S-055-20 says, for a file whose own change is the same at A and
  at H once its pin pairs are set aside

A pin moved by a release on main's own lines is main's change already; the pair covers a pin
on a line the pull request itself adds or rewrites, which a rebase after a release moves.
Nothing carries per path, and the only comparison that ignores where a line sits stays
D-108's reading of main's change.

This departs from D-108's "any other difference asks again" and from the last sentence of
D-131, "Security and protected-path asks are not files: lines and still ask at every head the
answer doesn't cover", only by the pin pairs above: the build records a `D-n` that supersedes
D-108 and D-131 for them and amends S-055-20 by name.

### (b) An answered pull request lands first

`skills/github-ship-watch/scripts/watch_state.py`'s `PRS_OPEN` row keeps the pull requests it
lists today (none that NEEDS_DECISION, UNTRUSTED, PRS_PARKED, or the land window's queue
holds) and its `#N` detail, with no other word, so the walk's subjects (`src/shipmill/walk.py`,
spec 061) read it as before. It only changes their order: first each one labelled
`needs-decision` whose newest question has a trusted reply, by that reply's time, oldest first
(the read NEEDS_DECISION already makes, so no new read), then the others as today.
`skills/github-pr-triage/references/landing.md` keeps its order (stacks first, D-96, then "the
oldest answered decision first") and adds that a pass records its review (D-132) of an
answered pull request before it reviews any unanswered one, so a release that moves main has
less time to make it rebase.

### (c) Work the App filed under an accepted plan or opportunity is accepted work

`accepted_issue` in `src/shipmill/classify.py` reads a `Spec for #N` issue as accepted, so
the spec reads `accepted-spec` rather than `scope` (D-88, spec 067), also when the issue is
open, filed by the App or carrying the agent marker (D-62), and its parent, read through
GitHub's sub-issues API, is an issue of the same repository that is either:

- open and labelled `opportunity` and `planned` (an accepted opportunity, D-10), or
- labelled `goal-plan` and read `PLAN_ACCEPTED` or `PLAN_FILED` by
  `skills/product-intake/scripts/intake_state.py`'s plan rules (spec 028, spec 096)

Every other case stays as S-067-5 says. This widens D-88, whose Rule reads "every Spec for
issue is an accepted opportunity (opportunity and planned) or an issue the maintainer filed",
and amends S-067-5's "an issue filed by the App or with the agent marker in its body" for these
issues: the build records a `D-n` that supersedes D-88. The level of `accepted-spec` still comes from the base's
`[decisions]`: at its default, `ask`, such a spec still asks, only in `accepted-spec`.

### (d) The files a spec names are allowed to its build

For an agent's pull request, `pr_gate.py`'s `files:` check (spec 085) also covers, for each
scoped issue whose body names a spec file `docs/specs/NNN-<slug>.md` whose text on the base
reads `status: approved` or `status: built`:

Amended in #3039 (spec 160): the spec file an issue builds is the `item builds=<path>` pair
opening shipmill's own body (D-62), or the `read builds=<path>` reading bound to a person's
body at its edited time, never a path its prose names; an outsider's body still widens nothing,
and a body edited after its reading binds none, so builds nothing until it is read again.

- each relative path, as S-085-8 reads a path, written in a code span in that spec's
  Behaviour or Acceptance criteria section on the base
- a test file (under a `tests/` directory, or named `test_*` or `*_test.*`) whose own change
  adds a test named for one of that spec's criteria, as `specs.py coverage` reads a name
  (`test_sNNN_k_...`, or a `proves: S-NNN-k` line)

This amends S-085-1, under which only the backticked paths of a counting comment's `Files:`
lines add up to an issue's allowance.

`skills/github-issue-triage/references/comments.md`'s Implement template says a spec's build
issue lists on its `Files:` line the spec file, the paths the spec names, and the file that
defines the command-line entry point a criterion runs through.

### (e) A spec approval or a departure from an approved spec carries while the spec's change is the same

When the answer doesn't cover H, these asks lift at H on the spec files alone:

- a `scope` or `accepted-spec` ask for a spec whose status becomes approved, when that spec file
  passes `specs.py same-approval` between A and H
- a `spec: <spec> changes approved Behaviour` ask (`approved_edits`, D-81, #1311), the
  departure from an approved spec the gate holds, when that spec file passes
  `specs.py same-approval` between A and H

`specs.py same-approval` (`skills/github-issue-triage/scripts/specs.py`) also reads as format
a criterion id the pull request's change adds at A, `S-NNN-k`, renumbered at H to the next
free id because H's merge-base holds `S-NNN-k` with other text, when the criterion's text
after the id is the same; it maps the id as it maps a claimed `D-n` (`renumbering`).

This departs from D-108's "same-approval alone carries nothing" for these asks, and refines
D-81's "any change to a criterion ... asks again" for a renumbering the base forced: the build
records a `D-n` that supersedes D-108 and refines D-81 by name.

### Together

When (a) carries the answer, `pr_gate.py` reads H as answered, with
`  accepted: answer carried over from <sha7>: only main's changes and pins moved to <version> since`.
When the answer doesn't cover H and every ask, spec ask, and `files:` line has lifted by (e)
or D-131, it reads H as answered, with
`  accepted: answer carried over from <sha7>: the asked files' own change is the same`. When
anything is left, the answered-at line stays as today.

## Acceptance criteria

(a) Main's change and moved pins

- S-122-1: `pr_gate.py` reads READY, with `  accepted: answer carried over from <sha7>: only main's changes and pins moved to <version> since`, a green pull request whose only ask is `security` for `.github/shipmill.toml`, answered with the recommended option at a head A that neither S-055-6 nor S-055-20 carries to H, when the change between A and H is main's change plus a line the pull request adds whose `uvx shipmill==` pin moved, in the same place and with the rest of the line the same, from A's version to the version `.claude-plugin/plugin.json` names at H's merge-base
- S-122-2: The same pull request reads NEEDS_DECISION with `  needs-decision: answered at <sha7>, and the change differs since` when the pin moved to any other version, when the pinned line differs in any other character, when a line of its own change moved within its file or keeps its text under another TOML table or YAML job, when its own change adds, removes, or rewrites any other line, also in `.github/shipmill.toml` alone, and when the base's `.claude-plugin/plugin.json` is missing or names no `version`; a binary file, a git read that fails, and a question naming no head carry nothing
- S-122-3: The same rule carries every other ask the answer lifted at A: a `protected` ask, from classify's zone or, without `[agents]`, from a REVIEW.md Protected areas glob, a `direction`, `decision-policy`, `contract-change`, `deploy-step`, `area-record`, or `unknown` ask, and a `files:` line whose file's own change is the same once its pin pairs are set aside; a `never` zone reads MAINTAINER_ONLY whatever the answer, and an approved spec the pull request edits that fails `specs.py same-approval` between A and H keeps NEEDS_DECISION, as S-055-20 says

(b) Landing order

- S-122-4: `watch_state.py`'s `PRS_OPEN` row lists the same pull requests as before, each as `#N` only, with those labelled `needs-decision` whose newest question has a trusted reply first, by that reply's time, oldest first, then the others as before, with no read beyond the one NEEDS_DECISION makes; `landing.md` says a pass records its review of an answered pull request before it reviews any unanswered one

(c) Accepted plans' and opportunities' work

- S-122-5: `shipmill decide classify --pr N` reports `accepted-spec` and not `scope` for a spec whose status becomes approved when its `Spec for #N` issue is open, filed by the App with the agent marker, and its parent is an open issue of the repository labelled `opportunity` and `planned`, or labelled `goal-plan` and read `PLAN_ACCEPTED` or `PLAN_FILED` by `intake_state.py`
- S-122-6: It still reports `scope` when that issue has no parent, its parent can't be read, its parent is an issue of another repository, a closed opportunity, an opportunity without `planned`, or a plan read in any other state, and when the issue's author is an outside contributor; S-067-5's other cases stay `scope`

(d) Files a spec names

- S-122-7: An agent's pull request whose named issue's body names an approved spec and whose `Files:` line allows only one other file reads no `files:` line for a path that spec's Behaviour or Acceptance criteria name in a code span on the base; a path the spec names only in another section, or a spec whose base status is `draft`, still reads `  files: <path> is outside what #<n> allows` (amended in #3039: whose issue builds an approved spec, by its body's `item builds=` pair or `read builds=` reading, not a spec path its body names)
- S-122-8: The same pull request reads no `files:` line for a file under `tests/` that its issue doesn't allow when that file's own change adds `def test_s<NNN>_<k>_...` or a `proves: S-NNN-k` line for a criterion of that spec, and keeps the line for a test file that names no criterion of it
- S-122-9: `comments.md`'s Implement template says a spec's build issue lists on its `Files:` line the spec file, the paths the spec names, and the file that defines the command-line entry point a criterion runs through

(e) Spec approvals and departures from an approved spec

- S-122-10: `pr_gate.py` lifts a `scope` or `accepted-spec` ask, whatever it says of the spec's work (#3152, D-233), and a `spec: <spec> changes approved Behaviour` ask, at a judged head the answer doesn't cover when that spec file passes `specs.py same-approval` between the answered head and the judged head, and reads READY with `  accepted: answer carried over from <sha7>: the asked files' own change is the same` when nothing else is left; a spec that fails it keeps the ask with `  needs-decision: answered at <sha7>, and the change differs since`
- S-122-11: `specs.py same-approval` exits 0 when the only difference between the two heads' change to a spec is a criterion id the change adds at the answered head, `S-NNN-k`, renumbered at the judged head because its merge-base holds `S-NNN-k` with other text, with the criterion's text after the id the same; a criterion whose text differs too, or a renumbering the base didn't force, exits 1
  - Amended by D-265 (#3963): once the base forced one criterion the change adds to move, the move of each other criterion the same change adds reads as format too, when the judged head's merge-base holds neither its old id nor its new one and its text after the id is the same and one of a kind among the spec's criteria at both heads; a move in a change where the base forced no added criterion, or whose text differs or appears twice, still exits 1

## Out of scope

- A question about a departure from a `D-n` that no code detects (`rule-departure` asked by a
  session with no gate ask behind it): the gate holds nothing for it today, so a session's
  reading of an answered head stays as landing.md says
- Lowering any zone's floor (D-48), or the default of `accepted-spec`: a repository still opts
  in with `[decisions] accepted-spec = "notify"`
- Holding a release while an answered pull request waits: (b) changes only the order a pass
  takes pull requests in
- An answer given on an issue before the pull request opened: S-055-7 and S-085-14 read it as
  before

## Decisions relied on

- D-16
- D-48
- D-62
- D-81
- D-138 (supersedes D-88)
- D-96
- D-140 (supersedes D-108)
- D-110
- D-119
- D-136 (supersedes D-131)
- D-132

## Issues

- shipmill/shipmill#2258: S-122-1, S-122-2, S-122-3, S-122-4, S-122-5, S-122-6, S-122-7, S-122-8, S-122-9, S-122-10, S-122-11

## Verification

- S-122-1: `pins_moved` in `pr_gate.py` read; a rebase moving the pull request's own pin to the plugin version reads READY with the pins line, beside main's change in the same file too, in `tests/test_answer_per_ask.py`; holds
- S-122-2: a pin moved to another version, another character, another line, a line moved within its file or under another TOML table, a plugin.json missing, unparsed, or with no version, a binary file, a failed git read, and a question naming no head each ask again, in `tests/test_answer_per_ask.py`; holds
- S-122-3: a protected ask without `[agents]` and every ask zone carry over, a files: line lifts with its pins set aside, a never zone stays MAINTAINER_ONLY, and an approved spec failing same-approval asks, in `tests/test_answer_per_ask.py`; holds
- S-122-4: `PRS_OPEN` lists answered pull requests first by their reply's time from the comments NEEDS_DECISION reads, and `landing.md` says a pass records their review first, in `tests/test_answered_lands_first.py`; holds
- S-122-5: `classify.py`'s `planned_work` read; an App-filed issue under an accepted opportunity or a plan read PLAN_ACCEPTED or PLAN_FILED, a relay counting for the base's role maintainer, reads `accepted-spec`, in `tests/test_accepted_plan_work.py`; holds
- S-122-6: no parent, an unreadable or other repository's parent, a closed opportunity, one without planned, a plan in any other state, and an outside contributor's issue stay `scope`, in `tests/test_accepted_plan_work.py`; holds
- S-122-7: `spec_allowed` in `pr_gate.py` read; a path in the approved spec's Behaviour or Acceptance criteria code spans lifts its files: line, one in Problem, a draft spec, an issue naming no spec, and a glob or folder span don't, in `tests/test_spec_named_files.py`; holds. Amended in #3039: the App's `item builds=` pair and a maintainer's `read builds=` reading lift it; prose naming the spec, the App's or a maintainer's read as building nothing, a body edited after its reading, and a reading of a path that is no spec don't; holds
- S-122-8: a test file adding `test_s054_1_...` or `proves: S-054-1` lifts, one naming no criterion of the spec doesn't, in `tests/test_spec_named_files.py`; holds
- S-122-9: `comments.md`'s allowed-files paragraph read, in `tests/test_spec_named_files.py`; holds
- S-122-10: `spec_asks_lifted` in `pr_gate.py` read; a spec approval and a departure from an approved spec lift while same-approval passes and ask when it fails, in `tests/test_answer_per_ask.py`; holds
- S-122-11: `forced_renumbering` in `specs.py` read; a criterion renumbered because main took its id reads as format, other text or an unforced renumbering exits 1, in `tests/test_answer_per_ask.py`; holds
