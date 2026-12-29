# S-166: v2 phase 4.0, the core: domain, ops, policy, forge, store, views, present, the routing entry and the import test

status: built
serves: G-23, G-15

## Problem

shipmill/shipmill#3254, part of #2646. `docs/v2-architecture.md` (accepted on 2026-12-16) moves
shipmill to a new core built beside the old code, then moves every command onto it one at a
time. Its section 4.0 is that core: `domain`, `ops` (the base types), `policy`, `forge`,
`store`, `views`, `present`, the routing `cli.py` and the import test. Section 4 says each phase
starts with a spec of its own, merged before its build (D-5); this is 4.0's.

4.0's start condition holds: spec 160 and spec 161 are `built`. Its input is ready:
`docs/v2-lift-findings.md` lists what each lifted module breaks of section 2's rules, with an id,
a fix and where the fix belongs (#3205, #3218, #3245, #3249), and `docs/domain-inventory.md`
Part 5 says what is left for `domain/`, step by step (#3246, #3248). Without this spec the
build has no agreed scope: which modules move, which finding each pull request fixes, how the
two choices #3218 left open and the policy layer's open choice are settled, where spec 155's
unbuilt parts go, and how big each pull request is, so that section 5's estimate can be checked
after 4.0 and the first two reads.

## Behaviour

4.0 lifts code that exists and is proven into the new packages, cuts its imports of old
modules, and leaves every old module importing the moved names from their new place. It adds
no feature, command, flag or config key (section 5, the freeze; section 7, answer 1), and it
changes nothing a user or a skill sees: every command prints what it printed, every config that
loads today loads the same way, with the same refusals, and every marker shipmill writes is
spelled as it is. The one exception is spec 155's approved, unbuilt behaviour, which 4.0 builds
inside `forge/` (section 8 below), as section 4.0 says.

Adds: `domain/`, `ops/`, `policy/`, `forge/`, `store/`, `present/`, `commands/`, `domain/__init__.py`, `src/shipmill/domain/`, `src/shipmill/ops/`, `src/shipmill/policy/`, `src/shipmill/forge/`, `src/shipmill/store/`, `src/shipmill/present/`, `src/shipmill/commands/`, `commands.MOVED`, `tests/test_v2_imports.py`, `ALLOWED`, `RE_ALLOWED`, `TOML_ALLOWED`, `domain.grammar`, `domain.codec`, `domain.ItemSource`, `domain.Hub`, `domain.RepoReads`, `domain.VerdictStore`, `domain.Clause`, `domain.ShipmillError`, `ops.Code`, `ops.Code.INTERNAL`, `ops.Refusal`, `ops.Refused`, `ops.Done`, `ops.Result`, `policy.load`, `policy.raw`, `policy.Settings`, `policy.RefusedKey`, `policy.Invalid`, `store.Kept`, `forge.call`, `forge.BudgetHold`, `forge.BudgetRecord`, `forge.RelationFailed`, `views.View`, `views.GRAPH`, `ItemGraphFilter`, `present.Result`, D-220; spec 155 adds `shipmill budget spend` (built in 4.1); the gate's state file `handed.json` exists at run time

### 1. Scope

Exactly section 4.0's list, built by lifting what exists:

| Package | Lifted from | Builds new |
|---|---|---|
| `src/shipmill/domain/` | `model.py` split by concept, `marker_text.py` (the codec), `config_marks.py` (R-8), `triage_states.py` (with `autonomy.StageKind`), `label_registry.py`, `lanes.py`, `version.py`, the claim's types of `claim_lease.py`, `start.Clause` (M-4), `readings.app_of` (S-3), `RepoName` of `deprecations_report.py` (R-7), the graph functions of `present.py` (P-4), the error base of `errors.py` (A-1) | the `Hub` base (O-4), the repo reads protocol (S-5), `GoalFacts`' typed end (M-1) |
| `src/shipmill/ops/` | `Code`, `Refusal`, `Refused` and `Done` of `operations.py` | `Code.INTERNAL` (O-2), the base result with `command` (O-1), the stored refusal's reader (M-5) |
| `src/shipmill/policy/` | `policy.py`, and the settings types and their parsers of `config.py`, `agents.py`, `autonomy.py`, `decide.py`, `environments.py`, `sandbox.py`, `land_window.py`, `downstream.py` | one strict `load` (R-2), the raw read (R-14), `RefusedKey` (O-10), `policy.Invalid` (O-5); `requires.py` (the `requires` check, which reads the installed version) and `schedule.py` (a lane's windows and freezes) move here too |
| `src/shipmill/store/` | the tables and codec of `item_cache.py`, `verdict_row.py` (S-3) | `Kept[Key, Value]` (section 2) |
| `src/shipmill/forge/` | `GitHubReads`, `GitHubDirection` (S-1), `item_list.py`, `item_facts.py`, `github_budget.py`, the logic of `scripts/gh_call.py` (F-6), `call_ledger` and `gh_kind` from #2828 (F-1) | `forge.call` (F-2), the routed spawns (F-7) |
| `src/shipmill/views.py` | itself | `View`, one per result type (P-1) |
| `src/shipmill/present/` | `present.py` | nothing |
| `src/shipmill/commands/` | nothing | `MOVED`, the empty registry of moved commands |

Spec 143's remaining families (#2727) are phase 4.2, not 4.0: 4.0 builds only the base types,
and every operation module (`answer.py`, `asking.py`, `claims.py`, `pr_open.py`, `progress.py`,
`readings.py`, `review_record.py`, `spec_open.py`, `wait.py` and the rest) stays where it is,
importing the base from `ops/`, until its family moves.

### 2. Layout and names

- Each new package sits under `src/shipmill/` beside the flat modules (section 2, answer 3)
- Two flat modules already hold a v2 name, `policy.py` and `present.py`. Each becomes the
  package of its name: its code moves into the package, whose `__init__.py` exports every name
  old code imports today, so no importer changes and nothing is renamed at the end
- `cli.py` (9,022 lines, imported by more than 150 modules and tests) keeps its name and its body through 4.5. 4.0
  puts the routing at the top of its `run`: a command named in `commands.MOVED` runs from
  `commands/`, any other runs the old parser as today. `MOVED` is empty after 4.0. The import
  test reads `cli.py` as an old module until 4.6, when the old body is deleted and the routing
  alone is left, under the name section 2 gives it; the entry point
  (`shipmill = "shipmill.cli:run"` in `pyproject.toml`) never changes
- An old module that loses code keeps a line per moved name that imports it from its new place,
  so its importers keep working (section 4.0: "Old modules import the moved code from its new
  place")

### 3. The import test

`tests/test_v2_imports.py` reads the imports of every module under the v2 packages, `views.py`
included, with an AST walk (standard library only, no new dependency), type-only imports under
`TYPE_CHECKING` and imports inside functions included, and holds section 2's rules:

- `domain` imports nothing of shipmill's outside it, and none of `subprocess`, `socket`,
  `urllib`, `http`, `sqlite3`, `os.environ`, `time.time`, `datetime.now`; the clock is an
  argument (`model.py`'s rule from spec 146)
- `policy` imports only `domain` and itself, so `ops` can import it with no cycle
- `ops` imports only `domain`, `policy` and itself
- `forge` and `store` import `domain`, `policy` and themselves, never `ops`'s operations, and
  never each other
- `views` imports result types only, and the `View` type it declares; `present` imports only its
  own `Result` and `views.View`, never a result type or a field name
- `commands` has no rule of its own in 4.0, since it holds only the empty `MOVED`; 4.1's spec
  states it when the first command moves
- no v2 module imports a flat module of the old tree, `cli.py` included, except through an entry
  of `ALLOWED`, a tuple in the test of `(v2 module, old module, names, reason)`; the test fails
  on an entry no import uses, so the list only shrinks
- `re` is imported only by the modules in `RE_ALLOWED`, each entry naming the kind of text it
  reads; `tomllib` only inside `policy/` and the modules in `TOML_ALLOWED` (R-14)

`ALLOWED`'s first entries are the old modules 4.0 cannot cut without moving a command or lifting
a rule module a command owns, each named in the pull request that adds it, with the phase that
removes it. As built:

| v2 module | Old module | Why it stays | Removed by |
|---|---|---|---|
| `domain` (`triage_states`) | `item_rules` (`STATES`) | `item_rules` holds the state table and the triage rules (#3114), 3,473 lines importing a dozen old modules; lifting it is the state readers' move | 4.1, the state readers |
| `domain` (`triage_states`) | `state.triage` | the triage read's script module, which `triage_states` imports today; cut when the state readers move | 4.1, the state readers |
| `forge` (`item_facts`) | `command_marks`, `item_marks`, `thread_marks`, `readings` | the per-kind readers of the marks an item's facts carry; each moves with the family that writes its kind | 4.1 (`readings`), 4.2 (the rest) |
| `forge` (`gh_call`) | `gh_call` (inside a function) | a gh call handed no runner of its own runs through the shim, which passes the host's state folder to `forge.call` (F-5) | 4.1 to 4.5, as the shim's callers call `forge.call` with the folder (F-8) |
| `policy` (`[decisions]`) | `scripts.decisions` | `decide.py` reads the decision zones through it; R-13 merges the two parsers | 4.2, asking and deciding |
| `policy` (`agents`) | `cli_command` | the CLI's form a `[product]` refusal names (#236) | 4.5, setup's commands |
| `policy` (`legacy`) | `refused` (inside functions) | the old reader's wrapper, so `policy/` holds no catalogued key (section 6) | 4.6, with the old reader |

A build pull request that needs another entry adds it with its reason; one that removes the need
deletes the entry in the same pull request. `domain.label_registry` needs none: the flat
`label_registry.py` keeps `python -m shipmill.label_registry docs`, which runs `label_docs`.

`RE_ALLOWED`'s first entries, by module (the choice in section 11.2):

| Module | Kind of text | Finding |
|---|---|---|
| `domain.codec` | the marker codec: keys' value shapes and the visible lines' templates | M-3, the codec itself |
| `domain.grammar` | refs, ids, logins, SHAs, times, dates, owner/name, and `label_registry`'s label grammars (a color, a section key, a spec number, a description's placeholder) | M-2, R-7 |
| `domain.version` | version strings | section 2's allowed kinds |
| `domain.claim` | the claim ref's commit message, a git object and not GitHub text | C-8 |
| `policy` (each settings module) | a value of the config file's own grammar: a glob, a branch name, a duration, a host, a lane window, a version bound | R-1 |
| `forge.gh_output` | gh's and GitHub's error text: a rate limit, a transient failure, a status line | F-9 |
| `store.files` | the cache's file name, its folder's path, `mount`'s lines | S-9 |

### 4. `domain/`

`model.py` is split by concept into modules of `domain/` (item, reference and kind, holder,
state, step, link, goal, label, the graph, lane, version, claim, the land window's one rule in
`domain.window`), and `model.py` imports it all back. A v2 module imports a concept from its own
module; `domain/__init__.py` exports the protocols below, `Clause` and `ShipmillError`. It adds no
concept the Foundation's inventory doesn't list (section 2).

Four concepts this section and section 12's row 4 first listed are not in `domain/` after 4.0, as
the answer on #3329 accepted: decision and plan move with their family in 4.2 (row 11 of the table
below), the environments' settings are `policy.environments`, and `changelog.py` stays in the old
tree, since it reads `policy.Style`, which `domain` can't import; the spec of the phase that moves
its commands places it.

The list read's types (`Listing`, `Listed`, `Blocker`, `Source`) are `domain.listing`, since `store`
keeps a listing and `forge` reads one, and neither imports the other (#3289).

The findings 4.0 fixes here, by id:

- **A-1**: the error base is declared in `domain/` (`ShipmillError`); `errors.ReleaseError` is
  that class under its old name, so every `except ReleaseError` still catches it
- **M-1**: `GoalFacts` holds its end as typed fields (met or dropped, the date, the reason),
  parsed once by the direction reader that builds it (`product.parse_end`); `domain` reads no
  `Met:` or `Dropped:` line
- **M-2**: the ref, id, login, SHA, stamp and date patterns move into `domain.grammar`, the one
  `domain` module on `RE_ALLOWED` besides the codec
- **M-3**: the registry and its codec become one `domain` module, `domain.codec`: `MARKS` (each
  kind's keys, writers and visible template, as D-197 declares them), `_TOKEN_SHAPES`, and
  `marker_text.py`'s `parse` and `render`. D-197 put the registry in `model.py` and the codec in
  an adapter, `marker_text.py`; section 2 makes both the domain's, so D-220 rewords D-197, and
  this spec amends S-160-5 (the one module that spells a marker line is `domain.codec`, which
  `marker_text.py` re-exports) and S-160-9 (the registry and the codec are one module, and
  nothing outside it holds a kind, key or template)
- **M-4**: `Clause` is declared in `domain/`; `start.py` imports it from there
- **O-4**: `domain.Hub` is the base protocol of a write's hub; each family's narrower hub moves
  with its operation in 4.2
- **O-13**: the codec's private `_Refused` is renamed `_Broken`
- **P-4**: `kept`, `view_tree`, `view_take`, `view_waits`, `view_waited_by`, `view_members`,
  `NAMED_BY` and `named_edge` move from `present.py` beside `ItemGraph`
- **R-7**: `RepoName` moves into `domain.grammar`; `deprecations_report.py`, `state_counts.py` and
  `cli.py` import it from there
- **R-8**: `config_marks.py` (the `upgrade`, `direction` and `permission` marker kinds) is lifted
  beside the codec, not into `policy/`
- **S-3**: `readings.app_of` (a login rule) and the `text-wait` label's name move into `domain/`
- **S-5**: `domain.RepoReads` declares the rules' repo reads (tags, compares, direction history,
  decided pull requests, the direction, both logins) as a protocol, freshness a parameter;
  4.0 declares it alone. Implementing it in `store` over the answers table and moving
  `triage.rules_of`'s callers onto it are 4.1's (#3289); until then the triage rules read through
  `item_rules.RepoReads`, another protocol of the same name
- **C-8**: the claim message is a git object, not GitHub text: `domain.claim` keeps its grammar
  and is on `RE_ALLOWED` by name

`domain.ItemSource` (spec 158's `model.ItemSource`), `domain.Hub`, `domain.RepoReads` and
`domain.VerdictStore` are the protocols `ops` reaches the outside through (section 2).

What Part 5 of the domain inventory leaves is not 4.0's where it lives in a module a command
owns; 4.0 lifts each type as it is and adds no field:

| Part 5 step | What is left | Where it goes |
|---|---|---|
| 2, holder | a start clause's holder as text (2.10) | 4.3, with `start.py` and the tick |
| 3, item reference | the text forms of 2.6 in `gate.Launch`, `gate.Running`, `gate.LastResult` and the history, `veto.Window.item`, `watch.IdleHand.waits`, `triage_line.Issue.note` | 4.1 (`watch`, `triage_line`), 4.3 (`gate`), 4.2 (`veto`) |
| 4, step | the hand-off's sentence in `model.Detail.step` and `thread_marks.HandOffMark.step` | 4.1, with `items show`'s move, since renaming the field changes its JSON |
| 5, hand | `watch.IdleHand` parsing `handed.json` | 4.1 (`watch`), with 4.3's `handed.json` codec |
| 6, wait | `item_list.Blocker`'s W4 and `text-wait` record | 4.1, the state readers (D-149 is checked there) |
| 7, watch row | `status.Row`, `findings.Finding`, `fleet.Row`; `walk.Flight`, `gate.InFlight` | 4.1 (`watch the fleet`), 4.3 |
| 8, state name | `str` states in `triage_line.Issue`, `walk.Waits`, `item_rules.StateRow.holder`, `model.Node.state` | 4.1 (the state readers, `items show`), 4.3 (`walk`) |
| 9, session | `SessionId` and the `str` sessions of 2.11 | 4.3, the gate's state files |
| 10, pull request | `walk.Pull`, `status.Pull` | 4.1 (`status`), 4.3 (`walk`) |
| 11, claim, decision, opportunity, plan | moved as they are | 4.0 lifts the claim's types; the rest move with their family in 4.2 |
| 12, start record | one parse of the start record | 4.3, with the start predicate |

### 5. `ops/`, the base

- `ops.Code` is today's `operations.Code`, each member with its rule source, plus **O-2**:
  `INTERNAL`, which exits 1; `FAILED` stays for a failed GitHub read and exits 2 (S-143-5)
- `ops.Refusal` and `ops.Refused` are today's types; `operations.py` imports them back.
  `INTERNAL` is never raised in a `Refused`: it is the code of the failure result an unexpected
  exception renders as (exit 1), so a `Refused` always exits 2
- **O-1**: `ops.Result` is the base result of section 2's output rule, and a refusal renders as
  `{"ok": false, "command": ..., "refusals": [{"code", "rule", "message", "fix"}]}`. The
  existing operations keep `as_json`'s `operation` and `item` keys until each moves in 4.2
- **O-3**: `ops.Done` holds `touched` and `wrote` alone; `operations.Done` becomes a subclass of
  it in the old tree that keeps `lines` and `extra` for the operations that haven't moved, and
  each loses them when its result type declares its fields in 4.2
- **M-5**: the stored refusal keeps its code as text in `domain`; the verdict store's reader in
  `ops` turns it into a `Code` and refuses an unknown one, so no second enum appears in `domain`
- `merge_gate.Queued` stays a subclass of `ops.Refused` (O-15)

### 6. `policy/`

`policy.load(text, where)` parses the whole of `.github/shipmill.toml` into one typed
`policy.Settings`, strictly: an unknown key, at any level, fails with exit 2 naming the key and
the fix (Q-1). A reader of one table reads its field of the settings (R-2). By finding:

- **R-1**: `Table`, `loads`, the `requires` check and the branch-name rule move into `policy/`;
  the watch's raw-dict readers (`config.config`, `environments_toml` and the rest) stay as they
  are, with `config.Refused`, until 4.1 moves the watch, and then read the settings' fields
- **R-2**: one `load`; `config.read`, `read_unchecked`, `loads_unchecked`, `policy_branch`,
  `branch_in`, `AgentsConfig.load` and `gh_identity_of` keep their behaviour for their callers
  until those move. A read of another repo's config for one table (S-038-4) is a declared raw
  read through `policy.raw`, which builds no settings
- **R-4**: the choice in section 11.3. `policy.load` knows none of the catalogued keys and
  readings (the table below) and refuses each as an unknown key; the malformed
  `[agents.sandbox]` keys (spec 087) stay coded refusals, `policy.RefusedKey`, since they are a
  bad value, not an old key (O-10)
- **R-5**: the refusals are a field of the settings; a command's result carries them and the
  renderer prints them once. `refused.py`'s module-level set stays for the old commands
- **R-6**: `policy/` is built without D-63's catalogue; `deprecations.py`, its doctor rows and
  `shipmill deprecations` stay in the old tree and are deleted at 4.6 with the old reader
- **R-9**: `policy.load` reads `[autonomy]` alone; `[agents] prompt` sets no level
- **R-14**: `policy.raw(text)` is the raw read (TOML only, no settings) for `classify.py`,
  `upgrades.py` and `init.py`, which must see a key strict parsing refuses; `tomllib` is imported
  only inside `policy/` and the old modules on `TOML_ALLOWED` until each moves
- **O-5**: `policy` can't import `ops` (section 3), so `policy.load` raises `policy.Invalid`, a
  `domain.ShipmillError` naming the key and the fix, and the command that loads the settings
  turns it into an `ops.Refused` with `BAD_ARGUMENTS`; `config.Refused` stays for the watch's
  callers until they move. A departure from O-5's wording, which had `policy` raise `ops.Refused`
  itself and so made `ops` and `policy` import each other. `land_window.py`'s
  code that names `Code` stays in the old tree; only `LandWindow`'s settings and parser move
  here, and `model.py`'s window rule, which names none, is `domain.window` (section 4)
- **O-10**: `refused.Refusal` becomes `policy.RefusedKey`, each with its code

**The old tree keeps D-63's path until its commands move.** No command reads `policy.load` in
4.0: `commands.MOVED` is empty. The old readers (`Policy.load`, `AgentsConfig.load` and the
one-table readers R-2 names) keep today's behaviour by removing the catalogued keys and readings
from the raw table, recording their refusals as today, and handing the rest to `policy/`'s
parsers. That wrapper lives in an old module (`refused.py`), on no v2 import path, and goes with
the old tree. So the settings types are declared once, in `policy/`, and no config that loads on
`main` before 4.0 stops loading after it.

The defaults chosen under D-63 stay as they are, copied unchanged: `[autonomy]`
`revert = "observe"`, `upgrade` and `land` `"propose"`, `[gates] veto_lanes` empty,
`close_milestone = false`, `[agents] merge` squash, `max_sessions = 1`, no `fanout_usage`, no
`[decisions.earned]`, no probes, and D-117's `idle_days` and `parked_days`.

The keys and readings `policy.load` refuses, each with the upgrade that takes a repo off it:

| Key or reading | Upgrade |
|---|---|
| `[lanes.stable] min_soak_days` | `stable-every-batch` |
| `[agents] plugin_update` | none yet: one of `removes`' shape |
| `[agents] prs` | `drop-agents-prs` |
| `[agents] prompt` read as `land = "act"` (S-040-6): a reading, not a key; `prompt` stays a key and sets no level | `agent-autonomy` |
| `[roadmap]` | `drop-roadmap` |
| `[notices]` | none yet: one of `drops`' shape |
| `[agents] credit` | none yet: a mapping (`author = "app"` reads as `credit = "decider"`) |
| `[agents] notify` | none yet: one of `removes`' shape |
| `[agents] remind_hours` | none yet: one of `removes`' shape |
| `[agents] state_labels` | none yet: one of `removes`' shape |

The six upgrades marked "none yet" are not 4.0's: they ship in a release before the first command
that reads `policy.load` (4.1's first move), filed when 4.0's policy pull request merges (section
11.3). shipmill's own config sets none of these keys.

### 7. `store/`

- **S-1**: `store/` keeps the cache's tables and codec and takes `Reads` as a protocol; the
  GraphQL reads go to `forge/`
- **S-2**: `StoredReads` keeps an answer under a key its caller gives, its runners passed in; the
  default runners move to the caller, so `store` imports no triage read
- **S-3**: `verdict_row.py` moves into `store/` with the cache
- **S-8**: the unused `marker: str = "Triage:"` parameter of `GitHubReads` and of
  `item_facts.issue_facts` and `pull_facts` is dropped
- **S-9**: the file name, the synced-folder check and `mount`'s lines move into `store.files`, on
  `RE_ALLOWED` by name
- `store.Kept[Key, Value]` is the interface of a kept judgment (section 2); the verdict store
  implements it, and 4.0 adds no second kept judgment
- What a write depends on is still read live, through `forge.call` and not `ItemSource`: the
  merge's verdict at its head, a `shipmill-hold` issue (D-15), a claim's compare-and-swap (S-6)

The readers that use the cache as a sink (S-4: the tick, the triage read, `pr_gate.py`) move onto
`ItemSource` in 4.1 and 4.3, not in 4.0.

### 8. `forge/`

`forge/`'s call path is lifted from #2828 (spec 155 part 1, #2816), which the maintainer chose on
2026-12-20 to finish on the current code: **the `forge/` call path pull requests start only after
#2828 merges**, and lift `call_ledger` and `gh_kind` as they land. The reads (S-1) don't wait for
it. By finding:

- **F-1**: `call_ledger` and `gh_kind` are lifted from #2828 into `forge/`; this spec builds none
  of their behaviour twice
- **F-2**: `forge.call` owns the one loop of attempts (S-155-1); `gh_call.run` is a shim over it
- **F-3**: `github_budget.Ledger` is renamed `forge.BudgetRecord`, so it isn't confused with the
  call ledger
- **F-4**: `gh_kind` owns `is_read`, `api_endpoint` and the retry rules; `app_gh` imports them from
  `forge`, and `forge` imports nothing of `app_gh`
- **F-5**: the state folder is passed in; `forge` imports no `store.credential_pauses`
- **F-6**: `scripts/gh_call.py`'s logic moves into `forge/`; the script stays a guard and a shim
  (D-185)
- **F-7**: the spawns spec 155 names (`app_gh` `capture_gh`, `probe_gh`, `feed_gh`,
  `gate.run_command` for `gh api user`, `precheck.gh_transport`, `cli._gh_component_read`) and
  `app_gh.tee_gh`, which #3208 added after spec 155, run through `forge.call`
- **F-8**: an argument list handed to `gh_call.run` is covered once F-2 lands; every other module
  that spawns gh itself moves to `forge.call` with its command (4.1 to 4.5). `gh auth token` and
  the rate probe stay exempt, as spec 155 says
- **F-9**: forge's reading of gh's output is `forge.gh_output`, on `RE_ALLOWED` by name
- **O-9**: `github_budget.Refusal` (a call the budget holds back, exit 75) is renamed
  `forge.BudgetHold`
- **O-8**'s name is taken now: a forge failure to read or write a native relation is
  `forge.RelationFailed`; `chains.py` switches to it when `link` moves in 4.2

**Where spec 155's remaining parts go** (the choice in section 11.4):

| Part | Criteria | Goes to |
|---|---|---|
| #2817, marked writes read back before a retry | S-155-8 | 4.0's `forge/`, after #2828: a retry by kind is `forge.call`'s, and the marker is a kind registered in `MARKS` (`call`, key `id`), written through `render`, since spec 155's positional `<!-- shipmill:call <id> -->` predates D-197 and the codec would read it as malformed. Spec 155's S-155-8 is amended in the same pull request |
| #2818, route the remaining gh spawns | S-155-2, S-155-3 | 4.0's `forge/`, with F-7; the argument lists F-8 leaves go with each command's move |
| #2819, a tick refused by the limit pauses | S-155-12 | 4.3, with the tick |
| #2819, `shipmill budget spend` and the retry policy page | S-155-13, S-155-15 | 4.1, when `budget spend` is written on the core over the call ledger 4.0 lifts; the page lands with it |

#2819 is split in two when its criteria are reassigned: spec 155's Issues lines are amended in the
pull request that files the second issue.

### 9. `views.py` and `present/`

- **P-1**: `views.View(model, text=(...))` is declared, with one view per result type; a result
  type with no view fails a test. `views.GraphView` (the names of `items show --view`'s graph
  filters) is renamed `ItemGraphFilter` and moves beside `ItemGraph` in `domain/`, so "view"
  names one thing
- **P-2**: `present/` imports only its `Result` and `views.View`
- **P-3**: the choice in section 11.1. The graph's text trees (`taken`, `status`, `tree_line`,
  `walked`, `tree`, `ahead`, `behind`, `members`, `graph_text`, `take_lines`) move out of
  `present` into the graph's view, `views.GRAPH`, as a declared text exception beside section 2's
  three; `present`'s text for every other result is one labelled line per field
- **P-4**: in section 4
- **P-5**: `STILL_OPEN`, `still_open` and `holds_text` stay in the old tree for `progress`, until
  4.2 moves them into the operation
- **P-6**: `present`'s `CONTROL` regex is rewritten with `str.translate` and a table; `present`
  imports no `re`

### 10. Findings 4.0 leaves to a move

Every finding of `docs/v2-lift-findings.md` whose **When** is **move** stays with its command's
phase, as that page says: O-6, O-7, O-8 (beyond the name in section 8), O-11, O-12, O-14, S-4,
S-7, C-1, C-2, C-3, C-4, C-5, C-6, C-7, R-3, R-10 (dead code, any phase), R-11, R-12, R-13,
R-16. O-15, S-6, C-9, R-15 and R-17 break no rule and stay as they are.

### 11. The choices this spec makes

Each is the maintainer's to confirm with the spec's approval; the recommendation is what the
spec states above.

1. **The graph's text (P-3).** Recommended: a declared exception on the graph's view, not the
   graph printed as fields. D-213 and D-214 chose the trees on 2026-12-19, after
   the ledger, and the freeze keeps what users see; printing the graph as labelled fields drops
   the shape a person reads. `present` still knows no field: the trees live on the view
2. **`re` outside section 2's kinds (F-9, S-9, C-8, P-6, the policy value checks).** Recommended:
   allowlisted by name, each entry naming its module and kind, and only P-6 rewritten. A lift is
   meant to change no behaviour, and rewriting gh's error reading, the mount check or the
   sandbox's value checks without `re` risks exactly the regressions the incidents behind
   them fixed; the list only shrinks, and section 2's purpose (no regex over a person's prose)
   holds. P-6 is a one-line `str.translate` with the same output and keeps `re` out of `present`
3. **The catalogued keys in v2 (R-4) and their upgrades.** Recommended: an unknown key, an error
   like any other, as section 2 says, and the six missing upgrades shipped in a release before
   4.1's first move. A fixed list of coded refusals inside `policy/` would be the deprecation
   path section 2 removes; D-64's lesson (one key must not stop a repo) is held by the order:
   the upgrade reaches every repo before any command reads strictly, and in 4.0 the old reader
   keeps D-63's path, so nothing changes for a repo yet. The upgrades change what external repos
   see (an upgrade issue), which is why this is asked
4. **Spec 155's remaining parts.** Recommended: section 8's table. #2817 and #2818 are the call
   path itself and belong in `forge/`; #2819's tick pause belongs to the tick (4.3) and
   `budget spend` to the reads (4.1), since building either on the old code now would start new
   work on a command whose move is scheduled (section 4, "How shipmill keeps releasing itself").
   S-155-8's marker spelling changes to the one grammar (D-197), an amendment of spec 155
5. **The import test's allowlist.** Recommended: section 3's entries and seven `re` entries,
   kept in the test itself, failing on an unused entry so the list only shrinks
6. **The pull request split.** Recommended: section 12's eleven pull requests, one session at a
   time on the core (section 5)

### 12. Build order and size

One build session at a time on the core (section 5, "Parallel work collides"). Each pull request
leaves `main` releasable, moves code with its importers switched in the same pull request, and
states in its body the lines it deleted and added, so section 5's 4.0 row (8 to 12 pull requests,
9,000 to 12,000 lines of v2 code, about half lifted) is checked after 4.0 and the first two reads.
"Moved" counts lines lifted (deleted from the old tree and added in the new); "new" counts lines
written.

| # | Pull request | Findings | Moved, rough | New, rough | Starts after |
|---|---|---|---|---|---|
| 1 | The packages' skeletons, `commands.MOVED` and the routing in `cli.run`, the error base, the import test with its empty lists | A-1 | 50 | 500 | this spec |
| 2 | `domain.codec` and `domain.grammar`: `marker_text.py`, `config_marks.py`, the patterns of `model.py`, `RepoName`, the claim message | M-2, M-3, O-13, R-7, R-8, C-8 | 900 | 200 | 1 |
| 3 | `domain/` concepts, part one: item, reference, kind, label, holder, state, step, link, `Clause`, `triage_states`, the `Hub` base, `ItemSource`, `RepoReads`, `VerdictStore` | M-4, O-4, S-3 (`app_of`, label), S-5 | 1,800 | 300 | 2 |
| 4 | `domain/` concepts, part two: decision, plan, goal, the graph and its filters, lane, version, changelog, environment, claim; `GoalFacts`' typed end | M-1, P-4, P-1 (the rename) | 1,900 | 300 | 3 |
| 5 | `ops/` base: `Code` with `INTERNAL`, `Refusal`, `Refused`, `Done`, `Result`, the stored refusal's reader | O-1, O-2, O-3, M-5 | 400 | 300 | 3 |
| 6 | `policy/`: the settings types and parsers, `load`, `raw`, `RefusedKey`, the old reader's wrapper | R-1, R-2, R-4, R-5, R-6, R-9, R-14, O-5, O-10 | 2,000 | 700 | 5 |
| 7 | `store/`: the cache's tables and codec, `verdict_row`, `StoredReads`' keys, `store.files`, `Kept` | S-1 (store), S-2, S-3 (`verdict_row`), S-8, S-9 | 1,600 | 300 | 3 |
| 8 | `forge/` reads: `GitHubReads`, `GitHubDirection`, `item_list`, `item_facts` | S-1 (forge) | 1,800 | 150 | 7 |
| 9 | `forge/` call path: `github_budget`, `gh_call`, `call_ledger`, `gh_kind`, `forge.call`, `BudgetHold`, `BudgetRecord`, `RelationFailed` | F-1 to F-6, F-9, O-8 (name), O-9 | 1,500 | 400 | 8 and #2828 |
| 10 | `forge/` routed spawns and marked writes: #2818, #2817, `tee_gh` | F-7, F-8 (the 4.0 part) | 100 | 700 | 9 |
| 11 | `views.View`, one view per result type, `views.GRAPH`, `present/` generic | P-1, P-2, P-3, P-5, P-6 | 400 | 500 | 4, 5 |

About 12,450 lines moved and 4,350 new, of which 1,000 to 1,500 in tests: about 16,800 lines of
v2 code, three quarters lifted, above section 5's 9,000 to 12,000, "about half lifted". The
difference is the policy settings' parsers and `forge`'s reads, which section 5 counted with
4.1; the comparison after 4.0 and the first two reads revises section 5's table with it. pull requests 2, 5, 7
and 11 may run in either order once their "Starts after" holds, but never in parallel.

### 13. The decision

D-220 records 4.0's layer rules and supersedes or rewords, for the layers 4.0 builds, the
decisions section 3 retires or rewords there:

- **D-63** is superseded for `policy/`: `policy.load` reads strictly with no deprecation path; the
  old reader keeps D-63's path for the commands that haven't moved, and goes with the old tree
- **D-64** is reworded: a key `policy.load` doesn't know is an error; a coded refusal that turns
  off only its feature is kept for a bad value of a key it knows (`[agents.sandbox]`)
- **D-188** and **D-124** are reworded: every gh call v2 makes runs through `forge.call`, which
  owns the budget, the per-bucket pause and the call ledger; `gh_call.run` is its shim
- **D-62** is reworded: the `agent` kind is in `domain`'s `MARKS`, added by `forge`'s write path
- **D-197** is reworded: the registry `MARKS` and its codec are one `domain` module,
  `domain.codec`, not a registry in `model.py` and a codec in an adapter; S-160-5 and S-160-9 are
  amended to name it (section 4, M-3)
- **D-192** and **D-193** are reworded: an operation returns `ops.Done` with what it wrote and
  reads nothing after; an item's facts are read through `domain.ItemSource`, which `store`
  implements
- **D-213** and **D-214** are reworded by section 11.1: the graph's trees are the graph view's
  declared text exception, and the graph filters are `ItemGraphFilter`, a pure function from
  graph to graph in `domain`, not a renderer's

## Acceptance criteria

- S-166-1: after 4.0, `src/shipmill/` holds the packages `domain`, `ops`, `policy`, `forge`,
  `store`, `present` and `commands`, and the module `views.py`; `policy` and `present` are
  packages whose `__init__.py` exports every name an old module imported from `policy.py` and
  `present.py` before 4.0
- S-166-2: (since #3729 `shipmill.cli:run` and the old parser are gone: `shipmill.commands.entry:run` runs every command, S-176-5) `shipmill.cli:run` runs a command named in `commands.MOVED` from `commands/` and any
  other through the old parser; `MOVED` is empty, and every command's output and exit code on
  `main` after 4.0 equal its output and exit code before
- S-166-3: `tests/test_v2_imports.py` fails when a `domain` module imports a shipmill module
  outside `domain`, or any of `subprocess`, `socket`, `urllib`, `http`, `sqlite3`, or reads the
  clock or the environment, a type-only or function-level import included
- S-166-4: the import test fails when an `ops` module imports anything of shipmill's but
  `domain`, `policy` and `ops`; when a `forge` or `store` module imports `ops`'s operations or the
  other adapter; and when `present` imports a result type or anything but its `Result` and
  `views.View`
- S-166-5: (since #3729 there is no `ALLOWED`: a v2 module imports no module outside the packages, with no entry to allow one, S-176-6) the import test fails when a v2 module imports an old flat module, `cli.py` included,
  that no entry of `ALLOWED` names, and when an entry of `ALLOWED` matches no import
- S-166-6: the import test fails when a module outside `RE_ALLOWED` imports `re`, and when a
  module outside `policy/` and `TOML_ALLOWED` imports `tomllib`; `present` is on neither list
- S-166-7: `errors.ReleaseError` is `domain.ShipmillError`, and no v2 module imports `errors`
  (A-1)
- S-166-8: `GoalFacts` holds a goal's end as typed fields, and `domain` holds no `Met:` or
  `Dropped:` pattern or prefix test (M-1)
- S-166-9: every ref, id, login, SHA, stamp, date and owner/name pattern of `domain` is in
  `domain.grammar`, and the marker keys' value shapes and visible-line templates are in
  `domain.codec` (M-2, M-3, R-7)
- S-166-10: `Clause`, the `Hub` base, `ItemSource`, `RepoReads` and `VerdictStore` are declared in
  `domain/`, and `start.py` imports `Clause` from there (M-4, O-4, S-5)
- S-166-11: `config_marks`' kinds, `readings.app_of` and the claim message's grammar are in
  `domain/` (the `text-wait` label's name too, until #3637 removed the label, S-173-34), and the codec's private parse signal is not named
  `_Refused` (R-8, S-3, C-8, O-13)
- S-166-12: `ops.Code` has `INTERNAL` and `FAILED`; an unexpected exception renders with code
  `INTERNAL` and exits 1, an `ops.Refused` (`FAILED` included) exits 2, and no `Refused` carries
  `INTERNAL` (O-2)
- S-166-13: an `ops.Refused` raised by a command that `commands.MOVED` names (a test registers
  one) renders as
  `{"ok": false, "command": ..., "refusals": [{"code", "rule", "message", "fix"}]}` with exit 2
  (O-1)
- S-166-14: `ops.Done` holds `touched` and `wrote` and no untyped field list (O-3)
- S-166-15: the verdict store's reader in `ops` turns a stored refusal's code into a `Code` and
  refuses a stored code `Code` doesn't hold (M-5)
- S-166-16: `policy.load` fails with exit 2, naming the key, on a config holding a key it doesn't
  declare at any level, each key of section 6's table included (the `prompt` reading is not a
  key, S-166-17), raising `policy.Invalid`, and returns one `Settings` for
  shipmill's own `.github/shipmill.toml` (R-2, R-4)
- S-166-17: `policy.load` reads `[autonomy]` alone: a config with `[agents] prompt` and no
  `[autonomy]` level reads `land = "propose"` (R-9)
- S-166-18: `policy.load` returns a malformed `[agents.sandbox]` key as a `policy.RefusedKey`
  with its code in the settings, and loads the rest (O-10, R-5)
- S-166-19: `policy.load` keeps section 6's defaults: for a config that sets none of them, each
  default equals the one `main` read before 4.0
- S-166-20: dropped in #3729, see S-176-4 (the old readers are gone): a config that loads through the old readers on `main` before 4.0 loads after it with
  the same settings and the same refusals, each of section 6's catalogued keys included
- S-166-21: `policy.raw` returns a config's TOML table with no settings and no check, for a config
  `policy.load` refuses (R-14)
- S-166-22: `store/` imports no triage read and no `forge` module, and `StoredReads` keeps an
  answer under the key its caller gives (S-1, S-2)
- S-166-23: `verdict_row` is in `store/`, `store.files` holds the cache's file and mount checks,
  and no read in `store` or `forge` takes a `marker` parameter (S-3, S-8, S-9)
- S-166-24: `GitHubReads`, `GitHubDirection`, `item_list` and `item_facts` are in `forge/`
  (S-1)
- S-166-25: (since #3729 `scripts/gh_call.py` is gone, and `gh_call.run` is `src/shipmill/forge/gh_call.py`'s, which calls `forge.call` as this says) `gh_call.run` calls `forge.call`, which runs the budget once per attempt, and
  `scripts/gh_call.py` holds a guard and a call alone (F-2, F-6)
- S-166-26: `forge` imports nothing of `app_gh` or `store.credential_pauses`, and `app_gh` imports
  `is_read` and `api_endpoint` from `forge` (F-4, F-5)
- S-166-27: `forge.BudgetRecord` is the per-bucket budget record, `forge.BudgetHold` the held
  call, and `forge.RelationFailed` the native relation's failure; no `forge` type is named
  `Refusal`, `Refused` or `Ledger` (F-3, O-8, O-9)
- S-166-28: each spawn spec 155 names and `app_gh.tee_gh` run gh through `forge.call`, and the
  call ledger records each (F-7, S-155-2, S-155-3)
- S-166-29: a marked write carries a `call` marker in the spec 160 grammar, rendered by
  `domain.codec`, and a write that failed ambiguously runs again only after a read back finds no
  marker of its id (S-155-8)
- S-166-30: `views.View` exists, every result type has one view, and a result type with none
  fails a test; `views.py` declares no graph filter names (P-1)
- S-166-31: `present` imports no domain type and no `re`, and renders any result as JSON and as
  one labelled line per view field, save a view declaring a text exception (P-2, P-3, P-6)
- S-166-32: `items show`'s text and JSON for each `--view`, on the same graph, equal their output
  before 4.0 (P-3, P-4, D-213, D-214)
- S-166-33: `docs/decisions.md` holds D-220, naming D-63, D-64, D-124, D-188, D-62, D-197, D-192, D-193,
  D-213 and D-214 as section 13 says
- S-166-34: each 4.0 build pull request's body states the lines it deleted and added, moved and
  new, as section 12 counts them

## Out of scope

- Moving any command: `commands.MOVED` is empty after 4.0; reads are 4.1, writes 4.2, the tick
  4.3, the release workflows 4.4, the rest 4.5
- Spec 143's remaining operation families (#2727): 4.2
- The six missing upgrades of section 6: filed when 4.0's policy pull request merges, shipped
  before 4.1's first move, built under their own issue
- The findings section 10 lists, each at its command's move
- `shipmill budget spend`, S-155-12, S-155-13 and S-155-15: 4.1 and 4.3 (section 8)
- Deleting `deprecations.py`, `shipmill deprecations` and the old reader: 4.6
- Any new feature, command, flag or config key (section 5)

## Decisions relied on

- D-5
- D-62
- D-249 (supersedes D-63)
- D-250 (supersedes D-64)
- D-124
- D-185
- D-187
- D-188
- D-192
- D-193
- D-195
- D-197
- D-199
- D-201
- D-213
- D-214
- D-220

## Issues

- shipmill/shipmill#3267: S-166-2, S-166-3, S-166-4, S-166-5, S-166-6, S-166-7, S-166-33, S-166-34
- shipmill/shipmill#3268: S-166-9
- shipmill/shipmill#3269: S-166-10, S-166-11
- shipmill/shipmill#3270: S-166-8
- shipmill/shipmill#3271: S-166-12, S-166-13, S-166-14, S-166-15
- shipmill/shipmill#3272: S-166-16, S-166-17, S-166-18, S-166-19, S-166-20, S-166-21
- shipmill/shipmill#3273: S-166-22, S-166-23
- shipmill/shipmill#3274: S-166-24
- shipmill/shipmill#3275: S-166-25, S-166-26, S-166-27
- shipmill/shipmill#3276: S-166-28, S-166-29
- shipmill/shipmill#3277: S-166-1, S-166-30, S-166-31, S-166-32

## Verification

Checked by #3277's build, the last, on `main` plus its pull request: each criterion's tests run
(`specs.py coverage --spec 166` lists one or more for each), and the files and outputs read.

- S-166-1: `src/shipmill/` lists the seven packages and `views.py`, with no flat `policy.py` or `present.py`; `policy` exports every name the old tree imported (`tests/test_s166_policy.py`), and `present` the generic names `cli.py` imported (`chosen`, `render`, `plain`, with `Format`, `json_of`, `shown`, `escaped`, `key_of`); the names section 9 takes out of `present` are at their new place, the filters in `domain.graph_filter` (P-4), the trees in `views` (P-3), the still-open list in `progress` (P-5), each importer switched (`tests/test_s166_views_present.py`), holds
- S-166-2: `commands.MOVED` is empty and `cli.run` routes through `cli.route` (`tests/test_v2_routing.py`); the output tests of the commands each build touched pass unchanged or with their import paths switched, holds
- S-166-3: `tests/test_v2_imports.py` passes on the tree and fails on each banned import and clock read in its table, holds
- S-166-4: the same test fails on each layer import outside section 3's rule, `present` importing a result type or anything but `Result` and `views.View` included, holds
- S-166-5: the same test fails on an old module with no `ALLOWED` entry and on an unused entry; `ALLOWED` holds the entries builds 3 to 9 added, each with its phase, holds
- S-166-6: the same test fails on `re` or `tomllib` outside its lists; `present` is on neither, and imports no `re` (P-6), holds
- S-166-7: `errors.ReleaseError is domain.ShipmillError`, and no v2 module imports `errors`, holds
- S-166-8: `GoalFacts.end` is a `GoalEnd` (a date and a reason), and the scan finds no `Met:` or `Dropped:` test in `domain`, holds
- S-166-9: `tests/test_s166_codec_grammar.py`: the patterns are `domain.grammar`'s and the shapes and templates `domain.codec`'s, holds
- S-166-10: `tests/test_s166_domain_concepts.py`: the protocols and `Clause` are declared in `domain/`, and `start.py` imports `Clause` from there, holds
- S-166-11: `config_marks`, `app_of`, `TEXT_WAIT` and the claim message's grammar are `domain`'s, and the codec's signal is `_Broken`, holds
- S-166-12: `tests/test_s166_ops.py`: `INTERNAL` exits 1, a `Refused` (`FAILED` included) exits 2, and no `Refused` carries `INTERNAL`, holds
- S-166-13: a registered moved command's `Refused` prints the four-key refusal object with exit 2, holds
- S-166-14: `ops.Done`'s fields are `touched` and `wrote`, holds
- S-166-15: the stored refusal's reader maps each code and refuses an unknown one, holds
- S-166-16: `tests/test_s166_policy.py`: `policy.load` raises `policy.Invalid` naming each catalogued and unknown key, a command loading it exits 2, and shipmill's own config loads to one `Settings`, holds
- S-166-17: a config with `[agents] prompt` and no `[autonomy]` level reads `land = "propose"`, holds
- S-166-18: a malformed `[agents.sandbox]` key is a coded `RefusedKey` and the rest loads, holds
- S-166-19: each of section 6's defaults equals the old reader's, holds
- S-166-20: dropped in #3729; before it, the old readers load each catalogued key with `main`'s refusals and messages, holds
- S-166-21: `policy.raw` returns the table of a config `load` refuses, holds
- S-166-22: `tests/test_s166_store.py`: `store` imports no triage read and no `forge` module, and keeps an answer under its caller's key, holds
- S-166-23: `verdict_row` and `store.files` are `store`'s, and no read in `store` or `forge` takes a `marker`, holds
- S-166-24: `tests/test_s166_forge.py`: the reads, `item_list` and `item_facts` are `forge`'s, holds
- S-166-25: `tests/test_s166_forge_call.py`: `gh_call.run` is a shim over `forge.call`, which runs the budget once per attempt, and the skill scripts hold a guard and a call, holds
- S-166-26: `forge` imports nothing of `app_gh` or `store.credential_pauses`, and `app_gh` imports `is_read` and `api_endpoint` from `forge`, holds
- S-166-27: `BudgetRecord`, `BudgetHold` and `RelationFailed` are named so, and no `forge` type is a `Refusal`, `Refused` or `Ledger`, holds
- S-166-28: `tests/test_s166_forge_spawns.py`: each named spawn and `tee_gh` runs through `forge.call` and is in the ledger, holds
- S-166-29: a marked write carries the codec's `call` pair and runs again only after a read back finds none, holds
- S-166-30: `views.View` with one view per result type (`ops.Result`, `ops.Done`, `ItemGraph`); a result type with none is found missing and its text refused; `views.py` names no filter, holds
- S-166-31: `present`'s modules import only `present.result`, `present.render` and `views.View`, and no `re`; a result's text is one labelled line per view field, the graph's its view's lines escaped; the escape table equals the old regex over the basic plane, holds
- S-166-32: `items show`'s JSON and text for each `--view` on the golden graphs equal build 4's golden file captured from `main` before 4.0's graph moves, and `claim N --build`'s take lines read as before, holds
- S-166-33: `docs/decisions.md`'s D-220 supersedes D-63 for `policy/` and rewords the nine section 13 names, holds
- S-166-34: the "Lines" part of each of builds 1 to 10's merged pull requests (#3279, #3282, #3286, #3329, #3297, #3301, #3288, #3290, #3296, #3300), read on GitHub and kept in `tests/fixtures/s166_34_build_lines.json`, states the lines deleted, added, moved and new; #3277's body states its own, holds
