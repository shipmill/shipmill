# shipmill v2: the architecture

status: accepted by the maintainer on 2026-12-16, with the answers in section 7 (part of
shipmill/shipmill#2646); this page merges after spec 161's pull request, #3001

This page is the design of shipmill v2: a new core built on the best designs the last specs
found, with every command written again on it, one at a time, beside the old code. It says why,
what the layers are and the rules between them, what happens to each of the 199 decisions, the
order commands move in, what it costs and what can go wrong, what stays out, and the
maintainer's answers to the questions it raised (section 7). It changes no code; a decision
records it, and each phase below starts with a spec of its own.

The maintainer's decision of 2026-12-16 frames it:

- v2 is built from scratch by architecture, with no backward compatibility, on the best
  solutions found so far
- it is built beside the old code, not as a big-bang rewrite: the core is new, commands move
  one at a time, each written fresh on the core, and a command's old code is deleted in the
  pull request that moves it
- work in flight (spec 160's build slices, spec 161) finishes on the code as it is, released
  in 0.336.0 and after; v2 starts from what they leave

The product does not change. Issue to release on GitHub, the skills, the gate, the release
lanes, the App, `.github/shipmill.toml`, specs, decisions and changelog fragments, and shipmill
releasing itself all stay. What changes is the shape of the code that does it.

## 1. Why

The Foundation (`docs/foundation.md`) declined a rebuild in #2646: shipmill ships almost daily
on many repos, and much of the code's shape records real incidents (D-35, D-56). The
incremental path it chose since has built, one spec at a time, every piece a new core needs:
one model (spec 146), operations with coded refusals (spec 143), one marker grammar (spec 160),
an item cache (spec 158), a verdict store (spec 159), one gh path (spec 155) and one answer per
read command (spec 161, D-201). What it has not changed, and can't cheaply, is that each command
still assembles its answer its own way, over old paths kept for compatibility nobody needs: there
are no customers, and the maintainer accepts no backward compatibility. Each increment now pays
for a bridge to code that the next increment removes (spec 161 keeps `status --item`'s schema 2
keys; spec 160 keeps a legacy-text reader under D-199; spec 158 runs beside the walk it may
replace). v2 drops the bridges and writes each command once, on the pieces already proven.

What the current architecture gets wrong, with the evidence:

| Problem | Evidence |
|---|---|
| A reader recomputes the world to answer about one item | `status --item` runs the gate's whole dry-run walk (D-190) to print one item: 103 s for 14 open pull requests on 2026-12-15, and a move whose state line ran it timed out at 180 s (#2889, #2898); `queue` runs the same walk; `pr_gate.py`'s verdict is judged again at full price by the merge, the walk and each session (spec 159) |
| Prose is parsed by many readers | before spec 160, 49 marker kinds had about 90 regexes in `src`, in four spellings, and the triage read, `pr_gate.py` and intake each guessed at a person's wording ("waits on #N", `Depends on`, a verdict's bold word, `accept W-1`), each guess repeated in every reader that needed it (#1005, #1976, #2478); the package holds 785 `re.compile` calls in 110 modules |
| One concept, several declarations | two `Holder` enums with seven and four values, five records of an open issue, four of a pull request; `queue` and its blocker disagreed about who held an item (#2646, #2363) |
| Output is built inside command functions | `cli.py` is 8,636 lines with 161 `print` calls and 34 `json.dumps`; 31 modules call `json.dumps` 121 times; `status --item` assembled its JSON from several records with keys dropped and added, and printed text lines no JSON field held, so its two outputs could disagree (D-201) |
| No one output contract | 108 subcommands, 45 with `--json`, each with its own JSON shape; a refusal is prose on stderr, so a session learns why from the wording, and one relay was refused twice in a row for two different reasons (spec 143) |
| GitHub calls outside one path | the App's installation ran out of its 5,000 GraphQL points an hour several times on 2026-12-13; `status`, `queue`, the gate's login read and `shipmill gh`'s own reads spent points with no reserve, no wait and no record (spec 155) |
| Each new fact costs a schema raise | spec 158's cache keeps no text, so each thing a reader needed from a comment became a typed field with its own extraction, a schema raise and a spec amendment, and goal plans would have added about ten more (spec 160, #2950) |
| The reconciler does everything | `gate.py` (8,775 lines) and `walk.py` (3,446) read GitHub, derive state, judge pull requests, decide and write, so a reader that wants one of those runs all of them |

None of these is a bug to fix in place: each is the shape the code grew into before the pieces
that replace it existed. The pieces exist now.

## 2. The layers and their rules

v2 keeps the Foundation's four layers and its two places outside them (D-195), and gives each
a package of its own under `src/shipmill/`. The old code is flat modules (`src/shipmill/*.py`);
v2 is subpackages, so the two never share a name and the old tree can be deleted at the end with
no rename.

```
src/shipmill/
  domain/      the model: concepts, rules, derivation, the marker registry and codec (spec 170)
    errors.py, grammar.py, reference.py, author.py, leaks.py    the base, what every area names
    marks/     the marks and their codec
    items/     the item and its rules
    gate/      the gate's records and history, the watch's rows and tiers
    measures/  the measures, the weekly ones, the drift series and the retro's counts
    release/   versions and lanes
  ops/         the operations: typed input, every rule checked before the first write, Done or Refused
  policy/      .github/shipmill.toml read once into typed settings; never written by code that acts
  forge/       the one gh path, the call ledger, GitHub's reads and writes (an adapter)
  store/       shipmill's own files: the item cache and the verdict store over SQLite, the gate's records (an adapter)
  host/        git on the checkout, and this machine: processes, launchd, worktrees, the sandbox (an adapter, D-237)
  reconcile/   the gate's tick, the release planner, operate
  commands/    one module per command: arguments in, a typed result out
    _<owner>/  a helper package: the pure logic of the command or family its owner names (spec 170)
  views/       the output model: one module per command, one View(model, text=(...)) per result type (D-224)
  present/     the generic renderer: JSON, text, NDJSON; knows no field, computes nothing
  cli.py       the old CLI; commands/entry.py is the entry: it runs a moved command, and hands any other to cli.run (D-224)
```

### The import rule

A test reads every v2 module's imports (an AST walk, no new dependency) and holds:

- `domain` imports nothing of shipmill's outside it, and nothing that reads GitHub, git, the host
  or the clock (the clock is an argument); `model.py`'s rule from spec 146, kept
- `ops` imports `domain` and `policy`, and reaches GitHub, git and the store only through
  protocols `domain` declares (`ItemSource`, `Hub`, `VerdictStore`), so an operation is tested
  with a fake and no network. It also holds the answers computed from the same facts that write nothing,
  such as `item_answer.py`, `host_checks.py` and the merge gate's rules: a module's folder says what it may
  import, not that it writes. They stay in `ops`, not in `domain` or a package of their own, and a new
  answer of that kind goes there too (D-248)
- `forge`, `store` and `host` implement those protocols and hold no rule. `store` and `host` import
  neither each other nor `forge`; `forge` may import `host`, which it asks what a push would send
- `reconcile` and `commands` call `ops` and read through `domain`'s protocols; neither writes
  GitHub except through an operation
- `views` imports the result types and nothing else; `present` imports only the result base
  type and the `View` type, never a result type or a field name
- no v2 module imports an old flat module, except through the entries of one allowlist in that
  test; the list only shrinks, and the old tree is deleted when it is empty (section 4.6)
- every layer but `domain` may import `cli_command` and `UVX`, how a hint names the CLI, from the package's
  `__init__.py`, which is not part of the old tree (spec 175)

Old code may import v2. That is how a moved concept stays declared once while unmoved commands
still use it.

### Git and the host (D-237)

One adapter, `host`, holds what shipmill asks of the machine it runs on and didn't write itself.
`store` keeps the files shipmill writes for itself, whatever their format. A module that needs both,
such as the reader of a gate's job beside its record, is split between them.

| In `host` | From |
|---|---|
| `host/git.py`: git on the checkout, `Git` | `gitrepo.py` |
| What a checkout says at a ref: its settings, the merge base, a spec's or a release's tree, a branch's state, two heads compared | 13 modules of `store` that read git |
| What a push would send, and the leak scan of it | `forge/push.py`, `forge/gitleaks.py` |
| A session's process: its start, whether it lives, its stop | `host/claude_session.py` and `host/processes.py` since spec 173 |
| Worktrees: listing, adding and removing them, and what git says of one: its changes, the branches that hold its head | `worktrees.py`, `gate.py`, and `tree_kept` of `store/launches.py` |
| launchd, the sandbox, the free disk, Claude's credential and login | `host/launchd.py` since spec 175; the sandbox in `host/sandbox.py`, the free disk in `host/disk.py`, the credential and login in `host/claude.py` since spec 173 |

What those modules decide, such as whether a worktree has landed or a pause still holds, is a rule and
goes to `domain`; the records they write go to `store`. So `tree_kept`, which says why a session's
worktree stays, is split: its reads go to `host` and its rule to `domain`, and `store/launches.py`
keeps the launch records alone. A type that names what git told, such as `gitrepo.py`'s `Tag`, which
`ops/area_record.py` takes, goes to `domain` too (`domain/release/`), since `ops` can't import `host`.

- **One adapter, not two.** A session started beside another needs a worktree and a process, and judging
  a worktree reads git and the live sessions. With two adapters each such step would be joined outside
  them, and the import test would need a second set of rules for no gain. The seam stays inside:
  `host/git.py` imports no other module of `host`, so a release job that needs git alone loads no
  launchd
- **The protocols.** `domain/gate/host.py` declares one small protocol per thing asked, as
  `domain/items/hub.py` does for GitHub: `Checkout` (a commit, a file at a ref, ancestry, changed
  paths, a fetch, a fast-forward), `Worktrees` (list, add, remove), `Sessions` (start, alive, stop) and
  `Machine` (free disk, whether the sandbox confines). `host` implements all four. The slice that first
  needs one declares it with the calls that slice makes, and no more
- **An effect on the machine is a write.** `reconcile` starts or stops a session, removes a worktree or
  moves a branch only through an operation, as it writes GitHub
- **The import test** gains the layer `host` (it may import `domain`, `policy` and itself), `host` in
  the rows of `forge` and `commands`, and a rule of its own: outside `host`, no v2 module starts a
  process, save `forge`'s calls of `gh` and a list of today's others that only shrinks

### Domain model (the Foundation)

One declaration per concept seen outside one layer (D-195): item, reference and kind (spec 153),
holder (D-191), state (spec 127's table), step, link, decision, plan, goal, label (spec 151),
and on the release side lane, version, changelog and environment. v2 takes `model.py` and
`triage_states` as its start, split by concept into `domain/` modules, and adds nothing the
Foundation's inventory doesn't list. Its central function is spec 158's `derive`: the facts of a
set of items, the gate's own state and the time in; each item's reading (holder, state, chain,
next step) out. Every reader derives with it, so two readers of the same facts can't disagree
(D-191).

### The base, the five areas and helper packages (spec 170, D-226)

`domain/` keeps at its top level only its `__init__.py` and the base: `errors`, `grammar`,
`reference`, `author` and `leaks`, what every area names. Every other module is in one of five
areas, each a subpackage one level deep whose `__init__.py` is its docstring alone, so a name is
imported from its module:

| Area | What it holds | May import beside itself and the base |
|---|---|---|
| `domain/marks/` | the marks and their codec (`domain.marks.codec`, which `marker_text.py` re-exports) | nothing |
| `domain/items/` | the item and its rules: facts, the read path, vocabulary, derived state, rules, goals, the graph, a changed file's history for its reviewer | `marks` |
| `domain/gate/` | the gate's records and history, claims, the start record, the watch's rows and tiers | `items`, `release` |
| `domain/measures/` | what the measures read of a repo, the weekly measures (`weekly`), who decided, the drift series, what the weekly retro counts | `marks`, `items` |
| `domain/release/` | versions, lanes, the changelog with its fragments, what a release waits on (milestones, veto windows), and later environment | `marks`, `items` |

A base module imports the base alone, and `domain/__init__.py`, which exports `Clause`,
`ShipmillError`, `Hub`, `RepoReads`, `ItemSource` and `VerdictStore`, may import any area. The
import test holds the table as `BASE`, `AREAS` and `AREA_MAY_IMPORT`; a row grows only in a pull
request that says why, and a row's area no import uses fails. A new `domain` module goes in its
area by this table.

A command's pure logic that no other command family sees goes to a helper package beside the
commands, `commands/_<owner>/`, where the owner is a command's module name or its first words
(`commands/_history/`, `commands/_states/`). `commands.MOVED` reads no helper; only its owners
import a helper; a helper imports `domain`, `policy` and its own package alone and keeps
`domain`'s bans. Logic two command families need is the model's and goes to `domain` (D-195).

### Marker grammar (spec 160, D-197 to D-199)

Every fact shipmill writes on GitHub for a reader to act on is one line
`<!-- shipmill:<kind>( <key>=<value>)* -->` under a visible line rendered from the same keys.
The registry of kinds and keys is the domain's (`MARKS`), its codec a pure function pair
(`parse`, `render`). A person's prose is read once, by the triage agent, and recorded as a
`read` marker; every deterministic reader reads only markers and GitHub's native fields and
relations. v2 has no prose reader at all: no regex over a comment's words outside the codec, a
rule the import test backs with a check that `re` is imported only by the codec and a short
allowlist (version strings, refs, globs). D-199 holds in its v2 form: a text with no marker
holds nothing, and v2 carries no legacy reader.

### Item cache (spec 158)

One row per item holding GitHub's facts and nothing derived, its marks and texts in their own
tables (spec 160), filled by every full read and by the operations' writes (`Done.touched`).
v2 makes it the only read path for an item's facts: a command, the gate and a skill script all
read `ItemSource`, and freshness is a parameter of the read (`list_age`, `--fresh`, D-196's hour
for repo reads), not a separate code path. What a write depends on is still read live: the
merge's verdict at its head, a `shipmill-hold` issue (D-15), a claim's compare-and-swap.

### Domain operations with coded refusals (spec 143)

Every write is an operation: a function in `ops/` taking a typed input and a hub, checking every
rule before its first write, returning `Done` (with what it touched) or raising `Refused` with
one or more coded refusals. A guardrail lives inside the operation it guards. v2 completes what
spec 143's slices started: every write a session, the gate or a workflow makes has an operation,
so `shipmill gh` holds no rule of its own; it routes a recognized write to its operation and
passes anything else to gh under the session's scope. The refusal codes (`Code`) are one enum,
each with its rule source (a D-N or S-NNN-k).

### Verdict store (spec 159)

A derived judgment that is expensive and deterministic from its inputs (a pull request's
verdict first) is kept with a key of every input it read, and reused while the key matches. The
merge never reuses one; it judges its own head. v2 generalizes the store's interface
(`store.Kept[Key, Value]`) but adds no second kept judgment until a measurement asks for one.

### One gh path and call ledger (spec 155)

Every GitHub call v2 makes goes through `forge.call`: one bucket, one priority, the budget's
reserve and waits, retries by the call's kind (a read, an idempotent write, a write that can't be
read back), and one ledger line per call naming its bucket, command, caller, cost, result, waits
and retries. Reads are batched GraphQL queries the cache's fill makes, not one call per reader.
An agent's own plain `gh` stays the agent's (the maintainer's scope for spec 155).

### Skill scripts as a guard and a shim (D-185)

A skill script holds a version guard and a call of its CLI command, nothing else, kept Python
3.10 compatible and standard library only. v2 changes only which command a shim calls; the rule
holds as written.

### The output rule

D-201 says this for read commands, and spec 161 (#3001) builds it with an output model; v2 makes
it every command's rule:

- **One result object.** Every command builds one typed result, its data model (a frozen
  dataclass deriving from `present.Result`), and that object is the only place anything it
  prints is computed. The data model stays flat: its fields are the answer, not its layout. An
  operation's result wraps its `Done`
- **One view per result type.** Which fields a person reads is declared apart from the data, in
  the output model `src/shipmill/views/`, one module per command (D-224): one `View(model, text=(...))` per result type, beside
  the data model, naming the fields its text shows by default (for an item: what it is, who holds
  it, what is needed by when). A result type with no view is a test failure
- **The renderer is generic.** `present` knows no field of any result. JSON is the data model's
  full serialization: every field under its own name, nothing added, dropped or renamed. Text is
  the view's fields, one labelled line per field from that field's value alone, and every field
  under `-v`. No text line exists without a field behind it, so the JSON and the text can't
  disagree
- **The format follows the reader.** JSON when stdout is not a terminal (an agent, a script, a
  pipe), text on a terminal; `--json` and `--text` override and are refused together. Logs and
  progress go to stderr, never stdout
- **Errors are results too.** A refusal prints spec 143's refusal object, `{"ok": false,
  "command": ..., "refusals": [{"code", "rule", "message", "fix"}]}`, and exits 2; an unexpected
  failure exits 1 with the same shape and code `INTERNAL`. A result's `ok` is `true`
- **Exit codes are declared.** 0 for a result, 2 for a refusal or a bad argument, 1 for a
  failure; a check whose answer is its status (a pull request's verdict, `release-ready`)
  declares its outcome-to-exit table on its view, so skills keep branching on it

Three kinds of command are exceptions, each declared on its view:

- **Shell values.** A command whose output is read by `$(...)` (`settle-minutes`, `app-token`,
  `ids`) prints the bare value in both modes and its JSON only under `--json`
- **Streams.** A long-running command (`gate` without `--once`, `operate --watch`, a pool run)
  prints NDJSON when stdout is not a terminal, one result per line, each a full serialization, and
  one text line per result on a terminal
- **Interactive prompts.** A command that asks a person (`init`, `app-create`, `app-login`)
  prompts only on a terminal; off one, every answer is a flag, and a missing one is a refusal
  naming it, never a hang

The tests check the result object, not two outputs side by side.

### Policy

`.github/shipmill.toml` stays the one settings file (D-4), read strictly (an unknown key fails)
into typed settings once per command. D-63 is retired with no backward compatibility: v2 has no
deprecation catalogue and no deprecation path, and a key v2 doesn't know, an old one included, is
an error. A renamed key is renamed, and shipmill's own repos get the change through an upgrade
issue in the release that makes it.

## 3. The decision ledger

Each of the 199 decisions on `main` is classified in the appendix as one of:

- **kept**: the rule holds in v2 as written. Most product, process and policy decisions, and
  every rule that records an incident's fix
- **kept-reworded**: the intent holds, but the wording names an old module, mechanism or
  command; v2 states it through a layer rule or a new name, given in the reason
- **retired**: v2 drops it: superseded in the ledger already, about compatibility, migration or
  deprecation, about prose v2 no longer reads, or about a mechanism v2 replaces (named)

Of the 199: 99 kept, 59 kept-reworded and 41 retired. Of the 41 retired, 37 are already superseded by a later decision in the ledger (D-190 by spec 161's D-200); the other four go with a mechanism v2 replaces: D-63's deprecation path (no backward compatibility), D-85 and D-93's relay prose (the `relay` marker, D-197), D-149's text-wait label (wait markers in the cache). The kept-reworded rows are mostly a rule that read a line of text and now reads a marker key, or a check in `shipmill gh` that is now an operation's coded refusal (D-187). D-63 is retired (an old config key is an error, no deprecation path); D-157 and D-169 become one rule in v2; D-161, D-164 and D-179 each lose a compatibility clause.

The maintainer accepted the classification as it stands on 2026-12-16. D-85, D-93 and D-149 are
checked again when the phase that replaces their mechanism starts (D-85 and D-93 in 4.2's relay
family, D-149 in 4.1's state readers), and that phase's spec confirms or reverses the
call. Spec 171 confirms D-85 and D-93, which D-229 and D-228 supersede, and restates D-103 and D-180 on
the marker (D-230, D-231). A retired decision is not removed from `docs/decisions.md`
(the ledger is append-only); each phase's spec adds a decision that supersedes the ones it
retires or rewords, naming them, as the repo's rule requires. D-200 and D-201, which spec 161
adds in #3001, are kept: D-200's reads are v2's first commands, and D-201 is the output rule
above, which v2 widens from read commands to every command.

## 4. Migration order

The rule for every move: a command moves in one pull request (or a short series), written fresh
on the core; the pull request lists the fix commits that touched the old command's modules
(section 5, "Lost fixes") and deletes the old command's code that no other unmoved command uses.
Reads move before writes, writes before the reconciler, the reconciler before the release
workflows, since each later group reads through the earlier.

### How tests move

- **v2's tests are written fresh.** They test the new result objects and operations; no old test
  code is ported. An old test file is deleted with the old command it covers
- **The old tests' cases are extracted first.** Before a command moves, its old tests' cases are
  extracted mechanically into a case list: one row per case, with its criterion id (S-NNN-k), its
  input fixture and its expected outcome or decision. v2's tests are written from that list. A
  case that no longer applies (one about the legacy marker format, say) is struck out by name,
  with its reason, in the move pull request
- **The old tests stay while the old code lives.** Until its command moves, an old test is left as
  it is: spec 160's and spec 161's builds, and any fix to an unmoved command, rely on them
- **From 4.4 on, nothing is compared.** The maintainer decided on 2026-12-26 that v2 needs no comparison
  with the old code: it runs live and is fixed, as the first version was. A builder still reads the old
  tests and fix commits while writing the new tests, and files no case list and no holder per case

### 4.0 The core

`domain`, `ops` (the base: `Code`, `Refusal`, `Refused`, `Done`), `policy`, `forge`, `store`,
`views`, `present` and the routing `cli.py`, with the import test. It lifts what exists and is proven
(`model.py`, `marker_text.py`, `item_cache.py`, `operations.py`, `github_budget.py`, spec 161's
`present.py` and `views.py`) into the new packages, cutting their imports of old modules, and builds what
spec 155 approved and hasn't built (`call_ledger`, `gh_kind`). Old modules import the moved
code from its new place. It starts only after spec 160's last slice and spec 161 have merged,
since both edit these modules now.

What the lifted modules break of section 2's rules, and where each fix belongs: [v2-lift-findings.md](v2-lift-findings.md).

### 4.1 Reads

Aligned with spec 161 (#3001), whose answer objects are v2's first results:

1. `items show`: one `ItemGraph` (D-213), where every question about one item is answered
2. the state readers the skills call (`state triage`, `state intake`, `state upstream` and
   `state watch`), as results over `derive`, so a session reads what the gate reads
3. the other reports: `status`, `factory`, `history`, `states`, `goals report`, `product plans`,
   `product show`, `product ids`, `review history`, `budget spend`, `decide levels`, `autonomy`,
   `window`, `roles`, `usage`, `leaks`, and of `shipmill script`: `metrics`, `trends`,
   `retro`, `plans`, `shipped` and `fleet`

Built by spec 169 ([169-v2-reads.md](specs/169-v2-reads.md)). `status --item`, `queue` and
`status --summary` are not moved: D-205 deleted them, and `gate --dry-run --walk` is the gate's own
listing until 4.3. `doctor` and `state setup` move in 4.5, with the setup code they check.

### 4.2 Operations

Every write behind an operation. Spec 171 lists the commands, the frame a write has on the core, and
the slices that run in parallel: relays and notes, asking and deciding, progress, claims, links and
waits, readings, reviews, pull requests and specs, `pool` (which this page first put in 4.5), and the
merge gate, `script pr-gate`, with the merge that reads its verdict.

Built by spec 171 ([171-v2-operations.md](specs/171-v2-operations.md)). `shipmill gh` is routing: it names
the command that owns a record, runs a plain text write and a merge as operations, and passes any other
call to gh, all of them sent by `forge.writer`. One import of an old module that was marked for this phase
stayed: `commands.state_watch` imported `scripts.specs` until spec 175 moved the checks of a repo's own files. The pre-check it also imported was the tick's own work and moved in 4.3 (spec 173).

### 4.3 The gate and its tick

`reconcile.tick`: read the cache (refreshing what its age bound requires), derive, decide what to
start, start it through operations, record its own state (`tick.json`, `handed.json`). There is
no shadow period: one pull request routes `shipmill gate` to v2's tick and deletes the old one
(`gate.py`; the walk moved before it). The launchd job runs one tick, v2's.

Spec 173 ([173-v2-gate.md](specs/173-v2-gate.md)) lists the slices. Their parts move first and the
old gate calls them, v2's tick lands unused, and the switch follows alone.

What replaces a side-by-side run as the net:

- the case list of `gate.py`'s and `walk.py`'s tests, extracted as for any move, from which v2's
  tick tests are written fresh
- golden files: in a pull request before the switch, the old tick's decide runs over each case (its
  tests' inputs and each case its fix commits record: an item's facts, the gate's state files, the
  time, the policy) and its decisions are recorded as golden files; v2's tick must reproduce each.
  An old decision that looks wrong is repeated too, and fixed after the switch (spec 173)
- full ticks of v2, and then of the last release on the files they left, in a scratch checkout with stand-ins for
  `claude` and `gh`. No dry run on a real repository: a dev-lane release can't be had (shipmill has no dev lane,
  and it would replace itself with the plugin's version, D-164), and the maintainer removed the comparison on the
  repositories with a gate. A situation no case holds shows only after the switch
- every gate on the maintainer's Mac stops for the switch, the sessions they started end, and the gates start
  after it, so no two versions work at once
- a wrong tick after the switch is handled as any bad merge: the pull request is reverted, a release cut and the
  plugin updated, with all gates stopped meanwhile, which brings back the old gate whole

### 4.4 The release workflows

`settle-minutes`, `plan`, `propose`, `prepare`, `land`, `close-proposal`, `cleanup`,
`close-milestone`, `milestones`, `notes`, `sync`, `ruleset`, `operate`, `downstream`, and the scripts
`changelog-guard` and `release-ready`. Last, because shipmill releases itself with its own checkout
(`tool: "."` in `.github/workflows/release.yml`), so a broken move here breaks the next release of
shipmill itself. Spec 174 gives the slices. This page first asked for a dev-lane release after each
move, and shipmill has no dev lane: a moved command is tested, reviewed and proved by the next stable
release, and nothing compares it with the old one. The workflows' files, inputs and outputs stay as
they are within this phase; their own redesign, if any, is a later spec.

Their writes on the workflow's own repo go out by `forge.workflow_writer`, which takes the token the
workflow passes as it is, where `forge.writer` asks for the App (spec 174 section 6). It is these
commands' alone, and it refuses to run in a session or outside a workflow's job.

### 4.5 Setup and the rest

Spec 175 lists the commands and gives the slices: `product` and `review` with their checks and edits, the
scripts `specs`, `decisions`, `test-proof`, `failed-tests` and `suite-lock`, `state setup`, `upgrade` (which this
page first put in 4.4), `merge-checks`, `app-token`, `app-login`, `app-logout`, `app-create`, `app-install`,
`launchd`, `init`, `plugin-clean` and `doctor`. Four of its nine slices don't wait for the gate's switch. By the
maintainer's rule of 2026-12-26 nothing is compared with the old code: no case list, no recorded output, no
replay, but ordinary tests, a review and a real run of each command.

It is built. Of the old tree a v2 module now reaches two modules alone: `commands/entry.py` hands `deprecations` and
`script gh-call` to `cli.py`, and `policy/legacy.py` hands the old settings reader's calls to `refused.py`. Both go with
4.6.

### 4.6 Removal

Spec 176 ([176-v2-removal.md](specs/176-v2-removal.md)) gives four slices. When 4.4 and 4.5 are done, the old
flat modules, the old cli and the old settings reader are deleted in ordinary 0.x releases, which can be
reverted. Once they have held, `1.0.0` is released, with the change of the major tag and no other code. This
page first had the deletion itself be `1.0.0`; a version on PyPI can't be replaced, so it holds nothing new.

Before 1.0 a breaking change moves the minor, so the lane reaches `1.0.0` through a tag `v1.0.0rc1` the
maintainer pushes. `v1` is created at the release, `v0` stays on the last 0.x release for good, and a repo whose
workflows pin `v0` moves to `v1` through an upgrade issue.

### How shipmill keeps releasing itself

- Every phase leaves `main` releasable: a command is either old or new, never half of each, and
  both trees ship in every release until 4.6 deletes the old one
- Moves in 4.1 to 4.3 don't touch the release workflows' commands, so a release during them runs
  the same code paths as before
- In 4.4 the workflow commands move in a few pull requests. The next stable release exercises each, and
  until it is out no other move on the release's path lands; a failure is fixed or reverted first.
  Neither needs a release, since the Release workflow runs `main` (spec 174 section 3)
- The plugin pins a released version (`uvx shipmill==<pin>`), so the skills a session runs never
  see a half-moved `main`
- Work started before v2 finishes on the old code and is released as usual; nothing new starts
  on a command's old code once its move is scheduled

## 5. Estimate and risks

### Size

| Phase | Pull requests | Lines of v2 code, rough | Effort, rough |
|---|---|---|---|
| 4.0 core | 8 to 12 | 9,000 to 12,000, about half lifted from existing modules | 4 to 6 session-days |
| 4.1 reads (about 25 commands) | 12 to 16 | 6,000 to 9,000 | 5 to 7 session-days |
| 4.2 operations (about 40 commands and `shipmill gh`) | 20 to 28 | 12,000 to 16,000 | 10 to 14 session-days |
| 4.3 gate and tick | 8 to 12 | 6,000 to 9,000 (from 12,200 in `gate.py` and `walk.py`) | 6 to 9 session-days |
| 4.4 release workflows (about 14 commands) | 10 to 14 | 7,000 to 10,000 | 6 to 8 session-days, plus a dev release each |
| 4.5 setup and the rest | 8 to 12 | 6,000 to 9,000 | 4 to 6 session-days |
| 4.6 removal | 2 to 3 | minus the old tree | 1 session-day |
| Total | 70 to 100 | 46,000 to 65,000 | 36 to 51 session-days |

The table is the estimate made before the build. 4.0 and the first two reads were measured on
2026-12-23 (S-169-17), a read's code being its lines under `src/`:

| Measured | Pull requests | Lines added | Lines deleted | Of them in `src/`, added and deleted |
|---|---|---|---|---|
| 4.0 core | 11 | 21,026 | 15,035 | not counted apart |
| `history` and `states`, #3408 | 1 | 2,474 | 1,688 | 1,858 and 1,528 |
| `script metrics` and `script trends`, #3411 | 1 | 3,662 | 3,345 | 2,557 and 2,568 |

A read's code came out as long as the code it replaced (1.2 and 1.0 times), not half of it, and
1.2 times what spec 169 section 6 gave its two slices. The later phases are revised from that: a
phase's lines double, 4.1 takes section 6's slices, 39,750 lines moved and new, at 1.0 to 1.2 times, and a
pull request of the measured size (about 2,200 lines of code) leaves the other phases' counts as
they were:

| Phase | Pull requests, revised | Lines of v2 code, revised |
|---|---|---|
| 4.1 reads | 27 | 40,000 to 48,000 |
| 4.2 operations | 27 (spec 171) | about 36,000: 25,500 moved, 10,700 new |
| 4.3 gate and tick | 22 (spec 173) | about 20,600: 14,300 moved, 6,300 new |
| 4.4 release workflows | 7 (spec 174) | about 10,800: 8,100 moved, 2,700 new |
| 4.5 setup and the rest | 9 (spec 175) | about 22,700: 19,700 moved, 3,000 new |
| 4.6 removal | 4 (spec 176) | minus the old tree |
| Total, 4.0 included in the pull requests alone | 107 | 130,100 to 138,100 |

4.2 is built. Its pull requests were measured on 2026-12-25, one for each build issue of spec 171 but the
last, which holds the docs and this row:

| Measured | Pull requests | Lines added | Lines deleted | Of them in `src/`, added and deleted |
|---|---|---|---|---|
| 4.2 operations, spec 171 | 28 | 67,627 | 50,049 | 31,670 and 32,285 |

Its code is again as long as the code it replaced, and 0.9 times what spec 171 gave its slices. The tests
grew by about 15,100 lines (32,386 added, 17,303 deleted), the recordings of the last release's writes
not counted apart.

4.3 is built. Its pull requests were measured on 2026-12-28, as 4.2's were: the build issues of spec 173 but
the last, which holds the docs and this row. Slices 16 to 18 took ten pull requests for their three rows, and
four more moved names and tests for the switch:

| Measured | Pull requests | Lines added | Lines deleted | Of them in `src/`, added and deleted |
|---|---|---|---|---|
| 4.3 gate and tick, spec 173 | 31 | 89,763 | 25,331 | 20,944 and 17,933 |

Its code is 1.2 times as long as the code it replaced, and as long as spec 173 gave its slices. Of the 67,430
lines the tests added, 42,475 were golden files, recordings and fixtures. The last pull request deletes the golden
files with the old whole-tick tests, about 56,000 lines, so they are not in the row.

4.4 is built. Its pull requests were measured on 2026-12-28, one for each build issue of spec 174 but the
last, which holds the docs and this row:

| Measured | Pull requests | Lines added | Lines deleted | Of them in `src/`, added and deleted |
|---|---|---|---|---|
| 4.4 release workflows, spec 174 | 6 | 12,170 | 8,293 | 8,753 and 7,046 |

Its code is 1.2 times as long as the code it replaced, and 0.8 times what spec 174 gave its slices. The
tests grew by about 2,100 lines (3,309 added, 1,174 deleted).

4.5 is built. Its pull requests were measured on 2026-12-28, one for each build issue of spec 175 but the
last, which holds the docs and this row:

| Measured | Pull requests | Lines added | Lines deleted | Of them in `src/`, added and deleted |
|---|---|---|---|---|
| 4.5 setup and the rest, spec 175 | 8 | 25,255 | 22,624 | 19,593 and 17,137 |

Its code is 1.1 times as long as the code it replaced, and 0.9 times what spec 175 gave its slices. The
tests grew by about 100 lines (5,394 added, 5,283 deleted).

The effort was not measured, so its column stands as the first estimate. Most of a move's lines
are lifted, so they cost less than new ones.

A session-day is one build session's working day at this repo's recent pace, with its reviews.
Several run in parallel within a phase, so the calendar time is shorter: about five to eight
weeks, the dev releases included. The v2 tree is expected at about half the
old one's 133,000 lines, because it has no second declaration of a concept, no prose reader, no
text assembly in commands, no compatibility path and no deprecation catalogue. That expectation
is checked, not assumed: each phase's spec states the lines its move deleted and added. The first
two reads don't bear it out: their v2 code is as long as the old.

### Risks and how each is contained

| Risk | Containment |
|---|---|
| **The second-system effect**: v2 grows features and generality the old code never needed, and the move never ends | The scope is this page: no new feature, command, flag or config key lands in v2 during the move, only what the old command does, in the new shape. A wish found on the way becomes an issue for after 4.6. One phase's spec at a time, merged before its build. The generic interfaces listed here (`Result`, `Kept`, `ItemSource`, `Hub`) and D-237's four protocols of `host` are the only ones; another needs its own decision |
| **Lost hard-won fixes**: the old code's shape records incidents (D-35, D-56, the postmortem's actions, the fix commits behind many tests), and a fresh rewrite forgets them | Four nets up to 4.3, of which 4.4 on keeps the first and the last (section 4, "How tests move"). Every decision is classified in the appendix, and a kept rule names the v2 place that enforces it in its phase's spec. Every old test's cases are extracted into a case list before the move, v2's tests are written fresh from it, and a struck case is named with its reason. The move pull request lists the `fix:` and `Fixes #N` commits that touched the old command's modules (`git log` over them) and says, per fix, where v2 holds it. Every action of `docs/postmortems/` is checked the same way in the phase that touches its area |
| **Two trees at once**: a fix must go into old and new | A command lives in exactly one tree; its old code goes in the pull request that moves it. A shared concept lives in v2 from 4.0, imported by old code, so it is fixed once |
| **shipmill can't release itself** (its own release runs `main`'s checkout) | Release workflow commands move last (4.4), in a few pull requests, each tested, reviewed and then proved by the next stable release before another one lands; a failure is fixed or reverted on `main` first, which needs no release (spec 174) |
| **The gate's tick acts wrongly on real repos** | No shadow period and no dry run on real repositories (the maintainer's calls): the old tick's decisions on its cases are recorded as golden files in a pull request before the switch, v2's tick must reproduce them, and full ticks and the way back are tried in a scratch checkout (4.3). A situation no case holds shows only after the switch; a wrong tick is then reverted with a release and the plugin's update, all gates stopped meanwhile, which brings back the old gate whole |
| **Skills read outputs that changed** | Each move updates the skill lines that read the command in the same pull request; spec 132's command-forms check runs in CI; JSON by default off a terminal gives skills the full result |
| **Parallel work collides** | One phase's moves are split by command, so two build sessions never edit one command; the core (4.0) is built by one session at a time, and starts only after spec 160 and spec 161 merge |
| **The estimate is wrong** | After 4.0 and the first two reads, the actual pull requests and lines are compared with this table, and the table is revised in this page before 4.2 starts |

## 6. What stays out

- The hosted side: v2 is the open core's architecture. Whatever runs shipmill for others reads and
  writes GitHub as a session does and is not designed here
- New features: none during the move (section 5)
- A second forge: GitHub only, as today
- Changes to what shipmill writes on GitHub beyond spec 160's grammar: markers, labels and
  workflow inputs stay as they are on `main` when the move starts
- The skills' structure and the plugin's packaging: they change only where a command they call
  changes
- The release workflows' own redesign: 4.4 moves their commands, not their jobs
- Anything private: this repository is public, and this page names no private repository,
  customer or paid feature

## 7. The maintainer's answers

The maintainer answered this page's open questions on 2026-12-16 and approved it with one
amendment on how tests move (answer 9); the sections above now say so:

1. **Freeze:** no new feature, command, flag or config key during the move (section 5)
2. **Start:** the core starts only after spec 160's last slice and spec 161 merge (4.0)
3. **Layout:** subpackages beside the flat modules, with no `shipmill/v2/` package and no rename at
   the end (section 2)
4. **Output:** the rule is widened to every command: one result object, the `views.py` output
   model, a generic renderer, JSON off a terminal, `--json` and `--text`, the three exceptions,
   and errors as spec 143's refusal object (section 2)
5. **Gate:** no shadow period; the old gate is switched off as soon as v2's tick lands. The net is
   golden files of the old tick's decisions, recorded in a pull request before the switch, which
   v2's tick must reproduce, and one `gate --once --dry-run` on shipmill's own repo from a
   dev-lane release before stable (4.3)
   Spec 173 amends it in two points, for the maintainer to confirm with that spec: v2's tick lands before
   the switch with nothing running it, and the dev-lane dry run goes, with nothing of its kind on real
   repositories in its place. All gates stop for the switch, so no two versions work at once
6. **D-63:** retired, with no backward compatibility: an old config key is an error, with no
   deprecation path (section 2, Policy)
7. **Version:** the release that removes the old tree is `1.0.0` and moves the major tag (4.6)
   Spec 176 amends it, for the maintainer to confirm with that spec: the old tree goes in an ordinary 0.x release,
   and `1.0.0` follows it, moving the major tag
8. **Ledger:** accepted as classified; D-85, D-93 and D-149 are checked again when their phase
   starts (section 3)
9. **Tests:** approved with this amendment: v2's tests are written fresh from a case list
   extracted mechanically from the old tests before each move, no old test code is ported, an old
   test file is deleted with its command, and the old tests stay as they are while the old code
   lives (section 4, "How tests move")

## Appendix: the decision ledger

| Decision | Title | v2 | Reason |
|---|---|---|---|
| D-1 | Only a push cancels the settle wait | kept | Release lane behaviour: push-only cancel group, lane=policy evaluates triggers as a scheduled run does |
| D-2 | Work branches keep the shipmill/ prefix | kept | Product rule on release work branches; collisions reported with a fix, never avoided by renaming |
| D-3 | Prose calls the release automation shipmill | kept | Naming policy for docs and skill prose, unchanged by the code's shape |
| D-4 | One factory config file | kept | Settings stay in .github/shipmill.toml, one section per layer, as the frame names |
| D-5 | Specs are files in docs/specs/ | kept | Process rule: a spec file merged before its build, unchanged in v2 |
| D-6 | Operations data starts minimal | kept | Operate reads only health URLs and deployments; external sources optional, a product scope rule |
| D-7 | Production deploys act by default | kept | Deploy autonomy default is product policy, independent of the code layout |
| D-8 | A hold stops all but hand hotfix | kept | Hold semantics for releases are product behaviour the v2 planner must honour |
| D-9 | Warn about permissions only where needed | kept | Doctor lesson: warn only when config or state needs the permission, avoiding ignored warnings |
| D-10 | Product intake never acts | kept | Maintainer accepts or declines opportunities; product policy unchanged |
| D-11 | A hold stops gate starting sessions | retired | Superseded by D-13, itself superseded by D-15 |
| D-12 | Whoever creates a worktree removes it | retired | Superseded by D-24, then D-91 |
| D-13 | Hold stops starts, not stuck sessions | retired | Superseded by D-15 |
| D-14 | Agent sessions write as App or not | kept-reworded | v2 form: the one gh path (spec 155) writes as the chosen identity, never falling back to host login (narrowed by D-65, D-98) |
| D-15 | Waiting session stopped after max_wait_minutes | kept | Incident fix (repo stalled 10 hours) and hold rule the v2 gate must keep |
| D-16 | Unattended sessions take only trusted authors' items | kept | Security control on who steers headless sessions; D-198 builds on it |
| D-17 | Headless sessions run as claude -p | kept | Probe-backed gate mechanism: print mode tracked by pid, never reads as waiting |
| D-18 | Release run recovers orphaned work branch | kept | Incident fix for cancelled runs; permission fallback stays visible, the v2 land command must honour it |
| D-19 | A gate without an App is unfinished | retired | Superseded by D-98 (identity host or none) |
| D-20 | Setup writes [agents] mode explicitly | kept-reworded | v2 form: setup's typed result reports a missing mode as an action, not a setup_state.py code |
| D-21 | Gate sessions ask via needs-decision protocol | kept-reworded | v2 form: questions posted by the shipmill decision ask operation (D-187) as a spec 160 marker |
| D-22 | Gate updates checkout's plugin daily | retired | Superseded by D-23, then D-35, D-43, D-44, D-50; plugin_update is gone |
| D-23 | Gate updates every install on checkout | retired | Superseded by D-35, chain ends in D-50 |
| D-24 | Merged PR head tip means landed | retired | Superseded by D-91 |
| D-25 | Stable promotion folds rc sections | kept | Incident fix (treaty could not release 1.0.0); changelog behaviour for adopting repos |
| D-26 | Stable fold drops rc intro prose | kept | Changelog fold rule protecting entries; text elsewhere still fails the fold |
| D-27 | Revision before fragments folder has none | kept | Changelog history rule letting older tags and rcs promote; not shipmill's own compatibility |
| D-28 | Stable skips when CI changed since rc | kept | Incident fix (promotions failing hourly, rc starved); planner behaviour v2 must keep |
| D-29 | Trusted marker comment confirms a close | kept-reworded | v2 form: a close-confirmed kind in the spec 160 grammar, trusted author only; SUSPECT_CLOSE derived by model.derive |
| D-30 | Unattended gate trusts shipmill upgrade issues | kept-reworded | v2 form: trust rests on label plus a spec 160 upgrade marker the repo's own workflow writes |
| D-31 | shipmill decides rollouts; platform executes | kept | Scope boundary between policy and deploy platforms, unchanged |
| D-32 | No roadmap plan; milestone is maintainer's | kept-reworded | Keep: no roadmap plan, wip under [agents]; drop the [roadmap] deprecation window (no compat) |
| D-33 | Squash merge; stack base merge commit | retired | Superseded by D-96 ([agents] merge setting) |
| D-34 | Agents work toward the written direction | kept | docs/product.md structure and REVIEW.md are product contracts, unchanged |
| D-35 | Gate starts no session on stale skills | retired | Superseded by D-43, then D-44 and D-50 |
| D-36 | Plugin hooks enforce irreversible-write rules | retired | Superseded by D-40, then D-54 |
| D-37 | Instruction changes land only if evals hold | retired | Gate retired by D-74 (evals not run, no gate depends on them) |
| D-38 | Accepted goal plan may create milestone | kept | Intake behaviour refining D-32; the maintainer's accept adds to the milestone |
| D-39 | Stable releases every green batch | kept-reworded | Keep release policy and breaking-change hand start; drop min_soak_days deprecation, the key is simply unknown |
| D-40 | Delivery hook failing to start warns | retired | Superseded by D-54 |
| D-41 | Environment hears fixes since previous release | retired | Superseded by D-69 (report fixes, never comment) |
| D-42 | A client repo's own docs are maintainer's | kept | Product boundary: shipmill never writes client docs |
| D-43 | Plugin pins release; gate loads latest | retired | Superseded by D-44, then D-50 |
| D-44 | Gate loads marketplace-installed plugin | retired | Superseded by D-50 |
| D-45 | Product manager owns cross-repo work | retired | Superseded by D-47, then D-84 |
| D-46 | Cross-repo plan lives in home repo | kept-reworded | v2 form: the maintainer's accept reaches each repo as a trusted spec 160 marker |
| D-47 | Coordinator owns cross-repo delivery | retired | Superseded by D-84 (component read-only token) |
| D-48 | Decision policy zones: act, notify, ask, never | kept-reworded | v2 form: decided written by shipmill decision decide (D-187) as a marker; no decided state label (D-154) |
| D-49 | Spec PR approved by merge or answer | kept-reworded | v2 form: the trusted answer is read once into a read marker (D-198) the gate checks, not reparsed |
| D-50 | A release publishes before moving references | kept-reworded | Keep publish-then-move ordering and pinned uvx; drop plugin_update deprecation and the notification (D-161) |
| D-51 | Agent stages have [autonomy] levels | kept | Config contract and defaults for triage, fix, land; product policy |
| D-52 | A draft PR belongs to its opener | retired | Superseded by D-67 |
| D-53 | Component may read home config | kept | Doctor back-link check stays valid alongside D-84's broader read token |
| D-54 | Write only as the App; else draft | kept-reworded | v2 form: writes only through the one gh path as the chosen identity; hook rules kept, refined by D-160 |
| D-55 | status reports pipeline; factory reports host | kept | Incident-backed command split; host checks never fail the pipeline report |
| D-56 | Prune runs after decision, never fails tick | kept | Incident fix (11 hours of stopped ticks); housekeeping can never stop the factory |
| D-57 | Gate checks for change, walks tiers | retired | Superseded by D-58 |
| D-58 | Change check reads each workflow's runs | kept-reworded | v2 form: change check fills the item cache (spec 158), walk derives with model.derive; refined by D-118, D-179 |
| D-59 | Setup removes committed plugin unless opted in | kept | Product rule that shipmill is each person's choice; plugin = repo opt-in stays |
| D-60 | Component part filed after spec merges | kept | Coordinator ordering rule so nothing waits across repos; incident-backed |
| D-61 | Mention a person only to act or veto | kept-reworded | Keep the writing rule; drop readers accepting both forms, logins read from spec 160 markers (D-197) |
| D-62 | Agent text told by marker, not author | kept-reworded | v2 form: the agent kind in model.MARKS, added by the one gh path; D-197 and D-198 build on it |
| D-63 | A config that loaded keeps loading | retired | Replaced by v2's no backward compatibility: no deprecated keys or readings; unknown keys still fail fast |
| D-64 | Refused key stops only its feature | kept-reworded | Drop deprecation windows; keep the incident lesson: a dropped key is a coded refusal that disables only its feature |
| D-65 | Owner chooses author; person opts in | kept | Identity and consent policy for assisted mode, unchanged; refined by D-133, D-170 |
| D-66 | Gate fast-forwards maintainer's default branch | kept | Safe catch-up rule that never loses work; refined by D-158's single fetch |
| D-67 | A person's draft is theirs; App drafts resume | kept-reworded | Same ownership rule; v2 states it as the land operation's DRAFT refusal, not pr_gate.py exit 8 or watch_state |
| D-68 | Relayed maintainer answer answers a goal plan | kept-reworded | Intent kept; v2 reads the App's relay marker naming a maintainer, not a Decision by first line |
| D-69 | Report fixed issues, never comment on them | kept-reworded | No notices on fixed issues stays; drop the deprecated [notices] key entirely, no compatibility reading |
| D-70 | Relayed maintainer answer accepts an upgrade PR | kept-reworded | Intent kept; v2 reads the relay marker's option or answer key, not the answer line's prose |
| D-71 | Evals run by hand and weekly | retired | Superseded by D-72, then D-74 |
| D-72 | Evals run only by hand until 60% | retired | Superseded by D-74 |
| D-73 | Merge as a person names no author email | retired | Superseded by D-133, itself superseded by D-170 |
| D-74 | Agent evals not run, no gate depends | retired | Superseded by D-235, which removes the evals |
| D-75 | No landing on a red default branch | kept-reworded | Rule kept; the repairing PR is named by the item marker's repairs key, not a Repairs: line |
| D-76 | Merge never closes a Part-of or unchecked issue | retired | Superseded by D-79 |
| D-77 | App asks deployments read as optional | kept | App permission policy holds as written |
| D-78 | Breaking entry needs a major-bumping heading | kept | Changelog fragment rule holds in v2 |
| D-79 | Closing keywords read as GitHub does | kept-reworded | Hard-won hold kept; v2 reads GitHub's closing references and the part_of marker or sub-issue relation, not body prose |
| D-80 | Reusable workflows pin uv exactly | kept | Workflow pinning policy unchanged |
| D-81 | Spec approval survives a format-only change | kept | Spec approval rule holds; refined later by D-140, not superseded |
| D-82 | Headless uv run starts only Python tools | kept | Delivery hook security rule holds in v2 |
| D-83 | Coordinator token also covers home repo | kept | Token scope rule holds; refined later, not superseded |
| D-84 | Component reads product repos read-only | kept | Token scope rule holds as written |
| D-85 | Answer by number and text takes option | retired | Prose answer parsing; replaced by the relay marker's option key and the read marker (D-198) |
| D-86 | Permission notice reads whole installation, read only | kept | Token scope rule for the notice holds |
| D-87 | Gate hands items one by one; idle waits | kept | Gate scheduling behaviour holds; later refinements stand beside it |
| D-88 | Accepted-spec zone with floor notify | retired | Superseded by D-138 |
| D-89 | Merge gate reads the newest trusted answer | kept-reworded | Newest trusted answer after newest question wins; v2 reads relay and read markers, no bare-number prose rules |
| D-90 | app-token mints narrower tokens on request | kept | Least-privilege token rule holds |
| D-91 | Worktree landed by matching merged PR commits | kept | Hard-won prune rule holds in v2 |
| D-92 | Prune uses patch-id verbatim, else matches none | kept | Incident fix on whitespace-only commits holds |
| D-93 | One relay grammar with Note and Basis lines | retired | Replaced by the spec 160 relay marker (D-197); basis becomes its key, still changing no outcome |
| D-94 | Private terms live in a machine file | kept | Leak check placement and no-off-switch rule holds |
| D-95 | close_milestone lets a release close its milestone | kept | Lane config behaviour holds as written |
| D-96 | Merge method is the maintainer's setting | kept | Product setting and stack rule hold |
| D-97 | Tier 3 walk reads open expedite opportunities | kept-reworded | Expedite first still holds; v2 derives it from the item cache, not a dedicated gh issue list read |
| D-98 | Gate without an App is unfinished setup | kept | Setup policy and identity choices hold |
| D-99 | Raising an autonomy stage is decision-policy | kept | Decision policy zone rule holds |
| D-100 | Gate records session ends; limits pause credential | kept | Session end and credential pause behaviour holds |
| D-101 | Protected or security PR may earn lower level | kept | Earned-level policy holds as written |
| D-102 | Public writes checked for private repos | retired | Superseded by D-107 |
| D-103 | A relayed veto counts as the maintainer's | kept-reworded | Kept; v2 reads the relay marker's veto=yes key, not an own: veto answer line |
| D-104 | No agent decision on a published vulnerability | kept-reworded | Per D-187 the decide operation refuses with a coded refusal, not shipmill gh parsing the body |
| D-105 | Spec 087 follows the macOS sandbox probe | kept | Sandbox facts from the probe still bind v2 |
| D-106 | Allowance edited after PR opened holds it | kept-reworded | Kept; v2 compares the verdict marker's edited time from the item cache with the PR's creation |
| D-107 | Private repos named in the private terms file | kept | Leak check rule holds as written |
| D-108 | Answer carries over a main-only rebase | retired | Superseded by D-140 |
| D-109 | Pre-PR answer never widens its files | retired | Superseded by D-131, then D-136 |
| D-110 | Widening agents.sandbox is security at ask | kept | Security classification rule holds |
| D-111 | Idle subjects wake on change; parked issues return | kept | Wake rules hold; waits-on is already a marker |
| D-112 | Outside failures recorded; limit or disk pauses host | kept-reworded | github_limit and disk ends still pause; permission part per D-113 and D-134, network part per D-183 |
| D-113 | Denied permission notifies, ends no session | retired | Superseded by D-134 |
| D-114 | Accepted plan's existing items become sub-issues | kept | Intake behaviour holds as written |
| D-115 | App may accept or decline opportunities on relay | kept-reworded | Kept; done by the opportunity operation writing a relay marker, decline reason read from its key |
| D-116 | Project check runs by reading alone | kept | Check process rule holds |
| D-117 | idle_days and parked_days defaults always apply | kept-reworded | Defaults 3 and 7 stay; no exception to D-63's upgrade rule needed with no backward compatibility |
| D-118 | Gate pre-checks with conditional REST reads | kept-reworded | Pre-check kept through the one gh path; timing clauses are D-156, D-157 and D-179 |
| D-119 | PR lands only on a head holding base tip | kept | Landing rule holds |
| D-120 | Relayed answer only under a question | kept-reworded | Per D-187 the relay operation refuses with no open question, not a shipmill gh body check |
| D-121 | files: hold reads the branch-named issue | kept | Branch name is native data; the hold still applies |
| D-122 | Gate deletes session logs after 30 days | kept | Retention rule holds |
| D-123 | Request handed to intake spared parked_days | kept-reworded | Kept; read from the verdict marker's opportunity verdict, not a triage comment's text |
| D-124 | GitHub limits kept per bucket on a host | kept-reworded | Per-bucket pause holds; v2 form is the one gh path and call ledger of spec 155 and D-188 |
| D-125 | Sweep alone builds the goal report | retired | Superseded by D-165 |
| D-126 | local_ports false follows decisions security | kept | Sandbox narrowing rule holds |
| D-127 | Prune removes finished PR worktree, keeps branch | kept | Worktree prune rule holds |
| D-128 | Leak check passes placeholder URL passwords | kept | Leak check refinement holds |
| D-129 | Claude Code line marks agent only on host login | kept-reworded | Kept for the doctor check; the stronger markers become spec 160's agent and needs-decision markers |
| D-130 | Needs-decision question needs a known zone | kept-reworded | Per D-187 the ask operation requires the needs-decision marker's zone key, not a shipmill gh check |
| D-131 | Accepting answer lifts files: at same file change | retired | Superseded by D-136 |
| D-132 | Agent code PR needs review by non-pushing session | kept-reworded | Kept; writer recorded as a spec 160 marker key, the Shipmill-Session commit trailer stays |
| D-133 | Assisted merge keeps author, names decider co-author | retired | Superseded by D-170 |
| D-134 | Every GitHub call failed ends no_github | retired | Superseded by D-147, which adds the github_limit exception |
| D-135 | Change check reads open PRs' Depends on targets | kept-reworded | v2: change check wakes a parked PR when an item its wait marker names changes |
| D-136 | Answer carries over main's change plus pins | kept | Landing rule on answered heads holds; it lives in the package pr_gate module |
| D-137 | Answered pull request reviewed and listed first | kept-reworded | v2: the typed queue result orders answered PRs first; landing reviews them first |
| D-138 | App-filed work's spec is accepted-spec zone | kept | Decision policy zone rule holds unchanged |
| D-139 | Approved spec's named files allowed to its build | kept-reworded | v2: the issue's spec link is read from a marker, not body prose; files rule holds |
| D-140 | Spec approval carries while spec change same | kept | Answer carry-over for unchanged approved specs is landing behaviour v2 keeps |
| D-141 | operate dispatches deploys as the App | kept | Release operate behaviour holds |
| D-142 | State labels on: tiers read only when due | retired | Superseded by D-154, which drops state labels |
| D-143 | Push environment rolls back via rollback branch | kept | Operate rollback mechanism holds |
| D-144 | API key file only with --sandbox | kept | Security rule for the gate holds |
| D-145 | Plan item under closed proposal moves to plan | kept | Product intake behaviour holds |
| D-146 | Trusted comment on idle gate runs change check | retired | Superseded by D-179: every pre-check move runs the change check |
| D-147 | no_github end, save rate limit's github_limit | kept | Hard-won session-end rule from an incident; v2 session-end reader must honour it |
| D-148 | List read reads bodies of text-wait issues | retired | Superseded by D-149 |
| D-149 | text-wait label written only with link change | retired | Superseded by D-242: wait markers and native blocked-by held in the item cache; no body reads |
| D-150 | Rebase-conflict session counts as head writer | kept | Review independence rule enforced by the delivery hook holds |
| D-151 | Green PR behind only non-code lands | kept | Landing rule holds |
| D-152 | Accept naming a measure requests its plan | kept | Product intake rule holds, refined by D-173 |
| D-153 | Parked-for-merge PR waits on maintainer | kept | Holder rule for status and queue holds |
| D-154 | No state labels; tiers read only when due | kept-reworded | v2: no state labels; due items come from item cache staleness, state_labels key removed not deprecated |
| D-155 | Subagent never writes git in gate checkout | kept | Delivery hook rule from an incident holds |
| D-156 | Sweep is change check floor, save outside waits | kept-reworded | v2: sweep floor and 60-minute outside wait on wait markers; drop pending clause and old precheck.json read |
| D-157 | Running session's tick skips pre-check, renews claims | kept-reworded | v2: one rule with D-169's cached-token renewal clause folded in |
| D-158 | Gate tick fetches default branch at most once | kept | Fetch economy rule holds; watch_state flag becomes an internal call |
| D-159 | PR hand ends when its wait closes or checks finish | kept-reworded | v2: the wait is a wait marker from shipmill link, not a Depends on line |
| D-160 | Sessions run shipmill at plugin's version | kept | Hook pin rule holds |
| D-161 | No desktop notification; notify keys deprecated | kept-reworded | v2: no notifications; notify and remind_hours removed and refused, no deprecation or null notified fields |
| D-162 | Headless session denies outliving tools by constant | kept | Headless safety rule holds |
| D-163 | Coordinator links blocked-by across product repos | kept-reworded | v2: a package link operation, not chains.py; token-scoped read rule holds |
| D-164 | Gate runs on the plugin's version | kept-reworded | v2: tick re-execs onto the plugin version; drop SWITCH_FLOOR and old tick.json compat |
| D-165 | Gate builds no goal report; retro proposes | kept | Gate and retro split holds |
| D-166 | Blocked-by NOT_FOUND names unreadable issue | kept-reworded | v2: the link operation's coded refusal names the issue the token could not read |
| D-167 | Host-cause preflight refusal pauses host first | kept | Host pause ordering from incidents holds |
| D-168 | Conflicting PR is never read idle | kept | Walk rule holds |
| D-169 | Running tick's renewal uses cached read token | kept | Token economy rule holds; folds into D-157's v2 form |
| D-170 | Assisted merge commit co-authors the App | kept | Credit rule holds |
| D-171 | Upgrade proposal and notice once per version | kept | Gate behaviour holds |
| D-172 | Sweep deletes lapsed claims of closed items | kept | Claim cleanup rule holds |
| D-173 | Opportunity accept names open goal or measure | kept | CLI operation rule holds |
| D-174 | retry-policy.md is the one retry policy | kept | Binding policy doc holds, as refined by D-188 |
| D-175 | Headless session loads repo settings, carries user keys | retired | Superseded by D-176 |
| D-176 | Headless session gets user env in process env | kept | Security rule: no user env value in an argument holds |
| D-177 | shipmill gh refuses unreadable Files: line | kept-reworded | v2: triage verdict operation takes typed Files input and refuses bad paths with a code |
| D-178 | PR held only by missing PR CI is parked | kept-reworded | v2: park reads one CI-trigger reader shared with doctor, not reimplemented in a script |
| D-179 | Pre-check move runs change check same tick | kept-reworded | v2: same rule; `launchd --every` removed, `gate --every` still accepted and ignored, so an old job keeps running (spec 175) |
| D-180 | Relay names question it answers | kept-reworded | v2: the relay marker carries an answers key in the one grammar; readers skip mismatches |
| D-181 | Decision note records choice with no question | kept-reworded | v2: decision-note is a registered marker kind with typed choice and until keys |
| D-182 | Open question has one reading | kept-reworded | v2: withdrawn and repeat questions read from markers by model.derive, not retro.py |
| D-183 | Session end read from result; network pauses host | kept | Hard-won session-end rules hold |
| D-184 | Pool review closes duplicate at notify | kept | Decision policy rule holds |
| D-185 | Skill script holds no logic | kept | Is v2 layer 7 |
| D-186 | Walk alone decides build start, one predicate | kept-reworded | v2: start predicate is a model rule derived over the item cache; held.json dropped |
| D-187 | Asking and verdicts written by their operations | kept | Is v2 layer 4 for these writes; shipmill gh refuses hand-written markers |
| D-188 | Every gh call through gh_call.run and budget | kept-reworded | v2 layer 6: one gh function, budgeted, retried by kind, recorded in the call ledger |
| D-189 | Agent PR opened by shipmill pr open | kept | Already an operation with coded refusals |
| D-190 | queue aliases the gate's dry-run walk | retired | Superseded by D-200: queue and status read the item cache |
| D-191 | Holder placed through chain by one model rule | kept-reworded | v2: model.derive places the holder through the chain over the item cache, not the walk |
| D-192 | Lifecycle move reads no item state after writes | kept-reworded | v2: an operation returns Done with what it wrote and reads nothing after |
| D-193 | Item facts cached, state derived on read | kept-reworded | v2 layer 3; D-200 settles that status and queue are its readers too |
| D-194 | PR verdict kept, keyed by every input | kept | Is v2 layer 5, the verdict store |
| D-195 | Shared concept declared once in the Foundation | kept | Is v2 layer 1 |
| D-196 | Cache keeps repo-read answers one hour | kept | Item cache policy holds |
| D-197 | Machine markers in one grammar | kept | Is v2 layer 2 |
| D-198 | Prose read once by triage agent | kept | Is v2 layer 2's reading rule |
| D-199 | Nothing migrated; legacy text holds nothing | kept | States v2's no-compatibility rule for markers |
