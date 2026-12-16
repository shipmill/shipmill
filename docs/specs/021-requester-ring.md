# S-021: The requester ring

status: built
serves: G-3

## Problem

The person who asked for a change is the first user who needs it and the best judge of
whether it works, and shipmill treats them like everyone else.

What happens today, with an issue fixed and closed:

- **The first notice reads as final.** `shipped.py` comments "Released in <tag>." on the
  first release whose range holds the fix, which on a repo with an rc lane is a
  pre-release: an issue reads "Released in v1.0.0rc38." and nothing says it is a
  pre-release, that a plain install won't pick it up, or when a stable release will carry
  it. The install line is free text the session passes with `--install`, so most notices
  carry none
- **The stable release says nothing.** A stable promotion stamps an rc's base (D-25), and
  the previous tag is usually a later rc built on top of that base, so the range from it
  to the stable tag holds only the stamp commit: an issue told of `v1.0.0rc38` never hears
  of `v1.0.0`
- **A deploy says nothing.** On a repo with `[environments]`, a fix that reaches staging or
  production is never reported on its issue
- **The requester's answer goes nowhere.** Whether the person who filed the issue tried the
  pre-release and it worked, or it didn't, is not read, so a promotion can't name it and a
  regression they report waits for the next triage pass to be noticed as one

The decision behind this spec: shipmill decides and reports who has a change and where,
and the platform delivers it (D-31). Delivering a change to one person only, through a
feature flag or a per-customer build, stays the platform's.

## Behaviour

**Retired in part by D-69 (#921).** shipmill posts no notice on a fixed issue: no
pre-release, stable, or deployment notice, so S-021-1 to S-021-4 are dropped; `[notices]` is
deprecated by D-63 and D-64 and read by nothing (S-021-5); the watch reports no UNANNOUNCED
or REQUESTER_CONFIRMED (S-021-6); and a stable promotion's reason counts no confirmed
requesters (S-021-8). What stays: `shipped.py` reads which closed issues a release or a
deployment fixed, with the holding rule and the stages below, and prints it as machine
output (`--json`, S-021-9) for a layer outside shipmill's core. Spec 160 (#2960, its D11)
retired the `available` marker the notices carried and the REQUESTER_REPORT row that read
the notices posted before D-69, so S-021-7 is dropped too. The notices already posted stay. The
rest of this section is the behaviour as built, kept as the record.

### Where a fix is available

For each closed issue a release fixed, shipmill posts one notice per **stage** the fix
reaches, in order, each at most once:

| Stage | When | Notice |
|---|---|---|
| `pre-release` | the first `dev` or `rc` tag holding the fix | `Released in <tag> (pre-release).`, the pin command, and the line "A plain install gets it with the next stable release" |
| `stable` | the first stable tag holding the fix | `Released in <tag>.` and the install command |
| `<environment>` | the first successful deployment of a tag holding the fix to that environment | `Deployed to <environment> in <tag>.` |

A tag **holds** a fix when the fix's commit is an ancestor of the tag's base (the commit
the stamp was made from), so a stable promotion holds every fix its rc held. A repo
without an rc or dev lane posts only `stable` and environment notices, which is today's
behaviour with the stage words added.

Every notice's first line is the marker `<!-- shipmill:available: <stage> <tag> -->`, and
the second line starts with the sentence above, so a notice is found by its marker and
an existing "Released in <tag>" comment still counts as told for that tag (no repo is
re-told after upgrading). Notices post through `shipmill gh` when `[agents] app_id` is
set, as `shipped.py` does today (spec 012).

### Install lines from the policy

A new section in `.github/shipmill.toml` (D-4):

```toml
[notices]
pin = "uv add 'treaty=={version}'"      # the pre-release notice's command
install = "uv add treaty"               # the stable notice's command
```

Both keys are optional and take `{version}`, `{tag}`, and `{name}`. Without them a notice
carries no command; `--install` on `shipped.py` keeps working and is used only when the
policy sets no `install`. Any other key under `[notices]` fails the policy with exit 2,
like every other section.

### The requester's answer

The pre-release notice ends with "If you filed this: react 👍 on this comment once it
works for you, or reply if it doesn't." The issue's author is the **requester**.

`watch_state.py` reads each pre-release notice's reactions and the comments after it:

- **REQUESTER_CONFIRMED**: the requester reacted 👍 to the notice. Reported only, with the
  issue, the tag, and when
- **REQUESTER_REPORT**: the requester commented after the notice, or reacted 👎. The row
  names the issue, the tag, and links the comment; under "watch" the session hands it to
  github-issue-triage as a possible regression. A report never opens a `release-blocker`
  or holds a lane by itself: the requester may be untrusted (D-16), and a hold is the
  triage verdict's to make
- A requester who answers nothing produces no row

Only the issue's author counts. Reactions and comments by anyone else are left to triage,
as today.

### The promotion names its confirmations

When a stable release promotes an rc, its plan reason (`shipmill plan`, the Release run's
summary) adds the count of issues that rc fixed and how many of their requesters
confirmed, such as `promotes v1.5.0rc3, soaked 1 day(s); 2 of 3 requesters confirmed`.
It is reported, never a gate.

### Where it lives

- `skills/github-pr-triage/scripts/shipped.py`: stages, the holding rule, markers, the
  `[notices]` commands
- `skills/github-ship-watch/scripts/watch_state.py`: UNANNOUNCED per stage,
  REQUESTER_CONFIRMED, REQUESTER_REPORT
- `skills/github-ship-watch/SKILL.md`: the rows and what a session does with each
- `src/shipmill/policy.py`: the `[notices]` section
- `src/shipmill/planner.py`: the confirmation count in a promotion's reason
- `docs/release-lanes.md`: the `[notices]` keys and the notices a requester gets

## Acceptance criteria

- S-021-1: dropped in #921, see D-69 and S-021-9: `shipped.py` posts `Released in <tag> (pre-release).` with the `[notices] pin` command for a closed issue whose fix the first rc or dev tag holds, and the marker `<!-- shipmill:available: pre-release <tag> -->` is its first line
- S-021-2: dropped in #921, see D-69 and S-021-9: For a stable tag that promotes an rc, `shipped.py` finds every closed issue whose fix the rc held and posts its `stable` notice, even when the range from the previous tag to the stable tag holds no fix commit
- S-021-3: dropped in #921, see D-69: A second run posts nothing; an issue with an existing `Released in <tag>` comment counts as told for that tag and stage
- S-021-4: dropped in #921, see D-69: After a successful deployment of a tag to an environment, the watch reports UNANNOUNCED for each closed issue whose fix the tag holds and that has no `<environment>` notice, and posting it writes `Deployed to <environment> in <tag>.`
  - Amended by spec 046 (D-57): the gate reads UNANNOUNCED from its sweep, every `[agents] sweep_hours`, and for a new release tag from that tag's own check (S-046-8, S-046-9); the watch's full report is unchanged
- S-021-5: dropped in #921, see D-69: `[notices] pin` and `install` substitute `{version}`, `{tag}`, and `{name}`; an unknown key under `[notices]` fails the policy with exit 2; without `install`, `--install` text is used as today
- S-021-6: dropped in #921, see D-69: `watch_state.py` reports REQUESTER_CONFIRMED when the issue's author reacted 👍 to its pre-release notice, and nothing for a 👍 by anyone else
- S-021-7: dropped in #2960, see spec 160 (D11): `watch_state.py` reports REQUESTER_REPORT when the issue's author commented after its pre-release notice or reacted 👎 to it; no label, hold, or reopen follows from the row alone
- S-021-8: dropped in #921, see D-69: A stable promotion's plan reason names how many of the issues its rc fixed have a confirmed requester, and the count never changes whether the lane is due
- S-021-9: `shipped.py <repo> <prev-tag> <tag> --json` prints one JSON object per closed issue the release fixed, with `number`, `tag`, `stage` (`pre-release` or `stable` by the tag, or the environment's name with `--environment`), and `source`; a stable tag that promotes an rc reports every fix the rc held, even when the range from the previous tag holds only the stamp commit; it writes nothing to GitHub, and `--post` and `--install` are refused as unknown flags

## Out of scope

- Delivering a change to the requester alone (a feature flag for their account, a
  per-customer build or index): the platform's, per D-31; a later adapter may report a
  flag's state as one more stage
- Preview environments built from a pull request before it merges: the platform's; a
  later spec may post their URL to the issue
- Gating a promotion on requester confirmations: reported only here, since a requester who
  never answers would hold the lane forever
- Telling users other than the issue's author, such as those who reacted to the issue:
  they receive the notices as subscribers already
- Replacing time-based soak with signals (`min_soak_days`): a separate spec

## Decisions relied on

- D-3: prose calls the release automation shipmill
- D-4: the `[notices]` section lives in `.github/shipmill.toml`
- D-16: a requester's report starts no unattended work by itself
- D-25: a stable promotion stamps its rc's base, which the holding rule follows
- D-29: notices are found by a first-line marker
- D-31: shipmill reports where a change is available; delivering it is the platform's
- D-69: shipmill posts no notice on a fixed issue and reports the link from an issue to its
  release as machine output; it supersedes D-41 and this spec's notices (#921)

## Issues

- shipmill/shipmill#392: S-021-1, S-021-2, S-021-3, S-021-5
- shipmill/shipmill#393: S-021-4
- shipmill/shipmill#394: S-021-6, S-021-7
- shipmill/shipmill#395: S-021-8
- shipmill/shipmill#921: S-021-9

## Verification

- S-021-1: dropped in #921
- S-021-2: dropped in #921
- S-021-3: dropped in #921
- S-021-4: dropped in #921
- S-021-5: dropped in #921
- S-021-6: dropped in #921
- S-021-7: dropped in #2960; before it, ran `test_s021_7_*` and read `requester_rows`: the author's comment after the notice or 👎 reported REQUESTER_REPORT, a report-only row that was no action and no agent's, passed
- S-021-8: dropped in #921
- S-021-9: ran the `test_s021_9_*` tests in `tests/test_shipped.py` and read `report` and `release_commits`: `--json` prints `number`, `tag`, `stage`, and `source` for each closed issue and nothing for an open issue or a pull request, a deployment's stage is its environment, a promotion reads its rc's fixes, the reads are the only gh calls, and `--post` exits 2, passes
