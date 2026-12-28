# S-151: One label name, compared case-blind in one place

status: built
serves: G-23

## Problem

shipmill/shipmill#2755, the first step of Part 5 of `docs/domain-inventory.md`, under the
foundation project #2646. GitHub compares a label's name without regard to case: a repo can't
hold both `needs-decision` and `Needs-Decision`, and it keeps the spelling the label was created
with. shipmill compares a label's name two ways (inventory 2.1):

- lowercased first: `status.Pull.maintainer`, `walk.person_item` (`HUMAN_LABEL`, `ROLE_PREFIX`),
  `credit.Filed.labels`, `item_status.who_merges`, `classify`, `gate.py`'s maintainer check,
  `handoff_close.person_labels`, `sandbox_grant`, `revert.py`'s label check, and
  `pr_gate.py`'s park
- as GitHub spells it: `status.Pull.ready`, `item_list.Listed.asked` and `text_waits` (gone in #3637, S-173-34),
  `walk.Pull.asked` and the walk's needs-decision pull requests, `answer.py`, `moves.py`,
  `link.py`, `milestones.py`, `land_window.LandWindow.held`, and in the scripts
  `triage_state.py`'s `needs-decision`, `upstream`, `decided` and `postponed` reads, and
  `setup_state.py`'s check for missing labels

So a repo whose `needs-decision` label was made by hand as `Needs-Decision` before setup reads
`asked` False in the walk: the change check sees no question on that pull request, and the list
read's `asked`, which the questions limit counts (spec 120), misses the item too. `status.read_pulls` reads a pull request labelled
`Role:Maintainer` and `Shipmill-Ready` with `maintainer` True and `ready` False. `setup_state.py`
reports `Needs-Decision` as a missing label, and `gh label create needs-decision` then fails
because the label already exists.

The labels field of an item declaration has four types: `frozenset[str]`, `tuple[str, ...]`,
`tuple[str, ...] | None`, lowercased or not (inventory Part 4). A second type named
`LabelName` exists in `src/shipmill/label_registry.py` for the registry's records alone.

## Behaviour

Adds: `model.LabelName`, `model.Labels`, `LabelName.key`, `LabelName.starts`, `Labels.prefixed`, `Labels.names`; it builds on `src/shipmill/state/`, `src/shipmill/state/triage.py`, `src/shipmill/state/intake.py`, `src/shipmill/state/watch.py`, `src/shipmill/state/upstream.py`, `src/shipmill/state/setup.py` and `src/shipmill/scripts/`, which spec 148's moves add.

### The type

`src/shipmill/model.py` (spec 146) declares the label name and the labels an item carries:

- **`LabelName`**: a label's name as GitHub spells it, in `value`, and `str()` gives that
  spelling. `key` is the one comparison of a label's name in the package: `value.lower()`.
  Two `LabelName`s are equal, and hash the same, when their `key`s are equal, so
  `LabelName("Needs-Decision") == LabelName("needs-decision")`. `starts(prefix)` says whether
  the name is one of a prefix's group, compared by `key`: it starts with the prefix in any case
  and is longer than it (`Role:Maintainer` starts `role:`; `role:` alone doesn't). An empty name
  raises `ValueError`
- **`Labels`**: the labels one item carries, in the order GitHub listed them, each a
  `LabelName`. `name in labels` takes a `str` or a `LabelName` and compares by `key`, so
  `label_registry.NEEDS_DECISION in labels` holds for an item labelled `Needs-Decision`.
  `prefixed(prefix)` gives the labels that start the prefix, in order, and `names` gives the
  spellings as GitHub gave them. An empty `Labels` is falsy

`model` still imports nothing but `shipmill.errors` from the package (S-146-1).

`src/shipmill/label_registry.py`'s own `LabelName` goes: its records take `model.LabelName`, so
the package declares one label name type. The registry's limit of 50 characters with no
surrounding whitespace stays a check of the names its records declare (`Label.__post_init__`),
not of a name read from GitHub. `Registry.by_name`, `Registry.covering` and `Prefix.covers`
compare through `LabelName.key` and `LabelName.starts`. `label_registry` imports `model`, and
`model` never imports `label_registry`.

### The item declarations carry it

Each item declaration that keeps labels holds them as `Labels`, read as GitHub spells them:
`item_list.Listed.labels`, `answer.Item.labels`, `link.OpenIssue.labels`, `credit.Filed.labels`
(no longer lowercased), `pool.Item.labels`, `item_status.PullDetail.labels`,
`item_links.OpenPull.labels`, and in `src/shipmill/github.py` `Issue.labels`, `OpenIssue.labels`
and `Outcome.labels`, with `SpecIssue.labels` and `IssueParent.labels` as `Labels | None` (None:
the labels can't be read, as today).

`github.PullChange.labels` keeps GitHub's spelling as a `tuple[str, ...]` on purpose (S-030-23):
`shipmill gh pr merge` names the label as the pull request carries it. Its readers in
`src/shipmill/cli.py` compare those names through `LabelName`.

### Every reader compares through it

Every comparison of a GitHub label's name in `src/shipmill/` goes through `LabelName` or
`Labels`, so each reading below changes only for a label spelled in another case:

- `src/shipmill/status.py`: `read_pulls` reads `ready` and `maintainer` from one `Labels`
- `src/shipmill/walk.py`: `walk.Pull.asked`, the walk's needs-decision pull requests, the change
  check's `asked`, and `person_item`, from `Labels`; `label_names` gives `Labels`
- `src/shipmill/item_list.py`: `Listed.asked` and `Listed.text_waits`
- `src/shipmill/gate.py`'s maintainer check of a parked pull request,
  `src/shipmill/item_status.py`'s `who_merges`, `src/shipmill/classify.py`'s accepted-opportunity
  and plan reads, `src/shipmill/handoff_close.py`'s `person_labels`,
  `src/shipmill/sandbox_grant.py`'s `kind_of`, `is_grant_label` and `labeler`,
  `src/shipmill/revert.py`'s check for its label, `src/shipmill/credit.py`,
  `src/shipmill/answer.py`, `src/shipmill/moves.py`, `src/shipmill/link.py`,
  `src/shipmill/milestones.py`, `src/shipmill/pool.py`, `src/shipmill/doctor.py`'s label rows,
  `src/shipmill/app_gh.py`'s `--add-label` read, and `src/shipmill/github.py`'s read of who
  added a label
- `src/shipmill/land_window.py`: `LandWindow.held` compares the config's `labels` and
  `bypass_labels` with the pull request's labels by `key`, so a window holding `rollout:high`
  holds a pull request labelled `Rollout:High`
- `src/shipmill/cli.py`: the S-030-23 hold and the label checks of a repo's labels

A label an output prints keeps the spelling it printed before. Labels a GitHub Actions runner
carries (`src/shipmill/deploy_runner.py`, `init.RunsOn`, `setup_state.py`'s `runs-on` reads) are
no item's labels and stay as they are.

### The skill scripts, once each moves

A skill script holds no rule of its own (D-185), so no script gets a copy of the comparison.
Ten scripts compare a GitHub label's name today:
`skills/github-issue-triage/scripts/triage_state.py`,
`skills/github-issue-triage/scripts/chains.py`,
`skills/github-issue-triage/scripts/upstream_state.py`,
`skills/github-pr-triage/scripts/pr_gate.py`, `skills/github-ship-watch/scripts/watch_state.py`,
`skills/github-ship-watch/scripts/fleet.py`, `skills/github-ship-watch/scripts/metrics.py`,
`skills/github-ship-watch/scripts/retro.py`, `skills/product-intake/scripts/intake_state.py` and
`skills/shipmill-setup/scripts/setup_state.py`. This spec's part for each of them is about the
package module that spec 148 moves the script's logic into, and it is built only after that
script's move lands:

- `triage_state.py`, moved to `src/shipmill/state/triage.py` by #2767 (S-148-5)
- `intake_state.py`, moved to `src/shipmill/state/intake.py` by #2768 (S-148-6)
- `watch_state.py`, moved to `src/shipmill/state/watch.py` by #2769 (S-148-7)
- `chains.py`, `upstream_state.py`, `pr_gate.py`, `fleet.py`, `metrics.py`, `retro.py` and
  `setup_state.py`, moved by #2771 (S-148-9) into `src/shipmill/state/upstream.py`,
  `src/shipmill/state/setup.py` and `src/shipmill/scripts/`

A move changes no behaviour (spec 148), so this spec's change to a moved module is a pull request
of its own after the move: the moved module compares each label's name through `model.LabelName`
or `model.Labels`, as the rest of the package does. Then the moved `triage_state.py` reads an
issue labelled `Needs-Decision`, `Upstream`, `Decided` or `Postponed` as it reads the lowercase
label; the moved `pr_gate.py` holds a pull request on an issue labelled `Needs-Decision` and holds
one labelled `Rollout:High` in a window naming `rollout:high`; and the moved `setup_state.py`
counts `Needs-Decision` as the `needs-decision` label it wants, not a missing one.

### The inventory

`docs/domain-inventory.md` 2.1 says the split is closed by this spec and names `model.LabelName`
as the one comparison; Part 4's Labels row names `model.Labels`; Part 5's first step names this
spec.

## Acceptance criteria

- S-151-1: `model.LabelName("Needs-Decision")` equals `model.LabelName("needs-decision")` and
  hashes the same, its `str()` is `Needs-Decision` and its `key` is `needs-decision`;
  `LabelName("Role:Maintainer").starts("role:")` is True and `LabelName("role:").starts("role:")`
  is False; `LabelName("")` raises `ValueError`
- S-151-2: for an item labelled `Needs-Decision` and `Text-Wait`, `"needs-decision" in labels`
  and `model.LabelName("TEXT-WAIT") in labels` are True, `names` is
  `("Needs-Decision", "Text-Wait")`, and `prefixed("role:")` of labels `bug`, `Role:Maintainer`,
  `role:infra` is `Role:Maintainer`, `role:infra` in that order
- S-151-3: `src/shipmill/label_registry.py` declares no `LabelName` and its records hold
  `model.LabelName`; `REGISTRY.by_name("Needs-Decision")` is the `needs-decision` record and
  `REGISTRY.covering("Role:Infra")` the `role:` record; a record whose name is longer than 50
  characters or has surrounding whitespace still raises `ValueError`; `model` imports nothing
  from `label_registry`
- S-151-4: the inventory's 2.1 case: `status.read_pulls` given a `gh pr list` answer whose pull
  request carries `Role:Maintainer` and `Shipmill-Ready` builds a `status.Pull` with
  `maintainer` True and `ready` True, the same as for `role:maintainer` and `shipmill-ready`
- S-151-5: the inventory's 2.1 case: a pull request labelled `Needs-Decision` in the change
  check's read reads `change_check.Pull.asked` True and the change check's `asked` True, and is listed
  with the pull requests that wait on an answer, the same as one labelled `needs-decision`; an
  `item_list.Listed` labelled `Needs-Decision` reads `asked` True (`text_waits` went
  with its label in #3637, S-173-34)
- S-151-6: `item_list.Listed`, `answer.Item`, `link.OpenIssue`, `credit.Filed`, `pool.Item`,
  `item_status.PullDetail`, `item_links.OpenPull`, and `github.Issue`, `github.OpenIssue`,
  `github.Outcome`, `github.SpecIssue` and `github.IssueParent` declare `labels` as
  `model.Labels` (`model.Labels | None` for the last two), and `credit.Filed.labels` of an issue
  labelled `Opportunity` and `Planned` keeps those spellings and holds `opportunity` and
  `planned`
- S-151-7: `github.PullChange.labels` stays a `tuple[str, ...]` in GitHub's spelling, and
  `shipmill gh pr merge` as the App still exits 2 for a pull request labelled `Needs-Decision`
  and runs `gh` for one without it (S-030-23)
- S-151-8: a land window whose `labels` is `["rollout:high"]` holds a pull request labelled
  `Rollout:High` in `land_window.LandWindow.held`, and a `bypass_labels` of `["full-ci"]` frees
  one labelled `Full-CI` there
- S-151-9: no module under `src/shipmill/` but `model.py`, `deploy_runner.py` and `init.py` calls
  `.lower()` or `.casefold()` on a label's name: a test reads each module's syntax tree and finds
  no such call whose receiver, or the iterable of the comprehension it sits in, names `label` (a
  name, attribute, key or call whose text holds `label`, in any case)
- S-151-10: built after the last of #2767, #2768, #2769 and #2771 closes: the S-151-9 syntax tree
  check, run over `src/shipmill/state/` and `src/shipmill/scripts/` too, finds no `.lower()` or
  `.casefold()` on a label's name there, save the `runs-on` reads moved from `setup_state.py`,
  and no file under `skills/*/scripts/` compares a label's name
- S-151-11: built after #2767 and #2771 close: the moved `triage_state.py` reads an issue
  labelled `Needs-Decision`, `Upstream`, `Decided` or `Postponed` with the same state and note as
  the issue labelled in lowercase, and the moved `upstream_state.py` reads a report labelled
  `Needs-Decision` as ASKED or ANSWERED as it reads one labelled `needs-decision`
- S-151-12: built after #2771 closes: the moved `pr_gate.py` holds a pull request naming an issue
  labelled `Needs-Decision` whose question is open, as it holds one naming an issue labelled
  `needs-decision`; its `--park` adds no `role:maintainer` to a pull request labelled
  `Role:Maintainer`; and its land window holds a pull request labelled `Rollout:High` under
  `labels = ["rollout:high"]`
- S-151-13: built after #2771 closes: the moved `setup_state.py`, in a repo whose labels include
  `Needs-Decision`, lists no `needs-decision` among the missing labels and creates none
- S-151-14: `docs/domain-inventory.md` 2.1 names `model.LabelName` and this spec as closing the
  split, and Part 4's Labels row names `model.Labels`

## Out of scope

- Moving the scripts' logic into the package: spec 148 (#2645) and its slices #2767, #2768,
  #2769 and #2771. Until a script's move lands, that script keeps comparing as it does today: the
  live misreadings in `triage_state.py` (`Needs-Decision`, `Upstream`, `Decided`, `Postponed`),
  `upstream_state.py`, `pr_gate.py` and `setup_state.py` (a `Needs-Decision` label read as
  missing) are fixed only by S-151-11 to S-151-13, after those moves. No script gets a copy of
  the comparison in the meantime (D-185)
- The holder of a goal and a project head (inventory 2.3's second case): #2756
- One item reference (inventory 2.2, 2.6): #2757
- The rest of Part 5 (hand, wait, watch row, state name, session, pull request): later specs
  under #2646
- A GitHub Actions runner's labels (`src/shipmill/deploy_runner.py`, `init.RunsOn`,
  `setup_state.py`'s `runs-on` reads): no item's labels, compared as today
- The label constants in `src/shipmill/label_registry.py` stay `str`: a write names a label as
  the registry spells it, and only a comparison changes
- What a label's spelling means to GitHub's search (`gh issue list --label`, a `labels:` filter
  of a query): GitHub matches those case-blind already

## Decisions relied on

- D-5
- D-153
- D-154
- D-185: a script holds no rule, so the scripts' part of this spec waits on spec 148's moves
  and no script copies the comparison

## Issues

The build issues, filled in once they are filed: one `- owner/repo#N: S-NNN-1, S-NNN-2` per
line, naming the criteria that issue delivers. Each criterion belongs to exactly one.

- shipmill/shipmill#2830: S-151-1, S-151-2, S-151-3, S-151-4, S-151-5, S-151-6, S-151-7, S-151-8, S-151-9, S-151-14
- shipmill/shipmill#2831: S-151-11, S-151-12, S-151-13
- shipmill/shipmill#2832: S-151-10

## Verification

Checked on main at 6ca2a4e3 plus the build's pull request for shipmill/shipmill#2832, by
running the package's own objects in a Python session besides the tests.

- S-151-1: `LabelName("Needs-Decision") == LabelName("needs-decision")` and their hashes were
  equal, `str()` printed `Needs-Decision` and `key` `needs-decision`; `starts("role:")` was True
  for `Role:Maintainer` and False for `role:`; `test_s151_1_*` covers the empty name
- S-151-2: `"needs-decision"` and `LabelName("TEXT-WAIT")` were in `Labels.of(["Needs-Decision",
  "Text-Wait"])`, `names` printed both spellings, and `prefixed("role:")` gave `Role:Maintainer`
  then `role:infra`
- S-151-3: `label_registry`'s syntax tree declares no `LabelName` class;
  `REGISTRY.by_name("Needs-Decision")` printed the `needs-decision` record holding a
  `model.LabelName`, and `covering("Role:Infra")` the `role:` record
- S-151-4: `test_s151_4_*` reads `Role:Maintainer` and `Shipmill-Ready` as `maintainer` and
  `ready` True through `status.read_pulls`
- S-151-5: `test_s151_5_*` reads a pull request labelled `Needs-Decision` as asked in the walk and
  the change check, and the list read's `asked` in any case
- S-151-6: `github.SpecIssue.labels`' type hint printed `Labels | None`; `test_s151_6_*` reads
  the twelve declarations' hints and `credit.Filed`'s spellings
- S-151-7: `github.PullChange.labels`' type hint printed `tuple[str, ...]`; `test_s151_7_*` runs
  `shipmill gh pr merge` as the App both ways
- S-151-8: `test_s151_8_*` holds `Rollout:High` and frees `Full-CI` in `LandWindow.held`
- S-151-9: the syntax tree scan of the top-level modules found no call outside `model.py`,
  `deploy_runner.py` and `init.py`
- S-151-10: run over `src/shipmill/state/` and `src/shipmill/scripts/`, the scan found
  `state/intake.py`'s `triage_owns`, `scripts/chains.py`'s `parse_item` and `scripts/metrics.py`'s
  `thread` lowering a label's name; they now compare through `model.Labels` and
  `model.LabelName.key`, and the scan finds only `state/setup.py`'s `shipmill_runners`, the
  `runs-on` read, exempt by its function's name. No file under `skills/*/scripts/` holds the
  word `label` in any case. `intake.triage_owns` read an issue labelled `Role:Infra` or `HUMAN`
  as a person's item and one labelled `bug` as none
- S-151-11: `test_s151_11_*` reads `Needs-Decision`, `Upstream`, `Decided`, `Postponed` and a
  `Role:` label as the lowercase ones in the moved triage and upstream readers
- S-151-12: `test_s151_12_*` holds a pull request on an issue labelled `Needs-Decision`, parks
  none on `Role:Maintainer`, and holds `Rollout:High` in the moved `pr_gate.py`
- S-151-13: `test_s151_13_*` counts `Needs-Decision` as present in the moved `setup_state.py`
  and creates no label
- S-151-14: `docs/domain-inventory.md` 2.1 names `model.LabelName` and spec 151, and Part 4's
  Labels row names `model.Labels`
