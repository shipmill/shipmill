# The Foundation

The Foundation is shipmill's one model of its own domain in code: each concept (an item, a
holder, a state, a step, a label, a reference) declared once, and every reader built on that
declaration. This page says what it is, where a concept belongs, and how one moves into it. It
links to the detailed sources rather than repeating them. The work is tracked under
shipmill/shipmill#2646.

## Why

The package and the skill scripts each declared the same concepts their own way: two `Holder`
enums with seven and four values, five records of an open issue, four of a pull request, and the
life of an item assembled from a state table, the walk's tiers, `queue`'s conditions and the
prose of `docs/state-model.md`. So two readers of one item could disagree: `queue` read an issue
blocked by one that waits on the maintainer's answer as `postponed`, and its blocker under the
maintainer
(#2646, G-23, #2363).

With one declaration per concept, a reader can't disagree with another about what an item is,
only fail to read it. A rebuild from a new architecture was declined (#2646, "Considered and
declined"): shipmill ships almost daily on many repos, and much of the code's shape records
real incidents (D-35, D-56). So the Foundation grows one concept at a time, the way spec 127
(one state table) and spec 128 (one label registry, `label_registry.py`) moved theirs.

## The layers

shipmill has four layers and two places outside them. The detailed source, with every module
placed in one of them and where the rule between them breaks today, is
[the inventory's Layers section](domain-inventory.md#layers).

- **The model**: the entities, how they relate, and the rules that derive an entity's state
  from GitHub's facts, such as who holds an item. It reads and never writes. It lives in
  `src/shipmill/model.py` ([spec 146](specs/146-domain-model.md))
- **The operations**: the moves the model allows (accept, answer, note, link, claim, hold,
  land, release), each one function with typed inputs, a result and a coded refusal
  ([spec 143](specs/143-domain-operations.md))
- **The guardrails**: the checks that refuse a move the model doesn't allow. Each lives inside
  the operation it guards, checked before its first write
- **The policy**: who may make which move without the maintainer (`[autonomy]`, `[decisions]`,
  the release lanes, `[agents]`), read from `.github/shipmill.toml` (D-4) and never written by
  the code that acts

Outside them:

- **The reconciler**: the gate and its walk, the release planner and `shipmill operate`, which
  compare the actual state with what the model and the policy want and start a session or an
  operation to close the difference
- **The adapters**: the CLI, `shipmill gh`, a script's `main`, the readers and writers of
  GitHub, git and the host, the config reader and the reports. An adapter holds no rule of its
  own

The Foundation is the model, the operations and the policy: what every other place reads.

## Where a concept belongs

A concept seen outside the layer or adapter that uses it is the Foundation's, declared once:
in the model, or in the operations for a move, or in the policy for a setting. A concept only
one layer or adapter sees stays inside it (D-195).

Every reader of an item must agree on what the item is, so a type two of them see has one
declaration; a type only one of them sees is that one's own detail, which it may change without
touching anyone else.

### A worked example: the item cache

[Spec 158](specs/158-item-cache.md) (the item cache, approved in #2907) places each of its concepts by this rule in its section "What is the model's and what
is the cache's". An item's facts, the relations between items and the read path are seen by
every reader, so they are the model's; the shared write path is the operations'; the cache's
age bound is the policy's; the SQLite tables, the schema version and the codec are seen by
nothing outside the cache, so they stay in its adapter. The gate, a session and `items show`
then read the same model types whatever stored them.

This page states the rule and points to the code; it describes no type. A type's fields and
behaviour are read from `src/shipmill/model.py` and its spec, so no prose copy can drift from
them.

## How a concept moves

One spec per concept, each its own release, in the order of
[the inventory's Part 5](domain-inventory.md#part-5-proposed-order-for-the-domain-types-module-proposal):
the concepts whose declarations disagree first, then those declared twice that agree, then
those declared once. A move ends with one declaration under `src/`, the old ones removed, and a
skill script that can't import the package pinned to the model's copy by a test (spec 127's way).

Built on `main`:

| Spec | What moved |
|---|---|
| [127](specs/127-state-table.md) | one state table: each triage state's tier, place, holder, step and writer |
| [146](specs/146-domain-model.md) | `model.py`: one `Holder`, the open item record `Item`, the rules of its holder and chain, the step's kind |
| [149](specs/149-walk-record.md) | `queue` and the walk read that record (D-191) |
| [151](specs/151-label-name.md) | one label name, compared case-blind (Part 5 step 1) |
| [152](specs/152-goal-holder.md) | a goal's and a project head's holder as the model's `Holder` (step 2) |
| [153](specs/153-item-ref-kind.md) | one item reference and kind, trust apart from the kind (step 3) |

The operations are built the same way: [143](specs/143-domain-operations.md) (the relay family),
[147](specs/147-progress-and-wait-operations.md) (progress and waits),
[150](specs/150-ask-decide-operations.md) (asking and deciding) and
[154](specs/154-coded-gh-refusals.md) (coded refusals), with spec 156 (opening a pull request)
approved and #2727 tracking the rest.

Next:

- Part 5 step 4, the hand-off's sentence under a name of its own (`item_links.Step` today),
  then step 5 (one reading of `handed.json`) and step 6 (a wait's forms), which spec 158 starts
  with `model.LinkKind`
- [Spec 148](specs/148-state-scripts-in-package.md) (#2645): the state scripts' logic into the
  package, so the gate reads the model in process
- #2735: the check that each concept has one declaration and that `queue`, the walk and the
  skills read it alike

## Where to look

- [docs/domain-inventory.md](domain-inventory.md): every concept, where it is declared, where
  declarations disagree, the order of moves, and the layers with every module placed
- [docs/state-model.md](state-model.md): the facts the model reads and where each is stored
- [docs/specs/](specs/): one spec per move, the ones above first
- [docs/decisions.md](decisions.md): D-190 and D-191 (one holder rule), D-195 (where a concept
  belongs)
