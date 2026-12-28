# v2 phase 4.0: what the lifted modules break

Phase 4.0 of [the v2 architecture](v2-architecture.md) lifts `model.py`, `marker_text.py`,
`item_cache.py`, `operations.py`, `gh_call.py`, `github_budget.py`, `present.py` and `views.py`
into `domain/`, `ops/`, `forge/`, `store/` and `present/`. This list is what in them breaks a
rule of section 2, so 4.0's spec fixes it on the way in and the core doesn't inherit it (#3205).

What `domain/` still has to take on, concept by concept, is the other half of 4.0's input:
[the domain inventory's Part 5](domain-inventory.md#part-5-proposed-order-for-the-domain-types-module-proposal)
marks each step done, partly done (with what is left) or not started, and its Part 2 says which
disagreements are still open, by file and line (#3246). This list doesn't repeat them.

Every file and line is on `main` at `1f16d96d4`, read after #3204, #3208, #3209, #3210 and #3216.
**When** says where the fix belongs: **4.0** in the lift itself, or **move** at the move of the
command that owns the code, with its phase. "Import rule" is section 2's import rule as 4.0's
AST test will hold it; "marker rule" is section 2's marker grammar (`re` only in the codec and a
short allowlist of version strings, refs and globs).

## Every module

| # | Where | Rule it breaks | Fix | When |
|---|---|---|---|---|
| A-1 | `model.py:22`, `marker_text.py:14`, `operations.py:18`, `github_budget.py:37`, `item_cache.py:37` | Import rule: each imports `shipmill.errors.ReleaseError`, an old flat module | Declare the error base in `domain/` and have `errors.py` re-export it, so old code keeps catching it | 4.0 |

## `model.py` to `domain/`

`model.py` has 33 lines that call `re.` (and the import on line 15). The issue's line 2505 is now line 2864.

| # | Where | Rule it breaks | Fix | When |
|---|---|---|---|---|
| M-1 | `model.py:2864`, `model.py:2875` | Marker rule: `GoalFacts` checks its `end` against `Met: <date>` / `Dropped: <date>: <reason>` with a regex, and `state` reads `startswith("Met: ")`. That is the grammar of a line a person writes in `docs/product.md`, not an id, a ref or the codec | Give `GoalFacts` typed fields (met or dropped, the date, the reason), parsed once by the direction reader that builds it, so `domain` holds no prose grammar | 4.0 |
| M-2 | `model.py:29`, `172`, `173`, `188`, `190`, `191`, `788`, `789`, `830`, `831`, `974`, `1061`, `1089`, `1090`, `1802`, and the inline `re.fullmatch` at `1861`, `1931`, `1935`, `1942`, `2057` | Marker rule: these are ref, id, login, SHA, stamp and date grammars, which the allowlist means to allow, but they sit in the same module as the domain's concepts, so an allowlist keyed by module can't tell them from M-1 | Gather them into one grammar module of `domain/` (refs, ids, logins, SHAs, times) and put that module on the allowlist | 4.0 |
| M-3 | `model.py:1762` to `1778` (`_TOKEN_SHAPES`), `2032`, `2033`, `2094` (visible-line templates) | Marker rule: the marker keys' value shapes and the templates of the visible lines are codec grammar outside the codec module | Move them beside `parse` and `render` in the codec module of `domain/`; `MARKS` keeps naming each key's type | 4.0 |
| M-4 | `model.py:27` (`from shipmill.start import Clause` under `TYPE_CHECKING`), used at `model.py:456` | Import rule: the AST walk sees a type-only import too, and `start.py` is an old flat module | Declare `Clause` in `domain/` and have `start.py` import it from there | 4.0 |
| M-5 | `model.py:3000` to `3004` (`StoredRefusal.code: str`) | Section 2, operations: a refusal's code is the one `Code` enum. `domain` can't import `ops`, so a stored verdict's refusal holds its code as plain text | Keep `Code` in `ops` as 4.0 says; the verdict store's reader in `ops` turns the stored text into a `Code` and refuses an unknown one, so no second enum appears in `domain` | 4.0 |

## `operations.py` to `ops/`, and every other refusal type

`operations.py` holds the one `Code` (line 22), `Refusal` (262), `Refused` (293) and `Done` (321).

| # | Where | Rule it breaks | Fix | When |
|---|---|---|---|---|
| O-1 | `operations.py:402` to `418` (`as_json`) | Output rule, errors are results: v2's refusal object is `{"ok": false, "command": ..., "refusals": [...]}`; `as_json` writes `operation` and `item` | Build the base result in 4.0 with `command`; keep `as_json` for the operations that haven't moved, and switch each operation's JSON when it moves | 4.0 base, move 4.2 |
| O-2 | `operations.py:135` (`FAILED`), no `INTERNAL` | Output rule: an unexpected failure exits 1 with code `INTERNAL`; `Code` has only `FAILED`, which exits 2 for a failed GitHub read (S-143-5) | Add `INTERNAL` to `Code` with its exit 1; keep `FAILED` for a failed read | 4.0 |
| O-3 | `operations.py:331`, `332` (`Done.lines`, `Done.extra`), `operations.py:345` (`as_dict` spreads `extra`) | Output rule, one result object: `extra` is an untyped list of key and value pairs spread into the JSON, so the data model doesn't declare the fields it prints | `ops.Done` keeps `touched` and `wrote`; each operation's result type declares its own fields (`created`, `link`, the comment) and wraps its `Done` | 4.0 base, move 4.2 |
| O-4 | `answer.py:208`, `asking.py:97`, `claims.py:69`, `pool.py:1233`, `pr_open.py:91`, `progress.py:35`, `readings.py:117`, `review_record.py:150`, `spec_open.py:141`, `wait.py:53` | Import rule: `ops` reaches GitHub only through protocols `domain` declares (`Hub` among them). `model.py` declares no `Hub`; ten operation modules each declare their own | Declare the `Hub` base in `domain/`; each family's narrower hub moves with its operation | 4.0 base, move 4.2 |
| O-5 | `config.py:270` (`Refused(SystemExit)`) | Section 2, operations: same concept as `ops.Refused` (bad input, exit 2) without a code | Merge: the policy reader raises `ops.Refused` with a code (`BAD_ARGUMENTS` or a new policy code); `config.Refused` stays for the watch's callers until they move | 4.0 (`policy`) |
| O-6 | `scripts/fleet.py:235` (`Refused(SystemExit)`) | Same as O-5, a copy of `config.Refused` | Merge into `ops.Refused` with `BAD_ARGUMENTS` | move 4.1 (`watch the fleet`) |
| O-7 | `scripts/chains.py:534` to `538` (string codes `CYCLE`, `CROSS_REPO`, `ISSUE_ON_PULL_REQUEST`, `BAD_ARGUMENTS`, `FAILED`), `scripts/chains.py:541` (`Failure(SystemExit)` with `code_name: str`) | Section 2, operations: same concept as `ops.Refused`, with the codes spelled again as strings that `Code` already holds | Merged in slice 15 (shipmill/shipmill#3525): `link` and `unlink` raise `ops.Refused` with `Code` members | move 4.2 (`link`, `unlink`) |
| O-8 | `scripts/chains.py:529` (`Refused(Exception)`: "the forge refused to read or write the native relation") | Section 2, operations: not a rule's refusal but a forge failure, under the name `Refused` | Done in slice 15 (shipmill/shipmill#3525): `RelationFailed` in `domain/items/relations`, which the operation maps to a code of its own (`RELATION_REFUSED`, `PLAN_KEPT`, `PRIVATE_NAMED`, `UNREAD_BLOCKER`) | move 4.2 |
| O-9 | `github_budget.py:200` (`Refusal`: bucket, resource, priority, reset) | Section 2, operations: a different concept, a call the budget holds back (exit 75), not a rule | Rename in `forge/` (such as `BudgetHold`) | 4.0 |
| O-10 | `refused.py:18` (`Refusal`: a config key refused, which turns off its feature) | Section 2, policy: D-64 is kept-reworded as "a dropped key is a coded refusal that disables only its feature", so this is a policy notice and not a write refused | Rename in `policy/` (such as `RefusedKey`) and give each its code; the drop-and-continue catalogue is policy's, read once into typed settings | 4.0 (`policy`) |
| O-11 | `downstream.py:468` (`Refusal`: an HTTP status and a fix for a dispatch GitHub refused) | Section 2, operations: a different concept, a forge answer | Done in slice 2 of spec 174: `DispatchRefused` in `domain/release/downstream` | move 4.4 |
| O-12 | `verify.py:419` (`Refusal`: the delivery hook's rule and its Instead line) | Section 2, operations: a different concept, the hook's verdict on a command part | Done in spec 175's slice 6 (shipmill/shipmill#3709): `HookRefusal` in `domain/gate/command_rules` | move 4.5 |
| O-13 | `marker_text.py:111` (`_Refused`) | Section 2, operations: a private parse signal named like a refusal; it ends as a `model.Malformed` | Rename it in the codec (such as `_Broken`) | 4.0 |
| O-14 | `app.py:310`, `314`, `318`, `app_login.py:107`, `claude_token.py:182`, `leaks.py:672`, `pool.py:1229`, `asking.py:39`, `gate.py:4063` | Section 2, operations: other types named `*Refused` that the issue doesn't list. Auth and token failures, a leak check's refusal, a relay's reason and a sandbox log are different concepts; `LeakRefused` and `LinkRefused` carry a rule's refusal as a plain `ReleaseError` | Rename the failures; `LeakRefused` and `LinkRefused` become `ops.Refused` with `LEAK` and the link codes, which `Code` already holds | move (each command's phase) |
| O-15 | `merge_gate.py:33` (`Queued(Refused)`) | None: a subclass of `ops.Refused` with one `GATE_QUEUED` refusal | Keep | - |

## `gh_call.py`, `github_budget.py` to `forge/`

| # | Where | Rule it breaks | Fix | When |
|---|---|---|---|---|
| F-1 | no `call_ledger.py`, no `gh_kind.py` in `src/shipmill/`; no test names `S-155-` | Section 2, one gh path and call ledger: spec 155 is `status: approved` (`docs/specs/155-gh-call-path.md:3`) and none of its 15 criteria is built: no `call_ledger`, `gh_kind`, `LIMIT_TRIES`, `CALL_MARKER`, `GH_SPENT`, `SHIPMILL_GH_BUCKET`, `SHIPMILL_GH_CALLER` or `budget spend` anywhere in `src/` or `tests/` | Build them in 4.0, as section 4.0 says | 4.0 |
| F-2 | `scripts/gh_call.py:281` (`run`) | Section 2: every call goes through `forge.call` and its budget. `gh_call.run` spawns gh with its own transient retry and never calls `github_budget.call`; the budget is reached only through the tick's shim on `PATH` or the session's gh helper (`github_budget.py:7` to `9`) | `forge.call` owns one loop of attempts (S-155-1); `gh_call.run` becomes a shim over it, so every caller that goes through it is covered without moving | 4.0 |
| F-3 | `github_budget.py:242` (`Ledger`) | Section 2: a "ledger line per call". This `Ledger` is spec 114's budget record per bucket (`host/github/<bucket>.json`), not spec 155's call ledger (`host/github/calls/<bucket>/<day>.jsonl`) | Rename it to say it is the budget record (such as `BudgetRecord`) when `call_ledger` lands beside it, so the two aren't confused | 4.0 |
| F-4 | `github_budget.py:394`, `404`, `541`, `579` | Import rule: `forge` imports `app_gh` (`api_endpoint`, `is_read`, `retried`, `on_terminal`, `unsure`, `WRITE_UNSURE`), the old `shipmill gh` module, lazily to dodge an import cycle | `gh_kind` (F-1) takes over `is_read` and `api_endpoint` (`app_gh.py:764`, `785`) and the retry rules; `app_gh` imports them from `forge` | 4.0 |
| F-5 | `github_budget.py:36` (`claude_pause.pauses_dir`) | Import rule: an old flat module, for the state folder's path | Pass the folder in, or move the path helper into `forge/` | 4.0 |
| F-6 | `gh_call.py:14` (`from shipmill.scripts import gh_call`) | Import rule: the logic lives in a `scripts/` module, so `forge` would import the old tree | Move the logic into `forge/`; `scripts/gh_call.py` imports it, staying a shim (D-185) | 4.0 |
| F-7 | `app_gh.py:2874` (`tee_gh`, added by #3208) | Section 2, one gh path: `shipmill gh`'s new write runner spawns gh with `subprocess.run` (`app_gh.py:2886`, `2888`). Spec 155's list of spawns to route (`docs/specs/155-gh-call-path.md:92` to `98`) predates it | Route it through `forge.call` with the other spawns spec 155 names: `app_gh` `capture_gh` (1337), `probe_gh` (1351), `feed_gh` (2234), `gate.run_command` (`gate.py:1917`) for `gh api user` (`gate.py:1986`), `precheck.gh_transport` (`scripts/precheck.py:234`), `cli._gh_component_read` (`cli.py:4380`) | 4.0 |
| F-8 | 27 files hold a `"gh"` list or tuple literal (107 places); 24 of them build a gh argument list: `agent_as_person`, `app_create`, `cli`, `deprecations_report`, `doctor`, `gate`, `github_auth`, `status`, `scripts/` `chains`, `failed_tests`, `fleet`, `metrics`, `plans`, `pr_gate`, `precheck`, `release_ready`, `retro`, `shipped`, `trends`, and `state/` `intake`, `setup`, `triage`, `upstream`, `watch` (34 places in `watch.py`). The other three only name gh (`app.py:1334`, `app_gh.py:189`, `github_budget.py:584`, `642`) | Section 2: every call goes through `forge.call`. An argument list handed to `gh_call.run` is covered once F-2 lands; a module that spawns gh itself is not | 4.0 routes what F-2 and F-7 name. Every other argument list goes when its command moves and calls `forge.call` with typed reads. `gh auth token` (`app_create.py:443`) and the rate probe (`github_budget.py:588`) stay exempt, as spec 155 says | 4.0 (F-2, F-7), move 4.1 to 4.5 |
| F-9 | `github_budget.py:53`, `54`; `scripts/gh_call.py:34`, `38`, `47`, `51`, `54` | Marker rule: `re` over gh's and GitHub's error text (a rate limit, a transient failure, a status line) is none of the allowlist's kinds | Add forge's reading of gh's output to the allowlist by name, or read the HTTP status and headers spec 155 already asks for (`--include`) | 4.0 |

## `item_cache.py` to `store/`

**Can it be the only read path (`ItemSource`) 4.1 needs?** Not as it stands. `items show`
and the live reads #3209 added (`claim --build`, `progress --holds`, `cli.py:6998`) do read
through it. The gate's walk, the triage read and `pr_gate.py` read GitHub themselves and only
write their results into it.

| # | Where | Rule it breaks | Fix | When |
|---|---|---|---|---|
| S-1 | `item_cache.py:1663` (`GitHubReads`), `1799` (`GitHubDirection`), and the imports of `item_list` and `item_facts` (`item_cache.py:36`) | Section 2: `forge` and `store` are separate adapters. The cache module holds GitHub's GraphQL reads and the JSON-to-facts extraction beside its SQLite codec | Split: `GitHubReads`, `GitHubDirection`, `item_list` and `item_facts` go to `forge/`; `store/` keeps the tables and the codec and takes `Reads` (`item_cache.py:71`) as a protocol | 4.0 |
| S-2 | `item_cache.py:1847` (`StoredReads`), `1865` (`from shipmill.state import triage`) | Import rule and section 2 ("store holds no rule"): the answers store imports the triage read for its default runners and keys a kept answer by gh's argument list or GraphQL text (`1876`, `1908`) | `store` keeps answers under a key the caller gives; the runners are passed in (they already can be, `1862`, `1863`); the defaults move to the caller | 4.0 |
| S-3 | `item_cache.py:36` (`readings`, `verdict_row`), `38` (`label_registry.TEXT_WAIT`) | Import rule: old flat modules. `readings.app_of` (`1064`) is a login rule, `verdict_row` is the verdicts table's codec (its docstring calls it model layer), `TEXT_WAIT` is a label (spec 151) | `verdict_row` moves into `store/` with the cache; `app_of` and the label name move into `domain/` | 4.0 |
| S-4 | `gate.py:1208` (`kept_listing`), `state/triage.py:3401` (`item_cache.record`), `scripts/pr_gate.py:2620` (`item_cache.record`) | Section 2, item cache: "a command, the gate and a skill script all read `ItemSource`". The tick list-reads GitHub every tick and the triage read and `pr_gate.py` read each item in full, then hand the facts to the cache: the cache is a sink here, not their read path | Those readers read through `ItemSource` with their freshness as a parameter. Phase 4.1 does this for the state readers and 4.3 for the gate. The gate's is done in spec 173 slice 11 (shipmill/shipmill#3626): `store.cache.read_listing` | move 4.1, 4.3 |
| S-5 | `cli.py:6694`, `6718` and `6719` (`triage.rules_of` with `stored.run`, `stored.execute`) | Section 2, item cache: the rules' repo reads (tags, compares, direction history, decided pull requests, the direction, both logins) don't go through `ItemSource`; they are served from the cache's answers table by D-196's hour or D-211's "as it is" | Declare them as a protocol of their own in `domain/` (repo reads, freshness a parameter), implemented by `store` over the answers table | 4.0 protocol, move 4.1 |
| S-6 | `scripts/pr_gate.py:1843` (`gh pr view` of the pull request), `scripts/pr_gate.py:1147` and `cli.py:6773` (`shipmill-hold` issue list), `claims.py:111` and `178` (a claim's ref moved from `before` to `after`) | None: live by rule (section 2: a merge's verdict at its head, a `shipmill-hold` issue under D-15, a claim's compare-and-swap) | Keep live; v2 routes each through `forge.call`, not `ItemSource` | - |
| S-7 | `cli.py:6714`, `6715` | None for a read: without `--fresh`, `items show` takes the hold from the kept listing (D-211), and `_live_graph` (`cli.py:7025`) reads it live before a write. The docstring of `_held` (`cli.py:6771`, `6772`) says "read live" without that condition | Say in 4.1's move that the hold is live only for a write | move 4.1 |
| S-8 | `item_cache.py:1670` (`marker: str = "Triage:"`), passed to `item_facts.issue_facts` and `pull_facts` (`item_facts.py:698`, `770`), whose bodies never use it | Marker rule: a leftover parameter that names the prose verdict prefix spec 160 replaced | Drop the parameter in the lift | 4.0 |
| S-9 | `item_cache.py:51` (`FILE`), `59` (`SYNCED`), `104`, `105` (mount lines) | Marker rule: `re` over a file name, a path and `mount`'s output, none of the allowlist's kinds | Add the store's file name and the host's mount lines to the allowlist by name, or parse them without `re` | 4.0 |

## `marker_text.py` to the codec in `domain/`

The codec itself (`marker_text.py:31` to `44`) is the allowlist's own entry. Other modules
still spell or read shipmill's hidden lines outside it:

| # | Where | Rule it breaks | Fix | When |
|---|---|---|---|---|
| C-1 | `github.py:156` (`CUT_MARK = "<!-- shipmill:cut -->"`), written by `github.py:937` into every body `GhCli._marked` cuts (`github.py:1214`), read back by `github.py:948` | Marker rule: `cut` is not a kind `model.MARKS` registers (`model.py:2149` to `2487`), and a blank line sits above it, so `marker_text.parse` reads it as `Malformed` in the signed text. Today that is a bug of its own, reported apart: by `model.prose_rule` (`model.py:2765` to `2767`) the item reads `MARKER_MALFORMED` | Register a `cut` kind and write it through `render`, or end a cut text with a visible line alone | move 4.4 (release proposals, `propose.py:150`), unless the bug's fix comes first |
| C-2 | `pool.py:869` (`<!-- pool:{json} -->`), read at `904` and `1590` | Marker rule: a second hidden-line grammar holding JSON, outside the codec | Make the pool's lines registered marker kinds | move (pool review's phase) |
| C-3 | `agent_as_person.py:37` (`VERDICT_LINE`), used at `110` | Marker rule: matches a verdict marker's spelling with its own regex on a text the codec doesn't parse (an unsigned body) | Have the codec say which kind a line claims, as `marker_text.written` already does (`marker_text.py:240`), and use that. Done in slice 8 of spec 175: `codec.claimed` says it, and `domain/items/agent_as_person.py` asks it | move 4.1 or 4.5 |
| C-4 | `label_docs.py:21`, `22` (`<!-- shipmill:labels <kind> -->` blocks) | Marker rule: a positional `shipmill:` spelling in docs files, outside the registry | Register a `labels` kind with a `kind=` key, or use a non-`shipmill:` fence in docs files | move 4.5: done, the fence is `label-table` and the generator `tests/label_docs.py` (spec 175) |
| C-5 | `review_history.py:58`, `60`, `61` (`OPENING`, `LABEL`, `HIDDEN_LINE`), used at `453` to `458` | Marker rule: strips marker lines with `<!--.*?-->` and finds a question's sentence by `Decision needed:` / `Decided without waiting:` prose | Read the opening pairs with `marker_text.opening` and `past_opening` (`marker_text.py:281`, `318`) | move (the retro's phase) |
| C-6 | `app_gh.py:2627` (`_HTML_COMMENT`), used at `2669` | Marker rule: drops every HTML comment by regex before looking for a bare mention | Drop marker lines through the codec (`marker_text.marker_line`, `marker_text.py:88`) | move 4.2 |
| C-7 | `app_gh.py:1840` (`_ORIGIN_LINE`, `Shipmill-Session:` and `Shipmill-Origin:` in a pull request body, spec 119), `review_record.py:29`, `scripts/pr_gate.py:4225` (the same key as a commit trailer) | Marker rule: "every fact shipmill writes on GitHub for a reader to act on is one marker line". The origin lines in a pull request body are such a fact in a grammar of their own | Make the body's origin a marker kind written by `pr open`; the commit trailer is git's and stays | move 4.2 (`pr open`, the merge gate) |
| C-8 | `claim_lease.py:19` (`_MESSAGE`) | Marker rule: the claim ref's commit message `shipmill claim #N / holder: / until:` is a grammar outside the codec. It is a git object, not GitHub text, so the rule's wording may not reach it | Put it on the allowlist by name, or encode it as a marker line | 4.0 decides |
| C-9 | `marker_text.py:256` to `260`, `272` to `278` (`_legacy`) | Marker rule: "v2 carries no legacy reader". This branch reads a legacy `<!-- shipmill-<kind>` spelling, but only to refuse it on a write | Keep it as the write check's refusal (`LEGACY_TEXT`); it holds nothing on a read | - |

## `present.py`, `views.py` to `present/`, `views.py`

D-213 (spec 162) removed `views.View` and let `present.graph_text` know the graph's shape "for
this answer alone", and D-214 (spec 163) made `views.GraphView` the list of `--view` names. Both
came after the ledger in section 3 was accepted, and both depart from section 2's output rule.

| # | Where | Rule it breaks | Fix | When |
|---|---|---|---|---|
| P-1 | `views.py:8` (`GraphView`, a `StrEnum` of `--view` names) | Output rule: `views.py` holds one `View(model, text=(...))` per result type. Here it holds the names of graph filters | Add the `View` type and one view per result type. Rename `GraphView` (it names `items show --view`'s graph filters) and move it out of `views.py`, so "view" names one thing | 4.0 |
| P-2 | `present.py:21` (imports `Edge`, `EdgeType`, `ItemGraph`, `ItemRef`, `Kind`, `Node`, `Take`) | Import rule: `present` imports only the result base type and `View` | Follows P-3 and P-4 | 4.0 |
| P-3 | `present.py:119` to `279` (`taken`, `status`, `tree_line`, `walked`, `tree`, `ahead`, `behind`, `members`, `graph_text`, `take_lines`), `present.py:397` (text refused for anything but an `ItemGraph`) | Output rule: the renderer knows no field, and text is one labelled line per field. The graph's text is trees built from its fields | 4.0's spec decides one of two: move the graph's text into the graph's `View` as a declared exception, like section 2's three, or print the graph as fields. Either way `present` keeps only generic JSON and text | 4.0 (needs a decision) |
| P-4 | `present.py:315` to `389` (`kept`, `view_tree`, `view_take`, `view_waits`, `view_waited_by`, `view_members`, `NAMED_BY`, `named_edge`) | Output rule: the renderer computes nothing. These are pure functions from graph to graph (D-214), which is domain logic | Move them into `domain/` beside `ItemGraph` | 4.0 |
| P-5 | `present.py:282` to `309` (`STILL_OPEN`, `still_open`, `holds_text`) | Output rule: the renderer computes nothing and prints a result. This writes the still-open list into the text `progress N --holds` posts on GitHub | Keep it out of `present/`: leave it in the old tree for `progress` until 4.2 moves it into the operation | 4.0 (leave out), move 4.2 |
| P-6 | `present.py:91` (`CONTROL`) | Marker rule: `re` for escaping control characters is none of the allowlist's kinds | Use `str.translate` with a table, or add it to the allowlist by name | 4.0 |

## The policy layer: `.github/shipmill.toml`'s readers to `policy/`

4.0 builds `policy/`, which the lifted modules above touch only at O-5 and O-10. This section
checks the config's readers against section 2's Policy rule: the file is read strictly (an
unknown key fails) into typed settings once per command, with no deprecation catalogue and no
deprecation path, so a key v2 doesn't know, an old one included, is an error (#3245). Its ids
are `R-` (the config's readers). Section 2's import rule and marker rule apply as above.

Every file and line is on `main` at `da72ffa2b`. The facts #3245 states hold, except for four:
`deprecations.py` has three importers, not one (`cli.py`, `doctor.py`, `deprecations_report.py`).
`deprecations_report.py` has two (`cli.py`, and `state_counts.py:27` for `RepoName`).
`config_marks.py` has six, not three (`doctor.py`, `item_rules.py`, `permission_notice.py`,
`state/triage.py`, `state/watch.py`, `upgrades.py`). `refused.py` has 137 lines. Of the 20
modules that call `tomllib.loads`, ten read the config outside `config.py`: `classify.py`,
`init.py`, `upgrades.py`, `state/intake.py`, `state/setup.py`, `state/watch.py`, and
`scripts/` `changelog_guard.py`, `decisions.py`, `pr_gate.py` and `trends.py`. The other nine
read other files: `command_forms.py`, `doctor.py`, `evals.py`, `land.py`, `specs.py` and
`stamp.py` read `pyproject.toml`, `command-forms.toml` or the evals manifest; `leaks.py` reads
the private terms file; `deprecations_report.py` and `scripts/fleet.py` read the fleet file.
`deprecations_report.py` reads the config through `config.loads`.

| # | Where | Rule it breaks | Fix | When |
|---|---|---|---|---|
| R-1 | `config.py:261` to `605`, the watch's reader (#3115): `config` (300), `environments_toml` (443), `deploy_autonomy_toml` (434), `agent_levels_toml` (406), `incident_label_toml` (460), `agents_table` (469), `product_home` (487), `triage_home` (499), `product_repos` (558) | Policy rule: a second parser of `[environments]`, `[autonomy]`, `[operate]`, `[agents]` and `[product]`, over raw dicts, beside `environments.parse` (`environments.py:116`), `AutonomyPolicy.parse`, `OperateConfig.parse` (`environments.py:91`), `AgentsConfig.parse` and `ProductConfig.parse`. It checks less: `environments_toml` reads only `from` and `bake_minutes`, with no unknown-key check and no bounds (`environments.py:136` refuses a negative `bake_minutes`), `agents_table` returns each value as TOML text, and none of it runs the `requires` check | Move `Table`, `loads`, the `requires` check and the branch-name rule (`config.py:79` to `109`) into `policy/`. The watch's readers read fields of the typed settings and keep `config.Refused` until they move (O-5) | 4.0 (`Table`, the reader), move 4.1 (the watch's readers) |
| R-2 | `config.py:28` (`read`), `33` and `40` (`read_unchecked`, `loads_unchecked`), `55` and `65` (`policy_branch`, `branch_in`), `agents.py:513` (`AgentsConfig.load`), `572` (`gh_identity_of`) | Policy rule, read strictly: each reads one table or one key and skips the top-level `allow` (`policy.py:294`), so a config with an unknown top-level key passes `gh_identity_of` and fails `Policy.load` | `policy/` has one `load` that parses the whole file into one settings object; a reader of one table reads its field. A read of another repo's config for one table (S-038-4, spec 038's doctor) stays, as a declared raw read that builds no settings | 4.0 |
| R-3 | `cli.py:3018`, `3043`, `3048` (the gate's `AgentsConfig.load` passed as three lambdas), and 34 more calls of `Policy.load`, `AgentsConfig.load`, `gh_identity_of` and `app_id_of` in `cli.py` | Policy rule, once per command: a tick reads and parses the file again for each field it asks for | A command receives the settings as a parameter, loaded once at its start | move (each command's phase; the gate's at 4.3) |
| R-4 | `refused.py:73` to `98` (`MIN_SOAK_DAYS`, `PLUGIN_UPDATE`, `drop`), `policy.py:32`, `340`, `216` to `220`, `286`; `agents.py:37`, `395` | Policy rule and D-64 as section 3 rewords it pull apart here. Section 2: a key v2 doesn't know, an old one included, is an error, which stops the whole config. D-64 kept-reworded: "a dropped key is a coded refusal that disables only its feature". The two catalogued keys are exactly that case | 4.0's spec decides one of two: the two keys become unknown keys, an error like any other (section 2 as written), or `policy/` keeps them as a fixed list of coded refusals (O-10's `RefusedKey`), each turning off only its feature. Either way the malformed `[agents.sandbox]` keys (`sandbox.py:305`, spec 087) stay coded refusals: a bad value, not an old key | 4.0 (needs a decision) |
| R-5 | `refused.py:124` to `137` (`_said`, `begin`, `report`) | Section 2, output rule: a module-level set prints each refusal on stderr "once per command", as a side effect of loading | The refusals are a field of the settings; the command's result carries them and the renderer prints them once | 4.0 (`policy`), move (each command's phase) |
| R-6 | `deprecations.py` (all 239 lines, `CATALOGUE` at `147`); `doctor.py:371`, `372`, `385`, `386`, `389`, `1643` to `1646`, `2420`, `2421` (its WARN rows); `cli.py:1110` to `1113`, `2471` to `2473`, `8060` to `8072` (`shipmill deprecations`) | Policy rule: D-63's catalogue, which section 2 deletes. Its docstring (`deprecations.py:4`, `5`) also says a refused key's config "fails to load", which spec 052 (`refused.py:1` to `3`) changed | Delete the catalogue, its doctor rows and the `deprecations` command, and take the keys out of the allow lists (`agents.py:398`, `406`, `407`, `419`, `424`; `policy.py:312`, `313`). Removing a command is a contract change. The keys' upgrades (the list below) must be in a release before the first command that reads `policy/` strictly, since from then a config that sets one fails that command | 4.0 (`policy/` built without them), the catalogue deleted at 4.6 with the old reader |
| R-7 | `deprecations_report.py` (all 319 lines); `RepoName` (`53` to `77`) imported by `state_counts.py:27` and `cli.py:5638`, `8067`, `8106`; `fleet_repos` (`80` to `115`) used by `cli.py:8069`, `8108` (`states`, spec 129) | Policy rule: the report runs D-63's catalogue over many repos and goes with it. Its owner/name type and its fleet file reader serve two other commands. `fleet_repos` reads the fleet file a second time, "as fleet.py reads it" (`scripts/fleet.py:254`) | Delete the report with R-6. `RepoName` goes into `domain/`'s grammar module (M-2); the fleet file gets one reader, in `fleet.py`'s new home | 4.0 (`RepoName`), move 4.1 (`watch the fleet`, `states`) |
| R-8 | `config_marks.py` (all 148 lines; `REPO = "shipmill/shipmill"` at `42`) | None of the Policy rule: it reads no config. It is the codec's: the `upgrade`, `direction` and `permission` marker kinds | Lift it into `domain/` beside the codec, not into `policy/` | 4.0 (with `marker_text.py`) |
| R-9 | `autonomy.py:34` (`_LANDS`), `129` (`PROMPT`), `249` to `260` (`read_prompt`, `is_read_from_prompt`); `config.py:353` to `403` (a copy of `_LANDS` and the reading); `state/watch.py:2133` to `2148`; `agents.py:533` to `536`; `policy.py:353` to `355`; `upgrades.py:309` to `317` | Policy rule: a deprecated reading. A config that sets none of `[autonomy]` `triage`, `fix` and `land` reads `land = "act"` from `[agents] prompt`'s words (S-040-6, "with no end date (D-63)") | `policy/` reads `[autonomy]` alone; a config that relied on the prompt reads `land`'s default, `propose`, which is a change in what its gate does. The `agent-autonomy` upgrade replaces it and must be offered first | 4.0 |
| R-10 | `state/watch.py:2156` to `2230` (`toml_tables`, `toml_string`, `environments_310`, `incident_label_310`), `2020`, `2110` to `2153`, `3287`, `5148` to `5245`, `7670`; `state/setup.py:540`, `1164`, `1219`, `1458` and their branches at `528`, `647`, `1111`, `1144`, `1198`, `1510`; `scripts/pr_gate.py:1055`, `1079`, `1103`, `1291`, `2193`, `2219`, `2263`; `scripts/changelog_guard.py:32` to `35`, `181`; `scripts/trends.py:82` to `85`, `200` | Policy rule, and the marker rule: regex readers of the config, a grammar of their own, for Python 3.10. None runs: each sits behind `tomllib is None`, but the package needs Python 3.14 (`pyproject.toml:8`) and `state/watch.py:764` imports `tomllib` unconditionally, as `state/watch.py:2157` says. Two callers do use `toml_tables` on 3.14: `state/setup.py:1553` reads `[changelog] fragments` with it, so an inline `changelog = { ... }` table reads as no fragments, and `state/watch.py:5295` scans for a misplaced `app_id` | Delete them and their tests. D-185 keeps Python 3.10 only in a skill script's guard and shim, which read no config. The two live callers read the settings instead (R-11) | any phase (dead code), at the latest its owner's move: 4.1 (`watch`, `setup`, `trends`), 4.2 (`pr_gate`), 4.4 (`changelog_guard`) |
| R-11 | `state/watch.py:1548` (`given_config`), `1576` (`releases_off`), `1740` (`milestone_lanes`), `2014` and `2092` (`requires_value`, `check_requires`, a copy of `requires.check`), `2039` and `2055` (`landing_branch`, `branch_refusal`, a copy of `config.py:88`), `3272` (`queued_label`), `5122` (`triage_mode_row`), `7665` (`trends_configured`); `state/setup.py:531`, `651`, `1118`, `1147`, `1202`, `1514`; `state/intake.py:3021` (`text_values`) and `3030` (`intake_autonomy`, a copy of `autonomy.py:303`) | Policy rule: each reads its own key or table from the raw TOML at its own call, with its own checks, beside the parser that already checks it | Each reads its field from the settings `policy/` loaded once | move 4.1 (the state readers) |
| R-12 | `scripts/pr_gate.py:1059` (`[changelog] fragments`), `1085` (`[environments]`, `[operate]`, `[lanes.hotfix]`), `1110` (`[autonomy] revert`), `1279` (`[land.window]`), `1296` (`[agents.roles]`), `2196` (the release and deploy workflows); `scripts/changelog_guard.py:237`; `scripts/trends.py:261` (`[trends]`, beside `config.py:232`) | Policy rule: the merge gate reads six parts of the config at the merge base's ref, each with tomllib on its own | `policy/` parses a config's text read at a ref, not only a file in the checkout; the gate parses it once and reads fields | move 4.2 (the merge gate), 4.4 (`changelog_guard`), 4.1 (`trends`) |
| R-13 | `scripts/decisions.py:120`, `152` (`Policy`), `167` to `209` (`policy`, `policy_from`, with its own `ZONES` and floors) | Policy rule: a second parser of `[decisions]`, with its own class named `Policy`, beside `decide.DecisionPolicy` | One `[decisions]` parser in `policy/`; the decisions log script reads its settings | move 4.2 (asking and deciding) |
| R-14 | `classify.py:483` (a pull request's config at its base and its head, compared raw, D-99, D-110), `upgrades.py:845`, `900` (`apply`: the config edited and its parse checked), `init.py:595` (the same for `init`'s edit) | None: a raw read by design. `classify` must see a key that strict parsing would refuse (S-087-11), and an upgrade reads the very config v2 refuses, which is how a repo leaves an old key | `policy/` gives a raw read (TOML only, no settings) for these readers, and the import test allows `tomllib` only inside `policy/` | 4.0 (the raw read), move (each owner's phase: 4.2, 4.4, 4.5) |
| R-15 | `hooks/delivery.py:216` to `249` (`parse_config`: `[agents]` `app_id`, `merge`, and `[hooks]`) beside `policy.py:164` to `178` and `agents.py:154` | Policy rule, one reader: the plugin's hook reads the config itself, because the plugin can't import shipmill (D-36, spec 026) | Keep it as a declared exception, outside `src/` | - |
| R-16 | `gate.py:149`, `5823` to `5831` (`tick.json`'s refusals matched back onto `refused.CATALOGUE`); `factory.py:35`, `status.py:68`, `roles.py:62`, `106` to `108` (the `--json` `refused` list, S-052-11) | Follows R-4 and R-5: stored and printed refusals name the catalogue | They read the refusals from the settings R-4 decides; `tick.json`'s codec moves with the tick | move 4.1 (`status`, `roles`, `factory`), 4.3 (`tick.json`) |
| R-17 | `upgrades.py:490` (`LEGACY_THROUGH`), `555` to `559` (`held_back`) | None: it parses no legacy text; it only counts an unread `shipmill-upgrade` issue (spec 160 D3), as C-9 refuses one | Keep | - |

Retiring D-63 removes the deprecation path, not the defaults chosen under it. These stay as they
are, and 4.0's spec copies them unchanged: `[autonomy]` `revert = "observe"` (`autonomy.py:172`),
`upgrade` and `land` `"propose"`, `[gates] veto_lanes` empty (`policy.py:433`),
`close_milestone = false` (`policy.py:131`), `[agents] merge` squash (`agents.py:150`),
`max_sessions = 1` (`agents.py:377`), no `fanout_usage` (`agents.py:379`), no
`[decisions.earned]` (`decide.py:332`), no probes (`operate.py:1062`), and D-117's `idle_days`
and `parked_days` (`agents.py:31`, `32`). Changing one is a contract change of its own.

### The deprecated keys and readings v2 drops

Each with the upgrade (`upgrades.py`) that takes a repo off it. In v2 a config that still sets
the key fails to load, so the upgrade has to ship in a release before that one.

| Key or reading | Read today | Decision | Upgrade |
|---|---|---|---|
| `[lanes.stable] min_soak_days` (refused, turns the stable lane off) | `refused.py:73`, `policy.py:340` | D-39, D-64 | `stable-every-batch` (`upgrades.py:379`) |
| `[agents] plugin_update` (refused, turns nothing off) | `refused.py:81`, `agents.py:395` | D-50 | None yet. `plugin-update` is withdrawn (`upgrades.py:465`), and no upgrade takes the key out |
| `[agents] prs` | `agents.py:333`, `398`, `467` | spec 040, S-040-9 | `drop-agents-prs` (`upgrades.py:421`) |
| `[agents] prompt` read as `land = "act"` (S-040-6) | R-9 | spec 040 | `agent-autonomy` (`upgrades.py:399`) |
| `[roadmap]` | `roadmap.py`, `policy.py:360` | D-32 | `drop-roadmap` (`upgrades.py:438`) |
| `[notices]` | `policy.py:134` to `161`, `361` | D-69 | None yet (`deprecations.py:180`) |
| `[agents] credit` | `agents.py:99` to `108`, `135` to `143`, `488` | spec 051 | None yet (`deprecations.py:189`). `author = "app"` reads as `credit = "decider"` and needs `app_id`, so its upgrade isn't a plain key removal |
| `[agents] notify` | `agents.py:343`, `475` | D-161 | None yet: "a config loses the key in its next change" (`deprecations.py:198`) |
| `[agents] remind_hours` | `agents.py:344`, `452` | D-161 | None yet (`deprecations.py:207`) |
| `[agents] state_labels` | `agents.py:374`, `494` | D-154 | None yet (`deprecations.py:216`) |

The five without an upgrade fit shapes `upgrades.py` already has: `removes` for one key in a
table, as `drop-agents-prs` does, and `drops` for a whole table, as `drop-roadmap` does. Only
`credit` needs a mapping. The other decisions section 3 rewords name no config key: D-164's
`SWITCH_FLOOR` (`plugin.py:478`) is a version floor, D-179's `--every`, accepted and ignored
(`cli.py:1300`, `2086`, `launchd.py:41`), is a flag that a launchd job's plist passes, and
D-117 drops nothing. Each goes when its command moves (4.3, 4.5); no config upgrade covers it.

shipmill's own config on `main` sets none of these keys. Its `[autonomy]` sets `triage`, `fix`
and `land`, so its prompt's "merge when green" is not read as a level, and shipmill/shipmill is
the only public repository under its owner. No key that shipmill's own repos use today becomes
an error under v2.
