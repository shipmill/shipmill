# S-162: Item graph: items show answers with one typed graph of nodes that carry the gate's take and typed edges, and prints only that graph

status: approved
serves: G-15, G-23

## Problem

Spec 161 made `shipmill items show N` the one item command, with one typed answer
(`model.ItemAnswer`, `model.GoalAnswer`) built in one place (D-201, D-205). It answers from the
item cache, but it spreads the same relations over fields that overlap and can disagree. A run
of 0.343.1 on shipmill/shipmill on 2026-12-19 showed four faults:

- **`needs` disagrees with `start`.** On #3114, `start.holds` names the blocker #3113 (`waits on
  shipmill/shipmill#3113 (relation)`, cleared by `#3113 closing`), while `needs` and `clears` are
  null. `needs` comes from `model.chain`'s placement (the chain's end, #3113, whose own reading
  names nothing that clears it), and `start` comes from `src/shipmill/start.py`. Two computations
  answer one question
- **`blocks` mixes membership with dependency.** On #3113, `blocks` lists #3114, which waits on
  it, next to #2889, its sub-issue parent. `items_show.show` adds an item's parent to its waiters
  on purpose. A reader can't tell a dependent from the project it belongs to
- **No take.** `start.candidate` says whether an issue is a candidate for build work, not whether
  the gate will take it. A pull request's answer lives elsewhere again (`verdict`,
  `verdict_error`, `state`), and #3107, an open pull request, reads `holder: nobody`, `needs: null`
  and `start.candidate: false`. Nothing answers "will the gate take N" in one field
- **The goal answer is its own assembly.** `items show G-n` builds `plans` and `projects` lines
  with code of its own (`items_show.goal_answer`), next to `children` for an issue's sub-issues
  and `conditions` for what keeps an issue open: three shapes of one relation, membership

It also found a bug, filed as shipmill/shipmill#3119: a NEEDS_PR issue's state note, which lists
its linked pull requests (`#3104:merged(part)`), is read as what clears it, so #3092's `clears`
named a merged pull request.

The maintainer asks four questions of an item, and each field answers part of one:

1. Will the gate take N, an issue or a pull request?
2. Which items depend on N, as a list or a tree?
3. Which items block N, as a list or a tree?
4. Which items are attached to a project or a goal, as a tree?

He decided in chat on 2026-12-19 (D-213) that `items show` answers with one typed graph. The
JSON is the contract, and the four answers are walks of it. No backward compatibility is kept for
v1. The same day he decided that `items show` prints only the graph, as JSON or as text, and that
every old output goes, on the condition that the graph covers everything the old output answered
(section 1 maps each old field to its place), that each node carries its item's labels, and that
the views of the graph (`--view`, one pure function from graph to graph per question) are a spec
of their own, spec 163.

Amended by #4046. Read with 0.473.0 on 2027-01-02, the answer also speaks for the gate, and
badly: on #4014 it said `take: yes, build` while the gate had handed that issue out and would take
it again only after 17:24 UTC, as `shipmill status` said; over 11 open items `walk`, `reason`,
`until`, `session` and `take.when` were null on every one, and `walk_error: "not walked by the
last tick"` stood on every one, where it reads as a fault. What a reader asks about the item is
missing: no link, no checks or conflicts of a pull request, no outcome of a closed item (#4027,
completed by #4029, said only `closed`), and `goal` null on #2088, whose newest verdict serves
G-2. One condition is said up to three times, in `needs`, `because[].clears` and
`edges[].clears`, and the answer for one busy item was 51 KB. Section 9 makes the answer about the
item alone and leaves whether and when the gate takes it to `shipmill status` and the gate's
listing.

Amended by #4047. `shipmill status` has `--schema` (S-009-40, D-263), and `items show` has none:
`items show --schema` is refused because the number is missing, so a reader guesses what each
field means. A reader with no background, given 13 answers of `items show --json` (0.473.0) and
nothing else, couldn't work out `own` beside `holder`, `holder: "postponed"` (which reads as a
state), `state: null` (a closed item in some answers, an open pull request in others),
`truncated`, `unread`, `unknown` and `by`, which way an edge points, or whether a null means "none"
or "not read". Section 9 has since dropped `tier`, `take` and its `clause` values; section 10 gives
the answer as section 9 leaves it a JSON Schema that says what every field and value means.

## Behaviour

Adds: D-213, `model.ItemGraph`, `model.Node`, `model.Edge`, `model.EdgeType`, `model.Take`, `model.Because`, `model.Answer`, `model.Action`, `model.Detail`, `src/shipmill/item_graph.py`, `item_graph.edges_of`, `item_graph.graph`, `item_graph.DEPTH`, `start.take`, `start.Held.on`, `model.Node.labels`, `items_show.goal_root`, `present.graph_text`

It changes `shipmill items show N` and `shipmill items show G-n` (`src/shipmill/cli.py`,
`src/shipmill/items_show.py`) to build one `model.ItemGraph` from the item cache
(`src/shipmill/item_cache.py`, `src/shipmill/item_graph.py`), to compute each node's take in
`src/shipmill/start.py`, and to print that graph alone, as JSON or text
(`src/shipmill/present.py`), removing `src/shipmill/views.py` and dropping spec 161's answer, its text and `-v`
and switching every reader of them in the same change. It amends spec 161 sections 1, 2, 3, 5, 6
and 8. It reads nothing more from GitHub than spec 161 reads, as D-211 amends it, writes nothing
on GitHub, and leaves the gate's tick, its walk and `model.chain` (`src/shipmill/gate.py`,
`src/shipmill/walk.py`) as they are.

### 1. The graph is the answer

`items show N` and `items show G-n` answer `model.ItemGraph`, the one answer type of the item
command (D-201, D-213). Its JSON, `present.json_of` of it, is the contract:

```json
{
  "root": "shipmill/shipmill#3114",
  "as_of": "2026-12-19T13:40:00+00:00",
  "nodes": {
    "shipmill/shipmill#2889": {"kind": "issue", "title": "...", "labels": ["project"], "open": true,
      "state": "BLOCKED", "holder": "maintainer", "needs": [], "take": null, "truncated": true,
      "unread": null},
    "shipmill/shipmill#3113": {"...": "..."},
    "shipmill/shipmill#3114": {"kind": "issue", "title": "...", "labels": [], "open": true, "state": "BLOCKED",
      "holder": "agent", "needs": ["shipmill/shipmill#3113 closing"],
      "take": {"answer": "no", "action": "build", "when": null, "because": [
        {"clause": "blocker", "on": "shipmill/shipmill#3113", "reason": "waits on shipmill/shipmill#3113 (relation)",
         "clears": "shipmill/shipmill#3113 closing", "who": "agent"}]},
      "truncated": false, "unread": null}
  },
  "edges": [
    {"src": "shipmill/shipmill#3114", "dst": "shipmill/shipmill#3113", "type": "waits_on",
     "clears": "shipmill/shipmill#3113 closing", "cycle": false},
    {"src": "shipmill/shipmill#3113", "dst": "shipmill/shipmill#2889", "type": "part_of", "clears": null, "cycle": false},
    {"src": "shipmill/shipmill#3114", "dst": "shipmill/shipmill#2889", "type": "part_of", "clears": null, "cycle": false}
  ],
  "detail": {"...": "..."}
}
```

- **`root`** is N's `model.ItemRef`, `owner/name#N` or `owner/name G-n`; **`as_of`** is the clock
  the graph was derived at; **`cache`** is `model.CacheAge` as spec 161 and D-211 give it.
  Amended in #3177 (D-216): the graph has no `cache`, and `model.CacheAge` and `model.RowAge` go
- **`nodes`** maps each item's ref to its `model.Node`, in `ItemRef` order (a repo's numbered
  items by number, then its goals). A node carries:
  - `kind` (`issue`, `pull` or `goal`), `title`, and `open` (null for an unread node)
  - `labels`, the item's labels as its cache row holds them, sorted, on every node, truncated or
    not; empty for a goal and for an unread node
  - `state`, its derived state or watch row, and `holder`, placed through its chain by
    `model.chain` as spec 149 places it
  - `needs`, the `clears` of each entry of its take's `because`, in order; empty when the take is
    yes
  - `take`, its `model.Take` (section 3); null only for a truncated node
  - `truncated`, true for a node the graph holds without expanding it: its take isn't computed
    and nothing past it is followed (section 2)
  - `unread`, why the read path couldn't read it, or null
  - Amended by #4046 (section 9): a node carries no `take` and no `needs`; an expanded node
    carries `ready` and `conditions` read off the take `start.take` gives it, and every node its
    `url`; `holder` is no longer placed through `model.chain` but worked out from the node's
    conditions (the `who` of the first in S-094-5's order, else the holder its state names)
- **`edges`** is a list of `model.Edge`, typed and directed, each `src`, `dst`, `type`, `clears`
  and `cycle`, in the order of `model.EdgeType`, then `src`, then `dst`. `src` waits on, is part
  of, or closes `dst`. The fields are `src` and `dst`, the `links` table's names (spec 158), since
  `present.json_of` names a field as the model names it and `from` is a keyword in Python.
  `clears` is set only on an edge that holds its node's take (section 4), and `cycle` only on the
  edge that closes a cycle (section 2)
- **`detail`** is `model.Detail`, the root's own fields that are no relation, carried over from
  spec 161's `model.ItemAnswer` and `model.GoalAnswer`: `own`, `step`, `walk`, `reason`, `until`, `session`,
  `walk_error`, `tier`, `verdict`, `verdict_error`, `unknown` and `facts` for an issue or a pull
  request; `by` and `facts` for a goal
- Amended by #4046 (section 9): an edge carries no `clears`; `detail` carries no `walk`,
  `reason`, `until`, `session`, `walk_error` or `tier`, and `detail.facts` no `goal`, and it
  gains `goals`, `pull` and `closed`
- Amended by #4047 (section 10): `items show --schema` prints this answer's JSON Schema, whose
  descriptions are the reference of each field and value

**Where each old field went.** The maintainer dropped spec 161's answer on the condition that the
graph covers everything it answered. Each field of `model.ItemAnswer`, `model.GoalAnswer`, their
lines and their text maps to a place in the graph:

| Old field | In the graph |
|---|---|
| `ref` | `root` |
| `kind`, `title`, `open`, `state`, `holder` | the root node's fields of the same names |
| `needs` | the root node's `needs`, the `clears` of its take's `because` entries |
| `due` | the root node's `take.when` (section 3, which adds the land window's opening) |
| `own`, `step`, `walk`, `reason`, `until`, `session`, `walk_error`, `tier`, `verdict`, `verdict_error`, `unknown`, `facts` | `detail` fields of the same names |
| `start.candidate` | the root node's `take.action` is `build` |
| `start.holds` | the root node's `take.because`, each entry its clause, `on`, reason, clears and who |
| `conditions` | the `dst` of the root's blocking edges and its direct members over `part_of` (one `part_of` edge into the root), each open or unread, with that node's `state`, `holder`, `needs` and `unread` (a blocker, stack, spec, revert or veto hold, an open `shipmill-hold` issue, a comment hold, a sub-issue, an unread relation) |
| `children` | the open direct members over `part_of` (one edge from the root), each node with its `state`, `holder`, `needs` and `title` |
| `blocks` | the `src` of the blocking edges whose `dst` is the root (a parent is no longer among them, section 1's last rules) |
| `unread` | the nodes whose `unread` is set, and the root's `unread` entries of `because` |
| `chain`, `root`, `clears` (spec 149's placement) | `holder` is still placed through `model.chain`; the path shows as `waits_on` edges, every path where `chain` showed the one `model.chain` followed, each node on it with its own `needs`. No skill reads these three |
| `cache` | `cache`, printed in both formats; Amended in #3177 (D-216): none, the answer names no cache age |
| a goal's `by`, `facts` | `detail.by`, `detail.facts` |
| a goal's `needs` | the goal node's `needs`, its `goal` entry's clears |
| a goal's `plans` | the goal's open direct members over `part_of` |
| a goal's `projects` | its plans' open members over `part_of` whose `labels` hold `project`, a closed plan's included (section 2); the reader picks them, and the graph has no `projects` field |
| the text's `ref`, `kind`, `title`, `state`, `holder`, `needs`, `due` and `cache` lines | `present.graph_text`'s root line, take line and `cache` line (section 5) |
| a goal's text: `by`, `plans`, `projects`, and each line's `title` | `present.graph_text`'s `by` line for a goal root, its `members` tree, and the title on each tree line (section 5) |
| `-v`, every field as text | `--json`, the whole graph |

**The edge types**, `model.EdgeType`, in this order:

| Type | Blocking | `src` → `dst` | Where it comes from today |
|---|---|---|---|
| `waits_on` | yes | the item → what it waits on | the `links` table's `waits_on` rows (the forge's blocked-by relation, the `item depends=` pair and the App's `waits-on` comment, D-203); a comment hold, a trusted reading's `holds` or the agent's newest word's (`triage.holds_facts`, read from the comments' marks); and the start record's open `blocker` holds on an item that is no sub-issue of it and no stack base |
| `stack` | yes | the item → its stack base's pull request | the start record's open `blocker` hold whose `pr` is an open pull request of the kept listing with a branch a stack can branch from (`start.stack_bases`) |
| `spec` | yes | the item → its spec pull request | the start record's `spec` holds (the spec pull request's `item spec_for=` pair) |
| `hold` | yes | the item → the holding issue | the kept listing's open `shipmill-hold` issues, from each build candidate of their repo (D-15, D-207) |
| `revert` | yes | the item → the revert pull request | the start record's `revert` holds (the App's `reverted #N by #R` marker) |
| `veto` | yes | the item → the spec pull request whose approval is in its veto window or vetoed | the start record's `veto` holds whose window is open or whose veto stands |
| `part_of` | no | the member → its parent, project or goal | the `links` table's `parent` rows (a sub-issue, which is how a project's issues and a plan's projects link today); `model.ItemFacts.project` (the `items.project` column, which no read fills today); a `goal-plan` plan whose plan pair names `G-n` → that goal (spec 161 section 8's rule) |
| `closes` | no | the pull request → the issue it closes | the `links` table's `closes` rows |

- **Edge extraction is the one place that knows sources.** `item_graph.edges_of` turns the facts
  in hand (the cache's rows), each issue's start record (computed by the triage rules from those
  rows, as `items_show.answer` computes N's today) and the kept listing into edges. No other
  module builds a `model.Edge`
- **Never dependency with membership.** A sub-issue is a `part_of` edge from the child to its
  parent and never a blocking edge, though the triage rules hold an open parent on its open
  sub-issues: the start record's `blocker` hold on a sub-issue gives no `waits_on` edge, and the
  parent's take names that sub-issue over the `part_of` edge (section 4). A sub-issue that is
  also a blocked-by relation of its parent is `part_of` alone, as `triage.holds_facts` counts it
- **The clauses with no item** (`wip`, `questions`, a hand) give no edge. They appear in
  `take.because` with `on` null

### 2. What the graph holds

From the root, the graph walks the cache's edges in three directions, each followed only along
its own types from the nodes it reached, and only through open nodes:

- **waits:** blocking edges forward, transitively: what N waits on, and what that waits on
- **waited by:** blocking edges backward, transitively: what waits on N, and what waits on that
- **members:** `part_of` edges backward, transitively (a goal's plans, a plan's projects, an
  issue's sub-issues). For a goal root alone the walk also passes a closed plan to that plan's
  open members labelled `project`, which it reads from the parents of the kept listing's open
  `project` issues as spec 161 section 8 read a goal's projects (a project open under a closed
  plan, S-161-29); such a project is a member walked like any other, and the closed plan's other
  members are not followed

A node these walks reach within the depth cap, and the root, is **expanded**: its take is
computed and it brings, as nodes, the other end of every edge its take names. Every other node is
**truncated**: it carries its kind, title, open, state and holder, `take` null, and brings
nothing and is followed no further. The truncated nodes are:

- the nodes the walks reach at the cap
- **ancestors:** the `part_of` edges forward from the root, transitively (N's parent, its project,
  its plan, its goal), one node each
- **closers:** the `closes` edges backward one level from the root and each expanded member (the
  pull requests that close it), and for a pull request root its `closes` edges forward (the
  issues it closes)
- the other ends an expanded node's take brings that no walk reached (section 4)

So no node is expanded without a walk reaching it, and the graph stays bounded by the walks: on
#3113, its parent #2889 is an ancestor and truncated, #2889's take is not computed, and #2889's
other sub-issues are no nodes of #3113's graph. The graph then holds every edge of the eight
types between two of its nodes, so a member that also waits on another member shows that edge.

- **Depth.** A node is at depth d along the walk that first reached it, the walks in the order
  above; a node reached by no walk is at depth 1 more than the node that brought it. The cap is
  `item_graph.DEPTH`, the drill's bound (`items_show.DEPTH`, 20, S-158-14)
- **Closed ends.** A blocking edge is kept whatever its `dst`'s state, so a closed blocker shows
  as a node with `open` false, but a walk keeps the edge into a closed node and goes no further from it. Section
  1's sources give an edge only for a hold that holds: an open blocker, spec or revert hold, a
  veto hold whose window is open or whose veto stands, an open `shipmill-hold` issue
- **Cycles.** `cycle` is set once the graph's nodes and edges are known, per edge family (the
  blocking edges, then the `part_of` edges): a depth-first search from the root follows that
  family's edges forward in their sorted order, then a further search starts from each node it
  hasn't visited, in `ItemRef` order, until every node is visited; `cycle` is true on each back
  edge these searches find. Each walk visits a node once
- **Stable.** The same cache rows, kept listing, gate state and clock give the same graph, byte
  for byte, in both formats
- **An unread item** is a node with `unread` set to why, `open`, `state` and `holder` null, and a
  take `unknown` when it is expanded (section 3)

**Where the edges come from at run time.** The reverse walks need the edges that end at N, which
the cache holds as other items' rows: the `links` table's index on `dst` answers `waits_on`,
`parent` and `closes`; the kept listing (D-211) holds every open issue's blockers and labels; and
the start record types (`stack`, `spec`, `revert`, `veto`) come from each open issue's start
record, computed from its row. So the graph reads N's drill (spec 158 section 5), the open set of
N's repo, and the members' rows. Spec 161 read the open set only with `[agents] wip` or
`questions` set; the graph reads it always, in the batched reads of #3095. As D-211 has it, a
warm `items show N` makes no `gh` run, and a row the cache lacks is read alone.

`item_graph.graph(facts, edges, root, take_of)` builds the graph from what it is given and reads
nothing: `facts` are the rows in hand, `edges` are `item_graph.edges_of`'s, and `take_of` is the
function that gives an expanded node's take, which `items_show` passes as `start.take` bound to
its inputs (section 3). So `item_graph` imports no module that reads GitHub, the cache or the
clock, and the reading is `items_show`'s, through `model.ItemSource`. The planned gate-from-cache
spec can call `edges_of` once over a repo's whole open set each tick and take every item's
subgraph from it.

### 3. Take: will the gate take this node

`take` is `model.Take`: `answer` (`yes`, `no` or `unknown`), `action` (`build`, `review`, `land`
or `none`), `when` (the time it changes on its own, or null) and `because`, a list of
`model.Because`, each `clause`, `on` (an item's ref or null), `reason`, `clears` and `who` (a
`model.Holder`). `unknown` reads as no: the gate takes nothing whose take is unknown. `because`
is empty for `yes` and holds at least one entry otherwise.

Amended by #4046 (section 9): `start.take` stays as this section gives it, and `claim N --build`
reads it as before (D-217), but no node of `items show`'s answer carries it: the answer shows a
node's `ready` and `conditions`, read off its take, and whether and when the gate takes an item is
`shipmill status`'s and the gate's listing's.

`take` is a rule, not a walk. It is computed by `start.take` alone, for an issue, a pull request
and a goal, from the node's derived reading, its start record, its stored verdict, the gate's
hands, the open blocking edges out of it and the states of the nodes its clauses name. No other
module builds a `model.Take` or a `model.Because` (S-161-16's rule, widened). `start.take` takes
everything it reads as arguments: `item_graph` calls it through `take_of` and never imports it.

**`start.Held` gains `on`**, the item a clause's hold is on (an `ItemRef`, or None for `wip`,
`questions` and `claim`), set by each clause from the hold it read, so `start.take` never parses a
reason. For a `blocker` hold on an issue whose pull request is a stack base
(`start.stack_bases`), `on` is that pull request, the `stack` edge's `dst`. The `hold` clause gives one `Held` per open `shipmill-hold` issue, in number order, where
D-207's gives one naming them all.

**`who`:** for an entry whose `on` is an item of the node's own repo, the holder of that item's
node; `elsewhere` for another repo's item, as `start.holder_of` compares them; `nobody` for an
`unread` entry, whose item has no holder; otherwise the `start.Held` holder read as a `model.Holder`
(`maintainer`, `agent`, `nobody`).

Amended by #4046 (section 9): "the holder of that item's node" is that node's holder as section
9 works it out from its conditions, not its placement by `model.chain`; `items show` passes those
holders to `start.take`.

**An issue**, the first row that matches, in this order:

| Case | answer | action | because |
|---|---|---|---|
| closed | `no` | `none` | one `state` entry: `closed`, `who` `nobody` |
| its start record can't be computed, as when a relation it reads is unread (`triage.holds_facts` raises) | `unknown` | `none` | one `unread` entry per unread relation, `on` it, `reason` its read's why, `who` `nobody` |
| open and no candidate for build work (no start record) | `no` | `none` | one `state` entry: `reads <STATE>`, `who` its own holder; `clears` the item's own clears before `model.chain` places it (its walk reading's reason, else its `Item.note`, else its `Item.why`), except that a state note listing linked pull requests (`#P:open`, `#P:merged(part)`) is never a `clears` (#3119): when the note is such a list, for IN_PROGRESS or AGENT_DRAFT it is `<P> merging`, `<P>` the open pull request's full ref, with `on` that pull request, and for another state the item's `Item.why` |
| a candidate the last tick handed and whose hand is HANDED or RUNNING | `no` | `build` | one `hand` entry, `who` `agent`, `clears` the session's end; `when` the hand's retry |
| a candidate that `start.holds` holds | `no` | `build` | one entry per `start.Held`, in its order: its clause, `on`, reason and clears, and `who` as above |
| a candidate that `start.holds` holds by nothing | `yes` | `build` | empty |

The `claim` clause holds nothing here, as in spec 161: a claim is the gate's own lease.

**A pull request**, the first row that matches, in this order, from its stored verdict (spec 159)
with the land window applied (`items_show.applied`):

| Case | answer | action | because |
|---|---|---|---|
| merged or closed | `no` | `none` | one `state` entry |
| labelled `needs-decision` (an open question) | `no` | `none` | one `question` entry, `who` `maintainer` |
| an open blocking edge out of it (a `shipmill wait` hold, which reads WAITS_ON, D-159) | `no` | `none` | one `blocker` entry per such edge, `on` its `dst`, `clears` `<dst> closing`, `who` as above |
| no stored verdict at its head | `unknown` | `review` | one `verdict` entry: `not judged at <sha7>`, `clears` the gate's run of `pr_gate.py` at that head, `who` `agent` |
| the verdict or its key couldn't be read, or a part of its key isn't in hand | `unknown` | `review` | one `verdict` entry with why |
| `READY` | `yes` | `land` | empty |
| `QUEUED` (held by the land window) | `no` | `land` | one `window` entry per `queued:` line, `who` `nobody`; `when` the window's next opening (`land_window.at(...).opens`) |
| `PENDING` | `no` | `land` | one `ci` entry, `who` `nobody` |
| any other word (`UNREVIEWED`, `FAILED`, `BLOCKED`, `DRAFT`, `NEEDS_DECISION`, `MAINTAINER_ONLY`, `REFUSED`) with a refusal whose `next` is `maintainer` | `no` | `none` | one entry per stored refusal: `clause` its code, `reason` its message, `clears` its fix, `who` `maintainer` for `next` `maintainer` and `agent` for `gate` or `you` |
| any other word, every refusal's `next` `gate` or `you` | `yes` | `review` | empty: a gate session reviews, fixes or rebases it |

The root pull request's verdict key is read as spec 161 reads it. Another pull request node's key
is built from what is in hand alone (its row, its threads' rows, the kept listing's base head and
the kept policy commit), and a part not in hand makes its take `unknown`, never a read.

**A goal** is planned by product intake, not taken by the gate: `no`, `none`, one `goal` entry
whose `reason` and `clears` are `model.goal_state`'s `needs` and `who` its holder.
`model.goal_state` reads the goal's open plans and its open members labelled `project` from the
graph's expanded member nodes (its arguments become `model.Node`s where they were
`model.ItemLine`s), as spec 161 section 8 counts them.

**`when`** is the earliest of a question's answer-by, a veto window's close, a hand's retry, the
walk reading's `until` and the land window's next opening; null when none applies.
`items_show.due_of` moves into `start.take` with the land window term added.

**Beyond D-186:** `start.py` decided whether build work starts on an issue. With `start.take` it
also says whether the gate takes a pull request, from the land path's own records: the stored
verdict `pr_gate.py` wrote and the land window. It computes no verdict, and the merge runs
`pr_gate.py` fresh as before (D-194).

### 4. One source for take, needs and clears

`needs`, an edge's `clears` and `take.because` are one fact said three ways, so they can't
disagree:

- a node's `needs` is the `clears` of each entry of its take's `because`, in order; a truncated
  node's is empty
- each `because` entry whose `on` is set names a node of the graph, and exactly one edge between
  the two carries that entry's `clears`: the blocking edge from the node to `on` of the clause's
  type (`blocker` → `waits_on`, or `stack` when `on` is a stack base, and each other blocking
  clause its own type), the `part_of` edge
  from `on` to the node for a parent's open sub-issue, the `closes` edge from `on` to the node
  for an issue in progress, or for an `unread` entry the edge of the relation that was unread
- every edge whose `clears` is set is named that way by a `because` entry, and every other edge's
  `clears` is null

These hold on the whole graph that `item_graph.graph` builds, and a test checks them there;
`model.ItemGraph` doesn't check them when it is built, since a view's graph (spec 163) keeps a
node's take and `needs` whole while it may drop the nodes they name.

So "what does #3114 need" and "what clears its edge to #3113" read the same text, from
`start.take`.

Amended by #4046 (section 9): the fact is said once, as a condition of the node; `needs` and an
edge's `clears` go, and the condition's `on` names the node at the other end of the edge.

### 5. Output: the graph alone, as JSON or text

`items show N` and `items show G-n` print the whole graph, and nothing else, in one of two generic
formats that print any `model.ItemGraph`:

- **JSON:** `present.json_of` of the graph, with the keys section 1 gives and nothing else
- **Text:** `present.graph_text` of the graph: the root's line; the root's take, `answer`,
  `action` and `when` (left out when null) on one line, then one line per `because` entry (its
  clause, `on`, reason, clears and who); then the `waits on` tree (blocking edges forward from
  the root), the `members` tree (`part_of` edges backward, each member's closing pull requests
  under it), the `waited by` tree (blocking edges backward), a `part of` line naming the
  ancestors nearest first, then in `ItemRef` order, a `closed by` line naming the pull requests
  whose `closes` edge ends at the root, and for a pull request root a `closes` line naming the
  issues it closes, and for a goal root a `by` line, its `detail.by`, each left out when the graph
  has none of it; then a `cache` line, `present.plain` of the `cache` printed as spec 161's text
  printed it (S-161-36). Amended in #3177 (D-216): no `cache` line; a closed node's state and holder read
  `closed`, and a pull request's null state is left out. Each tree follows section 2's walk of its family from the
  root, through open expanded nodes only, so a closed or truncated node is kept as an edge's end
  and not passed, except that a goal root's `members` tree passes a closed plan to its open
  `project` members as section 2's members walk does. An edge none of these reaches from the root is in the JSON alone
- **A tree line** is indented two spaces per depth: the edge's type, the node's ref (shown as
  `#N` in the root's repo), its state, its holder and `take=<answer>/<action>` (`take=-` for a
  truncated node), then the edge's `clears` when set, the node's `needs` as `needs=<a; b>` when
  not empty, its `labels` as `[a, b]` when not empty, then `(truncated)`, `(cycle)` or
  `(unread: <why>)` when they apply, then its title. A node that appears twice in one tree prints its line again
  with `(seen)` and nothing under it
- **The root's line** is its ref, kind, state, holder, `take=<answer>/<action>` and title
- Amended by #4046 (section 9): `ready=yes`, `ready=no` or `ready=-` where a line printed
  `take=<answer>/<action>` or `take=-`; a tree line prints no `clears` and no `needs=`; the root's
  take and `because` lines give way to its link, condition, pull request, closed and `serves`
  lines

The rest:

- **Choosing a format:** `--json` prints JSON and `--text` text; with neither, stdout picks as
  spec 161 section 2 says, and both together exit 2. `-v` is dropped: the JSON is the whole
  answer. `items show` takes no `--view`; spec 163 adds it, a view being a pure function from the
  graph to a graph that these two formats then print
- **Pure:** `present.graph_text` reads the graph alone, no GitHub, cache or clock (S-161-16), and
  knows no view, so a test builds a graph by hand and checks the text
- **Refines D-201 for the graph:** D-201's renderer knows no field. The text renderer knows the
  graph's shape (its nodes, edges and take), which is what a tree of it needs. `present.json_of`
  stays generic, and the other read commands keep D-201 as it is (D-213). `present.plain` gains
  one rule: a mapping keyed by a model value that is spelled as text (an `ItemRef`) prints each
  key as that text, so `nodes` prints keyed `owner/name#N`

### 6. What is dropped, with no compatibility period

The graph replaces these, which go with no compatibility period (the maintainer chose no
backward compatibility for v1):

- from `model.ItemAnswer`: `needs` as one text (now each node's list), `due` (now `take.when`),
  `chain`, `root`, `clears`, `conditions`, `children`, `blocks` and `start`; the other fields move
  into `detail`, and the type goes
- `model.GoalAnswer` with its `plans` and `projects` lines, and `items_show.goal_answer`'s
  assembly of them: a goal is the root of a graph whose members are its plans and projects. The
  goal's own reads stay as spec 161 section 8 and D-211 have them, in `items_show.goal_root`,
  which builds the goal's node and `detail`: the direction's tree read and blob SHA match,
  `keep_direction`, `NoGoal` and the measure's refusal, and the `tagged` and `reviewed` reads
- `model.KeptOpen`, `model.ItemLine`, `model.StartAnswer`, `items_show.conditions_of`,
  `items_show.children_of`, `items_show.line_of`, `items_show.start_answer`,
  `items_show.held_items`, `items_show.due_of` (moved into `start.take`), the waiters in
  `items_show.show`, `views.ITEM`, `views.LINE`, `views.GOAL`, `views.View`, `views.VIEWS`,
  `views.fields_of` (`src/shipmill/views.py` goes, spec 163 adds its own), `present.text_of`,
  `present.lines_of`, `present.render`'s View argument and `items show -v`. None survives
- **Every reader** of a field of `items show` switches in the pull request that changes it, by
  section 1's table, so a plugin release never names a field its pinned CLI lacks:
  - `skills/github-issue-triage/SKILL.md` and `references/spec-gate.md`, where a session the gate
    didn't start reads `start.holds` before a build: it starts one only when the root's `take` is
    `yes` and `build`, and otherwise reads its `because` entries for each hold's clause, holder and
    clears
  - `references/comments.md`'s hand-off pair: `step` reads `detail.step`, and its `waits=` items
    show as the `src` of the blocking edges into the root where it said `blocks`
  - `references/comments.md`'s check run that waits and `references/triage-rubric.md`'s
    VERIFY_DUE row, which name a hold's state as `items show` prints its `conditions`: they read
    the `dst` of the root's blocking edges and its direct members over `part_of` (one `part_of` edge into the root), each open or unread, each with its node's state, and the "Still open" lines print them
  - github-pr-triage's `references/landing.md` reads the stored verdict and the walk reading
    (`walk`, `session`, `until`) from `detail`
  - `docs/foundation.md` names `model.Detail.step` where it named `model.ItemAnswer.step`
  - `docs/gate-walk.md`'s row for `shipmill items show N` and `docs/domain-inventory.md`'s section
    on a step name the graph's places (section 1's table) where they named `needs`, `conditions`,
    `start`, `step`, `blocks` and `children`
  - `docs/flow.md`'s lines that read an item's or a goal's state, holder and what moves it, and
    github-ship-watch's description, read the root node's `state`, `holder` and `needs`, and stay
    as they are
- **Spec 161's criteria** whose behaviour this changes are marked in that file by this pull
  request with an `Amended by spec 162 (D-213)` line naming the criterion that replaces each:
  S-161-3, S-161-4, S-161-5, S-161-7, S-161-16, S-161-18, S-161-19, S-161-20, S-161-21,
  S-161-23, S-161-24, S-161-25, S-161-29, S-161-30 and S-161-31. Their tests move onto the new
  criteria in the pull request that changes the behaviour. The criteria D-211 added to spec 161
  (#3116, S-161-32 to S-161-36) name no field this drops and need no mark

### 7. Order and release

The graph is built after the pull request that makes `items show` answer from the cache as it is
(#3116, D-211) lands, since it reads the kept listing that pull request adds. Part 1 adds
the graph beside today's answer and changes no output; part 2 adds the take, switches the output
to the graph and the readers to it, and drops the old answer, in one pull request. Spec 163, the
views, builds after part 2. No part needs a hold of its own.

### 8. The build, in two parts

1. **The graph from the cache:** `model.EdgeType`, `model.Edge`, `model.Node` with its `labels`,
   `model.Detail`, `model.ItemGraph`, and the types `model.Take`, `model.Because`, `model.Answer`
   and `model.Action` (built by `start.take` in part 2; part 1's tests pass a hand-built `take_of`), `src/shipmill/item_graph.py` with `edges_of` and `graph`
   (section 2's walks, depth cap, cycles and order), `present.plain`'s ref-keyed mapping, and the
   open set read always. S-162-1 to S-162-8 and S-162-24
2. **Take per node, and the output switched to the graph:** `start.Held.on`, `start.take`
   (section 3), the `clears` of each
   edge and each node's `needs` from it (section 4), #3119's `clears` fixed for the take,
   `items show` printing the graph alone with `present.graph_text` (section 5), the fields and
   types of section 6 deleted, every reader switched, spec 161's amended tests moved, and the
   measurement. S-162-9 to S-162-23

### 9. Amended by #4046: the answer is about the item, and the gate's queue stays in status

Adds: D-268, `ItemCondition`, `Node.ready`, `Node.conditions`, `Node.url`, `Detail.goals`, `Detail.pull`, `Detail.closed`, `PullShown`, `ClosedShown`

The maintainer asked on #4046 that `shipmill items show N` say what state one item is in, and
leave whether the gate takes it, what its last walk did and when it looks again to the gate's
queue, which `shipmill status` and the gate's listing (`shipmill gate <owner/name> --dry-run
--walk`) show, and which #4040 joins to the state given here. This section changes
`src/shipmill/commands/items_show.py`, `src/shipmill/ops/item_answer.py`,
`src/shipmill/domain/items/graph.py`, `src/shipmill/views/items_show.py` and
`src/shipmill/ops/claim.py`, and departs from D-213 and D-214 where they make a node's take, its
`needs`, an edge's `clears` and the root's walk reading part of the answer, and from spec 149's
placement for `items show`'s holder, as D-268 records. The graph, its edges, its walks and its
two formats stay as sections 1, 2 and 5 give them; `start.take` and `start.holds` in
`src/shipmill/domain/gate/start.py` stay as section 3 gives them.

**No gate record.** `items show` builds its graph with an empty gate record (`GateRecord()` of
`src/shipmill/domain/items/walk.py`: no tick, no walk reading, no hand) in place of the gate's
own files that `store.gate_records.gate_record` reads (`tick.json`, `handed.json`), so no field of
the answer comes from the gate's tick, its walk readings or its hands. Each open node's own
holder, `detail.own` for the root, is then the holder its state names (`walk.waiting_holder`), as
for an item the tick didn't walk, and no take `start.take` gives it has a `hand` entry. The same cache rows and clock give the same
answer, byte for byte, whatever the gate's files hold or whether a gate runs on the host.

**Conditions, each said once.** A node of the answer carries no `take` and no `needs`, and an
edge no `clears`. An expanded node carries `ready` and `conditions` instead, read off the
`model.Take` that `start.take` gives it, the one place that computes it (section 3):

- `conditions` is a list of `ItemCondition`, a new type of `src/shipmill/domain/items/graph.py`
  beside `Node` (named apart from `holder.Condition` of `src/shipmill/domain/items/holder.py`,
  the status picture's condition, which this spec leaves as it is), one per entry of the take's
  `because`, in its order,
  each with `missing` (the entry's `clears`), `on` (the entry's `on`, an item's ref or null) and
  `who` (the entry's `who`). The clauses of the gate's queue give none: `hand`, `claim`, `wip`,
  `questions` and `window` say whether and when the gate takes the item, not what the item
  lacks, and `shipmill status` and the gate's listing name them. A closed node has no condition.
  No two conditions of a node are equal
- A condition is a fact, such as `the maintainer's acceptance` or `shipmill/shipmill#3113
  closing`, with no command in it: `start.take` words every `clears` so, and where a row named a
  run (a pull request with no stored verdict, whose clears was the gate's run of `pr_gate.py` at
  its head) it names the fact that run would give (`a merge verdict at <sha7>`). A state entry's
  clears read from a state note that holds a command names the state table's fact for that state
  (spec 127) in its place
- `ready` is true when the node is open, its take's answer is not `unknown`, and it has no
  condition; false otherwise. It takes the place of `take` as a property of the item: an issue
  the gate has handed, one held by `[agents] wip` or `questions` alone, and a pull request the
  land window holds alone read `ready` true
- a truncated node has `ready` null and no conditions, as it had `take` null and no `needs`

**Whose move it is, worked out from the conditions (#4045 part 2).** A node's `holder` is never
set beside its conditions: it is the `who` of its first condition in S-094-5's order (`attention`,
`maintainer`, `agent`, `people`, `elsewhere`, `postponed`, `nobody`), and with no condition the
holder its state names (`walk.waiting_holder`: for an issue triage's `held_by` of its state, for a
pull request spec 141 section 1's row table). A closed node's holder is null. So a pull request
whose head isn't judged yet, whose one condition is `a merge verdict at <sha7>` with `who`
`agent`, reads `holder` `agent`, where the chain placed it on `nobody` (#4038, and a pull
request of another repo, on 2027-01-02). The order, not the list order of `because`, picks the condition: `because` follows
the start predicate's clause order (a blocker before a spec hold before a veto), which says in
what order the rules are read, not who can move the item first, and S-094-5's order is the one
`model.chain` already ranks by (`nobody` last, S-149-3), so an item waiting on a blocker nobody
holds and on the maintainer's answer reads `maintainer`, as the chain reads it today.

A condition's `who` for an item of the node's own repo (section 3's rule) is that item's node's
`holder` by this same rule, so a waiter reads its blocker's holder as the chain read it: the
holders are worked out from the ends of the blocking edges inward, and where a blocking edge
carries `cycle` true, its `dst`'s holder for that `who` is the holder its state names. `items
show` no longer calls `model.chain`, and D-268 amends D-245 so that `items show` and the gate's
listing name the same `waits_on` (D-245's one rule stands) but not always the same holder, and
`items show` no chain; the gate's listing and the tick's items keep placing their
records by it (spec 149), and their holder may differ from the answer's where a condition's `who`
ranks above the chain's placement. `start.take` takes these holders as its `holders` argument, so
the take `claim N --build` prints names the same `who`.

**What it is.** Every node carries `url`, the item's page on GitHub
(`https://github.com/<owner>/<name>/issues/<N>` for an issue, `/pull/<N>` for a pull request),
null for a goal; with its ref, `kind`, `title` and `open` it says what the item is.

**The root's own facts.** `detail` carries no `walk`, `reason`, `until`, `session`, `walk_error`
or `tier`, and `detail.facts` no `goal`. It keeps `own`, `step`, `verdict`, `verdict_error`,
`unknown`, `by` and `facts`, and gains three fields, each read from the facts in hand, with no
GitHub read beyond what spec 158, D-211 and D-217 make:

- `goals`: the goals the item serves, as far as a read says, each `G-n` once in this order: those
  its body names (its `item serves=` pair, or the `read serves=` reading bound to a person's body,
  all of them where `item_marks.goal_of` took the first), those its newest trusted triage verdict
  serves (`verdicts.read`, as the merge gate's `gate_plan.verdict_goals` and `shipmill status`
  read them, #3992), and for a pull request those its plan's `Serves:` line names
  (`PullFacts.serves`). It is an empty list when a read names no goal (a verdict of a bug fix),
  and null when no read says: no serves pair or reading, no verdict and no plan line
- `pull`: for a pull request root, `PullShown`: `checks`, its head's check rollup word
  (`SUCCESS`, `FAILURE`, `PENDING`, `ERROR` or `EXPECTED`), null when its head has no checks;
  `conflicts`, true when its merge state is `DIRTY`, null when `UNKNOWN`, false otherwise;
  `draft`; and `review_missing`, whether a review is missing at its head, from the verdict
  `pr_gate.py` stored at its head (spec 159): true when that verdict reads `UNREVIEWED`, false
  when it reads `READY`, null when it reads any other word (`FAILED`, `PENDING`,
  `NEEDS_DECISION` and the rest, which the merge gate returns before it judges the review, so
  they say nothing of it), when none is stored at the head, or when it couldn't be read. Null
  for an issue and a goal
- `closed`: for a closed root, `ClosedShown`: `outcome`, `merged` for a merged pull request,
  `completed` for an issue closed as completed, `declined` for an issue closed as not planned or
  as a duplicate and for a pull request closed unmerged, null when the read gave no close reason;
  `at`, when it closed (its `closed_at`, else its close event's time); and `by`, the pull request
  whose close event closed an issue (`CloseEvent.pull`, as `owner/name#P`), null for a close by
  hand or by a commit and for a pull request. Null while the root is open

`step` stays: it is read from the item's own newest hand-off pair (`step_of`), which is written on
the item, so it is a fact of the item and no gate record.

**The default answer.** `items show N` with no `--view` prints the `item` view, the root and its
direct links in both directions (spec 163 section 1 as amended by #4046); the whole graph is
`--view tree`. `--view take` goes.

**Text.** The root's line is its ref, kind, state, holder, `ready=yes` or `ready=no` and title;
then a `link:` line with its `url`; then one line per condition, `  <missing>; on <ref>; who
<who>` (`on` left out when null); for a pull request root a `pull:` line, `checks=<word|none>
conflicts=<yes|no|unknown> draft=<yes|no> review_missing=<yes|no|unknown>`; for a closed root a
`closed:` line, `<outcome> <at>` and `by <ref>` when set; and a `serves:` line, the goals joined by
`, `, `none` for an empty list and `unknown` for null. A tree line prints `ready=yes`, `ready=no`
or `ready=-` where it printed the take, and no `clears` or `needs=`. The rest of section 5
stands.

**The gate and `claim --build` keep the take.** The gate's walk reads `start.holds` as before
(spec 130, D-186), and `claim N --build` reads the root's take from `start.take` as before
(spec 161 section 10, D-217): `src/shipmill/ops/item_answer.py` returns the root's `model.Take`
beside the graph, computed with the claim, the limits and the live reads `claim` passes today,
and `src/shipmill/ops/claim.py` reads that take rather than a node's. `claim`'s outcome, exit
code and printed take (S-161-37) are unchanged; no field of `items show`'s answer is read by it.

**Every reader switches in the same pull request** (section 6's rule), so no plugin release
names a field or view its pinned CLI lacks:

- `skills/github-ship-watch/references/item-status.md`: the row "Will the gate take it, and if
  not, why" names `shipmill status <owner/name>` and `shipmill gate <owner/name> --dry-run
  --walk`, and a row "Is it ready, and if not, what it lacks" names `items show N`; the `tree`
  view is named as `--view tree`, the whole graph, and `items show N` as the item and its direct
  links
- `skills/github-pr-triage/references/landing.md`: the sentence that names a conflicting pull
  request's hand by `detail.walk`, `detail.session` and `detail.until` names the gate's listing
  (`shipmill gate <owner/name> --dry-run --walk`) and `shipmill status` for the hand and its time
- `skills/github-issue-triage/SKILL.md` and `references/spec-gate.md`, where `claim N --build`
  prints the root's take, stay: that take is `claim`'s own output, not `items show`'s
- `skills/github-issue-triage/references/comments.md`'s hand-off pair still reads `detail.step`
- `docs/gate-walk.md`'s row for `shipmill items show N`, `docs/state-model.md`'s lines that say
  `items show` prints the clause that holds an item, `docs/domain-inventory.md` and
  `docs/foundation.md` name `ready` and `conditions` where they named `take`, `take.because` or
  `needs`, and the gate's listing and `shipmill status` for the clause that holds a hand

**Release.** The build's changelog fragment has a `### Breaking` entry: `take`, `needs`, an
edge's `clears`, `detail.walk`, `detail.reason`, `detail.until`, `detail.session`,
`detail.walk_error`, `detail.tier`, `detail.facts.goal` and `--view take` go with no compatibility
period, as section 6's did.

### 10. Amended by #4047: items show --schema

Adds: `items show --schema`, `ItemsSchema`, `src/shipmill/domain/items/json_schema.py`, `json_schema.meant`, `json_schema.SHARED`, `src/shipmill/ops/item_schema.py`, `item_schema.schema`, `item_schema.REFUSAL`, `item_schema.PULL_ROWS`, `item_schema.UNSHARED`, `views.base.schema_lines`, `tests/test_s162_items_schema.py`

`shipmill items show --schema` prints the JSON Schema of the answer section 9 gives, as `shipmill
status --schema` prints status's (S-009-40, D-263), so a reader learns what each field and each
value means from the command itself. It changes `src/shipmill/commands/items_show.py`,
`src/shipmill/views/items_show.py`, `src/shipmill/views/status.py`, `src/shipmill/views/base.py`
and `src/shipmill/domain/gate/status_schema.py`, adds `src/shipmill/domain/items/json_schema.py` and
`src/shipmill/ops/item_schema.py`, and changes no field or value of `items show`'s answer nor any
byte of `status --schema`'s: status's schema takes from the moved module only what it has today,
and gains no definition.

**The flag.** `items show --schema` prints the schema and reads nothing: it needs no number, opens
no checkout's item cache, reads no config and makes no call to GitHub. `run` returns
`ItemsSchema(NAME, item_schema.schema())`, a new `ops.Result` of
`src/shipmill/commands/items_show.py` beside `ItemsShown`, before it builds a `Sources` or calls
`read`, as `status`'s `run` returns `StatusSchema`. The number becomes optional to the parser
alone: without `--schema` a missing number is refused as today (exit 2, `BAD_ARGUMENTS`), and
`--schema` with a number, `-R`, `--fresh` or `--view` exits 2 with `--schema goes alone: it
describes every form of the answer`. `--json`, `--text` and neither print the same JSON: the
schema is JSON whatever the format, through `views.base.schema_lines`, the function
`views/status.py`'s `described` is today, lifted to `src/shipmill/views/base.py` and used by both
views. The help names it: `--schema describes each field of the JSON`. It is a flag of an existing
command, so D-260's naming rule for commands doesn't change.

**One schema for every form.** The schema is `oneOf` the answer and the refusal. The answer is the
object `items show N --json` and `items show G-n --json` print in each `--view` (spec 163's views
keep the graph's keys), `ok` true and `command` `items show` first; the refusal is `ops.Failure` as
it prints, `ok` false, its `command` and its `refusals`, each `item_schema.REFUSAL`. Every object
that prints a type's fields is closed (`additionalProperties` false) and lists every field as
required, since `present.json_of` prints each field, null or not. A map is no such object:
`nodes`, keyed by each ref's text (S-162-2), is an object whose `propertyNames` is the item ref
definition below and whose `additionalProperties` is `$defs.node`, and it requires no key.

**Refs.** `status --schema`'s `ref` definition, `owner/name#N`, takes a numbered item alone. A ref
of `items show`'s answer (`root`, a key of `nodes`, an edge's `src` and `dst`, a condition's `on`,
the refs of `detail.facts`) may be a goal's, `owner/name G-n` as `ItemRef.__str__` prints it, so
the items schema gives them its own `item_ref` definition: `oneOf` the shared `ref` and a
`goal_ref`, `^[^/\s]+/[^/#\s]+ G-[1-9][0-9]*$`. `closed.by`, always a pull request, takes `ref`
itself.

**Built from the answer's types, by status's code.** The helpers `status --schema` is written
with (`values`, `value_or_null`, `text`, `text_or_null`, `count`, `flag`, `flag_or_null`, `ref`,
`or_null`, `many`, `fields`, `DIALECT` and the `Word` and `Schema` types of
`src/shipmill/domain/gate/status_schema.py`) move to `src/shipmill/domain/items/json_schema.py`, which
`status_schema.py` imports back, so both schemas are written by the same code. The module is in
the `items` area, not at the top of `src/shipmill/domain/`, which holds the base alone (D-226):
its shared definitions take `Holder` and `item_rules.STATES` from `items`, the `gate` area's
`status_schema.py` may import `items` by `AREA_MAY_IMPORT`, and `ops` may import any of domain,
so no row of that table grows. It declares no class, so D-226's one name per area holds.
`src/shipmill/ops/item_schema.py` lives under `ops` because the refusal's `code` and `next` are `ops.refusal.Code` and
`ops.refusal.Next`; it imports the domain types and reads nothing. Every object of the schema
is written beside the type it describes, and a test holds each one's properties, in order, against
that type's fields: `$defs.node` against `Node`, `edge` against `Edge`, `condition` against
`ItemCondition`, `detail` against `Detail`, `pull` against `PullShown`, `closed` against
`ClosedShown`, `goal_facts` against `GoalFacts`, `goal_end` against `GoalEnd`, `item_facts` against the keys
`item_answer.facts_record` gives, `verdict` against the keys `ShownVerdict.record` gives,
`refusal` against `ops.result.Reported`, and the answer and the refusal against `ItemsShown` and
`ops.result.Failure`. So a field added to a type without its description fails that test, as
S-009-40's does for status (D-263: a change of the answer changes the schema in the same pull
request).

**Every field described, every value given its meaning.** Each property has a description. Each
closed set of values is an enum written `oneOf` one `const` per value, each `const` with the
value's own description, by `json_schema.meant(kind, meanings, said)`, which refuses to build when
`meanings` lacks a value of `kind` or names one it lacks. The values come from the types, never a
copy:

- `edge.type`: `EdgeType`'s eight, each saying which way the edge points (`src` waits on `dst` for
  the six blocking types, `src` is part of `dst` for `part_of`, `src`, a pull request, closes `dst`
  for `closes`) and where it comes from (section 1's table)
- `node.kind`: `Kind`'s `issue`, `pull` and `goal`
- `node.holder`, `detail.own` and `condition.who`: `Holder`'s seven in S-094-5's order, each with
  who moves the item (`postponed`: nobody until its postponement's revisit, a line of its own in
  spec 094; `attention`: the gate's own record holds it; `elsewhere`: an item of another repo;
  `people`: an assignee or the reporter)
- `node.state`: the names of `item_rules.STATES` for an issue, each described by its row's `fact`
  (the fact on GitHub that gives it, spec 127); the watch rows `item_rules.pull_row` gives an open
  pull request, each in `item_schema.PULL_ROWS` with its meaning; and `goal_state.GOAL_STATES` for
  a goal, each with its meaning
- `closed.outcome`: `Outcome`'s `merged`, `completed` and `declined`
- `detail.verdict.word`: `verdict.VERDICT_WORDS` and `QUEUED`, each with what the merge gate
  means by it
- `pull.checks`: `Rollup`'s (`src/shipmill/domain/items/item.py`) `SUCCESS`, `FAILURE`,
  `PENDING`, `ERROR` and `EXPECTED`
- a refusal's `code`: `ops.refusal.Code`'s, each described by the rule it names (its `source`),
  and its `next`: `ops.refusal.Next`'s `you`, `maintainer` and `gate`

The free texts stay strings, each described: a node's `title` and `unread`, a condition's
`missing`, `detail.step`, `detail.unknown`'s entries (a marker a newer shipmill wrote, named by
where it stands), `detail.verdict_error` and `detail.by`.

**What null means, field by field.** Every property that can be null says in its description what
null means there, and whether it means "none" (there is nothing to give) or "not read" (no read in
hand says). Where one field's null covers both, its description names the field beside it that
tells them apart; no value of the answer changes for it:

- `node.open`, `node.kind`, `node.title`: null only for a node that wasn't read (`unread` set)
- `node.state`: null for a node that wasn't read (`unread` set), for a closed item (`open` false:
  no state is derived for a closed item; `detail.closed` says how the root ended), and for an open
  pull request no watch row names (none)
- `node.holder`: null for a closed item (`open` false) and a node that wasn't read (`unread` set)
- `node.ready`: null only for a truncated node (`truncated` true: its take isn't worked out)
- `node.url`: null only for a goal
- `detail.own`: null for a goal and a closed root; it is the holder the root's state names, before
  its conditions, where `holder` is the one its conditions give (section 9)
- `detail.goals`: null when no read says, an empty list when a read names no goal (section 9)
- `detail.verdict`: null for an issue and a goal, and for a pull request with no verdict stored at
  its head or one that couldn't be read, `detail.verdict_error` then saying why
- `pull.conflicts`: null while GitHub hasn't worked it out; `pull.checks`: null when the head has
  no checks; `pull.review_missing`: null as section 9 gives it, `detail.verdict` and
  `detail.verdict_error` saying which case it is
- `detail.pull`: null for an issue and a goal; `detail.closed`: null while the root is open;
  `closed.outcome`, `closed.at` and `closed.by`: null as section 9 gives each

**Words both schemas use, defined once.** `json_schema.SHARED` holds the definitions and the
descriptions that mean the same in both schemas, and both take them from it, each with the text
`status --schema` gives it today: the `ref` and `time` definitions; the description of `command`
(`The command that answered`), of whether a pull request conflicts with its base branch
(`conflicts`), of an item's page (`ITEM_URL`) and of a goal's horizon (status's `goal.by`, `items
show`'s `detail.by`). A field that can be null takes the shared text and adds its own null case
after `; `, as status's `work.url` adds `; null for work about none` to `ITEM_URL` today, so the
shared text, not the null case, is what both say alike. It also holds the definitions of a holder (`Holder`'s values and meanings) and of an
issue's state (the state table's names and facts), which `items show` takes; status's answer names
no holder and no issue state today, so its schema doesn't take them and gains no definition. So
`status --schema` prints the same bytes as before.

A field name both schemas use is shared when each of its occurrences in both has a description
that is a text of `json_schema.SHARED`, or that text followed by `; ` and a null case; every other
one is on `item_schema.UNSHARED`, the name with why it
differs. Today the names both use are `ok`, `command`, `ref`, `title`, `url`, `kind`, `state`,
`verdict`, `unread`, `goals`, `next`, `step`, `on`, `at`, `by`, `checks`, `conflicts` and `fix`.
`command` and `conflicts` are shared; the rest are on `UNSHARED`:

- `ok`: true in an answer, false in `items show`'s refusal form, which status's schema lacks, and
  in status's `machinery` whether its problems are empty
- `ref`: status's is a numbered item and each field adds its own null case; a ref of `items show`'s
  facts may be a goal's
- `title`, `url`: status describes each several ways (an item's, a step's, a workflow run's), and
  `url` is also a workflow run's page there
- `kind`: status's `WorkKind` and `ProblemKind`, `items show`'s `Kind`
- `state`: status's `GoalState` words for a goal, `items show`'s issue states, pull request rows
  and `goal_state.GOAL_STATES`
- `verdict`: status's verdict on the whole factory, `items show`'s stored merge verdict
- `unread`: status's list of parts no read covers, `items show`'s why a node wasn't read
- `goals`: status's open goals of the direction, `items show`'s ids of the goals the root serves
- `next`: status's work an agent can take, a refusal's who takes the fix
- `step`: status's step of the maintainer's, `items show`'s hand-off step (spec 017), as spec 009
  says
- `on`: status's `On`, what an item waits on; `items show`'s item a condition is on, and the date a
  goal ended (`GoalEnd.on`)
- `at`: status's merge time, `items show`'s close time
- `by`: `items show`'s `closed.by` is a pull request, though its `detail.by` takes the shared
  horizon
- `checks`: status's `CommitChecks` words, `items show`'s `Rollup`'s
- `fix`: status's command or words that clear a problem, a refusal's command that clears it

Giving `checks`, a goal's `state` or `kind` one vocabulary would change an answer's values, which
this section doesn't do.

**The skills name it.** Where a skill tells a session to read `items show`'s JSON or names a field
of it, the same paragraph names `items show --schema` for what each field means:
`skills/github-pr-triage/references/landing.md` (its stored verdict read through `items show <n>
--json`), `skills/github-ship-watch/references/item-status.md` (its paragraph on `ready`,
`conditions` and `holder`) and `skills/github-issue-triage/references/comments.md` (its hand-off
pair's `detail.step`). `docs/domain-inventory.md` names `src/shipmill/domain/items/json_schema.py` and
`src/shipmill/ops/item_schema.py` beside `status_schema.py`.

**Release.** The build's changelog fragment has an `### Added` entry: `items show --schema` prints
the answer's JSON Schema, with the meaning of each field and value, and reads nothing.

## Acceptance criteria

- S-162-1: `model.EdgeType` has exactly `waits_on`, `stack`, `spec`, `hold`, `revert`, `veto`,
  `part_of` and `closes`, in that order, the first six blocking and the last two not; `model.Edge`
  refuses an edge from an item to itself and a `cycle` that is not a bool
- S-162-2: `model.ItemGraph` refuses a root that is not one of its nodes, an edge whose `src` or
  `dst` is not a node, two edges with the same `src`, `dst` and `type`, nodes not in `ItemRef`
  order, edges not in `EdgeType` order, then `src`, then `dst`, a truncated node with a take and
  an expanded node with none;
  `present.json_of` of it prints `nodes` keyed by each ref's text
  - Amended by #4046 (section 9): in place of the take, it refuses a truncated node whose
    `ready` is not null or that has a condition, and an expanded node whose `ready` is null
- S-162-3: on a fixture repo, `item_graph.edges_of` gives one edge per source row of section 1's
  table, of that row's type and direction: a blocked-by relation, an `item depends=` pair, an App
  `waits-on` comment and a trusted comment hold each `waits_on`, and so does a start record's
  open blocker hold; one whose `pr` is an open branchable pull request `stack` to that pull
  request; an open spec hold, an open revert hold and a holding veto hold each its own type; an
  open `shipmill-hold` issue in the kept listing `hold` from each build candidate; a sub-issue and
  a `goal-plan` plan naming `G-n` each `part_of`, while an unlabelled issue whose body opens
  `plan goal=G-n` and an issue whose relay reads `answer=accept goal=G-n` give none; a closing
  pull request `closes`. A closed spec
  hold, a merged revert hold and a veto hold whose window passed with no veto give no edge
- S-162-4: on a fixture of a parent issue with two open sub-issues, one of them also a blocked-by
  relation of the parent, whose start record holds a `blocker` on each, the graph has a `part_of`
  edge from each sub-issue to the parent and no blocking edge between them in either direction;
  an AST check finds that no module but `src/shipmill/item_graph.py` builds a `model.Edge`
  - Amended by spec 169 (slice 6): that module is `src/shipmill/domain/graph_build.py`, where `item_graph.py` moved
- S-162-5: on a fixture of #3114 waiting on #3113 (a blocked-by relation), both sub-issues of
  #2889 with a sibling #3115, the graph of #3113 has #3114 as its only waited-by node, #2889 as a
  truncated ancestor over `part_of`, and no #3115; the graph of #2889 has #3113, #3114 and #3115
  as expanded members over `part_of` and the `waits_on` edge from #3114 to #3113 among them; the
  graph of a goal has its plans, their projects and each project's sub-issues as expanded
  members, and each member's closing pull requests as truncated nodes; the graph of a goal whose
  only plan is closed has that plan and its open `project` issue as nodes, the project's
  sub-issues as expanded members, and none of the plan's other sub-issues
- S-162-6: on a fixture chain longer than `item_graph.DEPTH`, the node at the cap is `truncated`,
  carries `take` null and has none of its edges followed; an expanded node's take that names an
  item no walk reached brings it as a truncated node and nothing beyond it; a waits walk stops at
  a closed blocker, which shows with `open` false
- S-162-7: on a fixture of two issues that wait on each other, rooted at either one, exactly one
  of the two edges carries `cycle` true; on a fixture where X waits on the root and X and Y wait
  on each other, exactly one edge between X and Y carries `cycle` true; two builds of one graph
  over the same cache rows, kept listing, gate state and clock print the same bytes as JSON
- S-162-8: an item the read path couldn't read is a node with `unread` its why and `open`,
  `state` and `holder` null, and the edges that reach it are kept; `item_graph` imports no module
  that reads GitHub, the cache or the clock (an AST check)
- S-162-9: an AST check finds that no module but `src/shipmill/domain/gate/start.py` builds a `model.Take` or
  a `model.Because`; `start.Held` carries `on`, set by each clause, and the `hold` clause gives
  one `Held` per open `shipmill-hold` issue
- S-162-10: on fixtures of each issue row of section 3's table (closed; an unread relation; open
  with no start record; a handed candidate; a candidate held by a blocker, by a stack base, by a
  spec, by a revert, by a veto window, by `wip`, by `questions` and by two `shipmill-hold`
  issues; a candidate held by nothing), `start.take`
  gives that row's answer, action and `because`; for the #3114 fixture it gives `no`, `build` and
  one `blocker` entry `on` #3113 with `clears` `shipmill/shipmill#3113 closing` and `who` #3113's
  holder
- S-162-11: on fixtures of a pull request merged, labelled `needs-decision`, held by a `shipmill
  wait` hold with a `READY` verdict, with no stored verdict at its head, with an unreadable
  verdict, and with a stored verdict of `READY`, `QUEUED`, `PENDING`, and of each other word of
  `model.VERDICT_WORDS` once with a refusal whose `next` is `maintainer` and once with every
  `next` `gate`, `start.take` gives the first matching row of section 3's pull request table, and
  runs no `pr_gate.py`
- S-162-12: an IN_PROGRESS issue whose state note is `#3107:open` gets one `state` entry `on`
  #3107 with `clears` `shipmill/shipmill#3107 merging`, and a non-candidate whose note is `#3104:merged(part)` gets
  no entry whose `clears` names #3104 (#3119's case in the take; `Placement.clears` stays #3119's)
- S-162-13: dropped in #4046, see S-162-27. Was: on every fixture of S-162-10 and S-162-11 and on the graphs of S-162-5, each node's
  `needs` equals the `clears` of its take's `because` entries in order; each entry with `on` names
  a node joined to it by exactly one edge carrying that `clears`, of section 4's type; and no
  other edge carries a `clears`
- S-162-14: a node's `take.when` is the earliest of its answer-by, veto window close, hand retry,
  walk reading's `until` and land window opening, null with none, on one fixture per source
  - Amended by #4046 (section 9): of the take `start.take` gives, which `claim N --build` reads;
    no node of `items show`'s answer carries it
- S-162-15: a goal's take is `no`, `none` and one `goal` entry with `model.goal_state`'s needs and
  holder, `model.goal_state` reading its open plans and its open `project` members from the
  graph's nodes; on spec 161's S-161-29 fixtures it gives the same state and holder as before
- S-162-16: `items show N --json` and `items show G-n --json` print `present.json_of` of a
  `model.ItemGraph`, whose keys are `root`, `as_of`, `nodes`, `edges`, `detail` and `cache` and
  nothing else, and print no `conditions`, `chain`, `blocks`, `children`, `start`, `plans` or
  `projects` key anywhere; on a warm cache `items show N` reads N's
  drill, the open set of N's repo and the members' rows through `model.ItemSource` and makes no
  `gh` run (a logging runner counts none), and on an empty cache it reads N, its drill, the open
  set and the members' rows once each, in batches
  - Amended in #3177 (D-216): the keys are `root`, `as_of`, `nodes`, `edges` and `detail` and nothing else, no
    `cache`; a cache that opened read-only is said on stderr as
    `shipmill: items show: cache: read-only: <why>` and the answer still prints
  - Amended by spec 169 (S-169-16): the JSON starts with `ok` and `command`, the keys every moved command's result has
  - Amended by #4046 (section 9): no node has a `take` or `needs` key and no edge a `clears`
    key; `detail` has no `walk`, `reason`, `until`, `session`, `walk_error` or `tier` key and has
    `goals`, `pull` and `closed`; `detail.facts` has no `goal` key (S-162-26); the ban on a
    `conditions` key is lifted for a node's own `conditions`, the list of `ItemCondition` section
    9 adds; spec 161's top-level `conditions` field stays gone, and the other keys stay banned
- S-162-17: `items show N` and `items show G-n` print `present.json_of` of the whole graph with
  `--json` and `present.graph_text` of it with `--text`; with neither, stdout picks as S-161-22
  says; `--json` with `--text` exits 2; `-v` is refused as an unknown argument
- S-162-18: `present.graph_text` takes a `model.ItemGraph` and prints the root's line, the root's
  take line and one line per `because` entry, then the `waits on`, `members` and `waited by` trees
  under their headings, a `part of` line, a `closed by` line, for a pull request root a `closes`
  line, for a goal root a `by` line (each left out when empty), and a `cache` line printed as
  spec 161's text printed `cache`; each tree line is indented two spaces per depth and carries the
  edge type, ref, state, holder, `take=<answer>/<action>` or `take=-`, the edge's `clears` when
  set, the node's `needs` and `labels` when not empty, `(truncated)`, `(cycle)`, `(unread: <why>)`
  or `(seen)` when they apply, and the title; on a fixture graph that has all of them it prints
  every part; a goal whose only plan is closed prints that plan and its open project in its
  `members` tree; an issue with one closing pull request and no sub-issue prints its `closed by` line;
  S-161-16's AST check still finds that `present.py` imports no module that reads GitHub, the
  cache or the clock; and a test finds section 4's invariants on every graph of the fixtures
  - Amended in #3177 (D-216): no `cache` line; on a root line and a tree line a closed node's state and holder
    read `closed`, and a pull request's null state is left out (no `none`)
  - Amended by #4046 (section 9): the take line and the `because` lines give way to the lines
    S-162-32 names, and `take=<answer>/<action>` and `take=-` to `ready=yes`, `ready=no` and
    `ready=-`; a tree line carries no edge `clears` and no `needs=`
- S-162-19: on spec 161's fixtures, each row of section 1's table holds: the old field's value
  then is what the graph carries at that row's place now, but for the differences this spec makes
  on purpose, each checked by its own criterion instead (`needs` from the take where the chain
  gave null, S-162-10; `blocks` without the parent, S-162-5; `due` with the land window,
  S-162-14; #3119's `clears`, S-162-12; a condition's `clears` read off its node's take, S-162-13;
  a stack hold's `on` the base's pull request, S-162-10) (`start.holds` against the root's
  `because`, `conditions` against the `dst` of the root's blocking edges and its direct members over `part_of` (one `part_of` edge into the root), each open or unread, `blocks` against the
  blocking edges' `src`, `step` against `detail.step`, a goal's `plans` and `projects` against its
  members and their `project` label, and the rest)
  - Amended by #4046 (section 9): the rows whose place section 9 removes (`needs`, `due`,
    `start.candidate`, `start.holds`, `walk`, `reason`, `until`, `session`, `walk_error`, `tier`)
    are no longer checked against the answer; `start.holds` and `due` are checked against the
    take `start.take` gives, which `claim N --build` reads; `holder` is checked by S-162-35, not
    against `model.chain`'s placement, and the `chain`, `root`, `clears` row no longer holds for
    the answer
- S-162-20: `model.ItemAnswer`, `model.GoalAnswer`, `model.KeptOpen`, `model.ItemLine`,
  `model.StartAnswer`, `views.ITEM`, `views.LINE`, `views.GOAL`, `items_show.conditions_of`,
  `items_show.children_of`, `items_show.line_of`, `items_show.start_answer`,
  `items_show.held_items`, `items_show.due_of`, `items_show.goal_answer`, `views.View`,
  `views.VIEWS`, `views.fields_of`, `present.text_of` and `present.lines_of` are gone from the
  package, `src/shipmill/views.py` with them, `present.render` takes no View, and `items_show.goal_root` keeps the goal's own reads S-161-28 checks
- S-162-21: no file under `skills/` and no line of `docs/flow.md`, `docs/foundation.md`,
  `docs/gate-walk.md` or `docs/domain-inventory.md` reads
  `start.holds`, `conditions`, `children`, `blocks`, `chain`, `plans`, `projects`,
  `model.ItemAnswer` or a top-level `verdict`, `walk`, `session` or `until` of `items show` (in a
  sentence that names `items show`, so a `triage_state` note's `children K/N closed` is none); the
  line that read `start.holds` before a build reads the root's `take`, a check run's "Still open"
  lines and the VERIFY_DUE row read the `dst` of the root's blocking edges and its direct members over `part_of` (one `part_of` edge into the root), each open or unread, a hand-off's step reads `detail.step` and its `waits=` items the blocking edges into the
  root, and the landing reference reads `detail`
  - Amended by #4046 (section 9): the landing reference reads the hand of a conflicting pull
    request from the gate's listing and `shipmill status`, not from `detail` (S-162-33); a file or
    line may name a node's `conditions` (and its `ready`) in `items show`'s answer, as section 9
    adds them, while spec 161's top-level `conditions` field stays unnamed; a check run's "Still
    open" lines and the VERIFY_DUE row still read the blocking edges and direct members
- S-162-22: each criterion section 6 lists in spec 161 carries an `Amended by spec 162 (D-213)`
  line naming the criterion that replaces it, its old text kept, and `shipmill script specs
  coverage` passes
- S-162-23: on shipmill/shipmill, warm, a recorded run shows `items show N --json` for an issue
  that waits on another, for that other, for a project issue with sub-issues, for an open pull
  request and for a goal, each within 5 s and with no `gh` run but a goal's direction tree read
  where S-161-28 or D-211 makes one, and the blocker's blocking edges in from its waiter and none
  from its parent; the numbers and the items are written into Verification
- S-162-24: each node's `labels` is its item's labels as its cache row holds them, sorted, on an
  expanded and a truncated node alike, empty for a goal and an unread node; a goal's graph whose
  plan has two sub-issues, one labelled `project`, carries both as members and `project` in the
  one's `labels` alone
- S-162-25: `items show N --json`, for an open issue and for an open pull request, prints the
  same bytes when the gate's folder holds a `tick.json` that walked N (a HANDED reading with a
  session, a reason and an `until`) and a `handed.json` that handed N within the retry as when it
  holds neither file; `src/shipmill/commands/items_show.py` no longer imports
  `store.gate_records.gate_record`; on that fixture the root's `detail.own` is the holder its
  state names, and its answer names no session, no hand and no retry time
- S-162-26: `items show N --json` and `items show G-n --json`, with each `--view`, print no key
  named `take`, `needs`, `walk`, `walk_error`, `reason`, `until`, `session` or `tier` at any depth
  (a node's title or a condition's text is a value, not a key), no edge with a `clears` key and no
  `detail.facts.goal`; each node has `url`, `ready` and `conditions`, and `detail` has `goals`,
  `pull` and `closed`
- S-162-27: on every fixture of S-162-10 and S-162-11, the root's `conditions` are its take's
  `because` entries, in order, less those whose clause is `hand`, `claim`, `wip`, `questions` or
  `window`, each with `missing` the entry's `clears`, `on` its `on` and `who` its `who`; a closed
  root has none; no two conditions of a node are equal; and on the graphs of S-162-5 and of the
  #3114 fixture each condition's `missing` text occurs once in the answer's `--json`, as that
  condition's value
- S-162-28: on every fixture of S-162-10, S-162-11 and S-162-15, no condition's `missing`
  contains a backtick, `shipmill `, `uvx `, `gh ` or `pr_gate.py`; a pull request with no stored
  verdict at its head has the condition `a merge verdict at <sha7>`, `who` `agent`
- S-162-29: an expanded node's `ready` is true exactly when it is open, its take's answer is not
  `unknown` and it has no condition: an issue a `handed.json` hands with no other hold (the #4014
  case), an issue held by `[agents] wip` alone and a `READY` pull request held by the land window
  alone each read `ready` true with no condition; an issue held by a blocker, a closed issue and
  an issue with an unread relation read false; a truncated node's `ready` is null and its
  `conditions` empty
- S-162-30: for open pull request roots, `detail.pull` gives `checks` as the head's rollup word
  (`SUCCESS`, `FAILURE`, `PENDING`) and null for a head with no checks; `conflicts` true for merge
  state `DIRTY`, false for `CLEAN` and `BLOCKED`, null for `UNKNOWN`; `draft` as the pull request
  is; and `review_missing` true for a stored verdict `UNREVIEWED` at its head, false for a stored
  `READY` at its head, null for a stored `FAILED`, a stored `PENDING` and a stored
  `NEEDS_DECISION` at its head, and null with no verdict stored at its head; `detail.pull` is
  null for an issue and a goal
- S-162-31: `detail.closed` is, for a merged pull request, `outcome` `merged`, `at` its
  `closed_at` and `by` null; for an issue closed as completed by pull request P, `completed`, its
  `closed_at` and `owner/name#P`; for an issue closed as completed by hand, `completed` and `by`
  null; for an issue closed as not planned and for a pull request closed unmerged, `declined` and
  `by` null; and null for an open item; `detail.goals` is `["G-2"]` for an issue whose newest
  trusted verdict serves G-2 and whose body names no goal (the #2088 case), the union in order for
  one whose body pair names G-1 and whose verdict serves G-2, a pull request's `Serves:` goals for
  a pull request, `[]` for an issue whose newest verdict names no goal, and null for an issue
  with no serves pair or reading and no verdict
- S-162-32: `present.graph_text` of an issue root prints its root line with `ready=yes` or
  `ready=no` and no `take=`, a `link:` line with its url, one line per condition and a `serves:`
  line (`unknown` for null goals); of an open pull request root also a `pull:` line with
  `checks=`, `conflicts=`, `draft=` and `review_missing=`; of a closed issue root a `closed:` line with
  its outcome, time and `by #P`; no tree line carries `take=`, `needs=` or an edge's clears
- S-162-33: no file under `skills/` and no line of `docs/flow.md`, `docs/foundation.md`,
  `docs/gate-walk.md`, `docs/state-model.md` or `docs/domain-inventory.md` names `--view take`,
  or in a sentence that names `items show` a `take`, `take.because`, `take.when`, `needs`,
  `detail.walk`, `detail.reason`, `detail.until`, `detail.session`, `detail.walk_error` or
  `detail.tier` of its answer (a sentence naming `claim N --build`'s take is none);
  `skills/github-ship-watch/references/item-status.md` names `shipmill status` and `gate
  <owner/name> --dry-run --walk` for whether the gate takes an item, and
  `skills/github-issue-triage/references/comments.md` still names `detail.step`
- S-162-34: `claim N --build` on the fixtures of S-161-37 gives the same outcome and exit code as
  before this amendment, and the same printed take but for a `because` entry's `who`, which is
  the holder S-162-35's rule gives the item it is on, reading the root's take that
  `src/shipmill/ops/item_answer.py` returns beside the graph, and `Node` has no `take` field;
  the gate's walk hands the same rows on the fixtures of spec 130's tests, `start.holds`
  unchanged
- S-162-35: over a fixture per issue state of the state table (spec 127) and per pull request
  watch row, each open with no condition and again with each kind of condition `start.take`
  gives (blocker, stack, spec, hold, revert, veto, sub-issue, in-progress pull request, unread,
  question, verdict, ci, refusal, goal), and over conditions with two or more `who`s in each
  order, every expanded node's `holder` in `items show N --json` equals the `who` of its first
  condition in the order `attention`, `maintainer`, `agent`, `people`, `elsewhere`, `postponed`,
  `nobody`, and with no condition the holder `walk.waiting_holder` gives its state; a closed
  node's is null; an open pull request with no stored verdict at its head and no other condition
  reads `holder` `agent`; a waiter's blocker condition's `who` equals the blocker node's `holder`,
  on a chain of three and on a cycle of two; `src/shipmill/ops/item_answer.py` calls no
  `model.chain`
- S-162-36: `items show --schema` exits 0 and prints the same JSON with `--json`, with `--text` and
  with neither, equal to `item_schema.schema()`, which `jsonschema.Draft202012Validator.check_schema`
  accepts; run with `--repo` naming no checkout, a `Sources` whose every read raises and a logging
  `gh` runner, it makes no `gh` run and creates no item cache file; `items show` with neither a
  number nor `--schema` exits 2 with `BAD_ARGUMENTS`, and `--schema` with a number, with `-R`, with
  `--fresh` and with `--view` each exits 2 naming `--schema goes alone`; `items show --help` names
  `--schema`
- S-162-37: `items show N --json` validates against `item_schema.schema()` for an open issue in
  each state of `item_rules.STATES` a fixture of the state table gives, an open pull request in
  each row of `item_schema.PULL_ROWS` and in none, a merged pull request, a pull request closed
  unmerged, an issue closed as completed by a pull request and one closed as not planned, a root
  with an unread link and one with a truncated node, each in every `--view`; so does `items show
  G-n --json` for a goal, whose `root` and `nodes` key `owner/name G-n` match `item_ref`, and the
  refusal `items show` prints for an item that can't be read; a hand-built answer missing a
  required field, one with a key no type has, one with a value outside an enum, and one whose
  `nodes` has a key that is no item ref each fail validation, while an answer whose `nodes` holds
  any number of refs passes
- S-162-38: a walk of `item_schema.schema()`, `$ref`s followed, finds a description on every
  property, on every `oneOf` branch that is a `const`, and on every `$defs` entry that is an
  object; no bare `enum` keyword; each property that admits null has a description that contains
  `null`; `json_schema.meant` refuses to build when its meanings lack a value of its kind or name
  one the kind lacks, naming that value; and the descriptions of `node.state`, `node.holder` and
  `node.open` name `unread`, of `node.state` and `node.holder` name `open`, and of
  `detail.verdict` name `detail.verdict_error`
- S-162-39: each object of the schema lists, in order, the fields of the type section 10 pairs it
  with (`Node`, `Edge`, `ItemCondition`, `Detail`, `PullShown`, `ClosedShown`, `GoalFacts`,
  `GoalEnd`, `ops.result.Reported`, `ItemsShown`, `ops.result.Failure`, and the keys of
  `item_answer.facts_record` and `ShownVerdict.record`); the values of `edge.type`, `node.kind`,
  `node.holder`, `closed.outcome`, `pull.checks`, a refusal's `code` and `next`, and
  `detail.verdict.word` are exactly those of `EdgeType`, `Kind`, `Holder`, `Outcome`, `Rollup`,
  `ops.refusal.Code`, `ops.refusal.Next`, and `verdict.VERDICT_WORDS` with `QUEUED`; `node.state`'s
  are exactly the names of `item_rules.STATES`, the rows of `item_schema.PULL_ROWS` and
  `goal_state.GOAL_STATES`, each issue state described by its row's `fact`; and over the
  fixtures of `item_rules.pull_row`'s tests every row it gives is in `item_schema.PULL_ROWS`
- S-162-40: the `ref` and `time` definitions of both schemas, and the holder and issue state
  definitions of `item_schema.schema()`, are the objects `json_schema.SHARED` holds, and
  `status_schema.schema()` has no holder or issue state definition; the set of property names
  that occur in both `status_schema.schema()` and `item_schema.schema()`, at any depth, is exactly
  the names whose every occurrence in both has a description that is a text of
  `json_schema.SHARED` (alone, or followed by `; ` and a null case) together with the names on
  `item_schema.UNSHARED`, each with a reason, and no name is both shared and on `UNSHARED`; on the schemas of this section that
  is `command` and `conflicts` shared, and `ok`, `ref`, `title`, `url`, `kind`, `state`, `verdict`,
  `unread`, `goals`, `next`, `step`, `on`, `at`, `by`, `checks` and `fix` on `UNSHARED`, so a new
  name both schemas use fails the test until it is shared or listed; `status --schema` prints the
  same bytes as before the build, held by a test that compares `status_schema.schema()` with a
  copy of today's schema kept in the test, and S-009-40's tests pass unchanged
- S-162-41: `skills/github-pr-triage/references/landing.md`,
  `skills/github-ship-watch/references/item-status.md` and
  `skills/github-issue-triage/references/comments.md` each name `items show --schema` in the
  paragraph that names `items show`'s JSON or a field of it, and a test finds that every paragraph
  under `skills/` that names `items show` beside `--json`, `detail.`, `ready` or `conditions`
  names `items show --schema` too

## Out of scope

- `model.chain` and the gate's walk reading the graph's edges: `holder` stays spec 149's
  placement, and the walk keeps its own links (S-149-3). The planned gate-from-cache spec builds
  one graph per repo per tick and may move the chain onto it
  - Amended by #4046 (section 9): `items show`'s `holder` is no longer spec 149's placement but
    worked out from each node's conditions; the gate's walk, its listing and the tick's items keep
    `model.chain` and spec 149's placement
- The gate taking or refusing an item by `take`: the walk's tiers decide as before, and `take`
  says what they would decide from the cache's facts. Whether the walk reads `take` is the
  gate-from-cache spec's
- A `claim` in `take`: the gate's own lease, read by its walk (spec 161 section 1)
- Another repo's items beyond the edge that reaches them: an edge to another repo's item keeps
  that item as a node with its own take, and the walks don't follow its repo's reverse edges,
  which need that repo's open set
- A cross-repo product (a home repo and its components) in one graph
- `items list` and any listing command (D-205)
- The views of the graph and `--view`, each a pure function from graph to graph that the two
  formats print: spec 163
- Amended by #4046: whether and when the gate takes an item, its hand, the hand's retry and the
  running session: `shipmill status` and the gate's listing (`shipmill gate <owner/name>
  --dry-run --walk`), which #4040 joins to the state this answer gives; a new read of GitHub for
  the answer's pull request or closed facts: each comes from the facts in hand or the stored
  verdict
- Amended by #4047: a change of any value of `items show`'s answer so that one null never means
  both "none" and "not read" (section 10 documents each null and the field that tells its cases
  apart instead); one vocabulary for the fields on `item_schema.UNSHARED` (`checks`, a goal's
  `state`, `kind`); `Holder.POSTPONED` staying a holder (spec 094); a refusal form in `status
  --schema`; a schema for `claim N --build`'s take or any other command's answer

## Decisions relied on

- D-15
- D-16
- D-62
- D-159
- D-186
- D-194
- D-195
- D-201
- D-203
- D-205
- D-207
- D-211
- D-213
- D-214
- D-216
- D-217
- D-226
- D-245 (as D-268 amends it for `items show`'s holder)
- D-260
- D-263
- D-268
- D-270

## Issues

- shipmill/shipmill#3120: S-162-1, S-162-2, S-162-3, S-162-4, S-162-5, S-162-6, S-162-7, S-162-8, S-162-24
- shipmill/shipmill#3121: S-162-9, S-162-10, S-162-11, S-162-12, S-162-13, S-162-14, S-162-15, S-162-16, S-162-17, S-162-18, S-162-19, S-162-20, S-162-21, S-162-22, S-162-23
- shipmill/shipmill#4046: S-162-25, S-162-26, S-162-27, S-162-28, S-162-29, S-162-30, S-162-31, S-162-32, S-162-33, S-162-34, S-162-35
- shipmill/shipmill#4047: S-162-36, S-162-37, S-162-38, S-162-39, S-162-40, S-162-41

## Verification

- S-162-1, S-162-2, S-162-3, S-162-4, S-162-5, S-162-6, S-162-7, S-162-8 and S-162-24: built in
  #3144 (part 1, #3120), `tests/test_item_graph.py`
- S-162-9, S-162-10, S-162-11, S-162-12, S-162-13, S-162-14 and S-162-15: `tests/test_s162_take.py` (`start.take` per row of section 3's tables,
  `start.Held.on`, #3119's `clears`, `when`, and section 4's invariants on `items_show.answer`'s
  graphs), `tests/test_s161_goal_show.py` and `tests/test_s161_goals.py` (a goal's take)
- S-162-16, S-162-17 and S-162-19: `tests/test_s161_items_show.py`, `tests/test_s161_goal_show.py`
  and `tests/test_s161_as_is.py`, spec 161's fixtures on the graph
- S-162-18 and S-162-20: `tests/test_s162_output.py`
- S-162-21: `tests/test_s161_25_skills_switched.py`, `tests/test_skill_start_prose.py` and
  `tests/test_parent_check_docs.py`
- S-162-22: spec 161's amended criteria carry their `Amended by spec 162 (D-213)` lines, and
  their moved tests name the old criterion with a `# proves:` line, so `specs coverage` passes
- S-162-23: on shipmill/shipmill on 2026-12-19, from a checkout whose item cache had read each
  row once before (the warm-up run), `items show N --json` through a `gh` shim that logs every
  run, each warm:

  | Item | What it is | Time | `gh` runs | Graph |
  |---|---|---|---|---|
  | #3122 | an issue that waits on another (#3121) and on its spec pull request #3138 | 0.79 s | 0 | 5 nodes, 7 edges; take `no`/`build`, needs `#3121 closing` and `#3138 merging` |
  | #3121 | that other | 0.95 s | 0 | 5 nodes, 7 edges; take `yes`/`build`; one blocking edge in, the `waits_on` from #3122, none from its parent #2889 |
  | #2889 | a project issue with sub-issues | 4.92 s | 0 | 45 nodes, 59 edges; take `no`/`build` on its open sub-issues over `part_of` |
  | #3147 | an open pull request | 0.79 s | 0 | take `unknown`/`review`: not judged at its head |
  | G-23 | a goal | 1.46 s | 0 (its warm-up made the direction's tree read, 2 runs) | `GOAL_WRITTEN`, `no open plan` |

  The issue the spec named first, #3114, was unblocked by then (#3113 closed): #3114 read in
  3.57 s and #3113 in 3.95 s, no `gh` run, #3113 with one blocking edge in, from #3114
- S-162-25, S-162-26, S-162-27, S-162-28, S-162-29, S-162-30, S-162-31, S-162-32, S-162-33,
  S-162-34 and S-162-35: built in #4046 (section 9). S-162-25, S-162-26, S-162-29, S-162-30,
  S-162-31, S-162-33, S-162-34 and S-162-35: `tests/test_s162_item_answer.py` (`items show N --json` byte for byte with
  and without a `tick.json` walking N HANDED and a `handed.json` handing it, for #4 and the pull
  request #9; no key of the gate's queue at any depth in each `--view` of an issue, a pull request
  and a goal; `ready` on the #4014 case, `wip` alone and a held `READY`; `detail.pull`,
  `detail.closed` and `detail.goals` on each case the criteria name; no skill or doc naming a field
  or view that went; the holder rule over each `who` in each order, a chain of three, a cycle of two
  and each issue state of the state table). S-162-27 and S-162-28: `tests/test_s162_take.py` on the
  fixtures of S-162-10, S-162-11 and S-162-15, and the answer's JSON saying each condition once.
  S-162-32: `tests/test_s162_output.py`. S-162-34: `tests/test_s161_live_at_write.py`, whose
  S-161-37 fixtures print the same take as before (`who agent` on the hold), and a hand in the
  gate's files still holds `claim --build`. `start.holds`, `start.take` and the gate's walk are
  unchanged: `tests/test_start.py`, `tests/test_s173_start.py` and the take's own tests pass as they
  were. Holds. `start.missing` words a condition's fact from the take's entry, so the take `claim N
  --build` prints keeps its `clears` as before
