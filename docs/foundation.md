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
(one state table) and spec 128 (one label registry, `domain/items/label_registry.py`) moved theirs.

## The layers

shipmill has four layers and two places outside them. The detailed source, with every module
placed in one of them and where the rule between them breaks today, is
[the inventory's Layers section](domain-inventory.md#layers).

- **The model**: the entities, how they relate, and the rules that derive an entity's state
  from GitHub's facts, such as who holds an item. It reads and never writes. It lives in
  `src/shipmill/domain/items/` ([spec 146](specs/146-domain-model.md))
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
behaviour are read from `src/shipmill/domain/items/` and its spec, so no prose copy can drift from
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
| [146](specs/146-domain-model.md) | `domain/items/holder.py` and `domain/items/item.py`: one `Holder`, the open item record `Item`, the rules of its holder and chain, the step's kind |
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

- Part 5 step 4, the hand-off's sentence under a name of its own (`domain/items/graph.Detail.step`, text,
  since spec 161 dropped `item_links.Step` and spec 162 its answer for the item graph),
  then step 5 (one reading of `handed.json`) and step 6 (a wait's forms), which spec 158 starts
  with `domain/items/link.LinkKind`
- [Spec 148](specs/148-state-scripts-in-package.md) (#2645): the state scripts' logic into the
  package, so the gate reads the model in process
- #2735: the check that each concept has one declaration and that `items show`, the walk and
  the skills read it alike

## Markers

Every fact shipmill writes on GitHub for a reader to act on is a marker in one grammar,
`<!-- shipmill:<kind>( <key>=<value>)* -->`, under a visible line that says the same in words
([spec 160](specs/160-marker-grammar.md), D-197). The kinds and their keys are the model's
(`domain/marks/codec.MARKS`), and `parse` and `render` beside it are their codec. A key's value is typed, `?`
marks an optional key and `,…` a list; a key keeps its meaning forever, so the list only grows.
The table is checked against `domain/marks/codec.MARKS` by a test.

| Kind | Keys | Writers | Meaning |
|---|---|---|---|
| `agent` | none | the App's operations, a session through shipmill gh, the release workflow | The text is shipmill's own, written by an agent (D-62) |
| `needs-decision` | `zone=<name>?` `to=<login>` `head=<sha>?` `recheck=<direction>?` `asks=approve?` `spec=<path>?` `answer=recommended\|other?` | the App's operations | A question that waits on a person's decision in a zone |
| `relay-refused` | `reason=format\|zone` | the App's operations | A relayed answer shipmill refused, and why |
| `decided` | `zone=<name>` `until=<time>` `head=<sha>?` | the App's operations | A decision shipmill took at notify in a zone, open to a veto until a time |
| `withdrawn` | `question=<comment>?` | a session through shipmill gh | A question withdrawn |
| `answers` | `question=<comment>` | the App's operations | A comment that answers a question |
| `relay` | `by=<login>` `question=<comment>?` `option=<int>?` `own=<yes>?` `veto=<yes>?` `basis=item\|round\|standing?` `refused=format\|zone?` `answer=accept\|decline\|hold\|edit\|continue\|stop?` `works=<work>,…?` `except=<work>,…?` `until=<date>?` `item=<ref>?` `release=<yes>?` `reason=<text>?` `goal=<goal>?` `new_goal=<yes>?` | the App's operations | A person's decision relayed from a session, checked against the question's options or the plan's work once |
| `decision-note` | `by=<login>` `choice=<text>` `until=<text>?` `accept=<yes>?` | the App's operations | A note of a decision a person took, its choice and condition as the command was given them, and whether it accepts a self-found issue |
| `handoff` | `check=<yes>?` `step=<text>?` `waits=<ref>,…?` | a session through shipmill gh | A hand-off of the item to a person, its step and the items it waits on, with or without a check that must hold when it's done |
| `done` | `by=<login>` | the App's operations | A done report on an item handed to a person, relayed from a session, and who gave it |
| `status` | none | the App's operations | A status comment shipmill keeps on the item |
| `still-waits` | none | a session through shipmill gh | A reminder that the item still waits |
| `verified` | none | the App's operations, a session through shipmill gh | The item's check was verified |
| `close-confirmed` | none | a session through shipmill gh | A close of the item shipmill confirmed |
| `reverted` | `pull=<ref>` `by=<ref>` | the App's operations | A merged pull request reverted by another |
| `check` | `state=failed\|waiting\|after` `after=<time>?` `who=<login>?` | a session through shipmill gh | The state of the item's check: failed, waiting on a person, or due after the time state=after holds |
| `veto-handled` | `zone=<name>` | a session through shipmill gh | A veto taken up, in the zone of the decision it reverses |
| `waits-on` | `item=<ref>` `turn=<yes>?` | the App's operations | The item waits on another, or only its turn behind it, which is no hold |
| `review` | `verdict=merge\|refuse` | the App's operations | A review record's verdict |
| `findings` | `confirmed=<int>` `rejected=<int>` `minor=<int>` | the App's operations | A review's counts of findings |
| `writer` | `session=<session>` | the App's operations | The session that wrote a pull request's commits |
| `base-red` | `branch=<path>` | a session through shipmill gh | The base branch is red |
| `propose` | `lane=<name>?` `deploy=<name>?` | the release workflow | A release proposal on a lane, or a deploy proposal to an environment |
| `tag` | `name=<path>` | the release workflow | The tag a proposal releases |
| `incident` | `env=<name>` `tag=<path>?` `commit=<sha>?` `to=<path>?` `state=failing\|proposed\|rolled-back\|stopped\|healthy` `cause=health\|compare?` `to_commit=<sha>?` | the release workflow | An incident in an environment, at a tag or a commit, and the tag or commit it rolls back to |
| `project-stopped` | `reason=<text>` | a session through shipmill gh | The project was stopped, for the reason its stop gave |
| `intake-held` | none | a session through shipmill gh | Product intake is held |
| `plan` | `goal=<goal>` `rev=<int>` `work=<work>,…` | a session through shipmill gh | A plan of work for a goal, at a revision, with its work items |
| `plan-item` | `plan=<ref>` `work=<work>` | a session through shipmill gh | An issue filed for one work item of a plan |
| `plan-revised` | `rev=<int>` | a session through shipmill gh | A plan's new revision |
| `plan-replaced` | `by=<ref>` | a session through shipmill gh | A plan replaced by another |
| `plan-recheck` | none | a session through shipmill gh | A plan asked to be checked again |
| `plan-outcome` | `goal_check=holds\|fails\|unknown?` | a session through shipmill gh | A plan's outcome, by its goal's check, none for a goal with no check |
| `goal-overdue` | `goal=<goal>` `by=<date>?` `release=<yes>?` | a session through shipmill gh | A goal past its horizon, a date or the next release, exactly one of them |
| `rule-proposal` | `pulls=<int>,…` `place=lint\|type\|import\|test\|prose` | a session through shipmill gh | A proposed rule drawn from pull requests, and where it goes |
| `pool-review` | none | the App's operations | A pool review's issue |
| `pool-run` | `at=<time>` | the App's operations | One run of the pool review |
| `pool-state` | `open=<digest>` `direction=<digest>?` | the App's operations | The digests of the open items and the direction a pool run read, none for a repo with no direction |
| `upgrade` | `id=<name>` `version=<path>` | the App's operations, the release workflow | A config upgrade's issue, by the upgrade's id and the version that brings it |
| `direction` | none | a session through shipmill gh | The repo's direction issue |
| `permission` | `key=<name>` `access=read\|write` | the App's operations | A permission shipmill asks the App to be granted |
| `verdict` | `word=implement\|opportunity\|feature\|clarify\|needs-decision\|plan\|postponed\|wont-fix\|duplicate\|upstream` `serves=<goal>,…?` `lead=<goal>,…?` `plan=<yes>?` `hits=<nongoal>?` `grouped=<ref>,…?` `revisit=<path>,…?` `kept=<text>?` | the App's operations, a session through shipmill gh | A triage verdict and what its wording says |
| `item` | `builds=<path>?` `spec_for=<ref>?` `serves=<goal>,…?` `evidence=<ref>,…?` `check=<yes>?` `repairs=<path>?` `part_of=<ref>?` `depends=<ref>,…?` | the App's operations, a session through shipmill gh | What the body of an item shipmill files says |
| `filed` | `origin=gate\|steered` | the App's operations | Where the issue shipmill gh filed came from: a gate session or a session started by hand |
| `readings` | none | the App's operations | The item's one readings comment, which holds a read marker per text of a person it read |
| `read` | `of=<comment>` `edited=<time>` `v=<int>` `holds=<ref>,…?` `until=<date>?` `release=<yes>?` `veto=<yes>?` `done=<yes>?` `question=<comment>?` `option=<int>?` `own=<yes>?` `answer=accept\|decline\|hold\|edit\|propose\|continue\|stop?` `works=<work>,…?` `except=<work>,…?` `reason=<nongoal>?` `item=<ref>?` `answer_by=<date>?` `depends=<ref>,…?` `part_of=<ref>?` `check=<yes>?` `serves=<goal>,…?` `spec_for=<ref>?` `repairs=<path>?` `builds=<path>?` `goal=<goal>?` `new_goal=<yes>?` `why=<text>?` | the App's operations | What a person's comment or body says that a reader acts on, read once at its edited time |
| `call` | `id=<name>` | the App's operations, a session through shipmill gh, the release workflow | One gh write shipmill's call path sent, read back by its id before it is sent again |

## Where to look

- [docs/domain-inventory.md](domain-inventory.md): every concept, where it is declared, where
  declarations disagree, the order of moves, and the layers with every module placed
- [docs/state-model.md](state-model.md): the facts the model reads and where each is stored
- [docs/specs/](specs/): one spec per move, the ones above first
- [docs/decisions/](decisions.md), a file for each: D-190 and D-191 (one holder rule), D-195 (where a concept
  belongs)
