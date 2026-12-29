# S-047: The gate's sweep proposes config upgrades, and a fleet report shows who relies on a deprecated key

status: built
serves: G-1

## Problem

A config upgrade (spec 014) reaches a repo only when that repo cuts a release:
`shipmill upgrade --propose` runs in the `upgrade` job of `.github/workflows/land.yml`, after
a release lands, and nowhere else. A repo that releases rarely, or whose releases wait on a
hold, never hears of the upgrade. Spec 040's `agent-autonomy` upgrade had reached two of eight
connected repos when shipmill/shipmill#761 closed its deprecation window, while one
user-scope plugin (spec 039) puts each new shipmill release in front of every gate on a host
at once.

D-63 (shipmill/shipmill#735) answered the breakage: a config that loaded keeps loading, a
deprecated key or reading warns, and refusing it waits until no connected repo relies on it.
That rule needs two things shipmill lacks today:

- **Migrations that reach every repo.** Without them a deprecated key is relied on forever,
  and D-63's removal never comes
- **A way to check "no connected repo relies on it".** Today the maintainer would open every
  repo's `.github/shipmill.toml` by hand and read it against the deprecation, with nothing
  telling them which repos to open

## Behaviour

### The sweep proposes

The gate's sweep (spec 046, every `[agents] sweep_hours`, 6 by default) runs the upgrade
proposal for its repo before it runs `watch_state.py --json --sweep`, so the sweep's
UPGRADE_PENDING rows already see the issue it opened. It is `upgrade_issue.propose()`
(`src/shipmill/ops/upgrade_issue.py`), called in-process by `src/shipmill/gate.py`, the same code
`shipmill upgrade --propose` runs, with:

- the config of the default branch's head, which the gate's refresh moved its checkout to,
  never a session's branch
- the catalogue of the shipmill the gate runs, which is the plugin's pinned release (spec
  031): a shipmill release that adds an upgrade reaches every gate on the host within
  `sweep_hours` of the plugin moving to it, with no release in any repo
- the repo's `[autonomy] upgrade` level: under `observe` it opens nothing and only closes the
  issues of decided and withdrawn upgrades, as S-014-5 says for the command
- the App's identity (D-14, D-54): the gate writes the issue as the App. A gate whose config
  sets no `[agents] app_id` proposes nothing; its pending upgrades show in `shipmill status`
  and `shipmill doctor` as they do today (S-014-15), with the `--apply` command as the fix

**The trigger changed in #2503 (D-171).** The proposal no longer runs on every sweep: it runs
on the first tick, a sweep or not, after the gate's version or the config at the default
branch's head changed from what `proposed.json` in the gate's state directory says it last ran
at, once, and again on the next sweep after one that failed. A new upgrade can only come with
a new catalogue, and a config edit is what makes one pending or decides one whose issue the
proposal then closes (S-047-3), so a sweep with neither changed runs none. On a tick that
sweeps it still runs before the sweep's read (S-047-1); on one that doesn't, `sweep.json`
keeps its outcome beside the last sweep's rows (S-047-21).

The release workflow's `upgrade` job stays: a repo with no gate still hears of an upgrade on
its next release. Both write the same one issue per id, found by its marker, so a repo with a
gate and a release workflow gets one issue, not two.

### Two shipmills on one issue

The gate's shipmill and the one the release workflow runs (`land.yml`'s `$TOOL`) can be
different releases, and both rewrite the issue. A run never moves an issue backwards:

- it rewrites no issue whose marker records a version newer than its own catalogue's
  version of that upgrade, and reports it `UNCHANGED`
- it leaves alone an issue whose marker names an id its catalogue doesn't know and its
  `WITHDRAWN` map doesn't name (a newer shipmill's upgrade), neither closing nor rewriting it

### When the proposal fails

A failed proposal (GitHub refused the App's write, or a read failed) never stops the tick:
the sweep's reads still run, the tick still walks and launches, and the release lane and
landing go on, as S-014-8 keeps a failed `upgrade` job from stopping a release. The failure is
recorded in `sweep.json` as `"upgrades": {"error": "<first line, naming the upgrade>"}`, and a
successful proposal as `"upgrades": {"proposed": [{"id", "issue", "outcome"}]}`. `shipmill
factory`'s `gate` check (spec 044) reads it and reports a failed proposal as a problem, with
the error and its fix (the App's `issues: write`, as `_named` gives it). The decision line
of the tick that swept names the outcome: `upgrades: 1 opened` or `upgrades failed: <first
line>`.

`shipmill gate --dry-run` proposes nothing and prints the proposal the sweep would make,
from `shipmill upgrade --json`'s list; `--sweep` with `--dry-run` does the same.

### Deprecations, catalogued

Every deprecated key and reading D-63 keeps alive gets an entry in a new catalogue,
`src/shipmill/deprecations.py`:

- an id, such as `agents-prs` or `agents-prompt-land`
- the key or reading, and the release that deprecated it
- its replacement, and the upgrade id that migrates it (`agent-autonomy` for the `[agents]
  prompt` land reading, `drop-agents-prs` for `[agents] prs`, `drop-roadmap` for
  `[roadmap]`), or none
- a check over the parsed config that says whether the config relies on it

The entries at the start are `[agents] prs`, the `[agents] prompt` reading of the land
level (spec 040), and `[roadmap]` (D-32). `shipmill doctor`'s deprecation warnings
(`src/shipmill/doctor.py`) come from this catalogue, so the warning a repo shows and the
report below never disagree. A key shipmill already refuses (`[lanes.stable] min_soak_days`,
`[agents] plugin_update`) has no entry: nothing can rely on it, since its config fails to
load.

### Upgrades that retire a key

`agent-autonomy` adds `[autonomy]`'s keys and leaves `[agents] prs` in place, and no upgrade
touches `[roadmap]`, so a repo that accepts every upgrade still relies on both and D-63's
removal would wait on a hand edit in each repo (decided on shipmill/shipmill#906). Two
upgrades in `src/shipmill/upgrades.py`'s catalogue retire them, in the style of spec 029's
`stable-every-batch`, which deletes the key it replaces:

- `drop-agents-prs` applies to a config whose `[agents]` sets `prs`, and its edit deletes
  that line and adds nothing. The gate already ignores `prs` (spec 040), so it changes
  nothing a session does; it ends doctor's warning. It is decided once `[agents]` no longer
  sets `prs`, and closing its issue keeps the key, the warning, and the repo listed under
  `agents-prs`
- `drop-roadmap` applies to a config with a `[roadmap]` table, and its edit deletes the table:
  its header, its keys, and its lines up to the next table's header. When `[roadmap]` sets
  `wip` and the config has an `[agents]` table that sets no `wip`, it adds that `wip` to
  `[agents]`, which turns that limit on, since nothing reads `[roadmap]`'s `wip` today (D-32), and
  its issue names the limit; with `[agents]` setting `wip` already, or no `[agents]` table, it
  moves nothing and its issue says so. It is decided once the config has no `[roadmap]` table
- each is the migrating upgrade of its catalogue entry in `src/shipmill/deprecations.py`, so
  the sweep (above) offers it in every connected repo that relies on the key and
  `shipmill deprecations` reports its state there

An upgrade that only deletes is new to the catalogue: `upgrade --apply`, `--json`, and the
issue's body show it as the lines it takes out, with none added.

### `shipmill deprecations`

A new read-only command (`src/shipmill/cli.py`) answers D-63's question for the maintainer's
connected repos:

- `shipmill deprecations` reads the repos of this host's gate jobs (the launchd jobs `shipmill
  factory` reads); `--repo owner/name`, repeatable, and `--fleet <file>`, github-ship-watch's
  fleet file (`[[repos]] repo = ...`), name the repos instead, together with the host's when
  `--host` is given too. A maintainer whose gates run on several hosts keeps them in one
  fleet file
- for each repo it reads `.github/shipmill.toml` on the default branch through the contents
  API, with no clone, and the repo's `shipmill-upgrade` issues
- it prints one block per catalogued deprecation: its id, its replacement, and each repo
  that relies on it with the state of the migrating upgrade there: `issue #N open`,
  `asked, waiting`, `not now` (`shipmill-upgrade-later`), `declined` (closed without the
  key), `pull request #N open`, or `not proposed`. A deprecation no repo relies on reads
  `none of N repos`
- `shipmill deprecations <id>` prints that deprecation's block alone
- `--json` prints `{"repos": [...], "deprecations": [{"id", "replacement", "upgrade",
  "relied_on_by": [{"repo", "upgrade_state", "issue"}]}]}`

Exit 0 when no repo relies on the deprecations asked about, 1 when one does, and 2 when a
repo can't be read (no access, no config on the default branch, a config that fails to
parse): an unread repo is never counted as one that relies on nothing. No repos to read
(no gate job on this host and no `--repo` or `--fleet`) exits 2 saying so.

### Removing a deprecated key

The decision that refuses a deprecated key or ends a reading (D-63) cites the output of
`shipmill deprecations <id>` that read `none of N repos`, with its date and the repos it read,
in its Why. `docs/release-lanes.md`, where it says how shipmill retires a config key, gives
the steps: release the upgrade, let the sweeps propose it, run `shipmill deprecations <id>`
until it reads none, then decide.

### Docs

- `skills/shipmill-setup/SKILL.md`, The gate: the sweep proposes config upgrades as the App
- `skills/github-ship-watch/SKILL.md`, Config upgrades: issues come from the gate's sweep as
  well as the release workflow
- `docs/install.md`, where it lists the commands: `shipmill deprecations`
- Spec 014, under S-014-8, and spec 046, under S-046-8: a line saying spec 047 adds the
  sweep's proposal

## Acceptance criteria

- S-047-1: a sweep with a pending upgrade, `[autonomy] upgrade = "propose"`, and
  `[agents] app_id` set opens that upgrade's `shipmill-upgrade` issue as the App before
  `watch_state.py --sweep` runs, and that sweep's rows hold its UPGRADE_PENDING row
- S-047-2: the sweep reads the config of the default branch's head, not of a branch a session
  left checked out
- S-047-3: under `[autonomy] upgrade = "observe"` the sweep opens and updates no upgrade
  issue, and still closes the issue of a decided or withdrawn upgrade
- S-047-4: a gate whose config sets no `[agents] app_id` writes no upgrade issue, and
  `shipmill status` lists the pending upgrade with its `--apply` command
- S-047-5: dropped in #2503, see D-171 and S-047-21: a tick that doesn't sweep runs no upgrade proposal
- S-047-6: with an issue opened by the release workflow, the sweep updates that issue and
  opens no second one for the same id
- S-047-7: a run whose catalogue's version of an upgrade is older than the version the
  issue's marker records leaves the issue's title, body, and labels as they are
- S-047-8: a run leaves open, unchanged, an upgrade issue whose marker names an id that
  neither its catalogue nor `WITHDRAWN` knows
- S-047-9: a failed proposal leaves the tick's walk and launch as they would be without it,
  writes the error to `sweep.json`'s `upgrades`, and `shipmill factory`'s `gate` check
  reports it as a problem with its fix
- S-047-10: the decision line of a tick that swept names the proposal's outcome, and
  `shipmill gate --dry-run` writes no issue
- S-047-11: dropped in #3729, see S-176-5 (`shipmill deprecations` and its catalogue are gone): `src/shipmill/deprecations.py` holds an entry for `[agents] prs`, the
  `[agents] prompt` land reading, and `[roadmap]`, each with its replacement and migrating
  upgrade, and `shipmill doctor`'s deprecation warnings are exactly that catalogue's entries
  the config relies on
- S-047-12: dropped in #3729, see S-176-5 (`shipmill deprecations` and its catalogue are gone): `shipmill deprecations` with `--repo` read for two repos, one setting
  `[agents] prs`, lists that repo under `agents-prs` with its upgrade's state and exits 1;
  with neither setting a deprecated key it reads `none of 2 repos` for each and exits 0
- S-047-13: dropped in #3729, see S-176-5 (`shipmill deprecations` and its catalogue are gone): `shipmill deprecations` reports each of `issue #N open`, `asked, waiting`,
  `not now`, `declined`, `pull request #N open`, and `not proposed` from the repo's
  `shipmill-upgrade` issues and pull requests
- S-047-14: dropped in #3729, see S-176-5 (`shipmill deprecations` and its catalogue are gone): `shipmill deprecations` exits 2 naming the repo when a repo can't be read or its
  config fails to parse, and exits 2 when it has no repos to read
- S-047-15: dropped in #3729, see S-176-5 (`shipmill deprecations` and its catalogue are gone): `shipmill deprecations` with no `--repo` or `--fleet` reads the repos of this
  host's gate jobs, and `--fleet` reads github-ship-watch's fleet file format
- S-047-16: dropped in #3729, see S-176-5 (`shipmill deprecations` and its catalogue are gone): `shipmill deprecations --json` prints the shape given above
- S-047-17: dropped in #3729, see D-249 (the page's steps to remove a key end with a new major version): `docs/release-lanes.md` gives the steps to retire a config key, ending with
  `shipmill deprecations <id>` reading none before the decision
- S-047-18: `upgrade --apply drop-agents-prs` on a config whose `[agents]` sets `prs` deletes
  that line, keeps every other line byte for byte, and adds none; the upgrade then reads
  decided, and doctor gives no `agents-prs` warning
- S-047-19: `upgrade --apply drop-roadmap` deletes the `[roadmap]` table; with `wip = 3` in
  `[roadmap]` and an `[agents]` table without `wip` the result sets `[agents] wip = 3`, and with
  `[agents] wip` already set, or no `[agents]` table, it adds no line
- S-047-20: (since #3729 the catalogue of `src/shipmill/deprecations.py` is gone, and the sweep's part holds) `src/shipmill/deprecations.py` names `drop-agents-prs` as `agents-prs`'s upgrade
  and `drop-roadmap` as `roadmap`'s, and a sweep over a config that sets `[agents] prs` and
  `[roadmap]` opens an issue for each
- S-047-21: the upgrade proposal runs on the first tick, a sweep or not, whose gate version or
  config at the default branch's head differs from what `proposed.json` says it last ran at,
  once, and records them there only after it ran; a tick with neither changed, sweeping or
  not, runs none and mints no App token; a failed proposal runs again on the next sweep; a
  gate without `proposed.json`, or with one it can't read, runs it on its next tick (D-171)

## Out of scope

- Opening the upgrade pull request from the sweep: an agent session still does, after the
  maintainer's answer or under `act` (S-014-11, S-014-12); the sweep only opens the issue,
  as the release workflow does
- Refusing a deprecated key automatically once the report reads none: the refusal stays a
  maintainer's decision under D-63, and a repo outside the maintainer's fleet can't be read
- Repos that use shipmill but aren't connected to the maintainer (another owner's public
  repos): `shipmill deprecations` reads only the repos it is given or the host's gates
- A sweep that proposes for a component's home or a chain (spec 017, 043): each repo's own
  gate proposes for its own config
- An upgrade for `[agents] credit` (spec 051), catalogued after this spec with no migrating
  upgrade: its move to `[agents] author` is its own decision
- Changing `[agents] sweep_hours`'s default to reach repos sooner: 6 hours is soon enough for
  an offer

## Decisions relied on

- D-4: settings live in `.github/shipmill.toml`; the proposal reads that file
- D-10: the maintainer accepts or declines; shipmill proposes
- D-14, D-54: the gate writes as the App, and without it shipmill writes nothing
- D-58: the gate's timed sections run on its sweep (it supersedes D-57)
- D-249 (supersedes D-63): a key goes with no deprecation before it, and its upgrade stays to take it out (at the time of this spec it was refused only once no connected repo relied on it)
- D-171: the proposal runs once per gate version and config, not on every sweep (#2503)

## Issues

- shipmill/shipmill#903: S-047-7, S-047-8
- shipmill/shipmill#904: S-047-1, S-047-2, S-047-3, S-047-4, S-047-5, S-047-6, S-047-9, S-047-10
- shipmill/shipmill#905: S-047-11
- shipmill/shipmill#906: S-047-12, S-047-13, S-047-14, S-047-15, S-047-16, S-047-17
- shipmill/shipmill#911: S-047-18, S-047-19, S-047-20
- shipmill/shipmill#2503: S-047-21

## Verification

- S-047-1: `tests/test_gate_upgrades.py` runs a swept tick with a pending upgrade and `app_id` set; the issue is written as the App before the sweep's read, whose UPGRADE_PENDING row holds it
- S-047-2: the same file leaves the gate's checkout on a session branch with its own and an unsaved config while the default branch moves on; `head_config` reads the default branch's new head and moves no branch
- S-047-3: under `upgrade = "observe"` the swept tick opens nothing and closes the decided upgrade's open issue and a withdrawn one's
- S-047-4: without `app_id` the tick writes no issue, and `shipmill status` lists the pending upgrade with `upgrade --apply <id>`
- S-047-5: dropped in #2503
- S-047-6: an issue the release workflow opened is updated by the sweep, and no second issue opens for the id
- S-047-7: `tests/test_upgrade_proposals.py` gives an issue a marker newer than the catalogue's version; its title, body, and labels stay and the run reports it unchanged
- S-047-8: an issue whose marker names an unknown, unwithdrawn id stays open and unchanged
- S-047-9: a proposal GitHub refuses leaves the walk and launch as without it, `sweep.json` holds the error, and `shipmill factory`'s `gate` check reports it with its fix
- S-047-10: the swept tick's decision line reads `upgrades: 1 opened`, and `gate --dry-run` writes no issue and prints what it would propose
- S-047-11: dropped in #3729; before it, `tests/test_deprecations.py` compares the catalogue's entries with their replacements and upgrades, and doctor's `FAIL` rows with the keys a config relies on, for each entry alone and all together (S-175-24, spec 175)
- S-047-12: dropped in #3729; before it, `tests/test_deprecations_report.py` reads two repos, one setting `[agents] prs`; it is listed under `agents-prs` with its upgrade's state and the command exits 1, and with neither relying each block reads `none of 2 repos` and it exits 0
- S-047-13: dropped in #3729; before it, each of the six upgrade states is read from fake issues and pull requests
- S-047-14: dropped in #3729; before it, an unreadable repo, a config that fails to parse, and no repos to read each exit 2 naming the cause
- S-047-15: dropped in #3729; before it, with no `--repo` the command reads the host's gate jobs from their plists, and `--fleet` reads the fleet file as `fleet.py` does
- S-047-16: dropped in #3729; before it, `--json` prints `{"repos", "deprecations": [{"id", "replacement", "upgrade", "relied_on_by"}]}`
- S-047-17: dropped in #3729; before it, `docs/release-lanes.md`, Retired keys, gives the four steps, ending with `shipmill deprecations <id>` reading none before the decision
- S-047-18: `tests/test_retire_key_upgrades.py` applies `drop-agents-prs` to a commented config with an inline comment on `prs`, and to a CRLF file whose last line has no newline; each result is the input less that one line, the upgrade reads decided, `upgrade --json` lists nothing, and doctor gives no `[agents] prs` warning
- S-047-19: the same file applies `drop-roadmap` before `[agents]`, `[agents.roles]`, and `[[version_lines]]`, and at the end of the file; `wip = 3` lands at the end of `[agents]`'s body and the result loads, and with `[agents] wip = 7` or no `[agents]` the edit adds no line; an inline or dotted `[roadmap]` is refused with the file untouched
- S-047-20: `src/shipmill/deprecations.py` names `drop-agents-prs` for `agents-prs` and `drop-roadmap` for `roadmap`, and a swept tick over a config that sets both opens one issue for each, which `shipmill deprecations` reads as open
- S-047-21: `tests/test_proposed_on_change.py` runs a gate's first tick, later ticks and a sweep with nothing changed, a tick after a version change, one after a config edit that decides an upgrade (its issue closed), a refused proposal and the sweep after it, and an unreadable `proposed.json`; `tests/test_gate_upgrades.py` keeps the last proposal's record through two later ticks that mint no App token
