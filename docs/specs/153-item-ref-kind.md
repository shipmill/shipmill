# S-153: One item reference and one item kind in the domain model, with trust apart from the kind

status: built
serves: G-23

## Problem

shipmill/shipmill#2757, part of the foundation project #2646, the third step of
`docs/domain-inventory.md` Part 5 ("Item kind and reference", inventory 2.2, 2.6 and Part 4).

Spec 146 (shipmill/shipmill#2648) moved `ItemRef` and `Kind` into `src/shipmill/model.py`
unchanged and left unifying them to this spec. On main today an issue or pull request of a repo
is still named in several ways:

- **Reference types.** `model.ItemRef` (repo and number, its `key` compares the repo with
  `casefold()`), `link.LinkRef` (its `key` uses `lower()`), `milestones.IssueRef` (repo `None` for
  "this repo", so it needs `here()` before it compares with the others), `walk.Waited` (its own
  owner/name grammar, checked in `__post_init__`), and `pool.Ref` (lowercased on construction,
  added by spec 145 after the inventory was taken). The script `chains.py` declares `chains.Ref`
  (owner, name, number; `lower()`), and cannot import the package
- **References kept as text.** `model.Item.waits_on` is a `tuple[str, ...]` and `model.Item.parent`
  a `str`, filled by `queue.waits_on`, `item_status.pull_waits`, `item_status.idle_waits` and
  `item_status.check_waits`, which return `owner/name#N` text; `status.Issue.parent` is a `str`
  checked by a pattern of its own (`status.PARENT_REF`). So a reference reaches `queue`'s JSON
  unparsed, and each reader that compares two of them splits the text again (`queue.linked`,
  `queue.pull_links`)
- **The kind.** `model.Kind` is the enum `issue`, `pull`, but `item_list.Listed`, `answer.Item`,
  `github.SpecIssue`, `spec_open.Record`, `app_gh.CurrentRecord`, `pool.Item` and `pool._Stream`
  carry `pull: bool`. `chains.Item.kind` is a string that mixes the kind with the read's trust:
  `Issue`, `PullRequest`, `UNTRUSTED` (an issue by an untrusted author, D-16) or `UNREADABLE`

The inventory's case (2.2): `chains.py show --trusted-only owner/repo#N` on an issue an untrusted
author opened prints the row `owner/repo#N UNTRUSTED`, the trust put where the kind goes, while
`shipmill status --item` on the same issue reads kind `issue`. The comparisons agree on every name
GitHub allows (inventory 2.6), so the disagreement is in the types: each new reader picks one, and
a change to one doesn't reach the others.

## Behaviour

Adds: `trusted`, `kind`, `ItemRef.parse(text, home=None)`.

This changes the model (`src/shipmill/model.py`), the readers that declare their own reference
or kind (`src/shipmill/link.py`, `src/shipmill/milestones.py`, `src/shipmill/walk.py`,
`src/shipmill/gate.py`, `src/shipmill/pool.py`, `src/shipmill/item_list.py`,
`src/shipmill/answer.py`, `src/shipmill/github.py`, `src/shipmill/spec_open.py`,
`src/shipmill/app_gh.py`), the open item record's readers
(`src/shipmill/queue.py`, `src/shipmill/item_status.py`, `src/shipmill/status.py`,
`src/shipmill/item_links.py`, `src/shipmill/cli.py`), the package module that spec 148 moves
`skills/github-issue-triage/scripts/chains.py`'s logic into (shipmill/shipmill#2771), and
`docs/domain-inventory.md`. It adds no logic to any skill script (D-185), and writes nothing new
on GitHub or on disk.

### One reference

`model.ItemRef` is the one reference to an issue or pull request: a repo (`owner/name`) and a
number.

- **Its grammar.** An `ItemRef` refuses, at construction, a repo that isn't `owner/name` in
  `model.REF`'s grammar (`[\w.-]+/[\w.-]+`) or a number below 1, with a `ReleaseError` naming
  what it was given. No `ItemRef` can hold a quote, a space or a `#`, so a reader that puts one in
  a query (`walk.waited_query`) needs no check of its own
- **Its one comparison.** Its `key` is the repo `casefold()`ed and the number, and equality, hash
  and order all follow `key`: two spellings of one item are one `ItemRef`, one dict key, one set
  member. Its `str` keeps the repo as it was read (`Owner/Repo#5` prints `Owner/Repo#5`)
- **Its parse.** `ItemRef.parse(text, home=None)` reads `owner/name#N`, and `#N` as an item of
  `home` when a home repo is given; `#N` with no home, or any other text, is refused. A reader
  whose input pattern is stricter than this grammar keeps its own pattern at its boundary and then
  builds the `ItemRef`, so no input refused today is accepted: walk's `WAITED` for handed.json's
  `waits`, `WAITS_ON` for the waits-on marker, link's `OWN` and `FULL` for `shipmill link`'s
  arguments. Each command keeps its refusal's wording and exit code
- **`shown(home)`** stays: `#N` in home's repo, else `owner/name#N`

What goes, each replaced by `model.ItemRef`:

- `link.LinkRef`: `LinkRef.parse(text, origin)` becomes `ItemRef.parse(text, home=origin)` behind
  `shipmill link`'s and `shipmill unlink`'s own refusals ("names no repo and the checkout has no
  GitHub origin", "is no reference: write #N or owner/repo#N"); `link.LinkRequest.item` and
  `.other`, `link.OpenIssue.ref`, and the `Key` its maps use are `ItemRef` and `ItemRef.key`
- `milestones.IssueRef`: a spec's Issues line `#N` is read as an `ItemRef` of the repo the
  milestone is read in, so `milestones.parse_spec` and `milestones.specs_at` take that repo, and
  `Spec.numbers(repo)` compares `ItemRef`s; `IssueRef.here` goes
- `walk.Waited` and its `named`: `walk.Hand.waits`, `walk.Marker.item`, `walk.waits_on`,
  `walk.waited_items` and the gate's `held_items` and `cleared_pulls` key on `ItemRef`; the error
  texts that named `Waited.named` name `str(ref)`, the same text
- `pool.Ref`: the pool reads an item's repo lowercased, as today, and builds an `ItemRef` of
  it, so its record, its proposal ids and its fingerprints, which hash the reference's text, are
  byte for byte what they are today

`app_gh.IssueClose` stays: it is the `gh issue close` arguments as given, its `repo` None when
the arguments name none, filled only later by `IssueClose.target(default)`, so it is no
reference until then. `item_status.Ref` stays: it is the `--item` argument as given (its text, a number, and a kind
when a URL gave one), with no repo; with the repo it is read in, its number is an `ItemRef`.

### The record's references stop being text

- `model.Item.waits_on` is a `tuple[ItemRef, ...]`, and `model.Item.parent` an `ItemRef | None`.
  `queue.waits_on`, `item_status.pull_waits`, `item_status.idle_waits` and
  `item_status.check_waits` return `ItemRef`s, parsed once where they read the text (a triage
  state's note, a watch row's detail, a GATE_IDLE row). `queue.linked` and `queue.pull_links`
  compare `ItemRef`s with the repo's own, never split text with `rpartition("#")`
- `status.Issue.parent` is an `ItemRef | None`, parsed from triage_state.py's JSON line with
  `ItemRef.parse`; `status.PARENT_REF` goes, and a parent that isn't `owner/name#N` is refused with
  today's message, "triage_state.py printed a parent that is no owner/name#N"
- `status.Issue.note` stays text: it is triage_state.py's sentence (a wait's state, a mark, a
  `children K/N closed`), whose reading into waits is Part 5's step 6 (Wait)
- Spec 149 (shipmill/shipmill#2649, #2667, its pull request open) adds fields to this record and
  wraps it in `model.Reading`. Where a field of 149 names an item, the type holds it as an
  `ItemRef`, or as a number of the repo where 149 keeps the chain inside one repo (`chain`,
  `root`, `frees`), and prints the text 149 specifies. This spec changes no key or value 149 sets,
  and whichever of the two builds second follows this paragraph

### One kind, and trust apart from it

- `model.Kind` (`issue`, `pull`) is the one kind of an item. Every field that says whether an item
  is a pull request becomes `kind: Kind`: `item_list.Listed.pull`, `answer.Item.pull`,
  `github.SpecIssue.pull`, `spec_open.Record.pull`, `app_gh.CurrentRecord.pull`, `pool.Item.pull`
  and `pool._Stream.pull`. No other enum in the package has a member whose value is `issue`
- Trust is not a kind: see the next section, for the chain walk's items

### The chain walk, once spec 148 moves it

A skill script holds no logic (D-185), so this spec adds none to
`skills/github-issue-triage/scripts/chains.py`: until spec 148's slice 7,
shipmill/shipmill#2771, moves its logic into the package (S-148-9), the script keeps its own
`chains.Ref`, its `chains.Item.kind` strings, and every output as they are. That move is a move
and renames nothing (spec 148). The build of this part depends on #2771 and folds the moved
module into the model:

- the moved module's `Ref` goes: it uses `model.ItemRef`, whose `key` and equality are its
  `key` and `same` (owner and name compared case-blind, the number), whose `str` is its `str`,
  and whose `repo` is its `repo`; `owner` and `name` are the repo's two parts
- its `Item.kind` is a `model.Kind`, `issue` or `pull`, or `None` for an item that couldn't be
  read, and a new field `trusted` holds the read's trust (D-16), as the read decides it today
  for any item, issue or pull request (`trusted = not reader.trusted_only or reader.trusts(...)`,
  S-041-20): `False` for an item, issue or pull request, whose author the origins don't trust
  under `--trusted-only`, `True` for every other item read, and `None` for an unreadable one. Its
  checks (`waiting_for`, `show_rows`, `hold_state`, `weights`, `open_issue`) read `kind` and
  `trusted` where they read `UNTRUSTED` and `UNREADABLE` in the kind today, with the same results.
  An untrusted pull request is read as today (its Depends on lines not read): its row's `state`
  stays `OPEN` or `CLOSED`
- its `Issue.pull` becomes `kind: Kind`, as every other field of S-153-2
- the script at its path keeps only spec 148's guard and shim, so it holds no copy to pin; a
  test pins instead that the moved module declares no reference or kind type of its own: its
  references are `model.ItemRef` and its kinds `model.Kind`

### JSON compatibility (S-094-9)

No `--json` output loses or renames a key, and no value changes its meaning:

- `shipmill queue --json`, `queue --fleet --json` and `status --item --json`: the same keys and
  values, and `"schema": 1`. `waits_on` stays a list of `owner/name#N` strings, each spelled as it
  was read; `parent` an `owner/name#N` string or null; `blocks`' `ref` and `waits_on` the same.
  The one difference: an item whose `waits_on` today lists one item twice under two spellings of
  its repo lists it once, under the first spelling, since the two are now one `ItemRef`
- `status --summary --json`, `gate --dry-run --walk --json` and the gate's tick.json: unchanged
- `shipmill pool review --json`, `pool propose --json`, `pool take --json` and the pool's record:
  unchanged, references lowercased as today
- `chains.py show --json`, `impact --json`, `stalled --json` and `path --json` (run as the
  script or as spec 148's command for it): until this spec's chains part builds after
  #2771, unchanged. Then every row keeps every key and value it has today: `state` is still
  `UNTRUSTED` or `UNREADABLE` for such an issue, `waiting_for` still `untrusted` or
  `unreadable`, `title` and `executor` still null for them. Each row adds two keys: `kind`
  (`issue`, `pull`, or null for an unreadable item) and `trusted` (false for an item the read
  didn't trust, issue or pull request, null for an unreadable item, else true). The table lines,
  `owner/repo#N UNTRUSTED` among them, and the exit codes don't change
- `watch_state.py`'s rows (GATE_IDLE's `waits on owner/repo#N` among them), handed.json's `waits`
  and the waits-on marker: the same text

### The inventory

`docs/domain-inventory.md` names `model.ItemRef` and `model.Kind` as the one reference and kind
in 1.1, marks 2.2 and 2.6 resolved by this spec (as 2.3 says of spec 146), and lists in Part 4
what remains: the brief line text of `gate.Launch` and the history, and the records that carry a
repo and a number among other fields.

## Acceptance criteria

- S-153-1: no class under `src/shipmill/` other than `model.ItemRef` and `app_gh.IssueClose`
  (the arguments as given, its repo filled later) declares exactly the fields `repo` and
  `number`, `link.LinkRef`, `milestones.IssueRef`, `walk.Waited` and `pool.Ref` are gone, no
  module binds any of those names, and no enum under `src/shipmill/` other than `model.Kind` has
  a member whose value is `issue`
- S-153-2: no dataclass under `src/shipmill/` has a field named `pull` annotated `bool`, and
  `item_list.Listed`, `answer.Item`, `github.SpecIssue`, `spec_open.Record`,
  `app_gh.CurrentRecord` and `pool.Item` carry `kind: Kind`
- S-153-3: `model.ItemRef("Owner/Repo", 5)` equals, hashes and orders as
  `model.ItemRef("owner/repo", 5)` and prints `Owner/Repo#5`; `ItemRef.parse("#5", home="o/r")`
  is `o/r#5`, and `ItemRef.parse("#5")`, a repo with a space or a quote, and a number of 0 each
  raise `ReleaseError`
- S-153-4: `model.Item.waits_on` holds `ItemRef`s and `model.Item.parent` an `ItemRef` or None,
  `status.Issue.parent` is an `ItemRef` or None, and `status.PARENT_REF` is gone; on a fixture
  whose BLOCKED note names an item of another repo and whose line has a parent, `queue --json`
  prints `waits_on` and `parent` as the same `owner/name#N` strings it prints on main, and a note
  naming one item under two spellings of its repo lists it once
- S-153-5: built after shipmill/shipmill#2771 moves `chains.py`'s logic into the package: a test
  pins the moved module to the model: it declares no class with a repo and a number or an owner,
  a name and a number, its items' references are `model.ItemRef`s and their kinds `model.Kind`
  values or None, and for each spelling in a fixed table (owner and name in mixed case, a dot, a
  hyphen, an underscore) a reference it reads from a GraphQL node and from a Depends on line
  equals the `model.ItemRef` of that spelling and prints the same `owner/name#N` as on main
- S-153-6: built after #2771: the inventory's case 2.2: `show --trusted-only --json` of the
  moved chain walk on an issue an untrusted author opened reads `kind` `issue` and `trusted`
  false in its row, with `state` `UNTRUSTED`, `waiting_for` `untrusted` and `title` null as on
  main, and its table line is still `owner/repo#N UNTRUSTED`; `shipmill status --item` on the
  same issue's fixture reads kind `issue`; a pull request an untrusted author opened reads `kind`
  `pull`, `trusted` false and `state` `OPEN`; an unreadable item's row reads `kind` null and
  `trusted` null with `state` `UNREADABLE`; and a trusted open issue's row reads `kind` `issue`
  and `trusted` true
- S-153-7: built after #2771: every other key and value of the moved chain walk's `show --json`,
  `impact --json`, `stalled --json` and `path --json` on the script's existing fixtures is the
  same as on main, and so is every line of their text and their exit codes; and until then this
  spec's build changes no file under `skills/`
- S-153-8: `shipmill link` and `shipmill unlink` refuse `#N` with no GitHub origin and a text
  that is no reference with today's messages and exit 2; the walk refuses a handed.json `waits`
  and ignores a waits-on marker that walk's `WAITED` and `WAITS_ON` refuse today, with an owner
  holding an underscore among the fixtures; and the pool's record and proposal ids on its
  existing fixtures are byte for byte the same as on main

## Out of scope

- Moving `chains.py`'s logic into the package: spec 148's slice 7 (S-148-9,
  shipmill/shipmill#2771), as a move; this spec folds the moved module into the model after it
- `app_gh.IssueClose`: the `gh issue close` arguments as given, whose repo `target(default)`
  fills later; it may build an `ItemRef` there, but nothing here needs it
- `watch_state.py`'s `IdleHand.waits`, the idle hand's waited item as text in a script: Part 5's
  step 5 (Hand), one reading of handed.json that GATE_IDLE takes from the gate, removes
  `IdleHand` itself
- `status.Issue.note` and `item_list.Blocker`: a wait's forms are Part 5's step 6 (Wait,
  `docs/state-model.md` Part 3)
- The records that carry a repo and a number among other fields (`app_gh`'s writes,
  `item_status.Explanation`, `github.IssueParent`, `permission_notice.Filed` and
  others in inventory 1.1): each moves to `ref: ItemRef` with the step that owns its concept
- The brief line text of `gate.Launch`, `gate.Running`, `history.Launched` and `veto.Window`
  (inventory 2.6's fourth form): Part 5's step 9 (Session)
- Kinds that only share the name: `intake_state.Item.kind` (an intake thread's kind, a discussion
  among them), `fleet.Item.kind` (what the maintainer is asked), `answer.Kind`, `start.Kind`,
  `pool.Kind`
- A label's spelling (#2755), the goal's holder (#2756), coded refusals: their own specs under
  #2646

## Decisions relied on

- D-5
- D-16
- D-111
- D-185

## Issues

The build issues, filled in once they are filed: one `- owner/repo#N: S-NNN-1, S-NNN-2` per
line, naming the criteria that issue delivers. Each criterion belongs to exactly one.

- shipmill/shipmill#2834: S-153-1, S-153-2, S-153-3, S-153-4, S-153-8
- shipmill/shipmill#2835: S-153-5, S-153-6, S-153-7

## Verification

- S-153-1: imported `link`, `milestones`, `walk`, `pool` and `scripts.chains` and looked for `LinkRef`, `IssueRef`, `Waited` and `Ref`, and ran `tests/test_item_ref_kind.py`'s AST read of `src/shipmill/` with the moved chain walk in it: none is bound, and only `model.ItemRef` and `app_gh.IssueClose` declare exactly `repo` and `number`, holds
- S-153-2: ran the same file's read of every dataclass under `src/shipmill/`, the moved chain walk's `Issue` among them (`kind: Kind`): no `pull: bool` is left, holds
- S-153-3: ran `ItemRef("Owner/Repo", 5)` against `ItemRef("owner/repo", 5)` (equal, one hash, neither orders before the other, prints `Owner/Repo#5`), `ItemRef.parse("#5", home="o/r")` (`o/r#5`), and `parse("#5")`, `o r/x`, `o"/x` and number 0 (each `ReleaseError`), holds
- S-153-4: read `model.Item`, `status.Issue` and `queue`'s waits on the branch (`ItemRef`s, no `PARENT_REF`) and ran `tests/test_item_ref_kind.py`'s `queue --json` fixtures against main's strings, holds
- S-153-5: read the moved module's dataclasses (no `Ref`; `Item.ref` an `ItemRef`, `Item.kind` `Kind | None`, `Issue.kind` `Kind`), and walked a node and a Depends on line for each spelling of the table (mixed case, a dot, a hyphen, an underscore): each equals its `ItemRef` and prints as spelled, holds. A `#0` on a Depends on line, which no `ItemRef` holds, now holds nothing where main read it as an UNREADABLE hold (shipmill/shipmill#2835)
- S-153-6: ran `show --trusted-only --json` and the table on an outsider's issue and pull request: `evil/x#9 issue false UNTRUSTED untrusted`, title null, line `evil/x#9 UNTRUSTED`; `evil/x#10 pull false OPEN`; an unreadable `x/secret#4` null, null, `UNREADABLE`; a trusted open issue `issue true`; `status --item --json` on an outsider's issue reads kind `issue`, holds
- S-153-7: recorded `show`, `impact`, `stalled` and `path`, as a table and with `--json`, on ten fixtures of the existing tests (64 runs, `tests/fixtures/chains-153-main.json`) on main before the change, and compared the branch's: every line, exit code and stderr the same, each JSON row the same with exactly `kind` and `trusted` added, holds
- S-153-8: ran `shipmill link "#5" --blocked-by "#4"` in a folder with no GitHub origin and `shipmill unlink abc --blocked-by o/r#4`: today's two messages, exit 2; ran `tests/test_item_ref_kind.py`'s walk and pool fixtures (an underscore owner among them) against main's, holds
