# S-124: What the questions cost: the wait for an answer, the questions asked again, and what waits behind each

status: approved
serves: G-22

## Problem

The decision retro (`retro.py gather --decisions`, specs 030 and 058) counts, per zone, the
questions asked, those answered, and those answered with the recommended option, and what
became of the decided items. It says how often the maintainer agrees. It doesn't say what the
questions cost: how long an answer takes, how often a question is asked again after its
answer, and how much work waits behind an open one (shipmill/shipmill#2184, from #2145).

Counted by hand on shipmill/shipmill on 2026-12-04, from the comments' markers and
timestamps alone: 28 questions answered on the 100 pull requests merged from 2026-11-28 to
2026-12-04 waited 14.8 h at the median and 41.8 h at the 90th percentile; 7 of the 14 open
pull requests with a question carried one the maintainer had already answered on the same
pull request, 10 earlier answers in all, each with option 1 (#2134); and one answer, on
#1992, closed #1981 and freed #2035, which nothing listed apart from the other 18 open
questions (#2139). The counts took two reads and no judgement, so the retro can make them.

G-14's check names these three counts as the evidence that the maintainer's answer moves work
at once and that a question is asked once. They are evidence beside the retro's rule for a
zone's level (spec 058, #1046), not a new rule: no proposal reads them.

## Behaviour

All changes are in `skills/github-ship-watch/scripts/retro.py gather --decisions` (Python
3.10, standard library) and the Weekly retro section of `skills/github-ship-watch/SKILL.md`.
What specs 030 and 058 say of the windows, the trusted authors (D-29), the zone line, how a
question is found and how its answer is read (S-030-18: the first answer after it, before a
newer trusted question, a trusted person's reply or a maintainer's relay, D-68, D-70, D-93),
the counts, the rate, and the proposals stays as it is.

Adds: `wait`, `unanswered`, `asked_again_over_windows`, `asked_again_same_over_windows`, `asked_again_items`, `waiting`, `tests/test_retro_question_cost.py`

### Terms

- **The sample**: the trusted needs-decision questions posted in the `--lower-after` windows,
  the same questions `asks_over_windows` counts, per zone and in the `unzoned` row (spec 058)
- **Answered at**: for a question with no `answer=` on its zone line, the `createdAt` of the
  first answer after it, as S-030-18 reads that answer. A question whose zone line states
  `answer=recommended` or `answer=other` was answered in a session before it was posted
  (spec 030) and has no time apart from its own: it is left out of the wait sample and
  counted as `stated`
- **Unanswered**: a question of the sample with no `answer=` and no answer after it, that is
  the newest trusted needs-decision question on its item, on an item that is open. An older
  question followed by a newer one with no answer between them was replaced, not left
  waiting: it is in no wait sample and no unanswered list
- **The option an answer takes**: the number of the question's option the answer names, read
  as `takes_recommended` reads the recommended one (S-055-19, D-85): its number alone, its
  text alone, or both as listed; a relay's `own:` answer, or an answer naming no option or
  two, takes none. An `answer=recommended` zone line takes the option marked
  `(recommended)`; `answer=other` takes none

### The wait for an answer

Per zone, and in the `unzoned` row and under `all`, the report gains `wait`, over the
sample's answered questions with an answer after them:

- `answered`: how many, `stated`: the questions answered by their zone line
- `median_hours` and `p90_hours`: the hours from each question's `createdAt` to its answered
  at, the median as `statistics.median` gives it and the 90th percentile by nearest rank, as
  `metrics.py`'s `p90` computes it, each rounded to one decimal; both `null` with none

Per zone and in the `unzoned` row, `unanswered` lists each unanswered question of the sample
as `{"kind", "number", "age_hours", "waiting"}`, oldest first: `age_hours` the hours from its
`createdAt` to the report's end, rounded down, and `waiting` as below.

### Questions asked again

A question of the sample is **asked again** when its item has an earlier trusted
needs-decision question in the same zone (or, in the `unzoned` row, also with no zone line),
posted no earlier than the oldest window's start, that was answered: by its zone line's
`answer=` or by an answer after it. It is **asked again on the same option** when it is
answered too and the option its answer takes is the option the newest such earlier
question's answer took, both a number.

Per zone and in the `unzoned` row, the report gains `asked_again_over_windows`,
`asked_again_same_over_windows`, and `asked_again_items`, each asked-again question's item
as `{"kind", "number"}`, sorted by number and kind, one entry per question.

### What waits behind an unanswered question

`waiting` lists, for an unanswered question, the open items of the repo that wait on its
item, sorted by number and kind, each once:

- On a pull request: each open issue GitHub records it closes (its `closingIssuesReferences`)
- On an issue: each open issue GitHub records it blocks (its `blocking`, the native
  blocked-by relation `shipmill link --blocked-by` writes between two issues)
- On either, each open item among the issues and pull requests the retro reads:
  - whose body has a `Depends on` line naming the question's item in this repo, read in the
    strict shape of spec 041 outside a fenced block, as `triage_state.py` reads it: the hold
    `shipmill link --blocked-by` writes on a pull request, for which GitHub has no relation,
    and on an issue when the forge refuses the relation
  - whose newest `<!-- shipmill:waits-on <owner/repo>#N -->` comment by a `--bot` login names
    this repo and the question's item (spec 089)

The fetch reads, beside what it reads today, each issue's and pull request's `state`, an
issue's `body`, a pull request's `closingIssuesReferences`, and an issue's `blocking`, the first 20 of each with
their number and state, in the queries it already makes: no query is added. A list with more
than 20 exits 2 naming the item, as a thread reopened too often does today.

### The text output

Each zone's line, and the `no zone line` line, gain on a line of their own beneath:

```
    wait: 7 answered (2 stated), median 14.8 h, p90 41.8 h; asked again 3 (2 on the same option): #12, #34, #34
    unanswered: #56 for 31 h, waits: #57, #60; #61 for 2 h, waits: none
```

`no answered question` stands in for the median and p90 with none, and `unanswered: none`
with none. The `every question over the windows` line gains `, median W h, p90 P h` from the
`all` row's `wait`.

### The weekly retro

The Weekly retro section of `skills/github-ship-watch/SKILL.md` shows, in the Decisions section
of the tracking comment, per zone the wait (median and p90), the questions asked again with how
many took the same option, and each unanswered question with its age and what waits behind it.
No proposal reads these counts, and the retro still never edits `[decisions]`.

## Acceptance criteria

- S-124-1: `retro.py gather --decisions --json` reports per zone, in `unzoned`, and in `all` a `wait` with `answered`, `stated`, `median_hours`, and `p90_hours` over the sample's answered questions, each wait the hours from a question's `createdAt` to the first answer after it as S-030-18 reads it, the median as `statistics.median` gives it and the p90 by nearest rank, rounded to one decimal; a question answered by its zone line's `answer=` counts in `stated` and in no wait; both statistics are `null` with no wait
- S-124-2: Per zone and in `unzoned`, `unanswered` lists, oldest first, each question of the sample with no answer that is the newest trusted needs-decision question on its open item, with its `age_hours` to the report's end, rounded down; a question replaced by a newer one with no answer between them is listed in no `unanswered` and counted in no wait, and an unanswered question on a closed item is listed in no `unanswered` (an answered question counts in the wait whether its item is open or closed)
- S-124-3: Per zone and in `unzoned`, `asked_again_over_windows` counts the sample's questions whose item has an earlier trusted question in the same zone, posted no earlier than the oldest window's start, that was answered, and `asked_again_items` lists their items; an earlier question with no answer, or in another zone, makes none asked again
- S-124-4: `asked_again_same_over_windows` counts the asked-again questions whose answer takes the same option number as the newest earlier answered question's answer in the same zone, an `answer=recommended` zone line taking the option marked `(recommended)`; an answer that takes no option (an `own:` relay, a text naming no option, `answer=other`), or a question not yet answered, is not counted
- S-124-5: Each unanswered question's `waiting` lists, each once and sorted, the open issues its pull request closes (`closingIssuesReferences`), the open issues its issue blocks (`blocking`), the open items read whose body has a strict `Depends on` line naming its item, and the open items read whose newest waits-on marker by a `--bot` login names its item in this repo; a closed item, a marker by another author, and a marker that a newer waits-on marker by a `--bot` login on the same item replaced are left out
- S-124-6: The fetch reads `state`, an issue's `body`, `closingIssuesReferences`, and `blocking` within the issue and pull request queries it already makes, adding no query, and exits 2 naming the item when a list has more than 20 entries
- S-124-7: The text output adds, beneath each zone's line and the `no zone line` line, the `wait:` line (answered, stated, median, p90, asked again with the same-option count and items) and the `unanswered:` line (each item with its age and what waits behind it, or `none`), and the `every question over the windows` line adds the median and p90 of `all`
- S-124-8: No proposal reads `wait`, `unanswered`, or the asked-again counts: the same threads with and without answers' times or waiting items give the same `proposals`

## Out of scope

- A rule that moves a zone's level on these counts: they are evidence beside spec 058's rate
  (#1046); a rule on them would be its own spec
- Splitting a zone's questions by kind (a file outside the plan, a test file, an amendment to
  an approved spec): the kind is only in the question's words, and a marker beside the zone
  line is its own change (#2184's notes)
- Items that wait on an unanswered question at more than one remove (an issue blocked by an
  issue that the question's pull request closes): `waiting` lists direct waits only, and
  `chains.py` already walks a chain
- Waits-on markers on items the retro doesn't read (not updated since the oldest window's
  start): the retro reads no thread for them alone; W-1 of G-14's plan (#2208) moves waits to
  the blocked-by relation, which `blocking` reads
- Questions in other repos of a product: the retro reads one repo, as today

## Decisions relied on

- D-29
- D-48
- D-68
- D-70
- D-229
- D-89
- D-228

## Issues

- shipmill/shipmill#2184: S-124-1, S-124-2, S-124-3, S-124-4, S-124-5, S-124-6, S-124-7, S-124-8

## Verification

Filled in when the spec reaches `built`.
