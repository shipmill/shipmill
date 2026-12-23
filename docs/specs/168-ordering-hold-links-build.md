# S-168: A build left unstarted for an ordering rule the start predicate doesn't read waits on the build in progress

status: built
serves: G-23

## Problem

On 2026-12-21 at 03:17 UTC the gate handed one session a row with three build issues of spec 166,
shipmill/shipmill#3273, #3271 and #3270 (builds 7, 5 and 4). The session built #3273 as #3288 and
left the other two unstarted: "Only one core build may run at a time (spec 166 section 12), and
#3288 is that build". It wrote nothing on #3270 or #3271. #3288 merged at 03:51 UTC, yet the gate's
walk kept both as handed and unchanged (`UNCHANGED: every item was handed ... retried after
2026-12-22T03:14+00:00`) and `shipmill status` read them `GATE_IDLE ... wrote nothing on it`.
Builds 6 and 11 wait behind #3271, so phase 4.0 stood for about a day on a hold that cleared in 34
minutes (shipmill/shipmill#3298).

Spec 166 section 12's "one build session at a time on the core" is no clause of the start
predicate (spec 130), so the walk can't see it, and D-186 lets skill prose decide no start. The
skills already say a session that leaves a handed item because it waits on another item records
the wait with `shipmill wait` (`skills/github-issue-triage/references/comments.md`, "Name the item
it waits on for the gate", specs 089 and 147), and that a hold is a link, never prose (#1645). No
build step names an ordering rule a spec sets as such a wait, so the session wrote none.

## Behaviour

### The rule

A session handed several build issues it may not build at once, because a rule the start
predicate doesn't read orders them (spec 166 section 12's one build session at a time on the core
is the one today), builds the first and, for each build issue it leaves unstarted, runs:

```bash
uvx shipmill==<version> wait <left> --on <owner/repo#building> --why "<the rule>: one build at a time, after #<building>"
```

`<building>` is the build issue in progress, never its pull request: an issue waiting on an issue
gets GitHub's blocked-by relation (spec 147, `shipmill wait`), which the start predicate's
`blocker` clause reads, so the left issue reads BLOCKED while the build issue is open and is a
candidate again once it closes, with no other write on it. Its report names each left issue and
what it waits on.

When the build in progress is one the same session started in this pass, `<building>` is still
that build's issue, which closes when its pull request merges.

### Where it is written

- `skills/github-issue-triage/references/spec-gate.md`, "Dispatch the build": a bullet "An
  ordering rule the gate doesn't read" stating the rule above, naming spec 166 section 12 as its
  case today and `comments.md`'s "Name the item it waits on for the gate"
- `skills/github-issue-resolve/SKILL.md`: the same rule where it says what a session does with a
  handed issue it leaves unchanged, pointing to that bullet
- `skills/github-issue-triage/SKILL.md`, step 4's paragraph on the start predicate: one sentence
  that a session which leaves a handed build for such a rule records the wait, never prose alone

### What the gate does with it

The start predicate already reads the blocked-by relation through its `blocker` clause (spec
130), and the walk the `waits-on` pair through its marker read (spec 089). One thing is new: the
hand. Today an issue subject's hand holds it for `retry_hours` whatever happens (S-061-3,
`src/shipmill/walk.py`'s `given.within(now, retry)`), and only a pull request's hand ends early,
when what it waited on closed (spec 137, `released`). So B, whose wait cleared 34 minutes after
its hand, would still wait out the rest of the 24 hours.

The walk ends an ISSUES subject's hand the way spec 137 ends a pull request's: when every item
the subject depends on (S-160-23: its blocked-by relations and its `waits-on` pairs) closed, with
the latest close after the hand's `at`. B is then no taken subject, and the walk hands it on the
first walk after A closes. This changes S-061-3 for that case alone: a subject with no such
close, or whose last dependency closed before its hand, is held within `retry_hours` as today.

### The decision

D-222 refines D-186: a session may leave a handed build issue unstarted only for an ordering rule
a merged spec sets that the start predicate doesn't read, and only by recording the wait with
`shipmill wait` on the build issue in progress, so the predicate's `blocker` clause holds it from
then on; prose alone decides nothing. A rule that should hold before any hand belongs in the
predicate (#2353).

## Acceptance criteria

- S-168-1: `skills/github-issue-triage/references/spec-gate.md`'s "Dispatch the build" has a
  bullet that tells a session leaving a handed build issue unstarted for an ordering rule the
  start predicate doesn't read to run `shipmill wait <left> --on <owner/repo#building>` naming the
  build issue in progress, not its pull request, and names spec 166 section 12; a test reads it
- S-168-2: `skills/github-issue-resolve/SKILL.md` and `skills/github-issue-triage/SKILL.md` each
  state the same case and point to that bullet; a test reads both
- S-168-3: two build issues A and B, both with every dependency closed, are handed at once; after
  `shipmill wait B --on A` (run against a fake forge), the start predicate holds B with its
  `blocker` clause naming A while A is open, and once A closes takes B (`take` yes, action
  `build`) with no other write on B
- S-168-4: with B handed to a session whose only write on it was that wait, the gate's walk,
  within `retry_hours` of that hand, launches B on the first walk after A closes, not `UNCHANGED`
  naming B, and while A is open does not launch B
- S-168-5: an ISSUES subject whose dependencies all closed before its hand's `at`, or one with no
  dependency, is still held within `retry_hours` of its hand (S-061-3 unchanged there)
- S-168-6: `docs/decisions.md` holds D-222, refining D-186, with the rule under "The decision"

## Out of scope

- A clause of the start predicate for spec 166 section 12, or any ordering rule in code: #2353,
  the outcome marker postponed to v2 phase 4.3, stays the general answer
- Linking a spec's build issues in a chain at the split so the predicate orders them from the
  start: a change to the split, for the spec that sets an ordering rule to ask for
- A new marker kind, command, flag, or config key

## Decisions relied on

- D-186 (refined by D-222, which this spec adds)
- D-58
- D-87

## Issues

- shipmill/shipmill#3304: S-168-1, S-168-2, S-168-3, S-168-4, S-168-5, S-168-6

## Verification

- S-168-1: spec-gate.md's "Dispatch the build" read: its bullet "An ordering rule the gate doesn't read" runs `shipmill wait <left> --on <owner/repo#building>` on the build issue in progress, never its pull request, naming spec 166 section 12 and comments.md's "Name the item it waits on for the gate", in `tests/test_s168_ordering_hold.py`; holds
- S-168-2: github-issue-resolve's SKILL.md (Phase 3) and github-issue-triage's SKILL.md (step 4's start-predicate paragraph) each state the case and point to that bullet, in `tests/test_s168_ordering_hold.py`; holds
- S-168-3: `shipmill wait 5 --on romamo/demo#7` run through the CLI with chains.py against the fake forge writes the blocked-by relation and the hold comment alone; B's start record built from the forge's relations reads the `blocker` clause on #7 (take no) while #7 is open, and take yes with the action build once it closes, with no other write, in `tests/test_s168_ordering_hold.py`; holds
- S-168-4: a gate tick within retry_hours of the hand launches B on the first walk after A closes, where the walk without `freed_issue` reads UNCHANGED naming B, and a tick while A is open launches nothing; several dependencies free the hand only once all closed with the latest after it, and `due_items` reads such a hand as due, in `tests/test_s168_ordering_hold.py`; holds
- S-168-5: a subject whose dependencies closed at or before the hand, one with none, and a walk with no list read stay taken within retry_hours, in `tests/test_s168_ordering_hold.py`; holds
- S-168-6: `docs/decisions.md`'s D-222 refines D-186 with the rule, and the spec's "The decision" names it, in `tests/test_s168_ordering_hold.py`; holds
