# An item's status

Answer a question about one item, or about who holds what, with the call that answers that
question, each a shipmill command run from the checkout through the pinned uvx form the
skill's description names:

| Question | Call |
|---|---|
| Is it ready, and if not, what it lacks | `items show N` (the item and its direct links, the default) |
| Will the gate take it, and if not, why | `status <owner/name>` and `gate <owner/name> --dry-run --walk` |
| What it waits on | `items show N --view waits` |
| What waits on it | `items show N --view waited-by` |
| What belongs to it, and which pull requests close it or its parts | `items show N --view members` |
| The whole picture | `items show N --view tree` (the whole graph) |
| What is open and who holds each | `gate <owner/name> --dry-run --walk` |
| In what order the gate takes them | `gate <owner/name> --dry-run --walk --view tier` |

`items show N` says what state the item is in: whether it is `ready`, the `conditions` that keep it
there, each with what is `missing`, the item it is `on` and `who` clears it, its `holder`, its
link, and for a pull request its checks, conflicts and review, for a closed item how it ended. It
says nothing of the gate's queue: whether and when the gate takes an item, its hand, the hand's
retry and the running session are `shipmill status`'s and the gate's listing's (spec 162 section 9).

Read `items show N` as it is: it answers from the item cache, which shipmill's own writes keep
current, and that is the read every workflow uses (D-211, D-217). `--fresh` reads everything
the answer uses live, at the cost of reading the repo's list, the item, its links, the open set,
and the holds from GitHub: it is a person's debugging read, for an answer that looks wrong or an
investigation, never a step of a pass. A write that depends on holds reads them live itself
(`claim --build`, `progress --holds`, the merge gate). `--view` cuts the answer's size, not
the reads behind it (spec 163).

The answer is one typed graph (D-201): pick the view that answers the question rather than
picking fields out of `--json`, and never fall back to `gh pr list` by hand, which loses the
holder and the links.
