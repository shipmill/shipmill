# S-161: A component's gate reads its own repo alone; the home's gate computes the product view once

status: approved
serves: G-15

## Problem

A component's gate reads its whole product, though what it needs of it is a few numbers
(shipmill/shipmill#2481, part of #2480). On `main`:

- `src/shipmill/tick_read.py`'s `tick_token` mints, in a component, a probe token over the
  repo and its home, reads the home's `[product] repos` with it (`home_repos`), then mints a
  second token over the whole product (S-093-5); `src/shipmill/app.py`'s `mint_tick` calls
  `GET /repos/{repo}/installation` once for each repo it covers, so one mint over a product of
  a home and 22 components makes 23 such calls
- `src/shipmill/state/intake.py` (the logic behind
  `skills/product-intake/scripts/intake_state.py`) reads the product through
  `shipmill gh --product`: `product_of` reads the home's config for the `[agents] outcomes`
  and `projects` limits, `outcomes_in_flight` and `projects_active` count with one call per
  owner, and `product_plan_issues` reads each other repo's open plans with one process per
  repo, a query a page. The gate runs it in tiers 4 and 6 and in the sweep
  (`src/shipmill/state/watch.py`'s `intake_run`), so a tick that reads them all reads the
  product three times
- `src/shipmill/state/triage.py`'s `product_states` reads the holds of a component's issues
  on other repos' items through `shipmill gh --product`, and the change check
  (`src/shipmill/gate.py`'s `WatchState.waited_items`) reads the items idle hands and open pull
  requests wait on in any repo with the tick's token

On a component with 7 open items of such a product, a forced walk took 106 s, about 55 s of
it the two product reads of tiers 4 and 6; a sweep took 159 s and 607 calls, of which the
token took up to 13 s and the three product reads about 105 s, and it found no row; 35 of 56
sweep failures in the gate logs since October came from another repo's read inside product
intake (TLS timeouts, a 504).

The limits are the product's, set once in the home (spec 101, S-106-28), so every component
computes the same numbers on its own. Computed once by the home and handed to each
component, they cost a component's tick one read of its own repo.

## Behaviour

D-200, added with this spec, records the rule: a component's gate tick reads its own repo
alone and takes the product from a view the home's gate publishes in it. A component's
sessions are untouched: they still read the product through the read token (D-84, spec 065),
and a person's `intake_state.py`, `triage_state.py` or `shipmill status` run reads the
product as before. Only the gate's own reads change.

Adds: `src/shipmill/product_view.py`, `--product-view`, `intake_state.py --product-view`, `triage_state.py --product-view`, `watch_state.py --product-view`, `product-view.json`, `shipmill-product-view`, `<!-- shipmill:product-view`, `model.ProductView`, `product-view`, `<closed>`, `tests/test_s161_component_gate.py`, `tests/test_s161_product_view.py`; the gate's state files it reads exist at run time: `tick.json`, `sweep.json`, `precheck.json`; `watch_state.py --tier` and `triage_state.py --home` are flags of the package's modules today, their scripts shims (spec 148)

### The product view

The product view is what a gate needs of its product, for one repo of it. It is a Foundation
concept (D-195), seen by the home's gate that computes it, the component's gate that reads it,
and `intake_state.py` and `triage_state.py` that use it, so it is declared once, as
`model.ProductView` in `src/shipmill/model.py`, and its marker kind `product-view` joins
`model.MARKS` (D-197) and the Markers table of `docs/foundation.md`. Its keys:

| Key | Value | Means |
|---|---|---|
| `home` | `<path>` | the product's home, owner/name |
| `at` | `<time>` | when the home's gate read the product |
| `until` | `<time>` | `at` plus twice the home's `[agents] sweep_hours`: the view is taken until then |
| `outcomes_limit` | `<int>?` | the home's `[agents] outcomes`; absent without one |
| `outcomes` | `<int>?` | the open opportunities of the product's repos other than this one (spec 101's count) |
| `projects_limit` | `<int>?` | the home's `[agents] projects`; absent without one |
| `projects` | `<int>?` | the heads of the product's repos other than this one that read active or in focus (S-106-28) |
| `starts` | `<int>,…?` | this repo's held heads whose turn it is to start, by S-106-14's order across the product |
| `overdue` | `<ref>,…?` | the product's plans that read `PLAN_OVERDUE` (S-106-9) |
| `open` | `<ref>,…?` | items of other repos of the product read open |
| `closed` | `<closed>,…?` | items of other repos of the product read closed as completed (a pull request: merged), each with its close time |
| `not_planned` | `<closed>,…?` | items of other repos of the product read closed as not planned, each with its close time |

`<closed>` is a value type the codec (`src/shipmill/marker_text.py`) gains with this spec: an
item reference and the `closedAt` GitHub gave it, `<ref>@<time>` (`acme/api#12@2026-12-16T09:30Z`),
the time to the minute in UTC as `<time>` writes it. The close time is GitHub's own, read by the
home, so a reader that needs when an item closed (a pull request's hand, D-159) reads it from the
view as it read it from GitHub.

`open`, `closed` and `not_planned` name every item of another repo of the product that this
repo's open items wait on, as the deterministic readers know a wait after spec 160 (D-198): an
open issue's blocked-by relation (GitHub's `blockedBy`, D-163), and, on an open issue or pull
request, the `depends=` and `holds=` keys of the `read` markers in its readings comment and the
`item=` key of its newest `waits-on` marker, each in a comment of shipmill's own (D-62) by the
App, read through `marker_text.parse`. No body's or comment's text is read for them: a pull
request's dependency is its `read depends=` reading, which replaces the strict `Depends on` line
there (spec 160, section 4). A repo's own counts are never in its view: each gate counts its own
repo from its own read, so the part it can see changes is always fresh.

### Where a component reads it

The view of a component lives in the component: one issue titled `Product view`, labelled
`shipmill-product-view`, opened and edited by the App, whose body is a visible line saying
the view in words (`Product view of <home>, read at <at>, taken until <until>: outcomes K of
N, projects K of N`) with the `product-view` marker under it, then the agent marker (D-62).
A component's gate reads it with its own tick token, in one GraphQL read of its own repo, at
most once a tick, when the first of these needs it: the change check, when an idle hand or an
open pull request waits on an item of another repo (it runs before the tiers, so it reads the
view then, and the tiers and the sweep of the same tick take that read), tier 4 or 6, or the
sweep. A tick none of these needs reads no view. The view read is the oldest open
issue labelled `shipmill-product-view` whose author is the `--bot-login` and whose last
editor, when edited, is the `--bot-login` too (D-16), with exactly one well-formed
`product-view` marker whose `home` is the component's `[product] home`. Any other such
issue reads as none. The tick writes what it read to `product-view.json` in its state
directory, which its change check, tiers and sweep take; a dry run keeps it in a temporary file
removed when the tick ends, as it writes no state file of its own.

The record is not work: `shipmill-product-view` joins `src/shipmill/label_registry.py`,
`triage_state.py`'s `PROPOSAL_LABELS` (read as a proposal, as spec 145's record) and
`intake_state.py`'s `SKIP_LABELS` (never feedback).

How old a view a component takes:

- **Fresh** (the tick's start is before `until`): taken as it is
- **Stale** (at or past `until`): unknown. Each limit it names reads no room (`room` 0, so a
  new outcome is held as S-101-6 says and no head starts), its `starts` start nothing, and an
  item it names reads unknown. The text output's `note:` line on stderr says
  `product view of <home> read at <at>, past <until>: its limits read no room`
- **None**: no limit, as S-101-3 reads a home config that can't be read, with the `note:`
  line `no product view of <home> in <repo>: no limit read`; an item of another repo reads
  unknown

### What a component's tick reads

In a component (`.github/shipmill.toml` sets `[product] home`), every GitHub read a gate tick
makes names its own repo alone:

- **The token** (`src/shipmill/tick_read.py`): `tick_repos` asks for the gate's repo alone,
  and `tick_token` mints no probe and reads no home config (`home_repos` goes): one
  `GET /repos/{repo}/installation` and one access-token request. In a home repo and a lone
  repo the token covers what S-093-5 says; a cached token is reused as S-093-6 says
- **Intake** (`src/shipmill/state/intake.py`): `intake_state.py --product-view FILE` reads the
  limits and the other repos' counts from the view: `in_flight` is the repo's own open
  opportunities plus the view's `outcomes`, `active` its own active heads plus the view's
  `projects`, each limit the view's. A held head of its own that `starts` names reads
  `PROJECT_START_DUE`, `its turn to start`, while its own read still reads it
  `PROJECT_HELD`; the view's `overdue` is the product's overdue plans for S-106-9's
  `PLAN_WAITS` and the `overdue` key of `--json`'s first line. With the flag it runs no
  `shipmill gh --product` and reads no home config; without it, as before
- **Triage** (`src/shipmill/state/triage.py`): `triage_state.py --product-view FILE` reads a
  hold on another repo's item from the view (`open` BLOCKED, `closed` UNBLOCKED,
  `not_planned` UNBLOCKED with `:not_planned`), and one the view doesn't name, or names in a
  stale view, as unknown with D-60's note on a home item, as S-065-9 reads a failed read; its
  own GraphQL reads name its repo alone, and it runs no `shipmill gh --product`
- **The change check** (`src/shipmill/gate.py`, `src/shipmill/walk.py`): `waited_items` reads
  the component's own items alone. An item of another repo that an idle hand waits on or an
  open pull request depends on takes its state from the tick's one view read (above): closed,
  with the view's close time as its `closedAt`, when a fresh view names it under `closed` or
  `not_planned`; otherwise, in a stale view, a view that doesn't name it, or no view, it is not
  read and reads unknown, so an idle hand on it wakes after `[agents] idle_days` (D-111) and a
  pull request's hand stays. A pull request's hand thus still ends as D-159 says, once every
  item it depends on is closed with the latest close after the hand, the close times of other
  repos' items being the view's (`cleared_pulls`). `precheck.json`'s `outside` is false in a
  component, since a close in another repo now reaches it as the home's edit of its view, a
  change in its own repo. This replaces, in a component, D-135's read of another repo's items
  and D-156's 60-minute floor for them
- **The tiers and the sweep** (`src/shipmill/state/watch.py`): `watch_state.py --tier N` and
  `--sweep` take `--product-view FILE` and pass it to `intake_state.py`, and in a component to
  `triage_state.py` too

### What the home's tick reads and writes

In the product's home (`[product] repos`), the tick reads the product once
(`src/shipmill/product_view.py`), at most once a tick and only when tier 4 or 6 or the sweep
first needs it, so a tick that reads them all reads it once and a tick that reads none of them
reads none of it:

- **One batched read**: one GraphQL request per owner of the product's repos, the home
  included, through the tick's reads (its read token covers the home and its `[product] repos`,
  S-093-5): for each repo its open opportunities' count, its open project heads (as
  `projects_active` reads them), its open plan issues (as `product_plan_issues` reads them),
  its open issues' `blockedBy` items in other repos of the product with their state, stateReason
  and closedAt, the App's comments on its open issues and pull requests for their `read` and
  `waits-on` markers (parsed by `marker_text.parse` alone, D-198), and, for a component, its
  open `shipmill-product-view` issues. The items those markers name in other repos of the
  product, when any is not already in the answer, are read in one more request per owner, their
  state, stateReason and closedAt alone. A repo with more than a page of any of these gets one
  more request for that repo's next page alone. A request that fails fails the tiers that
  needed it, as a failed product count exits 2 today (S-101-5)
- **Each repo's view**: from that one read, the tick computes the view of every repo of the
  product, the home's included, as the table above says, with `at` the read's start and
  `until` `at` plus twice its own `sweep_hours`. It writes the home's own to `product-view.json`
  and runs its own tiers and sweep with `--product-view`, so `intake_state.py` reads no other
  repo there either; the home's `triage_state.py` gets no `--product-view` and reads its holds
  as before
- **Publishing**: after the read, the tick writes each component's view as its record, with the
  coordinator's product token (D-83: issues write, nothing more): it edits a record whose
  marker differs from the view in a key other than `at` and `until`, or whose `at` is
  `sweep_hours` or more before the read, in one GraphQL mutation request per owner, and opens
  the record in a component that has none. A dry run writes none. A failed write fails nothing:
  the tick's decision and exit are those of the same tick without it, and `tick.json`'s
  `product_view` names the write and its error's first line; the next tick that reads the
  product writes again

A home's sweep, every `sweep_hours`, reads tiers 4 and 6 and the sweep's intake, so a home
whose gate runs refreshes every view at least once a sweep, and a view is stale only once the
home's gate missed two sweeps.

### What changes in the older specs

- S-093-5's component clause is replaced: the build marks S-093-5 `dropped in #N, see S-161-1
  and S-161-2`, S-161-2 restating its clauses for a lone repo and a home repo
- S-101-5 and S-065-8 stand for a run without `--product-view`, a person's or a session's;
  the gate's runs take the view
- `docs/install.md`'s paragraph on the gate's own reads says that in a component they read
  the component alone and take the product from its view, and `docs/gate-walk.md` names the
  home's product read, the view and how old a component takes it

## Acceptance criteria

- S-161-1: in a component, `tick_token` with no cached token makes exactly one `GET /repos/<repo>/installation` request and one access-token request whose `repositories` is the component's name alone, reads no contents of the home, and returns a token over the component alone; with a cached token of the same App over the component with at least 30 minutes left it makes no request
- S-161-2: in a repo without `[product]` the tick's read token is asked for the gate's repo alone; in a home repo for the gate's repo and its `[product] repos`; a home listing a repo of another owner mints no token and the tick reads as the host with `why` naming that repo
- S-161-3: a component's tick that runs its pre-check, change check, every tier and the sweep, over stand-ins that record every GitHub request and command, makes no request that names a repository other than the component's (a GraphQL `repository` or `issueOrPullRequest` argument, a REST path, a `-R`), runs no `shipmill gh --product`, and writes no `app-token-read-<owner>.json`
- S-161-4: a component's sweep tick whose stand-in fails every request naming another repo of the product (a TLS error, a 504) ends with the same decision, exit code, and `sweep.json` rows as the same tick whose stand-in answers them
- S-161-5: a component's tick reads its view at most once, in one GraphQL request of its own repo, when its change check (with an idle hand or an open pull request waiting on another repo's item), tier 4 or 6, or the sweep first needs it, and its later readers take that read; a tick none of them needs reads no view; the view comes from the oldest open `shipmill-product-view` issue authored and last edited by the `--bot-login` with one well-formed `product-view` marker naming its `[product] home`; an issue by another author, last edited by another login, with a malformed marker, or naming another home reads as no view, and a real tick writes what it read to `product-view.json`, a dry run to no file of the state directory
- S-161-6: `intake_state.py --product-view FILE` with a fresh view naming `outcomes_limit=5` and `outcomes=3`, in a repo with 1 open opportunity, prints `outcomes in flight: 4 of 5 (product <home>)` and `--json`'s first line carries `{"limit": 5, "in_flight": 4, "room": 1}`; the same with `projects_limit` and `projects` gives the `projects` line and key; the run invokes no `shipmill gh --product` and reads no home config
- S-161-7: with `--product-view`, a held head of the repo that the view's `starts` names reads `PROJECT_START_DUE` with the note `its turn to start`, a held head it doesn't name reads `PROJECT_HELD`, and the view's `overdue` gives the `overdue` key of `--json`'s first line and S-106-9's `PLAN_WAITS` note
- S-161-8: with a view whose `until` is at or before the run's start, each limit it names reads `room` 0, no head reads `PROJECT_START_DUE` from its `starts`, and stderr carries the `past <until>` note; with no view in the repo, the outputs and exit code are those of S-101-3's run with no limit, and stderr carries the `no product view` note
- S-161-9: `triage_state.py --home <home> --product-view FILE` reads a hold on another repo's item BLOCKED when the view names it `open`, UNBLOCKED when `closed`, UNBLOCKED with `:not_planned` when `not_planned`, and unknown with D-60's note on a home item when the view doesn't name it or is stale; every GraphQL request it makes names its own repo alone, and it runs no `shipmill gh --product`
- S-161-10: in a component, the change check's `waited_items` reads only items of the component; an item of another repo that an idle hand waits on or an open pull request depends on reads closed, with the view's close time as its `closedAt`, when a fresh view names it under `closed` or `not_planned`, and is not read (unknown) when the view is stale, doesn't name it, or is missing; a pull request whose every dependency reads closed that way ends its hand by `cleared_pulls` with the latest of those close times, as D-159 says; and `precheck.json` records `outside` false
- S-161-11: a home repo's tick that reads tiers 4 and 6 and sweeps, over a product of one owner with every connection under a page and no `read` or `waits-on` marker naming an item the first request didn't answer, makes exactly one product read, one GraphQL request (one more when such a marker names an item of another repo), and every `intake_state.py` run of that tick gets `--product-view` naming the same `product-view.json`; no `shipmill gh --product` runs from `intake_state.py`; a home tick that reads neither tier and doesn't sweep makes no product read
- S-161-12: from one product read the home computes, for each component, `outcomes` and `projects` equal to the sums over the other repos of what `outcomes_in_flight` and `projects_active` count, `starts` equal to the component's heads `start_due` reads `PROJECT_START_DUE` over the whole product, `overdue` equal to `read_product_plans`' overdue, and `open`, `closed` and `not_planned` the states, with their close times, of the other repos' items its open issues are blocked by and that the `depends=` and `holds=` keys of the App's `read` markers and the `item=` key of the App's newest `waits-on` marker on its open issues and pull requests name; a marker by another author, and any text of a body or comment that is no marker, names nothing, and a fixture pull request whose body holds a strict `Depends on` line and no `read depends=` marker adds no item; a component's `in_flight` and `active` from its view and its own read equal the ones `intake_state.py` without `--product-view` computes over the same fixture
- S-161-13: after its product read, a home's tick edits a component's record only when its marker differs from the computed view in a key other than `at` and `until`, or its `at` is `sweep_hours` or more before the read; the edits of one owner go in one GraphQL mutation request with the coordinator's product token; a component with no record gets one opened, titled `Product view`, labelled `shipmill-product-view`, with the agent marker; a dry run writes none
- S-161-14: a home's tick whose record write fails ends with the decision and exit code of the same tick whose write succeeds, and `tick.json`'s `product_view` names the write and its error's first line
- S-161-15: a view's `until` is its `at` plus twice the home's `[agents] sweep_hours`, and its body's visible line says the same as its marker, which `marker_text.parse` reads with no malformed line; a `closed` or `not_planned` entry renders and parses as `<ref>@<time>`, and an entry without its time is malformed
- S-161-16: `model.MARKS` declares `product-view` with the keys of this spec's table, `docs/foundation.md`'s Markers table lists it, `src/shipmill/label_registry.py` declares `shipmill-product-view`, `triage_state.py` reads an issue with that label as a proposal, and `intake_state.py` reads it as no feedback
- S-161-17: `docs/install.md` says a component's gate reads its own repo alone and takes the product's limits from its view, `docs/gate-walk.md` names the home's one product read, the view, and how old a component takes it, and spec 093 marks S-093-5 dropped, naming S-161-1 and S-161-2

## Out of scope

- Goal reports and plans in the gate: they leave the gate in #2488; until it lands the view
  carries the product's overdue plans and the start order they decide, and once it lands the
  home's batched read drops the plan issues
- `shipmill status --summary` and the other read commands a person runs (#1995): they keep
  reading the product as before, through `shipmill gh --product`; they may take the view
  later
- A component's sessions: they read the product through the read token as D-84 says; only
  the gate's tick changes
- The home's own triage reads of holds on components' items and `upstream_state.py`'s reads
  of the components' reports: the coordinator's work, read as before with the home's tick
  token; the product read of this spec is intake's and the views'
- `src/shipmill/product.py` and `src/shipmill/product_home.py`: a component's direction
  (spec 071) is read by a session or a person, and intake's direction read in the gate is the
  checkout's own (`product show --local`); neither changes
- A product whose repos span owners: one request per owner, as today; nothing more
- An item of another repo that a component waits on by anything but a blocked-by relation or
  a marker of the App (a person's sentence no reading has turned into a `read` marker yet): the
  view names it not, so such a wait wakes after `idle_days` (D-111) or when the session reads it

## Decisions relied on

- D-4
- D-14
- D-16
- D-60
- D-62
- D-83
- D-84
- D-111
- D-135
- D-156
- D-159
- D-163
- D-172
- D-195
- D-197
- D-198
- D-200

## Issues

## Verification
