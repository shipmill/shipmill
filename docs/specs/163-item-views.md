# S-163: items show views: a pure function from graph to graph per question, chosen by --view

status: built
serves: G-15, G-23

## Problem

Spec 162 has `shipmill items show N` and `items show G-n` answer with one typed graph,
`model.ItemGraph`, and print only that graph, as JSON or as text trees. The maintainer asks four
questions of an item: will the gate take N, which items depend on N, which items block N, and
which items are attached to a project or a goal. Each is a part of the graph, but the whole graph
of a busy item answers all four at once, and a reader that wants one answer walks the graph
itself.

He decided in chat on 2026-12-19 that a view is a pure function from the graph to a graph, that
the output format is a layer of its own that prints whatever graph it is given, and that the
argument keeps the name `--view`. Spec 162 holds the graph and its two formats; this spec holds
the views.

Amended by #4046: the maintainer asked that `items show N` answer about the item alone and leave
whether the gate takes it to `shipmill status` and the gate's listing (spec 162 section 9). The
first question goes from this command, and with it the `take` view; and since the whole graph of a
busy item is what made its answer 51 KB, the default answer is the item and its direct links,
the whole graph asked for with `--view tree`.

## Behaviour

Adds: D-214, `views.GraphView`, `present.view_tree`, `present.view_take`, `present.view_waits`, `present.view_waited_by`, `present.view_members`, `items show --view`

It adds `--view <name>` to `shipmill items show N` and `shipmill items show G-n`
(`src/shipmill/cli.py`) and one function per view to `src/shipmill/present.py`, named
`present.view_<name>` (`view_waited_by` for `waited-by`), declared in `src/shipmill/views.py`,
which spec 162 removed with spec 161's `views.View` and which holds `views.GraphView` alone. It reads nothing spec 162 doesn't read and writes nothing on GitHub.

### 1. Views: one pure function from graph to graph

A view picks the part of the graph that answers one question; a format prints a graph. The two
are separate layers: spec 162's `present.json_of` and `present.graph_text` print any graph and
know no view, and `items show N --view <name>` (and `items show G-n --view <name>`) composes a
view with either.

**A view** is a function of `src/shipmill/present.py` that takes the `model.ItemGraph` and returns
a `model.ItemGraph` of the same shape: the same `root`, `as_of`, `detail` and `cache` (Amended in #3177 (D-216): no
`cache`), and a subset
of the nodes and edges, each node and edge as the whole graph has it (a `cycle` or `truncated` is
kept, not computed again). The result passes `model.ItemGraph`'s own checks (spec 162, S-162-2):
its root is one of its nodes, every edge's ends are nodes, and the order is the whole graph's;
since nodes and edges are kept whole and none repeats, its other refusals hold too. A view prints
nothing, reads nothing and knows no format. `views.GraphView`, a `StrEnum` whose values are the
`--view` names, declares them in this order:

| `--view` | Answers | Keeps |
|---|---|---|
| `tree` (the default) | all four | the whole graph |
| `take` | question 1 | the root and, for each `because` entry of its take whose `on` is set, that node and the edge spec 162 section 4 names for it: for `blocker` the `waits_on` edge, or the `stack` edge when `on` is a stack base; for `spec`, `hold`, `revert` and `veto` the edge type of the same name; the `part_of` edge from a sub-issue, the `closes` edge from an in-progress pull request, or the unread relation's edge; an entry with `on` null keeps nothing |
| `waits` | question 3 | the blocking edges reachable forward from the root, and their nodes |
| `waited-by` | question 2 | the blocking edges reachable backward into the root, and their nodes |
| `members` | question 4 | the `part_of` edges reachable backward into the root (a goal's plans, a plan's projects, an issue's sub-issues), their nodes, and the `closes` edges into the root and into each node at the member end of a kept `part_of` edge, with the pull requests at their other end; a goal's projects are the members whose `labels` hold `project` (spec 162 section 1) |

Amended by #4046 (spec 162 section 9, D-268). Adds: `view_item`, `ItemGraphFilter.ITEM`, `items show --view item`. The views, `ItemGraphFilter`'s values in
`src/shipmill/domain/items/graph_filter.py` (where `views.GraphView` moved and was renamed), are
in this order, with `item` the default and `take` gone (`view_take` and `ItemGraphFilter.TAKE`
with it, and `--view take` refused as any unknown name):

| `--view` | Answers | Keeps |
|---|---|---|
| `item` (the default) | the item and its direct links | the root, every edge of the graph with the root at one end, of any type and in either direction (what it waits on, what waits on it, its parent over `part_of`, its parts over `part_of`, the pull requests that close it, or for a pull request root the issues it closes), and the node at each such edge's other end |
| `tree` | all of them | the whole graph |
| `waits` | what it waits on | as above |
| `waited-by` | what waits on it | as above |
| `members` | what belongs to it | as above |

The `item` view is a view like the others: a pure function from the graph to a graph of the same
shape, holding only nodes and edges equal to the whole graph's, that gives its result again when
applied to it. Its text prints the root's lines (spec 162 section 9), the edges it keeps in the
`waits on`, `members` and `waited by` trees one level deep, and the `part of`, `closed by` and
`closes` lines.

**Reachable** means along spec 162 section 2's walk of that family, as spec 162 section 5's trees
walk it: from the root, through open expanded nodes only, so a closed or truncated node is kept as
an edge's end and not passed (read so, a closed or unread root reaches nothing). A view reaches
only what the graph holds, so it adds no node and no edge, and a view applied to its own result
gives that result again. A view keeps each node's take and `needs` whole, so they may name a node
the view dropped (spec 162 section 4's invariants are the whole graph's), and an edge it keeps
carries its `cycle` as the whole graph has it even when the rest of the cycle is dropped.

Amended by #4046 (spec 162 section 9): a node carries no take and no `needs`; a view keeps each
node's `ready`, `conditions` and `holder` whole instead, so a condition's `on` may name a node the
view dropped, and the graph's `holder` rule (the `who` of the node's first condition) is the whole
graph's, not recomputed on the view's nodes.

- **Pure:** each view reads the graph alone, no GitHub, cache or clock (S-161-16), so a test
  builds a graph by hand and checks the view's graph
- **Refines D-201 for the graph:** D-201's renderer knows no field. The views know the graph's
  shape (its nodes, edges and take), which is the point of a view per question, and
  `views.GraphView` declares which views exist (D-214)

### 2. Composition with the formats

`items show N --view <name>` applies the view, then spec 162's format: `--json` prints
`present.json_of` of the view's graph and `--text` prints `present.graph_text` of it; with
neither, stdout picks as spec 161 section 2 says. A view's JSON has the whole graph's keys, so a
reader parses it with the same schema. The text of a view's graph prints the parts of spec 162
section 5 that the edges it keeps give, and always the root's lines (the root's line, its take
line and one line per `because` entry), a goal root's `by` line and the `cache` line (Amended in #3177 (D-216): no
`cache` line; the `members` view prints `members: none` when the root has no member). The `part
of` line and a pull request root's `closes` line print in `tree` alone, but for a `take` entry
that names such an edge. Amended by #4046: they print in `tree` and in `item`, whose kept edges
hold the root's `part_of` edges out and a pull request root's `closes` edges out, and in no other
view; the `take` view is gone. With no cycle through the root:

- `waits`: the `waits on` tree, the same tree the whole graph prints
- `waited-by`: the `waited by` tree, likewise
- `members`: the `members` tree with each member's closing pull requests under it, and the
  `closed by` line
- `take`: for each edge its `because` entries name, that edge's line in the `waits on` or
  `members` tree, the `closed by` line or the `part of` line (an unread parent relation)

A blocking cycle through the root brings the cycle's edges into the other tree too: the `waits`
view of a root in a cycle also prints a `waited by` tree holding the cycle's edges alone, and the
`waited-by` view a `waits on` tree likewise. A `part_of` cycle can't pass through the root's
members and ancestors at once, since spec 162 marks one of its edges as a cycle and the members
walk stops there. With no `--view` the view is `tree`, so `items show N` prints what spec 162
prints, unchanged.

Amended by #4046: with no `--view` the view is `item`, and `items show N --view tree` prints what
spec 162 prints; the `take` bullet above goes with the view.

### 3. Order and release

This spec lands after spec 162 (#3139), and its build (#3122) after spec 162's part 2 (#3121),
which switches `items show` to the graph and its formats. It changes no field and no reader of
spec 162's output, so it needs no hold and no skill change.

## Acceptance criteria

- S-163-1: `items show N --view` and `items show G-n --view` take `tree`, `take`, `waits`,
  `waited-by` and `members` (`views.GraphView`, in that order), `tree` with no `--view`;
  `--view <name> --json` prints `present.json_of` of that view's graph and `--view <name> --text`
  prints `present.graph_text` of it, for each of the five; with no `--view`, `items show N` prints
  byte for byte what spec 162 prints; an unknown view name exits 2
  - Amended by #4046: the views are `item`, `tree`, `waits`, `waited-by` and `members`
    (`ItemGraphFilter`, in that order), `item` with no `--view`; with no `--view`, `items show N`
    prints byte for byte what `--view item` prints; `--view take` exits 2 as an unknown name
    (S-163-4)
- S-163-2: each of the five views is a function of `src/shipmill/present.py`, `present.view_<name>`, that takes a
  `model.ItemGraph` and returns a `model.ItemGraph`; on hand-built graphs, `tree` returns a graph
  equal to its input, `take` the root and the nodes and edges its `because` entries name,
  `waits` the blocking edges reachable forward and their nodes, `waited-by` the blocking edges
  reachable backward and their nodes, and `members` the `part_of` edges reachable backward, their
  nodes and the `closes` edges into the root and those members; each result keeps the input's
  `root`, `as_of`, `detail` and `cache`, holds only nodes and edges equal to the input's, passes
  spec 162's S-162-2 checks, and gives itself again when the view is applied to it; each view's
  `present.json_of` has the whole graph's top-level keys and each node and edge the whole
  graph's keys; a view writes nothing to stdout or stderr; S-161-16's AST check still finds that
  `present.py` imports no module that reads GitHub, the cache or the clock
  - Amended in #3177 (D-216): each result keeps the input's `root`, `as_of` and `detail`; the graph has no `cache`
  - Amended by #4046: the five views are `item`, `tree`, `waits`, `waited-by` and `members`, and
    `item` returns the root, the edges with the root at one end and their other nodes (S-163-5);
    `view_take` is gone
- S-163-3: on an issue root fixture with no cycle through the root that has every part an issue
  root prints, `present.graph_text` of the `waits` view's graph prints the root's lines, the
  `waits on` tree and the `cache` line alone, the tree equal to the whole graph's; the
  `waited-by` view's the root's lines, the `waited by` tree and the `cache` line alone; the
  `members` view's the root's lines, the `members` tree with each member's closing pull requests
  under it, the `closed by` line and the `cache` line alone; the `take` view's the root's lines,
  each edge its `because` entries name in the `waits on` or `members` tree, the `closed by` line
  or the `part of` line, and the `cache` line; on a pull request root fixture the `closes` line
  prints in `tree` alone; on a goal root fixture each of the five views prints the `by` line and
  the `members` view carries its projects' `project` label; the `members` view of an issue with
  one closing pull request and no sub-issue prints its `closed by` line; on a fixture of X and
  the root waiting on each other, the `waits` and `waited-by` views each print both trees, each
  holding the cycle's two edges, one marked `(cycle)`
  - Amended in #3177 (D-216): no view's text prints a `cache` line, and the `members` view of a root with no
    member prints `members: none` after the root's lines
  - Amended by #4046: the root's lines are spec 162 section 9's (no take line and no `because`
    lines); the `take` view's text is gone, and the `item` view's is S-163-5's; on a pull request
    root fixture the `closes` line prints in `tree` and in `item`, and in no other view
- S-163-4: `items show N` with no `--view`, `--json`, prints `present.json_of` of the `item`
  view's graph, and `--view tree --json` that of the whole graph; `items show N --view take`
  exits 2 naming the views `item`, `tree`, `waits`, `waited-by` and `members`; the `--view` help
  names no `take`
- S-163-5: on the issue root fixture of S-163-3 and on a pull request root fixture,
  `view_item` returns the root, every edge with the root at its `src` or `dst` (a `waits_on` edge
  out and one in, a `part_of` edge to its parent and one from a part, a `closes` edge in; for the
  pull request root its `closes` edge out) and the node at each edge's other end, and no other
  node or edge; its result keeps the input's `root`, `as_of` and `detail`, passes S-162-2's
  checks and gives itself again; `present.graph_text` of it prints the root's lines, each kept
  edge as a one-level tree line under its heading, and the `part of` and `closed by` lines, and
  for the pull request root its `closes` line

## Out of scope

- The graph, its edges, its take, its two formats, and dropping spec 161's answer: spec 162
- Views beyond the five, and a `--depth` flag: the depth cap is spec 162's `item_graph.DEPTH`
- `items list` and any listing command (D-205)

## Decisions relied on

- D-201
- D-205
- D-213
- D-214
- D-268

## Issues

- shipmill/shipmill#3122: S-163-1, S-163-2, S-163-3
- shipmill/shipmill#4046: S-163-4, S-163-5

## Verification

- S-163-1: built in #3122, `tests/test_s163_views.py` runs `items show N` and `items show G-n`
  through `cli.main` with each of the five `--view` names, `--json` and `--text`, and compares
  each with `present.json_of` and `present.graph_text` of that view's graph; no `--view` prints
  what `--view tree` prints byte for byte, and `tress`, `waited_by` and an empty name exit 2;
  `views.GraphView` lists the five in order and `cli.GRAPH_VIEWS` names `present.view_<name>` for
  each; holds
- S-163-2: built in #3122, `tests/test_s163_views.py` applies each view to five hand-built graphs
  (an issue root with every part, a pull request root, a goal root with a closed plan over its
  project, a cycle through the root, and spec 162's sample) and checks the nodes and edges each
  keeps, the same `root`, `as_of`, `detail` and `cache`, `model.ItemGraph`'s checks on the result,
  the view applied again giving the result, the JSON keys of the graph, each node and each edge,
  and nothing written to stdout or stderr; the AST check on `present.py`'s imports passes; holds
- S-163-3: built in #3122, `tests/test_s163_views.py` splits `present.graph_text` of each view's
  graph into its parts on the issue root fixture and compares them with the whole graph's (the
  `waits on`, `waited by` and `members` trees equal to the whole graph's, the `take` view's lines
  each a line of the whole graph's trees), and checks the pull request root's `closes` line in
  `tree` alone, the goal root's `by` line in each view and its project's `[project]` label in
  `members`, the `closed by` line of an issue's `members` view, and both trees with the cycle's
  two edges, one `(cycle)`, in `waits` and `waited-by`; holds. `present.graph_text`'s trees and
  the views share one walk, `present.walked`, and spec 162's tests of the whole graph's text pass
  as they were
- S-163-4 and S-163-5: built in #4046, `tests/test_s163_views.py`: `items show N` with no
  `--view` prints byte for byte what `--view item` prints and `present.json_of` of the `item`
  view's graph, `--view tree` the whole graph's; `--view take` exits 2 naming the five views, and
  the help names no take; `view_item` on the issue root fixture and the pull request root keeps
  the root, each edge with the root at one end and its other node, gives itself again and passes
  S-162-2's checks, and its text prints each kept edge one level deep with the `part of`, `closed
  by` and `closes` lines; S-163-1 to S-163-3 as #4046 amends them pass there too. Holds
