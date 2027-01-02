# Changelog

All notable changes to shipmill, named release-lanes before 0.3.0. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project follows
[Semantic Versioning](https://semver.org/). shipmill releases itself with its own
bot.

## [Unreleased]

## [0.479.0] - 2027-01-02

### Changed

- Specs 162 and 163 (`shipmill items show`) are amended so the answer is about the item alone: a node's `ready` and its conditions, each said once as a fact, take the place of the gate's `take`, `needs` and an edge's `clears`, and a node's holder is worked out from its conditions, the `who` of the first by precedence, else the holder its state names (#4045); the root's walk, reason, until, session, walk error and tier go, and it gains its link, its goals, a pull request's checks, conflicts, draft and reviewed head, and a closed item's outcome; the default view is the item and its direct links, `--view tree` the whole graph, and `--view take` goes; whether and when the gate takes an item stays in `shipmill status` and the gate's listing; both specs are `approved` again until built (#4046)

## [0.478.1] - 2027-01-02

### Fixed

- Gate: an open issue with the incident label gives a session its `INCIDENT_OPEN` row only when shipmill or a trusted person wrote it and no question waits on it, as `issue_origin.origin` and the question rule read it; an outsider's is the maintainer's, and `status` says an issue with the incident label waits to be read, an unknown author's is nobody's, and one with an open question is the maintainer's until a trusted answer. The change check's one query and the watch's own read of the incidents carry each one's author, association, body and comments for it (#4033)

## [0.478.0] - 2027-01-02

### Changed

- The gate's walk keeps what it has read, picked, met and held in one `WalkState`, and decides whether a subject is taken one way, `Taken` (free, picked, running, handed, idle or claimed), for an item that names subjects and for a landing row alike; what the walk hands and what it reads from GitHub are unchanged (#3824)

### Fixed

- Status: on a host without the App's key, an issue whose author isn't known still shows its question or its hold as the maintainer's, and a Bot with an OWNER, MEMBER or COLLABORATOR association is a trusted person's, not of an unknown author; `state triage`'s help says why it reads such an App's issue UNTRUSTED where `state watch` reads AUTHOR_UNKNOWN (#4032)

## [0.477.0] - 2027-01-02

### Changed

- When the gate takes an item again, `status` (its text and `next`'s `retry_when`), `factory`'s gate line, the gate's log and the gate listing's reasons now print the time as `2026-10-08 02:00Z`, the format `status` already uses for every other time, in place of `2026-10-08 02:00 UTC` (#4032)

## [0.476.0] - 2027-01-02

### Fixed

- `shipmill status`'s notice of the items the gate waits to take again keeps the retry time of a hand with no number, such as a failed release run's, beside a pull request's, names a landing pull request that wasn't the last launch by its number rather than its fingerprint, and an incident the maintainer holds waits on you rather than standing in `next` as the gate's work (#4032)
- `shipmill status`'s `last_landed` no longer lags for hours on a busy gate: it comes from whichever record is newer, the last change check's `precheck.json` flight (its `checked` as `recorded_at`) or the tick's in-flight record, which only a `QUIET` tick writes. It adds no GitHub read and no new record (#4032)
- The gate's log, a `QUIET` line's `handed:` and the `GATE_IDLE` row now take the time an item is taken again from `taken_again`, as `status`'s `next` does. An `UNCHANGED` line no longer says a flat `retried after <time>` for a hand whose session ended ok: it says `retried after <time> if it changed since, else at a time not known here`, since the walk marks such a hand idle at that time instead of handing it out. A `SESSION_DEAD` line says when the item is taken again in the same words. An idle hand whose time to be handed again has passed reads `on the next walk` in its `GATE_IDLE` row and leaves the `QUIET` line, where before it kept naming the past time (#4032)

### Changed

- Spec 009 (`shipmill status`) amends S-009-28 and adds S-009-66 to S-009-69: an open item's state and holder come from the item cache by the same derivation as `shipmill items show`, so what a session did shows before the gate's next walk; a hand given for an item's earlier state gives no retry for its present one; and `unplaced` becomes an object with `total` and `refs`, named in the text, which changes the JSON (#4040)

## [0.475.0] - 2027-01-02

### Changed

- Spec 009 (`shipmill status`) amends S-009-28 and S-009-53: the text gives what the answer doesn't know, the parts it skipped included, in one closing line with one command that reads it, and an item no read names a condition for says whose step it is, or `nobody named`, in place of "a person has to take it up"; the JSON is unchanged, and the spec is `approved` again until they are built (#4037)

### Fixed

- `items show` names the issues a pull request closes in `detail.facts.closes`, read off the graph's `closes` edges from the root, so it no longer says `[]` beside a `closes` edge; an issue's `closes` is empty, the pull requests that close it being the edges into it. Each triage state now names its own condition in `needs` when no note or walk reason says one (a `NEW` issue waits to be triaged, a `TRIAGED` one says no read names what would move it), in place of the shared "its next step" (#4045)

## [0.474.1] - 2027-01-02

### Fixed

- Under `land = "propose"`, a `shipmill-ready` pull request based on another open pull request's branch is no longer given to the maintainer to merge: the watch, `status` and `items show` say it waits on that pull request, whose `frees` counts it, and give it back once it is retargeted to the default branch. A pull request into a branch no open pull request has as its head, such as a release branch, stays the maintainer's, and its `status` step names the branch it merges into (#4035)

## [0.474.0] - 2027-01-02

### Changed

- Status: `next` lists what the gate can take now first, in the gate's order, then what waits for a retry, the earliest first, so items waiting hours for a retry no longer fill the first entries; every `shipmill status` command the answer prints names its repository; a pull request in `next` and `waits on others` is linked as `/pull/N`; `running` says `no gate session (workflow runs not read; ...)` when the runs weren't read; and the text says a step its kind shares once, a wait for a retry that `next` shows once, and a goal's title in short outside `--section goals` (#4036)

### Added

- Status: `next` in `--json` has `now` and `waits_for_retry`, how many of its total can be taken now and how many wait for a retry, which the text's heading says too, and each item of `next` and `waits_on_others` has its `url`, as those of `waits_on_you` have (#4036)

## [0.473.0] - 2027-01-02

### Changed

- The gate's walk builds what it found in one place, `finish`, by field names, for a walk that stopped at its picks and for one that read every tier, so no two of its fields can be swapped by position; what the walk hands and reads is unchanged (#3824)

### Fixed

- S-011-14 as #4028 amended it (a gate waiting out its retry is no problem and has no fix) now has a test that names it (#4028)

## [0.472.0] - 2027-01-01

### Breaking

- `shipmill status --json` says what it didn't read instead of a value that reads as a fact (#4015): an item in `waits_on_others` no longer waits on `nothing` but on `person_takes_up`, or on the next stable release when it was postponed with no condition and the repository releases; a standing measure with no measure to read is `unmeasured`, no longer `held`; and a goal's `open_work` is null when the open items weren't read or the goals of none are known, never a count of 0
- `shipmill status --json` gives each entry of `unread` and `skipped` as an object with its `part`, the `sections` it leaves incomplete, its `count` and the words in `what`, no longer as a string (#4016)
- `shipmill status` and `shipmill factory` no longer call a gate stuck whose work waits (#4028): after an `UNCHANGED` tick the verdict of `status` comes from the rest of its answer, and the gate check of `factory --json` reads `state` `on` and `ok` true, no longer `failing` and false, with no fix

### Changed

- `shipmill status --json` gives a goal's `open_work` the field `unread`, how many open items its count may miss since no read says their goals, and each item of `waits_on_others` the field `frees`, how many items wait behind it (#4015)
- `shipmill status --json` can be used without reading its prose (#4016): each of `machinery`'s problems and notices has a `kind` and its items in `refs`; a step has its item's `url`, and an `answer` step has in `question` the command that prints the question; each item says in `outsider` whether an outsider opened it
- `shipmill status` lists accepts after every other step, so a question is never cut off behind them (#4016)
- `shipmill status --text` prints each item's title, except that of an item an outsider opened, and says nothing twice: one link per step, no split the summary already gives, no folded count, and one line for all config upgrades on offer (#4016)
- Who wrote an issue is one rule, read from its author and its marks alone, and one table names each kind of issue shipmill's own workflows open, with who holds it, its step and who may take it up (D-267, superseding D-30). `status`, `items show` and the gate's walk take the holder and the step from that row. Two states are new: `PROPOSED`, a release or a deploy shipmill proposes, which the maintainer starts or declines and no agent session takes up, and `INCIDENT`, an incident shipmill opened, which an unattended triage leaves to the gate's own incident row (#4027)
- `items show` reads an outsider's issue `UNTRUSTED` where the repository's gate runs unattended, as the gate's walk does, and `status` gives it to the maintainer to read, whichever host asks (#4027)
- A proposal counts as shipmill's own only where shipmill opened it with its label and pair: the watch no longer finds one by its title, and `script fleet queue` lists the deploy proposal the workflow's own token opened (#4027)
- `status --json` leaves `outsider` null for an issue of `github-actions[bot]` while no read says who wrote it (#4027)
- On a host without the key of the GitHub App in `[agents] app_id`, an issue that App may have opened reads `AUTHOR_UNKNOWN` in `items show`, held by nobody, and `status` counts it in `unplaced` and names `issue_authors` in `unread`, since neither can tell it from an outsider's there (#4027)
- `shipmill status --json` says when the gate takes again each item it handed out: `retry_on` in `next` is a time, a change on the item, or unknown, `retry_at` is that time or the one it isn't taken before, and `retry_when` has both in words. An item that waits for a change is no longer given as the gate's to take: its `taken_by` is `nobody`. `last_landed` has `recorded_at`, when the gate wrote the record it comes from, since a later merge may be missing. The text says all of it (#4028)

### Fixed

- `shipmill status` dates a question by the gate's own record when the item cache has no time of it, and `skipped` says how many questions have no date (#4015)
- The gate's command tests no longer leave stand-in `claude -p` sessions running after they end: a `worlds` fixture ends every test `World` and waits for its sessions to exit whatever the test's outcome, and a stand-in session ends by itself after a deadline of its own, 10 minutes by default (#4018)
- A release proposal the release workflow opened no longer reads as an outsider's issue that triage owes a verdict: `status` lists it under what waits on you, with the command that starts the release (#4027)
- `status` gives no approve command for a deploy proposal that an outsider's issue only imitates (#4027)
- With a GitHub App configured, the item cache keeps the opening pair of an issue the workflow's own token opened, so a config upgrade's issue reads alike in the cache and in the live read (#4027)
- Whether the gate is stuck or waits is one rule over the action its last tick recorded, and when it takes an item again is the rule its own walk hands by, so `status`, `factory`, the listing of `gate --dry-run --walk` and the gate agree for the same items whatever the log's line says (#4028)

## [0.471.0] - 2027-01-01

### Added

- A test validates every GraphQL query and mutation shipmill sends against a saved copy of GitHub's public schema, offline and with no token: each query is checked as sent, the ones built at run time from representative arguments, and a scan of the source fails the test by name on a query it doesn't reach, so a query GitHub would refuse no longer passes every test (#4014)

## [0.470.1] - 2027-01-01

### Fixed

- `shipmill status` no longer says the gate takes the work in `next` on a host with no launchd job for the repo's gate: that work reads `taken_by` `nobody` with the reason that no launchd job runs the gate on this host, while work a running session holds stays the session's and a host with no launchd keeps today's answer (#4013)

## [0.470.0] - 2027-01-01

### Changed

- What an issue depends on beyond its relations is one rule whether it is read from the issue's text or its facts: the body's record (`item_marks.depends_named`) and whose waits-on comment records a wait (`item_text.records_wait`) are each decided in one place, and `depends_facts` moves beside `said_depends` in `item_text`, replacing `item_rules`' own copy and its `remark_recorder`. `state triage`, `items show`, the gate's listing and the tick read the same for every issue (#3430)

### Fixed

- A pull request labelled `human` and assigned to the maintainer waits on the maintainer in `items show` and the gate's walk, as `status` already said, since `human` counts as `role:maintainer`; both read the label in any case, so `Role:Maintainer` counts there too (#3946)
- `shipmill status` and `shipmill factory` no longer say the gate has no App where `[agents] identity = "host"` chose to go without one, and under `identity = "none"` they say the gate's sessions stop at their first write and give the same fix as the watch and `state setup` (#3979)

## [0.469.0] - 2027-01-01

### Added

- `shipmill status` says whether the repository is healthy, beside what to do. A step about a pull request has its `checks` and whether it `conflicts`, and a merge says since when it waits; `default_branch` has the checks of the default branch; each step and each piece of work names the goals it `serves`, and a goal's `open_work` counts the open pull requests whose plan names it; `why` says why nobody takes a piece of work; and `skipped` names what an answer from kept records left out, such as the workflow runs. Where a gate keeps its records, the default run still reads nothing more from GitHub, and the schema says that security alerts aren't covered (#3992)

### Fixed

- `shipmill status --section next` lists the review of a goal whose date passed since the last full read of the goals, as the whole answer does, and says so in `unread` when the direction can't be read, instead of `complete` with that work left out (#4005)

## [0.468.0] - 2027-01-01

### Changed

- The pool review reads an item's depends, trusted holds, newest trusted verdict and covered part through typed forms of those rules (`said_depends`, `trusted_said_holds`, `said_verdict`, `part_covered`), which the node rules now delegate to, instead of rebuilding GitHub nodes from its typed items, so `PoolComment.node`, `PoolItem.node` and `PoolItem.depends_node` are gone; the triage text's `triage_verdict` drops the triage marker it no longer read since spec 160. `pool review` and `state triage` print the same output (#3430)

## [0.467.0] - 2027-01-01

### Changed

- D-266 records that plain `shipmill status` works out a goal's state that follows from its date against today: a date goal the kept read recorded as written or planned whose date passed since reads overdue; it refines D-261's clause on the goals (#3993)

### Fixed

- `shipmill status` without `--fresh` reports a goal whose date passed after the last kept read of the goals as `overdue`, and its `next` asks for the goal's review instead of a plan, as `status --fresh` does; an overdue goal has the review alone in `next`, never a plan entry beside it (#3993)

## [0.466.0] - 2027-01-01

### Changed

- `state setup` reads the plugin install a gate session loads, and whether it is older than the latest release, from fields the watch fills on its version row (the install, the project the session loads as, and whether it lags) instead of reading the row's detail text back; what it prints, as text and with `--json`, is unchanged (#3818)

### Fixed

- The credential and host pauses the gates of one host share are read again and written under an exclusive flock, so a pause another gate wrote between a gate's read and its write is no longer overwritten, nor its start or lift journalled twice; the triage read's `snapshot.json` is written through a temporary file of its own per write, so two reads no longer move each other's away (#3871)
- `shipmill status` no longer exits 2 where the gate's hand of an issue or a pull request is idle; it reads the item as one the gate won't take until it changes (#3997)

## [0.465.1] - 2027-01-01

### Fixed

- Merge gate: a pull request a session pushed a commit to owes the independent review whoever opened it, so a Dependabot or person's pull request a session changed reads UNREVIEWED until another session's review record or a trusted person's approval covers its head, and `state watch` and `items show` read it so too, so status doesn't list it to merge; the plan and outside-files checks still hold only an agent's (#3956)

## [0.465.0] - 2027-01-01

### Fixed

- The merge gate and `script base-red` count the newest run of an Actions job's workflow, started by the same event, on the base's head, so an older failed run, such as a dispatched one, no longer keeps the base red after a newer run of the same workflow passed; a newer run whose job was cancelled or skipped leaves the older failure standing, two workflows with a job of the same name stay two checks, and a dispatched run never replaces a push-started run's failure (#3958)
- `shipmill status --schema` describes a goal's `id`, and the answer's `ok` and `command`, too, so every field of the schema carries a description, as S-009-40 asks (#3987)

### Changed

- `script pr-gate` run without `--bot-login` in a repo whose config at the default branch sets `[agents] app_id` takes the App's login from it, so the App's relayed answers count; where that login can't be read it exits 2 naming `--bot-login '<slug>[bot]'` instead of reading on without them (#3960)
- `shipmill pr open`, where D-132's session-trailer rule is on (`[agents] app_id` set and the App available to the session), reads the commits the branch carries over its base, local and pushed, before any write and refuses with COMMIT_WITHOUT_SESSION a commit of fewer than two parents that names no session on a `Shipmill-Session:` line, listing each one and the `git rebase --exec` and `git push` commands that add the trailer, the push's lease pinned to the pushed head's commit as the delivery hook's force-push rule asks (D-36); merge commits, a branch whose commits all name a session, a person's pull request (`--session none`), and a repo or session where the rule is off open as before (#3964)

## [0.464.0] - 2027-01-01

### Changed

- In a headless gate session, the delivery hook now refuses the session's own `git commit` and its own `git switch` or `checkout` to a branch in the gate's checkout, and names a worktree of its own instead (`git worktree add tmp/<name> origin/main`); `switch --detach`, a checkout of a commit, file restores, and every read still pass, so a gate session can no longer leave the checkout on a branch that every later tick refuses (D-264, superseding D-155) (#3955)

### Fixed

- `state watch` no longer reads a pull request's question asked again at a new head as answered by the answer to the older one: like the merge gate, it counts an earlier repeat's answer only at the same head, so it lists the pull request as waiting on a decision rather than under PRS_OPEN (#3959)

### Added

- `script changelog-guard check` reports, with exit 1, a test file the pull request adds or changes whose text names a changelog fragment in the tree, its `README.md` aside, one line naming the test file and the fragment: the stable release folds the fragments into the changelog before its CI runs, so such a test passed every pull request and release candidate and failed only the stable release. A test names a fragment by its path from the repo's root (`<fragments folder>/<name>.md`) or by a path built from parts, the fragment's file name quoted in a file that also quotes the fragments folder's name (`ROOT / "changelog.d" / "<name>.md"`). A test file is one named as a test (`test_x.py`, `x_test.go`, `x_spec.rb`, `x.test.ts`, `x.spec.js`, `XTest.java`) or under `__tests__/`; a fixture that builds its own fragments folder under a temporary path, with a name no real fragment has, passes (#3962)
- `shipmill factory --json` names the folder the gate's launchd job runs in as the gate check's `checkout`, read from the job's own definition (its `--repo`, else its WorkingDirectory), for the states `on`, `off`, `failing` and `stalled`, and null for `missing` or where no launchd job is read; the text line is unchanged (#3966)

### Breaking

- `shipmill status` answers with one object: what runs, what waits on you with the step to take, what waits on others, what comes next, how each open goal stands and what stops the machinery. Each open item is counted once, `--limit` cuts the lists (5 by default) and never the totals, `--section <name>` prints one part with only its own reads, and `--schema` prints the JSON Schema that describes every field. The text is worked out from the same object. The verdict says WORKING only while something runs, READY when an agent has work that nothing runs, and UNKNOWN when nothing was found but a part was never read here; a newer shipmill release is a notice and no verdict. With `mode = "off"` every read says releases are off. The old JSON keys are gone (`reasons`, `working`, `lines`, `rows`, `autonomy`, `checks`, `notes`, `facts`, `age`, `refused`, `saved_edits`, `items`, `release`, `landed`), and the verdict `WAITS ON YOU` is `WAITS_ON_YOU` in JSON (#3967)

## [0.463.0] - 2027-01-01

### Fixed

- A failed job of a dispatched run of the release workflow, its `ci` job included, no longer marks the default branch red in `script base-red`, nor in the merge gate when the config names a lane's or an environment's workflow: a hotfix dispatched from the default branch tests an older line's tree though GitHub records the run on the branch's head, whose own push CI tests its code. A release run started by a push keeps its `ci` job counted against the head (#3957)

### Changed

- `shipmill pr open --repairs <url>` refuses, before pushing or opening anything, a failed run an open pull request of the repo already repairs by its `item repairs=` pair, with ALREADY_REPAIRED naming that pull request, as `revert open` does; the same workflow run counts whether given as its run's, a job's or a check run's URL, and a run a closed pull request repaired opens as before (#3961)
- `spec same-approval` reads as format the move of a criterion the change adds when a rebase moved it together with one the default branch forced to another id, its text the same and one of a kind, so the maintainer isn't asked again about text they approved (D-265) (#3963)

## [0.462.1] - 2026-12-31

### Fixed

- An issue shipmill files or edits with a `## Check` section now reads as having a check: `shipmill gh issue create` and `shipmill gh issue edit --body`/`--body-file` put an `item check=yes` pair first in shipmill's own issue body when its `## Check` heading has none there, moving an item pair that stood under another opening pair (such as `filed`) and adding `check=yes` to one that lacked it. Before, such an issue read UNBLOCKED or NEEDS_PR instead of VERIFY_DUE, and the gate handed it out as build work. A body without the heading, a person's body, a pull request's and a comment's are sent as before (#3262)

## [0.462.0] - 2026-12-31

### Added

- `shipmill status --json` gives a script what it still had to take out of a reason's text or read from GitHub: each of `reasons` has `items`, the numbers of the repo's own items it is about; each of `items` has `asked_at`, when the question it waits on was asked, and `parent`, the open issue it is a sub-issue of with its `repo`, `number` and `title` (null for a parent in another repository); and `landed` is the last landed pull request's `number`, `at` and `title`. Every key there was and the text output stay as they were, and a default run makes no more GitHub calls. The title of a landed pull request shows once a gate on this release has run its change check (#3948)

## [0.461.0] - 2026-12-31

### Changed

- `shipmill status`, `shipmill goals report` and `shipmill product plans` print no `reads as app <app_id>` line on stderr when their reads went as the App, so a normal run's stderr no longer lands above the JSON. `reads as host: <why>` stays as a warning when `[agents] app_id` is set and the reads fell back to your `gh` login (#3947)

### Fixed

- `shipmill status` says in a note that the gate's journal can't be read, and still prints the rest of the report, instead of ending with an INTERNAL refusal (#3950)

## [0.460.0] - 2026-12-31

### Changed

- `shipmill status` says how long each item that waits on your decision has waited (`asked 21 h ago`), from the item cache, and gains a `now` line (the gate's running session and its item, or `nothing running`, and the open pull requests, with how old the gate's tick is, or that the gate has not ticked since its launchd job went stale) and a `last` line (the last landed pull request and how long ago), both from the gate's own records and `not recorded here` where no gate of the repo runs. The `autonomy`, `mode` and `landing` lines move below the work, and the `facts` line moves to the end. The text is reordered, so read `--json` in a script; a default run makes no more GitHub calls than before (#3943)

## [0.459.0] - 2026-12-31

### Added

- `shipmill status --json` gives the summary as fields, so a script needs no regular expression and no `items show` per number: each of `reasons` names its `holder`; `items` lists every open issue and pull request with its `number`, `kind`, `title`, `state`, `holder` and `why`, the reason the gate's walk gives; and `release` has the `version`, `commits_since`, `state` and `problems` of the repo line. An item no kept read has placed yet says so with a null `state`. Every key there was stays as it was, and the default run makes no read more (#3235)

## [0.458.0] - 2026-12-31

### Changed

- The triage text's `replies`, which no code called, is gone, and the cycles read (`cycle_links`, `cycles_facts`) drops the triage marker it no longer read since spec 160; `state triage` prints the same rows (#3430)

## [0.457.1] - 2026-12-31

### Fixed

- `downstream collect` no longer stops at one downstream's read that failed with no answer or a 5xx: it looks at that downstream again on each poll until its timeout, then fails its check naming the error, and still concludes the others; `downstream start` starts the collector for the runs it started even when a later check can't be written, and both exit 2 naming the downstream and the error (#3830)

## [0.457.0] - 2026-12-31

### Changed

- `status`, `factory` and `doctor` read the gate's sessions, the active workflow runs, and shipmill's latest release and plugin installs from fields the watch fills when it makes each row (whose session it is and what it does, a run's link, the latest release, the installs without their folders, the versions they name, and the install a session loads) instead of reading the row's detail text back, and an outdated install's update is always the row's own fix; what every command prints is unchanged (#3818)

### Fixed

- `shipmill gate` now saves a walk's `handed.json` before its `cursor.json`, as D-259 orders it ("read" marked last): a tick killed, or refused by the disk, between the two writes no longer leaves the change marked read and the hand it led to lost; the next walk reads the change again and finds its hand (#3871)

## [0.456.1] - 2026-12-31

### Fixed

- A headless gate session whose `git commit -m` message has a line starting with `#` now learns why Claude Code denied it: the delivery hook's new `commit-message` rule refuses the commit first, naming the line and the fix (rewrap it, or write "issue N"), and the implementer brief and needs-decision's "A denied tool call is a decision" say it is reworded and rerun, never an allowlist question (#3928)

## [0.456.0] - 2026-12-30

### Fixed

- A full `state watch` report, the weekly retro's run among them, keeps its GOALS and PLANS rows in `goals.json` beside the gate's `report.json` where a gate keeps its records. A plain `status` shows them from whichever of the two records is newer, naming its age on the `facts` line as `goals and plans`. Before, these rows read "never read here" on a host where nobody ran `status --fresh`. A `--tier` or `--sweep` read keeps nothing, and a default `status` still starts neither the goals' report nor the chain walk. The stalled chains still come from the last `--fresh`, since no gate tick reads them (#3920)

### Changed

- A self-found issue (spec 165) is accepted with `shipmill decision note <n> --by <login> --accept`, and a `+1` on its body no longer counts. The note can be recorded from a session, the gate reads it as it reads any new comment, instead of on a later sweep, a later note without `--accept` takes it back, and the flag is refused in a session the gate started. In a repository with `[agents] self_found_held_since`, record the acceptance of each open issue you accepted with a `+1`, or it reads held again. No read asks for those reactions any more (#3922)

## [0.455.0] - 2026-12-30

### Added

- `shipmill item done <n> --by <login> [--note TEXT] [--dry-run]` relays a person's done report said in a session onto their handed-off item, as a `done by=<login>` pair the App writes, so the item reads VERIFY_DUE; it counts from the `--bot-login` alone, an outsider's or another Bot's pair counting for nothing, and `--by` names an assignee, the maintainer, or the App itself for steps merged pull requests did. `shipmill gh issue comment` now refuses a comment whose first line starts with `done` on a person's item, naming `item done`, since such a comment of shipmill's own was accepted and never read, leaving the item with its person for good (#3876)

### Changed

- D-261 records that the full report, which reads the goals whole, is `shipmill status --fresh`, and that plain `status` shows the goals, plans and stalled chains as the last full read recorded them, naming their age; it refines D-165's clause on the full report. The shipmill-setup and github-ship-watch skills and `docs/gate-walk.md` now say so, and say which runs write `report.json` (#3919)

### Fixed

- The watch's CHAIN_CYCLE, CHAIN_STALLED, CHAIN_UNREADABLE, UPSTREAM_UNREADABLE and DRIFT rows name the pinned CLI in their fix (`uvx shipmill==<version> script chains show ...`, `state upstream <repo>`, `script trends <repo> --repo-dir .`) instead of `uv run --no-project python <path>` into the checkout or uv cache that ran the watch, so the report `status` keeps prints a command that still works from another checkout or after that one is gone (#3921)

## [0.454.0] - 2026-12-30

### Changed

- `shipmill status` answers from what the gate on this host already keeps (the last full read, the gate's walk, sweep and triage readings, and the item cache) instead of reading everything from GitHub on every run, so it takes seconds rather than minutes on a large repository. Its first line and a new `facts` line, and `facts` and `age` in `--json`, say how old each part is. The goals' report and the stalled chains show as last read. `status --fresh` makes the full live read and keeps it for the next runs; a repository with no gate on this host still reads live, and says so (#3843)

## [0.453.2] - 2026-12-30

### Fixed

- github-issue-triage lists the flagged issues by number and title first, then takes each from its read to its posted verdict before it reads the next, so a verdict no longer lands on the wrong issue; its and github-issue-resolve's issue read asks for `number`, and the implementer brief has the implementer read the issue itself first and stop when it isn't what the brief describes (#3914)

## [0.453.1] - 2026-12-30

### Fixed

- The test of S-177-17 checks that shipmill's own decisions folder holds every entry the single file held, D-1 to D-260, not only D-1 to D-252 (spec 177, #3804)

## [0.453.0] - 2026-12-30

### Changed

- shipmill's own decisions log is the folder `docs/decisions/`, a file for each entry, with `docs/decisions.md` as the page that says how it works. Every entry's text is unchanged (spec 177, #3804)

## [0.452.1] - 2026-12-30

### Fixed

- The merge gate offers `spec adopt` for a spec pull request only where it can write the `item spec_for=` pair: a body opening with another kind's pair or a malformed `item` pair is told to fix that pair or open the spec again with `spec open`, the fix `spec adopt`'s `MARKER_MALFORMED` refusal now names too (#3875)
- A pull request's test selection keeps the tests that check a repository path exists, `tests/test_s176_applies_to.py` and `tests/test_s176_module_names.py`, whenever its diff adds, deletes or renames a file: such a check raises no audit event, so the test map never linked them to the path, and a moved module turned main red unseen (#3904)

## [0.452.0] - 2026-12-30

### Fixed

- `shipmill state watch`: a failed release run whose land already pushed its version tag no longer gets a BOT_FAILED fix that reruns it, which land refuses (`<tag> exists on origin already`); the fix names what is left of the release instead, from the policy's lanes and environments: the GitHub release when the tag has none, the tag's publish (a wait while it may still run, the failed publish run's rerun, or the dispatch started again), the lane's environment deploys, then the after_publish workflows. The tag is the run's when its release commit was made on the run's head commit, never by the order runs started in. A run that failed before its tag reached origin, or whose only failed jobs come after land (read from the run's jobs, for such a run alone), keeps the rerun (#2393)
- `shipmill gh issue close <n> --reason completed` closes a postponed issue found built after all once the App's verified comment (`shipmill marker render verified`) follows its postpone verdict, instead of refusing it so that built work could only close as not planned; a won't fix stays refused, and the postponed refusal names the way out (#3751)
- CI's workflow lint step now also lints the downstream caller `init --downstream` writes, and the operate caller with a runner label, a runner list and a rollback branch, not only with its defaults (#3793)
- After a hotfix of an older series (v1.0.1 cut from v1.0.0 once v1.1.0 shipped), the release plan no longer releases the next version at once as `expedite #N complete` for an expedite item v1.1.0 already shipped, nor waits on a veto window of a pull request v1.1.0 shipped: both measure from the lane's highest version the candidate contains, not its newest tag by date (#3831)
- `doctor` reads the release and operate workflows' calls and grants from their jobs rather than searching their text: a commented-out call to `prepare.yml`, `land.yml` or `operate.yml` no longer passes, and a grant is read from the job at any indent, else from the file's top-level `permissions`, which a job's own `permissions` replace entirely, as GitHub does (#3832)
- A refusal printed as lines on stderr, as `shipmill gh` and other commands print theirs, keeps its `shipmill: <CODE>: <message>` line and now adds `shipmill: fix: <fix>` under it when its message doesn't already hold the fix, `shipmill: next: <next>` when the next step is the maintainer's or a gate's, and one `shipmill: written: <url>` line for each write a failed operation had already made (#3841)
- Two gates of one host writing the same state file, such as the shared credential and host pauses, no longer lose writes to `FileNotFoundError`: each write moves a temporary file of its own into place, and a failed write is a shipmill error naming the file that leaves no temporary file behind (#3871)
- The watch's `BOT_PLAN_FAILED` row names the error `shipmill plan` failed with, then its fix, as `<error>; fix: <fix>`, instead of the `shipmill: fix:` line under the error alone; its `shipmill: next:` and `shipmill: written:` lines no longer stand in for the error either (#3889)

### Changed

- The item rules no code called (`relayed_after`, `relay_refused_to`, `asked_at`, `remarks_answered`, `remarks_wait`) are gone, and the patched triage read's parked due reads typed values, without the raw issue node or its unused marker, so one fewer `domain` function reads a raw node (#3430)
- A pull request that changes a file under `docs/decisions/` can't earn a lower level, as one that changes `docs/decisions.md` can't (#3804)
- A decision a pull request claimed that was renumbered after the maintainer's answer is a change: `script specs same-approval` exits 1 and the merge gate asks again, where both used to carry the answer over to the new number. A reserved number never moves, so only an entry written with `--unreserved` meets this. A spec's criterion id that a rebase renumbered still doesn't ask (spec 177, D-257, #3805)
- `status` and `factory` read the rest of the watch rows they show from fields the watch fills when it makes each row (a failed release run's link, a promotion's proposal issue, an unsplit spec's id, the plugin installs a `PLUGIN_SHADOWING` row counts, and the issues `SPEC_DUE` and `FEEDBACK_DUE` list) instead of reading the row's detail text back; what every command prints is unchanged (#3818)
- `state watch` hands its rows to `status` as rows that carry what each detail says (the pull requests and items a row lists, and a parked pull request's people, merge and waits), so `status` reads those fields instead of reading the detail's words back, and no longer refuses a `PRS_OPEN`, `PRS_PARKED` or `PLAN_OPEN` row whose detail it can't parse; what every command prints is unchanged (#3818)
- shipmill's own commands follow a naming rule, D-260: `<entity> <verb>`, the entity in the singular, with one group for each entity. A test refuses a new group with a plural name and a new command under `script`; the names that were there before it stay (#3834)
- Decisions: D-255 records that a tick GitHub's limit paused skips the worktree prune, which refines D-56 (#3869)
- Decisions: D-234 applies to `src/shipmill/commands/zone_classify.py`, where #3897's rename moved `decide_classify.py`; the rule is unchanged (#3901)

### Breaking

- `adr add` in a repo with no decisions log starts the folder `docs/decisions/`, a file for each entry (`docs/decisions/D-1.md`), with `docs/decisions.md` as its page, where it used to start a single file. An older shipmill sees no decision there, so update the plugin and each pinned version first. A repo whose log is one file keeps it: `add` appends there as before, and every command reads it (spec 177, #3804)
- The commands of `shipmill script specs` are now under `shipmill spec`, beside `open` and `adopt`: `spec new`, `spec check`, `spec find`, `spec criteria`, `spec coverage`, `spec contradictions`, `spec split` and `spec same-approval`. Arguments, output and exit codes are the same, save the command's name in the JSON. `shipmill script specs <verb>` and `shipmill specs <verb>` exit 2, write nothing and name the new command. Change them wherever you call them, such as in a CI workflow, in the same commit that moves its shipmill version (#3825)
- The commands of `shipmill script decisions`, on the log of standing rules (D-n), are now under `shipmill adr`: `adr add`, `adr check` and `adr find`, beside the new `adr split`. Arguments, output and exit codes are the same, save the command's name in the JSON. `shipmill script decisions <verb>` and `shipmill decisions <verb>` exit 2, write nothing and name the new command. Change them wherever you call them, such as in a CI workflow, in the same commit that moves its shipmill version. `shipmill decision`, for a decision on one issue or pull request, stays as it is (#3826)
- `shipmill decide` is now `shipmill zone`: `zone classify`, `zone levels` and `zone record`, which read the decision zones and write nothing. Arguments, output and exit codes are the same, save the command's name in the JSON. `shipmill decide <verb>` exits 2 and names the new command. Change it wherever you call it, in the same commit that moves its shipmill version. `shipmill decision decide` and the `[decisions]` table of `.github/shipmill.toml` stay as they are. `script pr-gate --tool` needs a shipmill on the gate's side of this rename: with an older or a newer one the gate stops with exit 2, and the message names the fix (#3827)

### Added

- The decisions log can be the folder `docs/decisions/`, a file for each entry named by its id, so two pull requests that each add one no longer conflict. Every reader takes either form, `--file` and `--decisions` included, and a single file given there leads to the folder once its entries moved. `adr check` refuses entries in both forms, a file whose name isn't its entry's id, and a file with more than one entry (#3804)
- `adr split` turns a single-file log into the folder, each entry byte for byte. It runs only when you run it. **Before a split lands, update every shipmill that reads the repo**: the plugin, each pinned version, and a gate session already running. An older one reads the log as empty and says nothing: its `decide classify` (now `zone classify`) names no decision, so its merge gate judges pull requests without them. `split` prints this too (#3804)

## [0.451.2] - 2026-12-30

### Fixed

- A gate's tick that GitHub's limit pauses no longer reads GitHub for its worktree prune: a prune that was due runs on the first tick the pause lets through. The 10 minute hold after a refusal that names no reset counts from the refusal, not from the tick's start, which the refused calls' own waits had already put minutes back (#3792)
- A tick paused on its GitHub budget renews its working sessions' claims down to the last 5% of the budget too: the write read the repository's id at a session's reserve, was refused there, and the claim lapsed (#3789)
- Gate: a headless session whose `gate.json` couldn't be saved is no longer lost: the launch is on record before the session starts, and the next tick finds a session whose record wasn't completed by the lock on its log, keeps its worktree and claims, and starts no second one in its place. A launch the disk refuses to record starts nothing and gives back its claims, worktree and hand (#3809)
- `shipmill operate`: a rollback whose run or deployment failed is said once on its incident, with the run's link, and the incident no longer reads as rolled back but waits for a person, who can start it again with `--approve-rollback`, for tag and push environments and for answers that differ. shipmill still starts a rollback by itself only once. Before, the incident said `rolled-back` for good and the approval was refused (#3835)

## [0.451.1] - 2026-12-30

### Fixed

- `shipmill operate`: a rollback always gets its incident, for tag and push environments and for answers that differ. The incident is written before the rollback starts and completed with its result, so a run that dies in between starts no second rollback and opens no second incident. When GitHub refuses the incident, the rollback starts all the same, the run exits 2 naming the refusal, and each later run tries to open the incident until it exists. Before, a rollback that worked could leave no incident and hold no lane (#3814)

## [0.451.0] - 2026-12-29

### Changed

- Decisions: D-254 records the names the merge gate stops at beside those of D-234: a near miss of `[agents]`, of
  `[environments]` or of the `maintainer` role (#3816)

## [0.450.0] - 2026-12-29

### Changed

- A headless gate session may now read the installed shipmill plugin's files (`Read(~/.claude/plugins/cache/shipmill/**)` in `HEADLESS_TOOLS`), with the Read tool or a shell read, and a launch in the gate's checkout under `~/.local/share/shipmill/gates/<owner>/<repo>` adds a read of that one checkout, so a session in its own worktree can run `git -C` on it; neither grant writes anything, and no gate's session reads another gate's checkout (#2221)

### Fixed

- `script specs check` fails on a git conflict marker left in a spec, naming the file and the line, by the rule `script decisions check` has. A marker inside a code block counts too; an example of one is indented (#3794)
- `script test-proof` and the merge gate no longer count the skill's own script `skills/github-pr-triage/scripts/test_proof.py` as a test file. Any other `test_*.py` beside a script still counts (#3795)
- GitHub budget: `gh event listen` is a read, so it no longer holds the bucket's write turn while it listens and a merge beside it no longer waits five minutes; `gh event subscription list` and `view` are reads too, `create` and `delete` stay writes (#3808)
- Gate: a tick that fails after its walk, by a failed read, a full disk or a launch that raised, no longer leaves the change marked as read, so the next tick walks again instead of waiting for another change or the sweep (#3810)
- A trusted person's reply to a `## Check` that waits on them is read: the item reads `UNREAD`, for the agent, as after a hand-off, where it stayed `WITH_PERSON` and no session took it up. An outsider's comment still changes nothing (#3812)
- A server error, a rate limit or an answer that isn't JSON from GitHub while it refreshes a person's expired token no longer deletes their stored login: this write goes as the App, saying so, and the next one tries again. An OAuth error GitHub names, such as `bad_refresh_token`, still deletes it (#3813)
- A damaged item cache, or one another process keeps locked, no longer stops `script pr-gate` and `state triage`: each gives its answer and a note, `item cache: not written: <why>`, that names any item whose old row it couldn't drop (#3815)
- A spec approval whose `until` is before its comment, or more than 168 hours after it, no longer stops the triage read for the whole repository: that spec's build issues read BLOCKED, their note naming the pull request and what is wrong, and every other issue reads as before (#3839)
- A build issue held by an unread comment on its spec's pull request stays held in a patched triage read, where an hour after the last read it could start with nothing settled (#3839)
- `shipmill operate`: a health answer holding a number of more than 4300 digits, or JSON nested too deep to read, no longer ends the run in an internal error. It names no version, like any answer that isn't JSON, so the check goes by its status and time alone (#3840)
- One `shipmill gh` call waits at most 90 seconds in all, its gh helper's waits and a write's wait for its turn included, so it ends before Claude Code's two minutes and says why. It could wait five minutes for a reset, then again in the helper, and be killed with no word. A reset further away exits 75 with its time, a write whose turn doesn't come in time isn't sent and exits 75 saying so, and the call ledger holds these waits, the turn's as `turn`; `shipmill budget spend` of an older version can't read a ledger with such a line (#3842)

## [0.449.0] - 2026-12-29

### Fixed

- `shipmill operate`: when GitHub refuses to start a tag environment's rollback, the incident now opens as failing and names GitHub's error, for failed health checks and for answers that differ; every environment is reported, the run exits 2, and no later run tries the rollback again. Before, no incident opened and the run stopped there on every pass (#3797)
- `shipmill operate`: one environment that can't be read, or that an error stops, no longer ends the pass for the others. It is reported with its error, nothing is promoted from it or to it, the others get their checks, promotions, rollbacks and incidents, and the run still exits 2, now naming the environment. The error is on the report's last lines rather than on stderr, and `--json` gains `failed` (#3798)
- From version 1.0.0 `shipmill status` and the gate's upgrade proposal no longer crash with an internal error when they read the repository's committed workflow files; no 0.x reads them. A committed workflow that isn't UTF-8 is an error that names the file (#3806)
- Merge gate: a person's Request changes now withdraws that person's own earlier approval, so the pull request needs
  a review again. Before, the approval still counted, and only GitHub's branch protection could hold the merge. A
  new approval counts again; a comment, or another person's review, withdraws nothing, and the App's review record
  counts as before (#3807)
- Merge gate: a config on the default branch whose table is named almost `[agents]` or `[environments]` (at most
  two one-letter edits away, whatever the case, such as `[agnets]`) now stops the gate, naming the key and the
  table it was meant to be. Before, the gate dropped the table without a word and with it the questions for the
  zones, or the hold for an open incident. What to do: rename the table; the maintainer merges that fix by hand,
  since the gate reads the config too. Any other unknown table still stops nothing (#3816)
- Roles: a role of `[agents.roles]` named almost `maintainer`, such as `mantainer` or `maintainers`, is now refused
  by every command that reads the table, and stops the merge gate. Before, it loaded as another role, and the gate
  took every admin of the repository for the maintainer. What to do: rename the role to `maintainer`, or give a
  role that is meant to be another one a name more than two letters away. Other role names load as before (#3838)
- Merge gate: `**/` in a Protected areas glob of `REVIEW.md` now matches no folder too, as git reads it, at the
  glob's start and inside it. `**/*.sql` covers `schema.sql` at the repository's root, and `src/**/auth.py` covers
  `src/auth.py`; before, a change to such a file passed without the question. Everything a glob matched it still
  matches. A pull request that changes such a file now asks the maintainer. A glob of `[decisions.paths]` matches
  the same way, so its level now holds for the root's files too: check a `**/` glob there that sets a level below
  its zone's (#3829)
- Gate: emptying `tmp/` before a headless launch keeps a worktree at any depth under it with its files, not only one on the first level; `tmp/reviews/pr-1` was deleted with its uncommitted work (#3836)
- Gate: a change of the machine's time zone no longer makes a running headless session read as ended, which removed its clean worktree and freed its place for a second session; a session an older release recorded is still found after the upgrade (#3837)

### Added

- `script decisions add`, `script specs new`, `product add` and `review add-rule` reserve their number on GitHub, as the ref `refs/shipmill/ids/<prefix>-<n>`, before they write their file, so two branches never take the same one; their result says `reserved`. They now need a GitHub origin and an identity that may write, and exit 2 without them; `--unreserved` counts the number from the checkout alone, as before (#3803)
- `script ids reserve <id>...` reserves numbers already written, such as a fork's (#3803)
- `script ids check [--base <ref>]` exits 1 naming each number a change adds that nobody reserved; add it to your CI, with the whole history checked out (`fetch-depth: 0`) and `--base` where the default branch is not `main` (#3803)

### Changed

- `script decisions check` accepts a gap and ids out of order, and refuses an id that is there twice (#3803)

## [0.448.5] - 2026-12-29

### Fixed

- `land.yml`'s cleanup deletes a release's work branch only while it is at the run's own release commit: `shipmill cleanup` takes it as `--sha` and pushes the delete with a lease. A branch another run replaced meanwhile is left alone, the job's log says so, and the job passes; before, a re-run of an old run's failed jobs deleted the newer run's branch, and that release was skipped until a later run planned it again (#3800)

## [0.448.4] - 2026-12-29

### Fixed

- A git command that hangs no longer stops the gate's tick for good. A stalled HTTP read ends after 300 s under 1 byte/s, `git ls-remote` after 5 min in all, and `git fetch` and `git push` after 60 min, with every process they started; the error names the command. A read ended so runs once more, as after any network failure. A push ended so says it may have landed and is never run again blindly, and `shipmill prepare` reads the work branch on origin before it calls its push rejected (#3799)

## [0.448.3] - 2026-12-29

### Fixed

- The gate no longer stops on every tick when an ended session left a tracked file changed in the gate's own checkout: with no session running, the tick saves the changes under the worktree's git dir (`shipmill-displaced/<UTC stamp>-edits/`), checks the copy, restores the files, says where the copy is and goes on. `shipmill status` and `shipmill factory` name each copy until you delete it. A person's main working tree is never touched, and when the changes can't be saved whole the tick stops as before (#3790)

## [0.448.2] - 2026-12-29

### Fixed

- Spec 158 names the road `issue|pr comment --status` takes now, `ops.progress` through the write frame, in place of the `_status_settled` function that no code has (#3639)

## [0.448.1] - 2026-12-29

### Fixed

- A gate tick paused on its GitHub bucket (a holding `github_limit` pause, the bucket at its tick reserve, or GitHub's outage) still renews its working session's claims when due, their read and write at the write's reserve, then ends `PAUSED` as before, so a claim no longer lapses while its session works and a second holder can't take the item (D-238) (#3666)

## [0.448.0] - 2026-12-29

### Removed

- `shipmill deprecations` and `shipmill script gh-call` are gone, and with them the reader that kept a config loading with a removed key: a command that reads `.github/shipmill.toml` stops with exit 2 on a key shipmill doesn't know, naming it, and `shipmill upgrade` lists the edit that takes a removed key out. The merge gate and `shipmill gh pr merge` read past such a key and name it, and the writes read past a removed one (S-176-4, S-176-5, S-176-7, #3729)

## [0.447.0] - 2026-12-29

### Removed

- The old modules only tests still used, `shipmill.item_facts`, `operations`, `gh_call`, `agents` and `state.triage`, are gone, and their tests hold v2's modules; nothing of the CLI, the config or the workflows changes (S-176-4, #3729)

## [0.446.0] - 2026-12-29

### Changed

- The package's old module names are gone: a name such as `shipmill.model.ItemRef` or `shipmill.errors.ReleaseError` is imported from the module of v2 that declares it, and nothing of the CLI, the config or the workflows changes (S-176-2, #3727)
- The read-only answers in `ops` (`item_answer.py`, `host_checks.py` and the merge gate's rules) stay there, recorded as D-248 and in `docs/v2-architecture.md` section 2; nothing moves and no command's output changes (#3782)

## [0.445.0] - 2026-12-29

### Removed

- Internal: the lists of the old tests' cases, `docs/v2-cases/`, and the test that checked them (spec 176) (#3726)

## [0.444.0] - 2026-12-29

### Changed

- `shipmill` with no command, an unknown command, an option it doesn't have or the dropped `queue` answers with the refusal object every moved command prints, exit 2, and `shipmill --help` lists every command in one list with its line; none of these, nor `--version`, loads the old CLI, and `python -m shipmill` answers as `shipmill` does (S-175-29, #3712)
- Every command reads `.github/shipmill.toml` by one reader: a config with a removed or an unknown key, or without a key it must have (`name`, `mode`), now stops `shipmill gate`, which names the key and the fix, and with `--refresh` goes on at the first tick after the fix is merged; `shipmill gh` and `shipmill pr open` read past a removed key and say so, a write refuses a key of `[agents]` no release knew, and a fault in another table stops neither (S-175-27, D-247, #3712)
- `shipmill upgrade --apply` checks the edited config before it writes it (S-175-27, #3712)

### Removed

- `[agents] credit` has no effect any more: a merge names who decided it only with `[agents] author` set to `"app"` or `"decider"`, so set that in its place (S-175-27, #3712)

### Fixed

- Triage: a release proposal issue that the release workflow closed itself no longer reads `SUSPECT_CLOSE` among the recent closes (S-175-28, #3057)

## [0.443.0] - 2026-12-29

### Changed

- Three of the closed read's helpers in `domain` read typed values instead of GitHub's issue node: `person_item` reads an item's labels, `workflow_upgrade` its opener's login, whether a Bot, its labels and body (forge's `upgrade_node` reads them off a node), and `closed_vetoed` the comments and whether each is owed a reading; the closed query's page size `CLOSED_COMMENTS_CAP` moved to `forge/triage_facts.py`. `state triage` prints the same rows (#3430)

## [0.442.1] - 2026-12-29

### Fixed

- Under `[autonomy] land = "propose"`, `shipmill state watch`, `shipmill status` and `shipmill items show` no longer tell you to merge a `shipmill-ready` pull request the merge gate reads UNREVIEWED (an agent's code pull request with no review record naming a writer at its head): the watch asks the gate's own review check and lists it in `PRS_OPEN`, so a session reviews and records it first (#2857)

## [0.442.0] - 2026-12-28

### Changed

- v2: `shipmill gh`, `decide classify` and `decide record` read GitHub through v2's modules, and spec 174, the release commands' move, is built. `decide classify` given paths alone, or a change whose zones ask for no production record, now runs without `gh` installed. Where `gh` is missing and one of the two `decide` commands needs it, the refusal is `gh is not on PATH` with how to install it, as every other moved command says it (#3700)

## [0.441.0] - 2026-12-28

### Changed

- v2: `shipmill doctor` runs from v2's commands, and `shipmill.doctor` and `shipmill.agent_as_person` are gone (spec 175). It gives the same rows, one line each on a terminal or with `--text`; off a terminal it prints one JSON object with `failed` and the `rows`, each a `status`, a `name` and a `detail`, and a refusal as an object with exit 2. It still exits 1 when a row is `FAIL`. A config that sets a key shipmill removed (`[notices]`, `[roadmap]`, or `prs`, `notify`, `remind_hours`, `credit` or `state_labels` of `[agents]`) gets a `FAIL` row that names the key and the `shipmill upgrade --apply` that takes it out, where `doctor` used to warn or say nothing, so it now exits 1 there. It no longer keeps the product token it mints on disk (#3711)

## [0.440.3] - 2026-12-28

### Fixed

- A component's read of its product's home (`shipmill product show`, `product check`) keeps its token over the home alone in its own cache, `app-token-home-<owner>.json`, so a later `shipmill gh --product <home>` no longer takes that token and fails with `Could not resolve to a Repository` on the product's other repos until it nears expiry (#3771)

## [0.440.2] - 2026-12-28

### Fixed

- `shipmill gate` names the worktree a pruned inner baseline checkout was inside (`pruned <path> (inside worktree <outer>)`) instead of printing `(None)` for its missing branch (#3775)

## [0.440.1] - 2026-12-28

### Fixed

- `shipmill worktrees --prune` no longer keeps a finished agent worktree for its first day once its pull request merged or closed and the session that started its subagent exited, and removes a clean detached baseline checkout at a landed commit together with the worktree around it, instead of keeping both for good (D-246) (#3768)

## [0.440.0] - 2026-12-28

### Changed

- v2: `shipmill init`, `app-create`, `app-install` and `launchd` run on the v2 packages, and `shipmill.init`, `shipmill.land_job`, `shipmill.ticks`, `shipmill.app_create`, `shipmill.app_install` and `shipmill.launchd` are gone. Off a terminal each prints JSON, with `--text` for the lines, and a refusal as an object; `launchd --print` still prints the bare plist. `app-create` and `app-install` write what happens on the way to stderr and their answer to stdout. Off a terminal, `app-create` without `--owner` is refused when you administer more than one account, instead of taking your personal one. `init` needs a git checkout and writes at its top folder (#3710)

### Fixed

- `shipmill-setup` passes the self-hosted runner you chose to `init --operate` too (#2717)

### Removed

- `shipmill launchd --every`, which spec 138 left accepted and ignored: it is refused. `shipmill gate --every` still takes the flag, so an installed job keeps running (#3710)

## [0.439.0] - 2026-12-28

### Changed

- v2: `prepare`, `land` and `cleanup` run from v2's commands (spec 174). `prepare` and `land` read the config strictly: a key or a table v2 no longer reads (`min_soak_days`, `[notices]`, `[roadmap]` and the others `shipmill upgrade` removes) stops them with exit 2 and is named, before anything is pushed. `cleanup` reads no config, so it deletes the work branch whatever state the config is in. `land` runs only in a GitHub Actions job, with the job's own token (#3699)

### Fixed

- `land` reads everything that can stop a release before its first push: a changelog with no section for the version, a `pyproject.toml` it can't name on PyPI, or a job without `gh` used to stop it after the tag was out, with no GitHub release (#3699)
- `land` goes on when its push of the release commit, or of the commit that syncs `main`, landed although git reported an error, instead of leaving a release commit with no tag or failing on its own changelog section (#3699)
- A publish run `land` can't read now names the workflows still to start and the commands that start them, as every other failed wait for the publish does (#3699)

## [0.438.1] - 2026-12-28

### Fixed

- `shipmill gate --dry-run --walk` and the tick's items now name the same `waits_on`, holder and chain as `shipmill items show`: an open issue waits on its not-closed blocked-by targets, shipmill's marks and its open sub-issues, which the triage read now prints on its line (`blocked_by`, `depends`, `sub_issues`), plus its IN_PROGRESS note's open pull requests and its grouped opportunity, so a held project's issue blocked by a postponed issue reads `postponed` in both, and `items show` counts a parent's open sub-issues too (#3760)

## [0.438.0] - 2026-12-28

### Changed

- v2: `operate`, its approvals and its rollbacks run from v2's commands (spec 174). A pass and an approval write only in a workflow's job, with the job's own token, and with the App's where operate.yml passes one: a deploy, a rollback's branch and its start, and a deploy proposal. `--dry-run` still runs anywhere. It reads the config strictly, as `plan` does: a key or a table v2 no longer reads stops it with exit 2 and is named, so a repository that still has one gets no health check, deploy or rollback until it is removed. A push environment's rollback that GitHub refused is named after the report, on stdout, and still exits 2 (#3698)
- D-245 records the maintainer's answer on #3760: what an open issue waits on is one rule, its blocked-by relations, shipmill's marks, its open sub-issues and what its state note adds, which `shipmill items show`, the gate's listing and the tick's items all use; it supersedes S-094-3's note-only rule

## [0.437.0] - 2026-12-28

### Changed

- v2: `settle-minutes`, `plan`, `milestones`, `propose`, `close-proposal` and `close-milestone` run from v2's commands (spec 174). They read the config strictly: a key or a table v2 no longer reads (`min_soak_days`, `[notices]`, `[roadmap]` and the others `shipmill upgrade` removes) stops them with exit 2 and is named, where `plan` used to go on without it, so a repository that still has one releases nothing until it is removed. `milestones` prints JSON off a terminal, and `--text` gives its lines. `propose`, `close-proposal` and `close-milestone` write only in a workflow's job, with the job's own token (#3697)

### Fixed

- The release planner no longer takes a marker pasted into a person's comment for the App's own in a thread where the App has written nothing (#3645)
- `propose` and `close-proposal` find a release or deploy proposal only among the issues the App or `github-actions[bot]` opened, so an issue a person opens with the same marker is left alone. A proposal opened under a person's login is no longer found, and the next run opens its own (#3008)

## [0.436.0] - 2026-12-28

### Changed

- `app-token`, `app-login` and `app-logout` run from v2's modules. Their arguments, exit codes and stored files stay, and `app-token` still prints the token alone, or git's credential lines. `app-login` and `app-logout` now print JSON off a terminal like the other moved commands: `app-login` gives `login`, `app_id` and `path`; `app-logout` gives `login`, `app_id`, `revoked` and `why`, where `why` says what to do about a token GitHub didn't revoke, a line that was on stderr before. A session's `gh` helper starts the call budget from `shipmill.forge.budget`; a helper an earlier release wrote still works. No config change (#3708)

## [0.435.0] - 2026-12-28

### Changed

- Internal: the gate's move to the new core (spec 173) is done. The golden files of the old gate's decisions and the tests that ran them are gone, each case held by a test of the parts; `shipmill.history`, the old gate's journal code, is deleted; no import allowance waits on the gate any more (#3638)

### Fixed

- Gate: the summary of a session's end keeps a `- `, `* `, `> ` or `# ` inside its line; only one that opens the line is dropped (#3638)

## [0.434.0] - 2026-12-28

### Changed

- A headless `shipmill gate` that reads the plugin list and finds no shipmill install that applies to the checkout starts no session: the tick ends `PLUGIN_MISSING` with the install command as its fix and exits 2. It pauses no other gate, and the next tick starts sessions again once the plugin is installed (D-244, #3739)

### Removed

- `shipmill gate` no longer tests the delivery hooks before a session: its `HOOKS_FAILED` action and the host's `hooks_failed` pause are gone, and `gate --json` holds `hooks` as null. `shipmill doctor` still runs the full self-test, and is now the only place that shows an install without its hooks, hooks switched off in the settings, or hooks failing on one host. A pause or a journal line an earlier release left stops no gate and still reads in `shipmill history` (D-244, #3739)

## [0.433.0] - 2026-12-28

### Changed

- `shipmill state upstream` reads a report whose child is outside the product and can't be read any more, deleted or made private, as the new state `CHILD_UNREADABLE`, its note naming the child and GitHub's reason, and the watch lists it in the new row `UPSTREAM_CHILD_UNREADABLE`, a person's action that starts no session. Before, one such child made the command exit 2 and no report of the product was routed or closed (D-243, #3758)

### Fixed

- `shipmill unlink --blocked-by` takes shipmill's own records of a wait off (the `item depends=` pair, the waits-on comments) when the issue waited on is outside the product and no login reads it any more, deleted or made private. It answers `text only`, its `error` naming GitHub's own relation as what it can't see or remove; with no record to take off it exits 2 with `UNREAD_BLOCKER`. Before, it exited 2 and the item waited forever (#3758)

## [0.432.0] - 2026-12-28

### Changed

- Gate: a tick whose GitHub call the rate limit refuses ends `PAUSED`, naming the budget and its reset, and no longer `ERROR`. It starts no session and counts no failed sweep. A refusal by GitHub's secondary limit pauses the bucket for 10 minutes, during which no gate on it reads GitHub (#3635, #2819)

### Fixed

- Gate: above `max_sessions` 1, no session's claims are released while the pause that a session's end put on the host holds; the first tick after it releases them. Until now a session other than the newest let its claims go at once, and read GitHub under its own rate-limit pause to do so (#3635, #3145)

## [0.431.0] - 2026-12-28

### Changed

- The `text-wait` label is gone: no command writes or reads it, and `shipmill setup` no longer asks for it. An issue
  waits on what its blocked-by relations and its marks name, and the gate's list read takes the marks' waits from the
  item cache, so an issue still wakes when an item it waits on closes. `doctor` drops its `text-wait` row. A label left
  on an issue means nothing and can be removed (#3637)

## [0.430.0] - 2026-12-28

### Changed

- v2: `notes` and `sync` run from v2's commands, and `prepare` and `land` take the changelog, its fragments and stamping from v2's modules (spec 174). Stamping works out every edit first, so a changelog it refuses, or a version line it doesn't find exactly once, leaves the CHANGELOG, the fragments and the version files as they were. `notes` and `sync` take `--json`, work from a subfolder of the checkout, and read the config strictly: a key shipmill no longer reads stops them with exit 2 (#3696)

## [0.429.0] - 2026-12-28

### Changed

- `shipmill plugin-clean` runs from v2's commands (spec 175, slice 6): off a terminal it prints one JSON object with
  each install, what becomes of it and the step left to a person, and a refusal as an object; `--text` prints the
  lines a terminal shows. A removal that fails now names the folders cleaned before it. Its flags and exit codes
  stay. The gate's checks of the plugin, the delivery hook and `[agents] verify` run from v2's modules too, with no
  change in what they report (#3709)

## [0.428.0] - 2026-12-28

### Added

- `shipmill upgrade` offers `workflows-major` from a shipmill whose major version is above the one a repository's workflows pin: it moves the `uses:` lines of shipmill's workflows to that major version, writes a local land job anew, and changes nothing else. No 0.x release offers it (#3707)

### Changed

- v2: `shipmill upgrade` and `shipmill merge-checks` run on the v2 packages, and `shipmill.upgrades`, `shipmill.merge_checks`, `shipmill.landing` and `shipmill.deploy_runner` are gone. Off a terminal both print JSON, with `--text` for the lines: `upgrade --json` prints an object with the list under `upgrades`. `upgrade --propose` still prints lines everywhere, so the release summary keeps them, and now runs only in a GitHub Actions job with `GH_TOKEN` set, refusing an agent's session. An issue it opens shows in the item cache at once (#3707)

## [0.427.0] - 2026-12-28

### Changed

- `shipmill link --blocked-by` and `shipmill wait` record that a component's item waits on an issue outside its product, and the coordinator's `link --product` and `wait` do too; until now both refused it with `CROSS_REPO`, so an upstream report whose fault is in such a repo could be tied to its issue by nobody. What is outside is read from the home's `[product] repos`, and a component that can't read that list refuses. Links between the product's own repos stay the coordinator's, an outside issue is never a sub-issue, and one the App can't read is refused with the reason (D-241, #2862)

## [0.426.2] - 2026-12-28

### Fixed

- `shipmill gate` and `status`: a handed pull request's time on another UTC day names its date, `until 2026-12-14 09:12 UTC`, and `tick.json` keeps the item an idle hand waits on, so `status` prints the line the gate printed (#2641)
- `gate --dry-run --walk`, `tick.json` and `items show`: a waiting issue says what clears it, such as `NEEDS_PR: a pull request that closes it` or `IN_PROGRESS: #9 merging`, and no longer lists its linked pull requests there; the state's `note` keeps the list (#3128, #3131)
- `state triage --json` and the walk's listing: a self-found issue that only the maintainer's `+1` holds names the maintainer as its holder, not `nobody` (#3334)
- The rule that a pull request is handed again once its question is asked or answered is on record as D-240 (#3353)

## [0.426.1] - 2026-12-28

### Fixed

- `shipmill state upstream` reads the issues GitHub records an upstream report blocked by, as it reads its sub-issues: a report blocked by an open issue, in any repo, reads `ROUTED` instead of `ROUTE_DUE` with `no children`, and one with more than a page of them is refused rather than read in part (#3718)
- A re-run of a release run whose work branch was deleted no longer fails `land` when another run released the same version meanwhile: it lands nothing, exits 0, and names the commit the other run's tag points at; a tag at the run's own release commit still refuses (#3721)

## [0.426.0] - 2026-12-28

### Changed

- D-239 records the maintainer's answer on #2857: under `[autonomy] land = "propose"`, a `shipmill-ready` pull request the merge gate reads UNREVIEWED is listed for a session to review, not in `PRS_PARKED`'s `TO_MERGE`; it refines S-061-11 and S-040-11

## [0.425.5] - 2026-12-28

### Fixed

- `decision ask` refuses a question on a pull request whose checks haven't started, as it does while they run, where CI runs on pull requests. When none starts within five minutes of the pull request's last change, the question may be asked (#3693)

## [0.425.4] - 2026-12-28

### Fixed

- A tick of `shipmill gate` whose session can't be started no longer hides the item: the next tick walks to it again (#3665), its claims are released at once instead of an hour later (#3676), and a session the same tick had already started gets its end in `shipmill history` (#3675)

## [0.425.3] - 2026-12-28

### Fixed

- Product intake: a project head with more than 100 cross-references is read to the last one, by further queries on that head alone, where one with more stopped the read and each sweep of its repository's gate (#3738)

## [0.425.2] - 2026-12-28

### Fixed

- Gate: a session that ends because Claude's API can't be reached (`api_error: "connection_failed"`, or a text with `ENOTFOUND`) reads `network`, not `error`: the host pauses until GitHub answers, and the end counts no attempt (#3719)

## [0.425.1] - 2026-12-28

### Fixed

- `move-major-tag.yml` installs the release's shipmill once, while it waits for PyPI, and mints the App's token with that install. It no longer asks PyPI's index again after the wait, so an older page of the index can't fail the token's check as a bad key (#3734)

## [0.425.0] - 2026-12-27

### Changed

- The triage read's decisions of how far back a closed issue's comments are read (`check_due`, `reading_due`, `closed_comments_due` and `shipmills_reading`) moved as they were from `domain/items/closed_rules.py` to `forge/triage_facts.py`, since they read GitHub's answer; `state triage` prints the same rows (#3430)
- Spec 176 lists its four build issues (#3689)
- v2: `shipmill downstream start` and `shipmill downstream collect` run on the v2 packages, and `shipmill.downstream` is gone. They write their checks with the workflow's own token through a writer of their own, so they now run only in a GitHub Actions job with `GH_TOKEN` set, and refuse an agent's session. `downstream.yml` calls them as before. When the pull request's head has moved, the line that says so is on stdout, still with exit 1 (#3695)
- `product check` and its edits (`add`, `edit`, `retire`, `measure`, `goal`, `held`, `serves`, `met`, `drop`), and `review check`, `add-rule`, `protect`, `set-cap` and `retire`, print one JSON object off a terminal, and a refusal as a JSON object on stdout with exit 2; on a terminal or with `--text` they print the lines they printed. `review show` prints Markdown unless `--json` is given, as before. They run in a git checkout only. The delivery hook and `state watch` read the checks' JSON, and a check that crashed is no finding (#3703)
- `script specs`, `script decisions`, `script test-proof` and `script failed-tests` print one JSON object when stdout is not a terminal, a refusal too, and their lines with `--text`; `script suite-lock` still prints its command's output alone and exits with its code. `script specs check` holds the `serves:` lines to the direction as `product check` reads it, so a `docs/product.md` that breaks its grammar fails the check (#3704)

### Fixed

- `review check`, `review show` and the edits of REVIEW.md read its sections as the merge gate does: a heading with closing hashes counts, and one inside a fence doesn't (#3541)
- `script decisions check` fails on a git conflict marker left in the log (#2916), and `script decisions find` finds a path written in backticks or with a note after it (#3063) and exits 0 in a repo with no log
- `script specs contradictions` no longer reports a file the repo's own command keeps on its host (#2814) or a flag that a skill script's package module holds (#2905), and reports a subcommand that the code only quotes elsewhere (#2763)
- `script test-proof` reads a module of the package named `test_*.py` as no test (#3263)

## [0.424.0] - 2026-12-27

### Changed

- v2: `ruleset`, `script changelog-guard` and `script release-ready` run from v2's commands, and one reader of workflow files serves every module (spec 174). A refusal of the two scripts is now a `shipmill: …` line on stderr, still with exit 2, and both take `--json`. `script changelog-guard check` reads the whole config as the merge gate does, so a config the gate refuses stops it with exit 2. `ruleset` also reads a CI workflow whose jobs are indented by other than two spaces (#3694)
- v2: `state setup` runs from `commands/` and reads the config through `policy` alone, so a config another command refuses is refused here too, with its fix. Its JSON is one object with the rows in it. `--fix` writes the missing labels, the plugin's lines of `.claude/settings.json` and the branch setting, and nothing at all when `[agents]` names no identity (#3706)

### Fixed

- `state setup` reports `CHANGELOG_RULES` for a config whose `[changelog]` is an inline table too (#3250)
- A project's head with 51 to 100 cross-references no longer fails `state intake`, and with it the gate's sweep: the read takes GitHub's full page of 100. Past that it is still refused (#3737)

## [0.423.0] - 2026-12-27

### Changed

- Decisions: a tick paused on the GitHub bucket still renews its running session's claims, once v2's tick is the gate's (D-238, #3666)
- Spec 175 lists its nine build issues (#3686)
- v2 plan: spec 176 says how the old tree goes in ordinary releases and how 1.0.0 follows, with the new major tag `v1` (#3689)

## [0.422.0] - 2026-12-27

### Changed

- `shipmill gate` runs v2's gate, and the old one is gone with its module `shipmill.gate`. A tick decides, launches, prints and records as before, and reads the state the old gate left. Two texts differ: a malformed argument is told as every v2 command tells it (`shipmill: BAD_ARGUMENTS: …`, exit 2 as before), and `--help` is laid out anew (#3634)

## [0.421.0] - 2026-12-26

### Changed

- v2: the launch of the gate's new tick is held by tests of its own, which stay once the old gate and its recorded ticks go (#3633)
- Tests: what follows the gate's new tick (its record, its journal, the prune, the sessions' worktrees and the catch-up) is now held by tests of its own that need no recorded tick, and each names the old cases it holds. Nothing in shipmill changes (#3633)
- v2: the gate's launch, its record and its journal are written anew in `reconcile`, and nothing runs them yet: `shipmill gate` works as before. Each recorded tick, one that starts a session included, is now run by the new tick too, with the same answer, files and effects, and no more reads of GitHub (#3633)
- Tests take each name from the module that has it, no longer through the old gate, so the switch to v2's gate can delete `shipmill.gate`; what is the old gate's own they take from `tests/old_tick.py`. Nothing in the package changes (#3634)
- v2: what the gate prints of a tick, `--json` and the lines of its log, is written anew in `domain/gate/tick_answer.py` and `views/gate.py`, and nothing runs it yet: `shipmill gate` works as before. Each recorded tick is now told by it too, word for word as before (#3634)
- The gate's small readers of its checkout, its sessions' logs and its own files moved out of `shipmill.gate` into `shipmill.host`, `shipmill.store` and `shipmill.domain`, where the gate's v2 command takes them from. No tick decides, prints or writes anything else (#3634)
- v2: what the App's check, a session's env, the upgrade proposal, the permission notice and the plugin's installs do is held by direct tests, no longer only by the gate's old whole-tick tests (#3638)
- v2 plan: spec 174 says how the commands the release workflows run move, in seven pull requests, each proved by the next real release (#3669)
- Spec 174 lists its seven build issues (#3669)
- v2 plan: spec 175 says how setup, the App's commands, `doctor` and the other commands left in the old tree move, in nine slices, and what is then left for 1.0.0 (#3686)

## [0.420.0] - 2026-12-26

### Changed

- Spec 173: for the switch to v2's gate, every gate on the Mac stops, the running sessions end, and the gates start again after it, so no two versions work at once, and the way back is the same with the plugin's update. The dry runs of both gates on real repositories are dropped (#3634)

### Fixed

- Tests: the tests that run `shipmill gate` through the CLI no longer read the machine's installed plugin, whose other version replaced pytest's worker process (#3677)

## [0.419.0] - 2026-12-26

### Changed

- v2: the gate's tick up to its launch is written anew in `reconcile`, and nothing runs it yet: `shipmill gate` decides as before. Each recorded tick that starts no session is decided by the new tick too, with the same answer, files and effects, and no more reads of GitHub (#3631)
- v2: the gate's new tick, up to its launch, has lasting tests of its own, step by step in a world of faked ports. Each names the old whole-tick cases it holds, and every old case that starts no session is either named or has an owner (#3631)
- v2: `doctor`, the product's home and the deprecations report no longer import the gate's module; nothing changes for a user (#3634)

## [0.418.0] - 2026-12-26

### Fixed

- An issue whose body is the needs-decision question, as `shipmill decision ask --new` files it, reads as asking that question: `items show` and `state triage` (by its facts or by its text, open or closed) and `state upstream` read it NEEDS_DECISION `waits on a reply` and DECIDED once the maintainer answers, `decision answer` takes an option of it, its relay is taken up once the label is off, and `shipmill gh` lets the `needs-decision` label come off once it is answered, where each read only the comments and the item read `labelled, no question` (#3612)
- A headless landing session lands the pull requests that are ready while its reviewers run, and records each review when it returns: github-pr-triage launches the reviewers in the background and keeps the turn open until the last one reports, where it waited for the slowest one before it did anything else (#3654)

### Changed

- `shipmill worktrees` prints JSON off a terminal without `--json`, and a table on one or with `--text`; its JSON gains `ok` and `command` beside `worktrees`, and a failure, `--dry-run` without `--prune` included, is a JSON refusal on stdout with exit 2, no longer a line on stderr. Its verdicts, reasons and removals are unchanged (#3615)
- v2: the headless sandbox and the grants its labels open move to `host`; what a sandboxed session may reach is the same (#3616)
- v2: Claude's credential, its login check and its pause move to `domain`, `host` and `store`; nothing changes for a user (#3620)
- v2: the pauses every gate on a host shares move to `domain`, `store`, `forge` and `host`; nothing changes for a user (#3621)
- The gate reads how a headless session ended, its denied tools and its sandbox refusals through v2's
  modules; every answer is as before (#3622)
- v2: a session's arguments, settings, prompt and start, and the rule that tells which sessions live, move out of `gate.py`; a session starts with what it started with before (#3623)
- v2: the start predicate, the one parse of a start record and what names an item of the gate's walk move to `domain`; nothing changes for a user (#3625)
- The gate's change check and its read of the state moved out of the gate's two modules into v2's layers, with the same calls to GitHub and the same answers; the gate now reads the list of open items through the item cache (#3626)
- `shipmill script precheck` prints one JSON object with `ok`, `command` and `outcome` off a terminal, as the other moved commands do, and refuses a missing or malformed `--kept` file by name; the gate's pre-check and its read token moved into v2's layers, with the same calls to GitHub and the same decisions (#3627)
- The gate's upgrade issues and its App permission issue are written, updated and closed by operations, with the same titles, bodies and labels as before (#3628)
- v2: the gate's walk moves to `reconcile` with its inputs and trace typed, and the tiers and swept rows are declared once; nothing changes for a user (#3629)
- v2: the listing of `gate --dry-run --walk` and a tick's items move to `domain`, and the listing reads its verdicts from `script pr-gate` in the same process; nothing changes for a user (#3630)
- v2: a tick's stop of a stalled session, and of one that waited on the user too long, are operations, and the types of `gate.json`'s launches and the live sessions move to `domain`; which session is stopped, and when, doesn't change (#3631)
- v2's command frame can print a command's own record for `--json`, and its errors as lines on stderr, for a command whose output a log keeps. No command uses either yet; `shipmill gate` does when it moves (#3634)

## [0.417.0] - 2026-12-26

### Changed

- v2: golden files record what the gate decides, prints, writes and starts on each case of its tests, which its move is judged by; nothing changes for a user (#3614)
- v2: the gate's state files are read and written by codecs in `store`, with their types in `domain`; each file stays byte for byte what 0.415.1 writes (#3624)

## [0.416.1] - 2026-12-26

### Fixed

- A spec pull request's answer stays standing when another merged pull request adds a row to a table of that spec the answered edit didn't touch: each table row now compares as a block of its own, as a list item does, so only a change to the same row asks again (#3617)
- `shipmill readings show` lists the text of an author trusted by write access on the item's repo (an association that reads NONE or CONTRIBUTOR, such as a member whose membership is private), as triage reads it unread, so a session can record its reading; it asks the repo's permission read once per author, as `items show` does (#3618)
- The release planner's veto windows now count a maintainer's veto that holds a pasted agent marker line where `[agents] app_id` is set, as `state triage` and the merge gate already do (S-171-47), so a release no longer goes out over a veto triage reads as VETOED; without the App the marker still keeps the comment out (#3619)

## [0.416.0] - 2026-12-26

### Changed

- shipmill's own releases land as a GitHub App of their own, through `[release] app_id` and the environment `shipmill-release` (#3595)
- v2 plan: spec 173 says how the gate and its tick move, in slices the running gate uses before one switch (#3605)
- Spec 173 lists its 22 build issues (#3605)
- v2: git on the checkout and the leak scan of a push move to `host`, an adapter beside `forge` and `store`; nothing changes for a user (#3613)

## [0.415.1] - 2026-12-25

### Fixed

- A re-run of a release run whose CI was cancelled no longer fails `land / land` on the work branch an earlier attempt's cleanup deleted: `shipmill land` exits 0 with nothing to land, saying the next release run plans the release again, and land.yml skips its proposal, upgrade, and milestone jobs. A failed `prepare / ...` or `land / ...` job in a run of `.github/workflows/release.yml` is a release failure, whatever event started the run, so `script base-red` and the merge gate don't read the default branch as red on it; a failed `ci` job of that run still reads red (#3600)

## [0.415.0] - 2026-12-25

### Fixed

- Triage: a postponed issue with revisit paths comes back only when a stable release changed one of them, also when the releases since changed 300 files or more, past what GitHub's compare lists: `state triage` and `items show` list the changed files from the checkout's own tags, and ask GitHub only when the checkout can't answer (#3167)
- The skills' rule for writes says that a pull request opens with `shipmill pr open`, `shipmill spec open` or `shipmill revert open`, since `shipmill gh` refuses to open one (#3598)

### Changed

- v2 design: git and the host are one adapter, `host`, beside `forge` and `store`, with the protocols `domain` declares for it (D-237, #3433)
- `shipmill gh` runs from the new core: gh's output, byte for byte, its exit code and every refusal are as before, and it starts without loading the old CLI. Every write of a session now goes to GitHub through one writer, which chooses the identity and checks the text for leaks (S-171-41, S-171-43, S-171-49, #3535)
- `shipmill gh pr create`, and the `gh api` calls that open a pull request, exit 2 with `PULL_REQUEST_BY_OPERATION` in every mode, App or host, before any token or read and whatever the body holds. Open one with `shipmill pr open`, a spec's with `shipmill spec open`, and a revert with `shipmill revert open`: they check the plan and write the origin lines, which `shipmill gh` no longer reads from a new pull request's body (S-156-8, S-171-42, #2869, #2800, #3597)
- `shipmill init --caller --land-as-app` keeps the `land-environment` the release workflow already names, instead of always writing `shipmill-land` (#3602)

### Added

- Spec 172: an optional `[release] app_id` lets releases land as a GitHub App of their own instead of the agents' App; the spec alone, no code yet (#3595)
- An optional `[release] app_id` lets releases land as a GitHub App of their own instead of the agents' App: `shipmill land`, `shipmill ruleset`, `init --land-as-app` and `doctor` take the App from it, and `doctor` warns while the ruleset still lets the agents' App past (spec 172) (#3602)

## [0.414.0] - 2026-12-25

### Fixed

- `shipmill factory`'s gate check, with `--json` and `--only gate`, and `shipmill status` read a gate launchd job that is installed but not loaded as off (`state: off`, `ok: true`), with no `launchctl bootstrap` fix, rather than as STUCK: unloading the gate is the maintainer's choice; the gate line still says "not loaded" (#2592)
- `shipmill gh` as the App: a merge or a direct write to the default branch is refused unless it passes the merge's checks, and so are a direct write to a `release/` branch, a change of which branch is the default, and a call that can't be read for certain. The refusal names `shipmill gh pr merge` and comes before any token, except where only the pull request tells the branch: that takes one read. Under `--product` they are refused too. Reads and all other writes run as before, and a release's own commit doesn't go through `shipmill gh` (#3589)
- The delivery hook's `app-writes` rule holds every write of gh's own commands and every `gh api` write however its flags are written, each refused with its `shipmill gh` form. Reads pass as before (#3593)

### Changed

- `shipmill gh pr merge` as the App asks `script pr-gate` for its verdict in its own process rather than in a child process, and still merges only the head it judged READY; what it prints, its exit code and each refusal's code stay as they were, the merge API's PUT still refused before any token. A gate that breaks while it reads fails closed with `GATE_NO_VERDICT`, its traceback where a child's stderr stood (S-171-40, #3534)

### Removed

- `state/intake.py`, which no command read, and the names `state/triage.py` still gave that no command read since their readers moved to `domain` and `forge`; the tests that checked a rule through an old name check it where the rule lives, and no command prints anything different (#3585)

## [0.413.0] - 2026-12-25

### Changed

- `shipmill claim --list` leaves out the claims of closed items. It reads which are closed in one query per 100 claims; when that read fails it lists every claim and says why in `unread` (S-102-13, #2860)
- shipmill's own repository holds the work its agents find themselves by `[agents] self_found_held_since = 2026-12-12` instead of a prompt sentence sending it under a held project; `docs/install.md` names the key, `docs/state-model.md` names the `hold` and `found` clauses, and D-236 records spec 165's rule (#3325)
- Internal: the triage rules keep no state between calls: one derivation's readings are its caller's to keep and hand back to an issue's start record, and five rules drop the triage marker nothing read; nothing a command prints changes (#3430)
- `script pr-gate` prints one JSON object unless stdout is a terminal or the run is told `--text`: `ok`, `command` (`script pr-gate`, where `--json` gave `operation` `pr-gate`), `exit` and `prs`, each pull request's entry as `--json` gave it. `ok` is true whenever it judged; the verdict is each entry's `verdict` and the run's `exit`. With `--text` it prints the lines it printed, and each verdict keeps its exit code (S-171-18, #3518)
- `script pr-gate` exits 2 when a `gh` read or write fails, or GitHub lists fewer files than the pull request changes, with the refusal every moved command prints on stdout: `ok` false, `command` and `refusals`, and no `exit` or `prs`. It exited 1, the code of a FAILED verdict, with a `pr_gate:` line on stderr (S-171-18, #3518)
- `shipmill gh pr merge` and the gate's tick read the merge gate's verdict from its JSON, never from its printed lines (S-171-20, #3518)
- `spec open` and `spec adopt` run on the v2 core, and `spec open` opens its pull request through the operation `pr open` uses. Both take `--json`, which prints one flat object: `ok`, `command` and `item`, with `pull`, `url` and `already` for `spec open`, and `issue`, `dry_run`, `already`, `warnings` and `lines` for `spec adopt`. Off a terminal that object is what they print, where they printed plain lines: `--text` gives the lines. A refusal names every broken rule at once, each with its code; a spec that isn't ready is `SPEC_UNREADY`, and a branch another change holds is `BRANCH_TAKEN`. A shipmill marker line in `spec open`'s `--body-file` is refused, as `pr open` refuses one (#3529)
- `shipmill revert open` runs on the v2 core and names every rule a call breaks at once, each with its code. Run again after a failure, it takes up the branch and the pull request the first run left and reopens only the issues still closed, where it refused the branch as already there. It fetches the default branch first, so the `[autonomy] revert` level it reads is the current one, and it names the failed check, the merges and an open repair by the same reads as `script base-red`. Off a terminal, and with `--json`, it prints one flat object: `ok`, `command`, `item`, `url`, `reopened` and `already`; on a terminal it prints the lines it printed before (#3530)
- `pool review`, `pool propose cluster` and `pool take` run on the v2 core. Their JSON is one flat object: `command` for `operation`, and the fields that were under `result` beside it. `pool review` gives the repo as `repo`; `pool take` gives the item it wrote on as `item`, its zone as `zone` and `zone_level`, and `resumed`. The settings are the default branch's, a repo with no `.github/shipmill.toml` there is refused, and a command that would write asks for its identity before any read of GitHub (#3532)
- `pool take` writes a cluster's links by the operation `shipmill link` runs, as relations alone: one the forge refuses is `LINK_REFUSED`, where it left a text record that the next review read as a link someone had removed. A decided comment mentions the maintainer in lower case (#3532)
- `shipmill gh` runs a create, comment, edit, label, close or reopen as one operation, its `gh api` form held to the same rules. An edit of a question comment is refused and names `decision ask` (#3310). An issue whose newest verdict is wont-fix or postponed closes only as not planned or as a duplicate (#3229). An edit can't drop or change a pair an operation owns (#3316). A `gh api` write that names a state or a label in a file or in its query, or a repo by its numeric id, is refused

### Fixed

- A renewal by `shipmill claim` without `--minutes` never ends the claim sooner than it did, so a session's renewal no longer cuts a longer lease to the default; `--minutes` still sets the lease asked for, and the rerun a failed write suggests now names it (S-102-11, #2860)
- `spec open` run again after a failure finishes the job: it finds the branch and the pull request the first run left, and posts the verdict or the hold the issue lacks, where it refused the branch it had pushed itself. A run under another session's id finishes it too, such as the gate's next session's, and the pull request keeps the origin lines of the session that opened it. A run with another `--body-file` is refused. A run with nothing left to do says so (#3529)
- `spec open` refuses a body over GitHub's size before it pushes the branch, where the refusal came after the push (#3529)
- A `pool take` that fails between two writes is finished by the same command run again: `written` names what landed, and the proposal stays open in the record until the last write, where the retry answered `PROPOSAL_UNKNOWN` and the comments were never posted. A close or a link that someone else made is still `PROPOSAL_STALE` (#3532)
- A `pool review` whose run comment failed after it rewrote the record writes its proposals' lines on the next run (#3532)
- `pool take` refuses a duplicate whose two issues were linked since it was proposed (#2776)
- The declines and the events of a closed `Pool review` record still count, so a new record doesn't propose again what the maintainer declined (#2776)
- The line a duplicate cites is cut at 300 characters, so 30 proposals fit the record's body, and a code span that most issues hold no longer makes the review compare every pair (#2776)
- `shipmill revert open` run again by another session after a failure finishes the job: it keeps the origin lines of the pull request the first run opened and reopens the issues that are left. A refusal to open the pull request keeps its own advice (#3584)

### Removed

- `shipmill evals check`, `evals compare` and `evals explain`, the evals of the agents' instructions under `evals/`, and their workflow: nothing had run them since D-74, and D-235 now removes them. `shipmill evals` is an unknown command; git's history keeps the suite (#3488)

## [0.412.0] - 2026-12-25

### Removed

- About 1,290 lines no command read: the names `state/triage.py` and `state/intake.py` still gave to readers that have since moved to `domain` and `forge`, and the unused names of the layers. The tests that checked a rule through an old name check it where the rule lives; no output changes (#3487)

### Changed

- `script base-red` prints one flat JSON object unless stdout is a terminal or the run is told `--text`: `ok` and `command` beside the keys `--json` gave (`state`, `branch`, `sha`, `failed`, `pending`, `rerun`, `candidates`, `repair`, `asked`). With `--text` it prints the lines it printed. It still exits 0 with a reading; a read that fails exits 2 with the refusal every moved command prints on stdout, where it wrote a `base_red:` line on stderr (S-171-17, #3517)
- `state watch` takes the default branch's reading as `script base-red` made it, no longer through its JSON. A reading that fails stops the watch with `script base-red failed: <reason>` (#3517)
- `link`, `unlink`, `wait` and `project check` run on the v2 core as one operation each, with a code for every refusal; `script chains link` and `unlink` are the same operation. Their JSON is one flat object: `link` and `unlink` gain `other`, `error` and `lines`, and lose `comment`, `dry_run` and `label_removed`, which were always null or false. `wait --linked` and `link --by-wait`, which the two called each other with, are gone. The settings are the default branch's (#3525)
- In a repo whose config sets no identity (no `.github/shipmill.toml`, no `[agents]`, or neither `app_id` nor `identity` in it), `link`, `unlink` and their `script chains` forms are refused, where without `[agents]` they wrote with plain gh: add `--as-host` to write that one call as your own gh login, as `shipmill gh` has it. It is refused where `app_id` is set or `identity = "none"`. The same refusal of `pr open` names its own `--as-host` form (#3525)
- Where the config sets no identity, the refusal of `decision note`, `decision veto`, `goal-plan answer`, `project add`, `focus`, `unfocus`, `continue`, `hold`, `resume`, `stop` and `check`, `opportunity accept` and `decline`, and `wait` no longer ends with a `gh --as-host` line to allow the one call: it named a temporary file the command had deleted. The three identity choices and the setup command stay (#3524, #3525)
- A command that writes as the App asks for its key before any read of GitHub, so on a host without the key it exits 2 at once, a rerun with nothing left to write included. A dry run skips this check, but still needs the key for what it reads as the App (#3525)
- `decision ask`, `decision decide` and `triage verdict` print one flat JSON object unless stdout is a terminal or the run is told to print text: `ok`, `command`, `item`, `comment`, `dry_run`, `label_added`, `label_removed`, `already` and `lines`, with `head` for the first two, `until` for `decision decide` and `files` for `triage verdict`, where `--json` gave `operation` and `result`. A refusal is the object every moved command prints, names every broken rule and exits 2 (S-171-29, #3526)
- `decision ask` on an item whose newest question still waits for a person refuses with `OPEN_QUESTION` and writes nothing, also when the pull request got a new push since. The refusal names the open question and prints the comment that takes it back, after which the question is asked at once (S-171-30, #3526)
- `decision ask --new` names the issue it filed in `item`, where it wrote `#new`, and refuses a `--label` the repo doesn't have before it files anything (#3526)
- `shipmill pr open` takes `--repairs <URL>`, which opens the body with the pair that names the failed run a pull request repairs, and refuses a branch that adds a spec, naming `shipmill spec open`, whose pair names the issue the spec is for. Run again after a lost answer, it finds the pull request the first run opened and prints `already`, where it tried to open a second one. `--json` prints one flat object: `ok`, `command`, `item`, `comment`, `dry_run`, `label_removed`, `plan`, `already` and `lines`, where it nested them under `result` and named the command `operation`. The skills' steps that open a pull request for a config upgrade, a direction, a met goal or a red check now use it (#3528, #3020, #3021, #3124)
- `shipmill window`, `shipmill roles` and `shipmill gh pr merge` go on past a config key shipmill doesn't read, or has removed, on the default branch, as `decide classify` does: the key is dropped and named, in the command's `refused` list or on the merge's stderr. `roles --config` still refuses it (D-234, #3550)
- A mistyped name of the table `[decisions]` or `[land.window]`, such as `[decision]` or `[lnad.window]`, stops the commands the merge gate runs and the merge, since its levels or its hours would be lost unseen. An unknown key of `[land.window]` still does. Each refusal names the key and what it was probably meant to be (D-234, #3550)

### Fixed

- `wait` in a repo whose config sets no identity is refused before it writes anything, where it linked the two items with plain gh and then had its comment refused (#3525)
- `wait` names the link it made when its comment then fails, a `link` or `unlink` that fails between two writes names what landed, and each run again finishes the job; `project check` run again links the check issue it already filed, where it filed a second one (#3525)
- A link the forge refuses says why by its code: the blocker the token can't read, a goal plan whose body stays as accepted, a private item that no text on a public one may name, or the forge's own refusal (#3238)
- Every caller of `link`, `pool take` among them, tells shipmill's own text by the App's login, so a body or a comment a person pasted never counts as a record of a wait (#3117)
- A marker with a number longer than 18 digits is refused when it is written, where it was written and then read as malformed, and the gate's journal and walk read none (#3354)
- `decision ask`, `decision decide` or `triage verdict` that stopped after its comment is finished by the same command again: it adds the label that is left and posts no second comment. The same command given twice posts one comment and answers `already` (S-171-3, #3526)
- `decision ask` no longer emails the maintainer again about a question already open (#3225)
- `decision ask` counts the newest run of each check, so a cancelled run that a newer one replaced holds no question (#2968)
- The `CI on` line of a question counts as green only the checks that passed and names the others, as `5 checks green, 1 skipped` (#2815)
- `decision decide` with a stage's zone, such as `release`, refuses with `NOT_NOTIFY` and the zone's level, where it had no code (#2815)
- `decision ask` refuses a text that cites an option by its number when the recommended option moves to the top and changes the numbers (#3309)
- One unknown or removed config key no longer stops the merge gate in a repo with a land window, nor the merge of a pull request the gate reads READY (#3550)
- `roles`, `autonomy`, `decide levels` and `decide classify` no longer end in `INTERNAL` when their text form names a removed key (#3550)

## [0.411.0] - 2026-12-25

### Changed

- The merge gate, `shipmill triage verdict` and `shipmill pr open` read plans, allowed files and closing keywords by the same modules (#3515)
- `shipmill triage verdict` refuses, with `FILES_UNREADABLE`, a `--files` path that names a folder of the default branch without its slash (#3335, #3203)
- A file outside the issue's allowed files stays held, and the merge gate now gives the `shipmill decision ask` command that asks the maintainer about the files (#3317)
- The merge gate refuses a pull request that adds a spec and would close an open issue other than the one the spec was written for; the refusal gives the closing words, where they stand and what to write instead (#3318)
- The merge gate holds a pull request whose issue's question has only a relay its marker refuses: that relay is no answer, as every other reader reads it (D-228, #3516)
- `decision note`, `decision veto`, `goal-plan answer`, `project add`, `focus`, `unfocus`, `continue`, `hold`, `resume` and `stop`, and `opportunity accept` and `decline` print one flat JSON object unless stdout is a terminal or the run is told to print text: `ok`, `command`, `item`, `comment`, `dry_run`, `label_removed`, `already` and `lines`, where `--json` gave `operation` and `result`. A refusal is the object every moved command prints, names every broken rule and exits 2 (S-171-26, #3524)
- The same commands read the maintainers, and `opportunity accept` the goals, from `origin/HEAD` and not the working tree. They refuse a config with a key shipmill doesn't declare or no longer reads, naming the key and the edit (S-171-48, #3524)
- A move that fails after its relay exits 2, where it gave `gh`'s own exit code (#3524)
- `decision answer` finds an open question by the rule every reader uses. It takes the maintainer's answer where an earlier relay names no maintainer or another question, which it refused with `NO_OPEN_QUESTION`. A question that asks again at the same head what the maintainer answered with the recommended option is settled, and the same question at another head takes a new answer. The moves an open question holds go by the same rule (S-171-26, #3524)
- `shipmill review record` runs from the v2 core and prints one JSON object off a terminal or with `--json`: `ok`, `command`, `item`, `head`, `verdict`, `review` and `already`. On a terminal or with `--text` it prints the line it printed before. The review it posts is the same byte for byte. A refusal names every broken argument at once, and a checkout with no App is refused with `APP_ALONE`. Run again after GitHub's answer was lost, it finds the review it posted and posts no second one (#3527)
- What `shipmill pool review` finds is computed in the domain from what was read, with the same proposals, seeds and record as before; a reference or goal id of more than 18 digits names no item or goal there, as everywhere else (#3531)

### Fixed

- The merge gate's line for a held file says when an allowed path is a folder named without its slash, and how to write it (#2829, #3335)
- The design gate lists `docs/decisions.md` in the verdict's `Files:` when the answer will be recorded there, so the pull request that records it isn't held (#2902)
- The merge gate no longer prints an ask the maintainer answered at a head that conflicts with its base, and an answer that approved a spec counts at a later head with the same spec though the ask also says the spec's work is, or isn't, accepted (#3152)
- `shipmill script specs same-approval` and the merge gate leave out a spec's Issues and Verification sections, which are filled in after the approval, so a stacked spec isn't asked again when its base lands them; a heading or a criterion's line added there still asks, and so do an empty section added and a section moved, which read as format (#2967)
- A decision a spec's pull request claimed reads as the same one once main lands it under another number with the same title and fields, so the spec isn't asked again (#3143)
- A `project` or `opportunity` move, or a `goal-plan answer`, that stopped after its relay is finished by the same command again: it makes the label or the close that is left and posts no second relay. The failure lists what was written in `written` (S-171-3, #3524)
- The same `goal-plan answer`, `decision veto` or move given twice posts one relay: the second says `already posted` and exits 0. A plan answer is posted even when a decision note says the same, since a note moves no plan (#3226)
- A refusal names the rule in force: `NO_DECIDED_COMMENT`, `NOT_READ_BACK`, `RELAY_UNCOUNTED` and `FORK_FIRST` named D-93, D-103 and D-218, which later decisions replaced (#3242)

## [0.410.0] - 2026-12-25

### Fixed

- The comment that hands the maintainer a `never` zone's pull request gives a merge command with its origin lines, so that hand merge no longer counts as `unknown` (#2631)
- A deleted or moved issue no longer fails the triage read when it is a self-found issue whose reactions the read asks for: it drops out, as any other issue read by number does. The watch now reads every open pull request instead of the first 100, and refuses a list of 1000 or more, which `gh` may have cut (#3486)
- `autonomy`, `window`, `roles`, `usage`, `decide levels`, `state triage`, `state intake`, `state watch`, `items show`, `product show`, `product ids`, `product plans`, `script trends` and `evals check` read the settings at the checkout's top. Run in a subfolder they found no config there and answered as if the repo had none; they now answer as at the top, and refuse a folder that doesn't exist or is in no git checkout (#3489)
- `script fleet queue` runs each repo's triage read in that repo's clone, not in the folder it was started in (#3489)
- Every reader now takes the `land` level from `[autonomy]` alone. The gate, `doctor`, the change classifier and `shipmill upgrade` read `land = "act"` from "merge when green" or "land" in `[agents] prompt` when the config set no agent stage, even from "do not land anything"; they now give the default, `propose`. A repo that relied on those words adds `land = "act"` to `[autonomy]`, and `doctor` warns until a level is set (#3490)
- Triage: a request grouped into another repo's item first and an opportunity of its own repo second reads as grouped into its own repo's (#3491)
- Markers: the App's markers count when `--bot-login` spells its login in another case (#3491)
- State watch: a base branch reading takes the 64-digit commit id of a SHA-256 repository, and an age is never negative (#3491)
- Goals report and state intake: incidents are counted by the config's `[operate] incident_label`, read at `origin/HEAD`, not always by `incident` (#3491)
- Retro: a kept week is measured again when a rule it counts by changes, such as whom to trust (#3491)
- Doctor: the `claim_minutes` check reads the launchd job's `StartInterval`, not a `--every` that nothing reads (#3491)
- A rule's refusal, such as a time without a timezone, ends every command with its message and exit 2, not as an internal error (#3492)
- Trust: a defect in the permission read stops the command instead of reading as no permission (#3492)
- An origin on a host whose name only ends in `github.com`, such as `notgithub.com`, is no GitHub repository (#3492)
- History: a session's `cost_usd` that is no finite number is refused, naming its line (#3492)
- Every rule that reads a triage verdict counts only the verdict markers of trusted authors (D-16) (#3494)
- The gate writes `gate.json`, the record of the sessions it started, to a temporary file and moves it into place, so no reader finds half a file. A malformed one now says to check that no session it names still runs and then to move it aside, never to delete it, and a launch time with no time zone, or a fingerprint or a session that is no string, reads as malformed (#3495)
- Reads of GitHub that stopped short without saying so now read to the end or fail. An error on an issue that waits by a recorded line no longer drops its wait, an issue keeps its blockers past the first 20, a plan held until a release sees the release behind any number of newer tags, and a page with no cursor to go on from fails the read instead of being asked for again (#3496)
- `status` reads an issue's state by the same settings as `state watch` and `items show`: `[agents] parked_days`, the self-found hold's date and the product's home, which it left out, so a parked issue read TRIAGED there and PARKED_DUE in the watch (#3505)
- `decision answer` stopped halfway exits 2 with `written`, the relay's URL, and the same command again takes the label off without posting a second relay (S-171-3, #3509)
- `decision answer` given twice posts one relay: the second says `already posted` with its URL and exits 0. `decision note` does the same when the newest record on the item already holds the same choice by the same person (#3226)
- Item cache: a read begun before a write and ended after it, in the same process or another, no longer brings back or serves the item as it was before the write, and a list read that finishes late no longer replaces a newer one; a locked or damaged cache is a shipmill error naming the file, and processes that first open it at once all open it (S-171-45, #3510)
- The merge gate says why a `shipmill` command it runs refused, not what uvx wrote on stderr (#3513)
- A fork's approved pull request that the land window holds no longer holds every other pull request into its base, a fork named beside another pull request is judged once, and the fix for a fork's head missing from the checkout fetches that head (#3260)
- `shipmill gh pr merge` adds the queued label only for a land window hold, and refuses `GATE_NO_VERDICT` for a QUEUED it can't explain (#3260)
- `state triage`, `items show`, `state upstream` and the watch read whether a needs-decision question is answered by one rule: an answer or a relay that names another question, or a relay in the name of someone who is no maintainer, no longer answers it and leaves an earlier answer standing. An item that read answered by one may ask again once (#3514)
- A maintainer's veto that quotes an agent's line counts for the triage read and the merge gate where the App is set (#3514)
- `state triage` and `items show` read a question that repeats an answered one as answered, as the merge gate does. The item cache keeps a hash of each ask a question names, so its schema rises to 28 and each cache is read once more in full (#3514)
- `shipmill state watch` names what stopped its chain walk: an unexpected error is a CHAIN_UNREADABLE row with the error's type and message, its traceback on stderr (#3519)
- `shipmill link`, and a pool's take, report a link that ends in any unexpected error as failed, exit 1 with its traceback, where one other than an `OSError` stopped the whole command (#2858)
- A readings comment counts in the hold rules only from the App or, where no App is set, a trusted author, so an outsider's can no longer hold an item or undo a reading (#3015)
- `readings record` stopped between two comments exits 2 with `written`, the URLs of those it wrote, and the same command again makes the writes that are left (S-171-3, #3521)
- `readings record` and `readings show` refuse a page of comments that names no next cursor, where they read the first page again without end (#3521)
- `shipmill claim` whose new ref GitHub created without answering reads as claimed, and any other failed claim names the `--holder` to run it again with, so a rerun never meets its own claim as another holder's (#3523)
- `github-issue-resolve` claims an issue with `--build` in a session the gate didn't start, and stops naming what holds it (#3217)
- `items show`, `review history` and `script trends` refuse a config that is not UTF-8 text by its name instead of ending in `INTERNAL` (#3536)
- `decide classify` and `decide record` find the checkout's top from a subfolder, where `decide classify` lost the decisions that may cover the change and `decide record` found no settings (#3536)
- Goals report and state intake: blocker issues are counted by the config's `[gates] blocker_label`, read at `origin/HEAD`, not always by `release-blocker`; with the gate off, none is (#3553)

### Added

- `shipmill pool review --json` lists the self-found issues the triage read holds under `held`, proposes `held-stale` for one not updated for 30 days within the review's caps (least recently updated first), and notices a 30-day crossing from the list read alone; `shipmill pool take` closes a `held-stale` issue as not planned, with the decided comment and label at `notify` and `ask` (#3324)

### Changed

- A test now holds that no function of `domain` takes or gives a raw JSON mapping beyond a list of today's exceptions that may only shrink, and the item rules `verdicts_seen`, `checks_text`, `trusted_verdict` and `direction_gone` no longer take the triage marker that spec 160's verdict pair replaced; nothing they read or print changes (#3430)
- Spec 171 lists its 27 build issues, and says that slice 14 closes #3226 and that an unknown config key doesn't stop the merge gate. Spec 158 says when the item cache drops a tombstone since S-171-45, and spec 003 no longer says that `gate.json` is deleted (#3482)
- Spec 171 plans phase 4.2 of the move to v2, the operations: every write shipmill makes on GitHub in a session, from `shipmill decision answer` to `shipmill gh pr merge`, moves to the new core in 27 pull requests. D-228 to D-231 state an answer's rules on its marker alone, in place of D-93, D-85, D-103 and D-180. Nothing changes in this release (spec 171) (#3482)
- Decisions: D-232 ends the reading of `[autonomy] land` from the words of `[agents] prompt`, which D-63 kept until no connected repo relied on it (#3490)
- `decision answer` prints one flat JSON object unless stdout is a terminal or `--text` is given: `ok`, `command`, `item`, `comment`, `dry_run`, `label_removed`, `already` and `lines`, where `--json` gave `operation` and `result`. A refusal is the object every moved command prints, with every broken rule in it, and it exits 2 (S-171-1, S-171-2, #3509)
- Every moved command's refusal says whose move comes next, in `next`: `you`, `maintainer` or `gate` (#3509)
- `decision answer` reads the maintainers from `origin/HEAD`'s config, not the working tree's; where `origin/HEAD` names no commit it refuses before any write, with the two git commands that set it. It refuses a config with a key shipmill doesn't declare or no longer reads, such as `[agents] state_labels`, naming the key and the edit (S-171-48, #3509)
- `shipmill decide classify` and `shipmill decide record` run from the v2 core (spec 171). Each prints JSON unless stdout is a terminal or `--text` is given, with `ok` and `command` beside the keys it had, and a refusal is a JSON object on stdout with exit 2. `decide classify` lists each config key shipmill doesn't know, a removed key included, under `refused` and judges by the rest, so such a key doesn't stop the merge gate's zone check, though a zone `[decisions]` misspells still does; `decide record` refuses one (#3511)
- `decisions.py add --zone` reads `[decisions]` with the same parser as every command, so its refusal of a malformed table is worded as theirs (#3511)
- Who decided a pull request, the trailers that name them, and a change's `Shipmill-Session:` and `Shipmill-Origin:` lines are read and written by the new core; credits and origin lines are the same (spec 171) (#3512)
- The merge gate reads `docs/product.md` by the rule of `shipmill product check`: a direction it refuses on the default branch, a missing section among them, stops the gate with each break named by its file and line, and the maintainer merges the fix by hand (#3513)
- The merge gate and `shipmill decide classify` read the sections of `REVIEW.md` as CommonMark (#3513)
- `shipmill script chains show`, `impact`, `stalled` and `path` run from `shipmill.commands`. Their JSON is one object with `ok` and `command`: `rows` as before, `notes` for what GitHub refused to give, `outcome` (`clear` or `action`) on `show` and `stalled`, `days` on `stalled` and `milestone` on `path`. They print JSON unless stdout is a terminal or `--text` is given, a refusal is the object every command prints, and `path` over a milestone with nothing open prints no rows as JSON. Row fields and exit codes are as they were, save an unexpected error, which is `INTERNAL` and exits 1 (#3519)
- `shipmill script landed` prints one JSON object off a terminal: `landed`, and each commit's `commit`, `subject`, `fate` and `copy`; `--text` prints the lines it printed before. It still exits 1 when a commit didn't land, and a git failure now exits 2, never 1. `shipmill marker render` prints its pair as before, and takes `--json` (spec 171) (#3520)
- `readings record` and `readings show` print one flat JSON object unless stdout is a terminal or `--text` is given. `readings record` gives `ok`, `command`, `item`, `comment`, `dry_run`, `label_removed`, `already`, `lines`, `of`, `replaced` and `dropped`, where `--json` gave `operation` and `result`; `readings show` adds `ok` and `command` to its `item` and `texts`. A refusal is the object every moved command prints, and it exits 2 (S-171-1, S-171-23, #3521)
- `readings record` writes only the readings comments that change: the same reading again writes nothing and says `already` (#3521)
- `shipmill progress --json` prints one flat object: `ok`, `command`, `item`, `comment`, `dry_run`, `label_removed`, `already`, `lines` and `created`, where it nested them under `result` and named the command `operation`. `shipmill gh issue|pr comment <n> --status` runs the same operation and prints the comment's URL, where it printed GitHub's whole answer; a write that fails there exits 2, where it passed on `gh`'s own exit code (#3522)
- `shipmill claim` prints one flat JSON object unless stdout is a terminal or `--text` is given: `ok`, `command`, `item`, `outcome` (`claimed`, `released`, `not claimed`, `held` or `not ready`), `holder`, `until` and `take`, which `--build` fills. `claim --list` prints one object with the list under `claims`, where `--json` printed the bare list. The exit codes stay: 1 when another holder's claim is live or `--build` found the start held (#3523)
- `shipmill claim` reads `[agents] claim_minutes` from `origin/HEAD`'s config, not the working tree's, and refuses a config with a key shipmill doesn't declare or no longer reads (#3523)
- `state watch`, `state triage`, `state intake`, `state upstream`, `items show`, `product plans`, `roles`, `usage`, `script trends` and `review history` read the settings the default branch has, at `origin/HEAD`, not the working tree's, as `status` does, so a branch can't set the rules it is read by. `--config` still wins where a command takes it, and `roles` takes it now. A checkout whose `origin/HEAD` names no commit is refused with the two git commands that set it (#3536)
- `decide levels` reads the config at `origin/HEAD` by default, not the working tree's, as `decide classify` does, so a branch that sets a level is answered with the level it would replace. `--ref` still names another commit (#3546)

## [0.409.0] - 2026-12-25

### Changed

- Spec 169, v2's phase 4.1, is marked built, its Verification naming what proves each criterion, and `docs/v2-architecture.md` section 4.1 lists the commands that phase moved (#2646)

### Fixed

- An accepted opportunity whose goal question is already open no longer starts a product-intake session on every gate tick: while a needs-decision question on it waits for an answer, or it carries the `needs-decision` label, `state intake` notes it `asked which goal it serves` and the watch leaves it out of PLANS. `queue` lists it as before, and an answer that names no open goal makes it an action again (#3170)

## [0.408.0] - 2026-12-25

### Changed

- `shipmill factory` prints one JSON object on one line when stdout is not a terminal, or with `--json`: `checks` and `refused` as before, each check with its `check`, `ok`, `value`, `fixes` and, on the gate's, `state`, beside `ok`, `command`, `repo`, `passed` and the text's `lines`. `passed` is whether every check passed, and sets the exit code, 0 or 1 as before; the object's own `ok` says only that the command answered. `--text`, or a terminal, prints the lines as before. A bad argument, a folder outside git and a repo that isn't origin's are refused as a JSON object with `ok` false and exit 2, and a crash exits 1 with `ok` false, so read `ok` before `checks`. factory reads the checkout's `.github/shipmill.toml` once, and a key shipmill doesn't read, a removed one included, is the error of the gate, github app and checkout checks, naming the key; the others run, and `refused` lists what the settings refused, such as a malformed `[agents] sandbox`. The watch's sections of this host are read in factory's own process (spec 169, S-169-33) (#3376)

## [0.407.0] - 2026-12-24

### Changed

- `shipmill status` prints one JSON object when stdout is not a terminal, or with `--json`, instead of the summary's text or the watch's JSON lines and an AUTONOMY line: `verdict` (`STUCK`, `WAITS ON YOU`, `WORKING` or `IDLE`), `reasons` each with its `text` and `fix`, `working`, the summary's `lines`, `action`, which says whether a row needs action as exit 1 does, the watch's and this host's `rows`, every stage's `autonomy`, this host's `checks` as `factory --json` gives them, and `notes`; `--text`, or a terminal, prints the summary as before, and `--rows` prints the watch's rows, a JSON object off a terminal too. A refusal is a JSON object with `ok` false and exit 2, and a crash exits 1 with `ok` false. status reads `.github/shipmill.toml` once, committed at `origin/HEAD`, so a checkout behind origin reports the autonomy and fixes of origin's config (#3237), and a key shipmill doesn't read, a removed one included, refuses the run with exit 2 naming the key; a checkout whose `origin/HEAD` names no commit is refused naming `git remote set-head origin --auto`. A level comes from `[autonomy]` alone, never a word of `[agents] prompt`. The watch, its host sections and triage are read in status's own process, and `--item`, `--summary` and `--full` are refused as JSON objects (spec 169, S-169-31) (#3374)

## [0.406.0] - 2026-12-24

### Changed

- `shipmill script fleet` `report`, `queue` and `overview` print one JSON object when stdout is not a terminal, or with `--json`, and the table on one, or with `--text`. Each object says in `outcome` (`clear`, `action` or `failed`) what the exit code says; a report's row gains `action`, and its `metrics` is null without `--metrics`; the queue's object always holds `order` and `impact_error`, and each item `holds`, null without `--order impact`. A refusal (the fleet file, an argument, a login) is a JSON object with exit 2 instead of a line on stderr. A repo whose `.github/shipmill.toml` shipmill can't read, or whose roles name no maintainer, gets a `REPO_ERROR` and the others are still shown, with exit 2. A watch row that carries `expedite`, `impact` or `start` no longer reads as a failed check, and `--metrics` over repos that measure different things prints `-` where a repo lacks a measure instead of stopping. `overview` reads every repo's report, then every repo's queue. An abbreviated flag is refused, and `fleet.py` loaded as a module holds no names (spec 169, S-169-32) (#3375)

## [0.405.0] - 2026-12-24

### Changed

- `shipmill state watch` prints one JSON object when stdout is not a terminal, or with `--json`, instead of a JSON line per row, and the table on one, or with `--text`: `rows` holds the rows with the keys they had, `notes` the lines that went to stderr, and `action` says whether a row needs one, as exit 1 does. A refusal is a JSON object with exit 2 and no notes, and `status`, `factory`, `fleet` and the gate no longer take a crash of the watch, which exits 1 too, for a report with rows to act on. A `.github/shipmill.toml` that shipmill can't read refuses every read but `--host` before any call to GitHub. The land window is read in the watch's own process, so PYPI_WAIT no longer stands in for it; `[trends]`' newest bucket ends at `--now`; and a word of `[agents] prompt` sets no level in TRIAGE_MODE. `--repo` names the checkout, with `--repo-dir` kept as its second name, and an abbreviated flag is refused. `watch_state.py` loaded as a module holds no names (spec 169, S-169-30) (#3373)

## [0.404.0] - 2026-12-24

### Changed

- `tests/test_v2_names.py` holds one class name per area of `domain`: a name declared twice in one area, the base counting as one, fails unless `REPEATED` lists it with its modules and why, and an entry whose name its area declares once fails, so the list only shrinks (spec 170, slice 3) (#3454)

## [0.403.0] - 2026-12-24

### Changed

- The implementer's and the reviewer's final reports end with a "Found, not done" section, one line per problem the agent noticed and did not fix, and github-issue-triage and github-pr-triage give each line one outcome: a link to the open issue that covers it, a new issue, or dropped with a reason. The agent that found it never files it (#3470)

## [0.402.0] - 2026-12-24

### Changed

- `script retro findings`, `proposal` and `dedupe` print one JSON object with `ok` and `command` when stdout is not a terminal, or their lines with `--text`; a refusal is JSON on stdout with `ok` false and its `refusals`, exit 2. `findings` adds `repo` beside `window`, `findings` and `proposed`, its window's times with their UTC offset; `proposal` gives `outcome` (`new`, `duplicate` or `full`), `title`, `duplicate` and `waiting`, still exit 1 for a duplicate or a full pool; `dedupe` gives `outcome` and `verdicts` in place of a JSON line per title, still exit 1 when a title is filed or declined, and refuses an empty or repeated title before any read. `findings` and `proposal` trust an author GitHub shows as NONE who has write access (D-223). `retro.py` runs `shipmill script retro` with its arguments and holds no names (#3368)
- `shipmill state intake` and `shipmill product plans` print one JSON object when stdout is not a terminal, or with `--json`, instead of a JSON line per row (`product plans` printed text), and the lines on one, or with `--text`: `rows` holds the requests and opportunities, `plans`, `heads`, `goals` and `reports` what `--plans`, `--projects` and `--goals` add, null when not asked; `outcomes` and `projects` hold the product's counts under their limits; `notes` holds the lines that went to stderr; and `action` says whether a row needs one, as exit 1 does. A refusal is a JSON object with exit 2. In a checkout, a `.github/shipmill.toml` or `docs/product.md` that shipmill can't read refuses the run before any call to GitHub, and a direction's file that is a link in git is refused, not followed. `--tool` is gone, since the direction is read with no other shipmill, and `--stale-report`, which nothing has passed since D-165: either exits 2. `intake_state.py` loaded as a module holds no names (spec 169, S-169-26) (#3370)
- The rules of the watch's other tiers, its host rows and its direction, upgrade and operate rows (`shipmill.state.watch`) stand in `domain`, and the reads they need in `forge` and `store`. Every row reads and prints as before. The regular-expression readers of `.github/shipmill.toml` for Python 3.10 that only the watch held are gone: nothing ran them, since the package needs Python 3.14 (spec 169) (#3373)

## [0.401.1] - 2026-12-24

### Fixed

- `state intake --plans`: a plan accepted in part, or one with a Work item an accepted opportunity carries, no longer costs a read of every `project` issue on each pass, since such an item is never filed (G-15) (#2991)

## [0.401.0] - 2026-12-24

### Changed

- `shipmill state upstream` and `shipmill script shipped` print one JSON object when stdout is not a terminal, or with `--json`, instead of a JSON line per row, and a line per row on one, or with `--text`. `state upstream` has `home`, `rows` with each report's `ref`, `state` and `note` as before, and `action`, whether a report needs the coordinator, as exit 1 says. `script shipped` has the release's `tag` and `stage`, `fixed` with each closed issue's `number`, `tag`, `stage` and `source` as before and its `title`, `open` with the ones still open, and `notes` with what went to stderr. A refusal is a JSON object with exit 2, and `upstream_state.py` and `shipped.py` loaded as modules hold no names. `state upstream` reads the whole `.github/shipmill.toml`, so a config that shipmill can't read refuses it (spec 169, S-169-20) (#3364)
- v2's `domain` package is now a base (`errors`, `grammar`, `reference`, `author`, `leaks`) and five areas, `domain/marks/`, `domain/items/`, `domain/gate/`, `domain/measures/` and `domain/release/`, each module moved under its own name (`measures.py` as `domain/measures/weekly.py`), and the import test holds which area may import which; no command, flag or output changes (spec 170) (#3453)

### Fixed

- The test of the names `shipmill.policy` exports passes when its file runs alone, whatever ran before it (#3451)

## [0.400.0] - 2026-12-24

### Changed

- `items show` runs from v2's `commands/` (spec 169, slice 6). Its JSON starts with `ok` and `command`, then holds the item graph as before, and its text is unchanged. An item that can't be read, or an item cache that can't open, now exits 2 instead of 1, and every refusal prints the refusal object on stdout, as each moved command does (#3361)
- `items show` reads `.github/shipmill.toml` strictly: a retired key such as `[agents] notify` or `remind_hours`, or a config with no `name` or `mode`, is refused by name; `shipmill upgrade` rewrites the retired ones. `claim N --build` and `progress N --holds` still take them (#3361)
- `shipmill state triage` prints one JSON object when stdout is not a terminal, or with `--json`, instead of a JSON line per issue, and a line per issue on one, or with `--text`: `rows` holds the fields each line had, each null, or false for a flag, where the line left it out; `room` holds the last line of `--wip`, else null; `notes` holds the lines that went to stderr; and `action` says whether a row needs one, as exit 1 does. `--states` prints its table the same way. A refusal is a JSON object with exit 2. `--patch` no longer needs `--json`, and `triage_state.py` loaded as a module holds no names. In a checkout, a `.github/shipmill.toml` or `docs/product.md` that shipmill can't read refuses the read; with the new `--config FILE` that config is checked in the checkout's place, and the watch, the fleet queue, intake and `shipmill status` pass the one they read (spec 169, S-169-19) (#3363)
- `script retro gather` and `goals report` run on one read, and print JSON when stdout is not a terminal, or lines with `--text`; a failure is JSON on stdout with its refusals, still exit 2. `goals`, `decisions` and `reviews` are always there, null when not asked for; a goal's `grew_most` is null unless it missed a lead-time target, and holds a null `measure` when no stage compares; a decision proposal's `from` and `to` are `before` and `after`. `retro.py gather` is gone: run `shipmill script retro gather` with the same arguments; `retro.py` keeps `findings`, `proposal` and `dedupe` (#3367)
- `script retro gather --decisions` reads the whole config strictly, as every moved command does: a key a release took out is refused by name until `shipmill upgrade` removes it (#3367)
- The watch's tiers 1 to 3 (`watch_state.py --tier 1`, `2` and `3`, which the gate runs on each tick) read `.github/shipmill.toml` once and whole, as `shipmill` itself does: a key it doesn't know, `[agents] notify` and `remind_hours` among them, or a missing required key now ends the read with exit 2, naming the key and the fix, where the tier read past it. `shipmill upgrade` drops the two old keys. Every row reads and prints as before (spec 169) (#3372)
- `decide levels`, `autonomy`, `window`, `roles`, `usage`, `product show` and `product ids` run from `commands/` (spec 169, slice 23). Off a terminal they print one line of JSON with `ok` and `command` first, and text with `--text`; `roles --flags` and `product ids` stay bare text unless `--json` is given. A refusal is a JSON object with `ok: false` on stdout, exit 2, no longer a line on stderr. They load `.github/shipmill.toml` strictly: a removed or deprecated key, or any other break, exits 2 naming the fix, where the first was dropped with a warning; for an old key `shipmill upgrade` lists the edit that removes it; `roles`, `usage` and `product show` (goals or non-goals without `--local`, or a goal with a `serves:` line) need the whole file valid, `name` and `mode` included. `autonomy` and `decide levels` read no `land` level from `[agents] prompt`: run `shipmill upgrade --apply agent-autonomy` to keep it. `product show --json` gives null for a section not asked (#3377)
- `shipmill review history` prints one JSON object with `ok` and `command` when stdout is not a terminal, or with `--json`; a script that reads its text adds `--text`. The items and their keys are the same. A refusal is an object on stdout, still exit 2. It reads `.github/shipmill.toml` strictly, so a key `shipmill upgrade` removes, such as `[agents] notify` or `remind_hours`, is refused (spec 169, S-169-38) (#3418)

### Fixed

- `script intake`'s goal report names the gather's own reason when it refuses, instead of an empty one (#3367)
- `state triage`, `state intake`, `script fleet` and `state watch` name why `product show`, `roles` or `window` refused; since those commands moved to `commands/` the reason they printed was empty (#3415)

## [0.399.0] - 2026-12-24

### Changed

- A command's own pure logic now lives in a helper package beside the commands, `commands/_<owner>/`, which is never a command and which only its owners import (spec 170 section 3, D-226): the gate's load chart moves to `commands/_history/chart.py`, the eval case and a run's result to `commands/_evals/`, and the types of `states`' counts to `commands/_states/counts.py`, while the sums and labels only its text reads move to its view; `history --chart`, `states` and the `evals` commands print what they printed (#3452)

## [0.398.0] - 2026-12-24

### Changed

- Spec 170 lists its three build issues, #3452 to #3454, one per slice (#3431)

## [0.397.1] - 2026-12-24

### Fixed

- `shipmill script fleet` `report`, `queue` and `overview` turn a repo's check that exits 0 or 1 but prints what fleet can't read into that repo's `REPO_ERROR` row, naming the step and the first line of the error, and still report the other repos, exiting 2; before, the whole run stopped with one `error:` line and no rows. A malformed fleet file, a bad argument or a login that can't be read still stops the run (#3446)

## [0.397.0] - 2026-12-24

### Changed

- shipmill's own CI runs a pull request's tests from the test map: `check` and `pytest-2` to `pytest-4` restore the newest map and pass `--test-map-select` on a pull request alone, while a push to main, a run by hand and a release's call still run the full suite; on a push to main, a pytest job that failed names each failed test the selection would have left out (`selection miss: <test id>`) from the map saved for the commit's parent (spec 164) (#3158)

### Fixed

- A gate session's prompt names every issue and pull request of the item it hands, a whole item's too, not only a cut item's, so a session handed open pull requests under an issue-triage prompt knows which ones to review (#3447)

## [0.396.0] - 2026-12-24

### Added

- CLI: `shipmill spec adopt <PR> [--dry-run]` names the feature issue of a spec pull request the App opened before the `item spec_for=` pair existed. It checks the pull request, its spec and the issue, then writes the pair into the body, so the thread, the approval and the reviews stay (#3441)

### Fixed

- Merge gate: `SPEC_NO_ISSUE` on shipmill's own pull request body names `shipmill spec adopt`, not `readings record`, which always refuses that body, so an approved spec pull request from before the pair can land (#3441)

## [0.395.0] - 2026-12-24

### Changed

- A test now checks the claim that every reader uses the domain's one derivation (D-191) while spec 169 moves the readers: `tests/test_v2_derive_readers.py` lists each module that still derives an item's state or holder with the old rules rather than `derive` (`DERIVES_ALONE`), and each one outside `forge` and `store` that reads items through the forge without `ItemSource` (`READS_FORGE_ALONE`). Each entry names the slice or phase that removes it. A new such module fails the test, and so does an entry that no longer applies (#3429)

## [0.394.0] - 2026-12-24

### Changed

- `state triage` reads an issue that shipmill's own `waits-on` comment holds as BLOCKED, with or without the `text-wait` label. It read HOLD_UNLINKED without the label, and NEEDS_PR or NEW in a read with no `--bot-login`. A project's check issue held that way reads VERIFY_DUE, CHECK_FAILED or WITH_PERSON once the item it waits on closes; it stayed BLOCKED (#3362)
- `state triage` takes a commit line that starts `Fixes #09` as closing issue 9, as the merge gate does (#3362)
- The triage read's rules live in `domain` and its reads of GitHub in `forge`; `state/triage.py` imports each name back (spec 169) (#3362)

### Fixed

- A comment whose id GitHub gives in a shape the model refuses holds its own issue UNREAD and no longer ends the whole triage read (#3108)

## [0.393.0] - 2026-12-24

### Changed

- v2's reads (spec 169, slice 5): the triage rules' reads of a repo, its tags, compares, direction history, decided pull requests and the two logins, have one protocol, `domain.RepoReads`: `forge/repo_reads.py` reads them live, `store/answers.py` keeps each for the `max_age` asked for, and `RuleReads` in `domain/item_rules.py` derives what the rules ask. `items show` reads through them; its first run after the upgrade reads those answers from GitHub once more, and its answers don't change (#3360)
- `shipmill script plans check` and `items` print one JSON object when stdout is not a terminal, or with `--json`, and labelled text on one, or with `--text`: `check` an `outcome` (`well formed`, or `broken` with exit 2) and its `problems`, each a `file`, `line` and `rule`, instead of lines on stderr; `items` the `plan` and its `items`, which hold the fields each JSON line had. A check needs a direction that `shipmill product check` passes, and `items` counts an author with write access whose association reads NONE (D-223) (spec 169, S-169-27) (#3369)

## [0.392.0] - 2026-12-24

### Fixed

- `state watch --snapshot` takes the gate's snapshot when a row carries start holds, so a gate session no longer reads the whole state again (#3035)

### Changed

- The start record's types are `domain/start_record.py`'s, which `start.py` imports back; every record reads and prints as before (spec 169) (#3416)

## [0.391.0] - 2026-12-23

### Added

- The self-found hold's read side (spec 165): with `[agents] self_found_held_since` set, the gate passes it to the triage read as `--self-found-since`, and an open issue the App filed itself in a gate session on or after that date, outside accepted work, reads BLOCKED `self-found, held until the maintainer accepts it` until a `+1` on its body by the maintainer; its start record carries a `found` hold, which `shipmill items show` names with the maintainer as its holder. The triage read asks for the `+1` reactions only of those issues, in a query of its own, and its other queries are unchanged without the key; the item cache keeps the reacting logins (#3323)

### Changed

- Spec 169 moves `review history` in a slice of its own, reads a goal's plan through `domain.goal_plan`, has slices 12 and 16 wait for the mark readers, and deletes `item_graph.py` with `items show` (#3341)
- v2's reads (spec 169, slice 4): the triage rules and the state table are declared in `domain/item_rules.py`, and what they read of an item's text in `domain/item_text.py`; `item_rules.py` and `forge/item_facts.py` import the names back, `domain.triage_states` no longer reaches the old tree, and no command's output changes (#3359)
- The watch's row is one type, `domain/watch_row.py`, which `shipmill gate` walks as the watch made it; every row reads and prints as before. A `handed.json` the gate never writes is refused in the gate's own words (spec 169) (#3371)
- `shipmill evals check` and `shipmill evals compare` print one JSON object with `ok`, `command` and `outcome` when stdout is not a terminal, or with `--json`, and labelled text on one, or with `--text`, instead of their own lines; `evals explain` still prints its Markdown, or an object holding it with `--json`. Exit codes are the same: 1 when a case breaks a rule or a run is worse, 2 on a malformed input, now printed as a refusal object on stdout (spec 169, S-169-35) (#3378)
- `leaks check` and `leaks push` print JSON on stdout when it is not a terminal, and a check that couldn't run is JSON there too. A finding is `ok: true` with `outcome: found`, still exit 2; `--text` prints the refusal or the warnings as before, now on stdout. The delivery hook reads the JSON, and still reads an older version's text (#3379)
- Decisions: D-225 records that a fork's approved pull request holds no base while an item it waits on is open, refining D-218 and D-219 (#3400)

### Fixed

- The leak check prints `…` for a secret in the place a finding names, such as a file's path or the name `--field` gives, and `leaks check` and `leaks push` do the same in the text of an error, such as a ref that doesn't exist (#3379)
- pr_gate: a fork's approved pull request that waits on an item still open no longer holds its base, so the pull request it waits on, and every other one, can land first (#3385)
- Under `land = "propose"`, a pull request labelled `shipmill-ready` that is also in the land window's queue waits on a person's merge (`TO_MERGE`) instead of reading `LAND_DUE`, which handed it to an agent's session (#3417)

## [0.390.0] - 2026-12-23

### Changed

- `shipmill history` and `shipmill states` run from v2's `commands/` (spec 169, slice 11), start without the gate or the old CLI, and print JSON when stdout is not a terminal, `--text` for the lines. Their JSON has a new shape: each answer is one object with `ok` and `command` first; `history` gains `until`, a limit end's `unpushed` is null on every other session's end, `--chart` answers with `wrote`, and `--follow` prints one object per line with `repo`, null without `--fleet`, and one with `since` alone for a gate with no tick yet. No key was removed. A refusal is `{"ok": false, "command": ..., "refusals": [...]}` on stdout with exit 2. `states --add` reads a file with or without `ok` and `command`, so it takes an older release's; an older release refuses a new one's, so update the host that sums first (#3365)
- `shipmill states` refuses a row named by no triage state or kind in its table too, as `--json` did, since it might be an item's text (#3365)
- `script metrics` and `script trends` print JSON when stdout is not a terminal, or a line per measure or series with `--text`, and a failure is JSON on stdout with its refusals, still exit 2. Each measure's JSON gains `detail`, and always holds its own counts, zero or null with no data; `--markdown` stays. `metrics.py` and `trends.py` run the commands with the same arguments, but no script can load them for their names (#3366)
- `script trends` reads the whole config strictly, as every moved command does: a key a release took out, such as `[notices]` or `[agents] notify`, is refused by name until `shipmill upgrade` removes it, and with `[trends]` set the watch's full report stops on it too (#3366)

### Fixed

- `shipmill history` prints the ticks in a row that only waited on one session as one line, from the first's start to the last's end, instead of a `RUNNING` line per tick; a line of its own begins where another tick comes between them or the session's log stops growing. `--json` and `--follow` keep one record per tick (#2861)
- `script metrics` counts only a pull request merged into the repo's default branch as a merge, so a stacked pull request merged into the branch below it no longer counts twice (#2750)

## [0.389.0] - 2026-12-23

### Changed

- v2's reads (spec 169, slice 3): one reader each for a closing keyword, in the three readings D-79 keeps (`domain.closing`), a pull request's `## Plan` section (`domain.plan_section`) and the direction (`policy.direction`), each held to today's readers on the same texts, with the texts it reads differently in `docs/v2-cases/text-readers.md`; no command uses them yet, so nothing it prints changes (#3357)

### Fixed

- The watch, the triage read and `items show` no longer wait on the maintainer for a question that was withdrawn: they read the item by the question before it, as `pr_gate.py` and `shipmill decision answer` do (D-182) (#3386)

## [0.388.0] - 2026-12-23

### Changed

- Spec 169 lists its 26 build issues, and spec 155 gives `budget spend` and the retry policy page to the first of them (#3341)
- v2's reads (spec 169, slice 4a): the nine modules that read shipmill's marks (`agent_marker`, `command_marks`, `item_marks`, `plan_marks`, `plan_rule`, `question_family`, `readings`, `thread_marks` and `verdicts`) are declared in `domain/`; each old module imports its names back, `readings.py` keeps `readings record` and `readings show`, and no command's output changes (#3403)

### Added

- Six config upgrades take out the old keys that had none: `drop-notices` (`[notices]`) and, under `[agents]`, `drop-agents-plugin-update`, `drop-agents-credit`, `drop-agents-notify`, `drop-agents-remind-hours` and `drop-agents-state-labels`. A repo that sets one of the keys gets an upgrade issue for it, as for any upgrade; accept it, since a coming release's commands refuse a config that still sets one. None changes what shipmill does in the repo: `credit = "decider"` becomes `author = "app"` where it names the decider of a merge, and the other keys go with no line in their place (#3356)

### Fixed

- A veto relayed with `shipmill decision veto` on a pull request now reads as the maintainer's own in the watch and in `items show`, open or merged, as `pr_gate.py` already read it (D-103) (#3382)
- A maintainer's comment on a pull request that answers its question in their own words now goes to a session to read, instead of the pull request still waiting on the maintainer; one on a merged pull request after its decision, which may be a veto, reads `VETOED` as on a closed issue (#3384)

## [0.387.0] - 2026-12-23

### Changed

- Spec 169 moves the mark readers in a slice of their own before `item_rules`, never keeps the direction, and lets a wait hold an issue with no `text-wait` label (#3341)
- The `shipmill` console script starts at `shipmill.commands.entry`, which runs a command moved to v2's core without loading the old CLI; every other command runs as before, and `shipmill --help` lists both (spec 169, D-224) (#3355)
- The types of the gate's records (the tick, the ticks, the sessions, the handed list) are in `domain/gate_records.py` and their codec in `store/gate_records.py`; the files a running gate keeps read and write as before (spec 169) (#3358)

### Added

- `shipmill budget spend` sums what shipmill's own gh calls spent of GitHub's limits on this host: calls, GraphQL points, REST requests, refusals and time waited, by caller, command or bucket, over up to the 7 days its call ledger keeps (spec 155) (#3355)

### Fixed

- Gate: a pull request due to land from the land window's queue (LAND_DUE) is no longer handed to a second session while a live session or another holder's claim holds it, and the session that lands it claims it (#3383)
- A project's check issue no longer reads as due while a part of the project couldn't be read: the part counts as open, as a parent's unread child does (#3387)
- `items show` and the gate's check count the App's `waits-on` comment on a project's check issue, on an upstream report and in a loop of issues without the `text-wait` label too, as the triage read's text does (S-160-23) (#3388)

## [0.386.1] - 2026-12-23

### Fixed

- GitHub calls: `gh issue close`, `issue reopen`, `pr close` and `pr reopen` with a comment given as `-c` never run again after an ambiguous failure, so the comment is posted once (#3343)
- Item reads: an issue's full read keeps every pull request its timeline links, past the first 50 events (#3344)
- Call ledger: a GraphQL call is charged the drop in remaining points only when no other call moved the bucket's record while it ran, so overlapping calls are no longer charged the same points; otherwise its cost is unknown (#3347)

## [0.386.0] - 2026-12-23

### Changed

- Spec 166's text says what phase 4.0 built: the import test's `ALLOWED` entries, where decision, plan, changelog, environment, the land window's rule and the listing's types are, that `domain.RepoReads` is implemented in phase 4.1, and `product.parse_end`; no criterion changes (#3340)
- Write the spec for v2 phase 4.1, the reads: which commands move to the core, the pieces they share, and 25 slices that mostly run in parallel (spec 169, D-224) (#3341)

### Fixed

- `[publish] tag_message` and `release_title` are checked when the config is read: a template that can't be formatted with `{name}` and `{version}`, such as `{nme}` or an unclosed `{name`, is refused naming the key, where it failed only after the release commit was pushed (#3345)
- An `after_stamp` command with an unclosed quote and a `schedule` window whose zone is a path, such as `/UTC` or `../UTC`, are refused as config errors that say what was given and exit 2, where each ended in a bare `ValueError` (#3346)
- shipmill's own tests no longer read or write the host's real state: each `shipmill history` run takes a state folder of its own, so a host with a real gate pause passes them; the tests that ran gh on the host's budget and call ledger (the decider's `pr create`, the stdin feed, the chain views' permission read and three `doctor` runs) take their own state folder or a stand-in for GitHub; and the factory test no longer pins `CalledProcessError`'s wording, which Python 3.15 changed (#3348)

## [0.385.0] - 2026-12-23

### Fixed

- Gate: a pull request whose question was answered while the asking session still ran is handed again on the next tick, not after `retry_hours`, when the answer had already taken the `needs-decision` label off (#1447)
- Markers and references: a number longer than 18 digits is refused as malformed, like any other value off the grammar

### Changed

- v2's core, two concepts phase 4.0 left in the old modules (spec 166): the label registry is `domain.label_registry`, its patterns `domain.grammar`'s, and the land window's one rule is `domain.window`; `label_registry.py` and `model.py` import every name back and declare nothing of their own, and no command's output changes (#3336)

## [0.384.0] - 2026-12-23

### Changed

- v2's core, build 11, the last (spec 166, now built): `views.View` declares one view per result type, and `present` is a package and a generic renderer that imports only its own `Result` and `views.View`, escaping text with a table, not a regex; the item graph's text trees are its view's, `views.GRAPH`, and the still-open list `progress N --holds` writes is `progress`'s; no command's output changes (#3277)

## [0.383.0] - 2026-12-23

### Changed

- v2's core, build 4 (spec 166): the goal, the direction's reads, the goal's state and the item graph are `domain/` modules, with the graph's filters and their walk (`items show --view`), the release lane and the version; a goal's end is typed fields, its date and reason, which the item cache keeps as such (its schema moves to 26, so the cache is read again once); `views.GraphView` is `ItemGraphFilter`; the old modules import each name back, and no command's output changes (#3270)

### Fixed

- An organization member whose membership is private is no longer an outsider to the gate: where GitHub's author association reads NONE or CONTRIBUTOR to the token that asks, the repo's permission read decides, and write, maintain or admin access trusts the author (D-223, refining D-16), read once per author per run and failing closed, so the gate, `items show` and the scripts give one answer whichever token reads; `doctor` names a person whose permission the App's token can't read, with the workaround (#3299)

### Added

- `[agents] self_found_held_since`, a TOML date that will turn on spec 165's self-found hold; without `[agents] app_id` the key is refused, naming it and why, and the rest of the config still loads. `shipmill gh issue create` now opens every issue body it files with a `filed origin=gate|steered` pair, placed under any `item` pair the body opens with. A body that already holds a `filed` pair is refused with `WRITER_BY_OPERATION` before gh runs (#3322)

## [0.382.0] - 2026-12-23

### Changed

- Spec 165's Issues section names its build issues #3322, #3323, #3324 and #3325

## [0.381.0] - 2026-12-23

### Added

- The test-map workflow, `.github/workflows/test-map.yml`, builds the test map on every push to main and by hand: the full suite in 4 shards under `--test-map-build` with `COVERAGE_CORE=ctrace`, its parts combined by `python -m tests.testmap combine` into `test-map.json.gz` and saved to the actions cache under `test-map-v<format>-<sha>`; a shard passes on pytest's exit 0 or 1 and fails on any other, and the combine fails on a missing or mismatched part, spec 164 (#3156)

## [0.380.0] - 2026-12-23

### Changed

- shipmill's own gh calls that ran outside the call path now go through it: `shipmill gh`'s reads before a write, its writes fed the stdin it read, its `issue create`, a component's `--product` read, the gate's login read and the pre-check's conditional reads each run by spec 155's rules and leave a line in the host's call ledger, the skill scripts' lines name the script, and each App token carries its bucket beside it, so its calls count against the App's budget. A comment, an issue or a pull request shipmill creates this way ends with a `call` marker under the line `Sent as write <id>.`, and a write that failed on a cut connection or a 5xx is read back by that marker before it is sent again, so it is never posted twice (#3276)

## [0.379.0] - 2026-12-22

### Changed

- A session that leaves a handed build issue unstarted for an ordering rule of a merged spec the start predicate doesn't read now records the wait with `shipmill wait <left> --on <the build issue in progress>`, as the spec gate's "Dispatch the build" and both triage skills say, and the gate's walk ends an issue's hand once every item it depends on closed after the hand, so the left build is handed on the first walk after the build it waited on merges instead of a day later (spec 168) (#3304)

## [0.378.0] - 2026-12-22

### Added

- shipmill's own test suite runs only the tests a diff can reach under `pytest --test-map-select <map>`: it diffs the map's commit against the checked-out commit and keeps a test whose function changed, that loads a name changed at module level (followed through imports, re-exports, derived names and classes), whose test module or helper changed, that opened the changed path, or that always runs (it spawned Python or ran `git` on the checkout, has no data, or failed in the map's run); the harness, the dependencies, the CI workflows, a `.py` file outside the measured folders, and a missing, mismatched, unparsable or non-ancestor map run the full suite, naming why; one summary line comes before the tests, each kept test's rule under `-v`, `--shard` splits the kept tests as before, and a shard keeping none passes (spec 164) (#3157)

## [0.377.0] - 2026-12-22

### Changed

- v2's core, build 6 (spec 166): `policy` is a package holding the config's settings types and their parsers, lifted from `policy.py`, `config.py`, `agents.py`, `autonomy.py`, `decide.py`, `environments.py`, `sandbox.py`, `land_window.py`, `downstream.py`, `requires.py`, `schedule.py` and `roadmap.py`, each of which imports its names back; `policy.load` reads the whole config strictly into one `policy.Settings`, refusing a key no parser declares, the removed and deprecated keys included, with `policy.Invalid` naming the key and the fix, and reads `[autonomy]` alone for the levels, `policy.raw` reads a config's TOML with no check, and a malformed `[agents.sandbox]` key is a coded `policy.RefusedKey` in the settings. No command reads `policy.load` yet: the old reader keeps its deprecation path through `refused.py`, so every config loads as before, with the same refusals and messages, and no command's output changes (#3272)

## [0.376.0] - 2026-12-22

### Changed

- Landing: an accepted `scope` answer is no longer asked again after a review fix or a conflict-resolving merge of main that touches only files the answered head already changed. Until the new head's independent review is recorded the pull request reads UNREVIEWED instead of NEEDS_DECISION, so nothing is asked; once the review passes it reads `answer carried over from <sha7>: no file beyond the answered ones, and the review of <sha7> passed`, and a refusing review asks again (#3292)

## [0.375.0] - 2026-12-22

### Changed

- v2's core, build 5 (spec 166): the operations' base types are `ops/` modules: `ops.Code` with its rule sources and a new `INTERNAL`, an unexpected failure's code that no `Refused` carries, `Refusal`, `Refused`, `Next`, `Done` holding `touched` and `wrote` alone, with `operations.Done` a subclass keeping the old fields, the base result `ops.Result` naming its command, and the verdict store's reader of a stored refusal, which refuses a stored code `Code` doesn't hold; a moved command's refusal prints the refusal object with exit 2 and an unexpected failure the same shape with `INTERNAL` and exit 1, `operations` imports each name back, and no command's output changes (#3271)

## [0.374.0] - 2026-12-21

### Changed

- v2's core, build 9 (spec 166): the gh call path is `forge/` modules: `forge.call` runs every gh call and `gh_call.run` is its shim, the budget is `forge.budget` with its per-bucket record `BudgetRecord` and a held call `BudgetHold`, the call ledger, the kinds with `is_read`, `api_endpoint` and the retry rules (`forge.gh_kind`, which `app_gh` imports), gh_call.py's rules (`forge.gh_call`) and the reading of gh's output (`forge.gh_output`), and `forge.RelationFailed` is named; forge imports no `app_gh` and no `claude_pause`, the host's state folder passed in, the old modules import each name back, and no command's output changes (#3275)

## [0.373.0] - 2026-12-21

### Changed

- Every gh call shipmill's own code makes now runs through one function, `shipmill.gh_call.run`, and spec 114's budget exactly once: retried by its kind (a read, an idempotent write, or a once write), waited for GitHub's primary limit from the answer's headers or GraphQL's own `rateLimit` (never REST `/rate_limit`'s `graphql`), a `session` call's waits capped at 90 s, a reset beyond the bound ending `GitHub's <resource> limit of <bucket> is spent until <time>` with exit 75, and one line per call written to the host's call ledger under `host/github/calls/`; a report's secondary-limit waits (60, 120, 240 s) move from `metrics.py` into the budget, and a `github_limit` pause lifts on GraphQL's own probe; a call whose App token names no bucket yet runs outside the budget, as before, rather than on `host` (spec 155, #2816)

## [0.372.0] - 2026-12-21

### Changed

- v2's core, build 8 (spec 166): GitHub's reads are `forge/` modules: `GitHubReads` and `GitHubDirection` (`forge.reads`), the list read (`forge.item_list`) and the extraction of an item's facts (`forge.item_facts`), whose `issue_facts` and `pull_facts` drop their unused `marker` parameter; the listing's types are `domain.listing`'s, so `store` imports no old module for them, the old modules import each name back, and no command's output changes (#3274)

## [0.371.0] - 2026-12-21

### Changed

- v2's core, build 7 (spec 166): the item cache's tables and codec, the cache, its file and mount checks (`store.files`), the kept answers and the verdict rows are `store/` modules, with `Kept`, the interface of a kept judgment; the store keeps an answer under the key its caller gives and imports no triage read, `GitHubReads` drops its unused `marker` parameter, the old modules import each name back, and no command's output changes (#3273)

## [0.370.0] - 2026-12-21

### Changed

- v2's core, build 3 (spec 166): the item, its facts and changes, kind, label, holder, state, step, link, the walk, the read path and the verdicts are `domain/` modules, with `triage_states`, the start predicate's `Clause`, the `app_of` login rule and the `text-wait` label's name; `domain` declares the `Hub` base and `RepoReads`; the old modules import each name back, and no command's output changes (#3269)

## [0.369.0] - 2026-12-21

### Changed

- v2's core, build 2 (spec 166): the marker registry and its codec are one module, `domain.codec`, with `config_marks`' kinds beside it; the ref, id, login, SHA, stamp, date and owner/name patterns and `RepoName` are `domain.grammar`'s, and the claim message's grammar is `domain.claim`'s; the old modules import each name back, and no command's output changes (#3268)

## [0.368.0] - 2026-12-21

### Changed

- v2's core starts (spec 166, build 1): the packages `domain`, `ops`, `forge`, `store` and `commands`, `cli.run` routing a command `commands.MOVED` names to the core (none yet), `errors.ReleaseError` as `domain.ShipmillError`, and an import test holding the layer rules; no command's output changes (#3267)

## [0.367.0] - 2026-12-21

### Changed

- Spec 166 plans v2's core (phase 4.0): `domain`, the `ops` base, `policy`, `forge`, `store`, `views` and `present` lifted from today's modules with an import test holding the layer rules, in eleven pull requests that change no command's output (D-220, #3254)

## [0.366.0] - 2026-12-21

### Added

- shipmill's own test suite records a test map under `pytest --test-map-build <dir>`: each process writes a part naming, for every test, the functions it ran (by coverage.py's per-test contexts, reduced to the innermost `def`), the checkout paths it opened, the folders it listed, and whether it spawned Python or ran `git` on the checkout, with what a test module's collection and a shared fixture ran given to the tests they serve; without the option nothing of coverage.py is imported (spec 164) (#3155)

## [0.365.0] - 2026-12-20

### Changed

- The specs.py, test_proof.py and watch_state.py tests run their cases in the test's own process, through the package function each shim calls, keeping each script's process cases for the shim and its guard: `specs.main` and `test_proof.main` take the folder they read, and `watch.main` the home folder and the working folder, each this process's by default, so the seven modules' test seconds fall from 104 to 63 (#3136)

## [0.364.3] - 2026-12-20

### Fixed

- Landing: a fork's approved pull request now holds every other landing into its base only when `pr_gate.py` would read the fork itself READY, or PENDING only on its running checks, so a fork refused, blocked, asked about, `never`, or unreviewed no longer stops the repo, and `shipmill gh pr merge` refuses a pull request held behind such a fork with code `FORK_FIRST` and no land-window `queued_label`, so the watch no longer hands it as LAND_DUE again and again; the fork's workflow runs are read on every page (D-219) (#3258)

## [0.364.2] - 2026-12-20

### Fixed

- Landing: a fork's pull request whose workflow run a maintainer approved, at a head that holds its base's tip, now lands before any other: while it is open, not a draft, not conflicting, waiting on no person, with no failed check and with an approved `pull_request` workflow run at its head, `pr_gate.py` reads every other pull request into that base that would otherwise be READY as QUEUED, exit 10, with a `queued: fork #N lands first: ...` line and code `FORK_FIRST`, and asks no branch update, so no landing sends the fork behind again and onto a new approval (D-218) (#3166)

## [0.364.1] - 2026-12-20

### Fixed

- `docs/domain-inventory.md` entry 2.9 points at `item_rules.start_hold` and `start_record` on their own lines, 450 and 466, not the line above each (#3246)

## [0.364.0] - 2026-12-20

### Changed

- `docs/v2-lift-findings.md` gains a policy section: where the readers of `.github/shipmill.toml` (the strict reader, the watch's second reader, the partial and repeated reads, the deprecation and refusal catalogues, the dead Python 3.10 regex readers, and the scripts that parse the config themselves) break v2's Policy rule, each with its fix and phase, and the list of deprecated keys and readings v2 drops, each with the config upgrade that replaces it or a note that none exists yet (#3245)
- `docs/domain-inventory.md` and `docs/state-model.md` are refreshed against `main` after specs 151, 153, 158, 160, 161 and 162: each Part 2 entry says whether it is closed (by which spec or pull request) or still open (with file and line), the inventory's Part 5 marks each step done, partly done or not started, and `docs/v2-lift-findings.md` points phase 4.0 to that list (#3246)

## [0.363.0] - 2026-12-20

### Fixed

- `shipmill goals --help` and the top of `shipmill --help` now say the list of goals, the product's included for a component, is `shipmill product show --section goals`; the top of `shipmill --help` gains a `goals` and a `goal-plan` line, and the help of `plan`, `goal-plan` and `product plans` each says which plan it means and names the other two (#3232)

### Changed

- The github-ship-watch skill maps each question about an item to its call: `items show N --view take`, `waits`, `waited-by`, `members`, or the whole `tree`, and `gate <owner/name> --dry-run --walk` (with `--view tier` for the take order) for who holds what; it says `--fresh` is a person's debugging read and `--view` cuts the answer's size, not its reads, and that the answer is one typed graph, not fields picked out of `--json` or a `gh pr list` by hand (#3233)

## [0.362.1] - 2026-12-20

### Fixed

- `shipmill gate <owner/name> --dry-run --walk` prints its listing while a gate session runs: the dry run walks on past `RUNNING` to the open set, reads the running session's item as `running`, and still prints the `RUNNING` decision a real tick stops at; the real tick and a dry run without `--walk` stop at `RUNNING` as before (#3220)

## [0.362.0] - 2026-12-20

### Changed

- The triage rule, chains, tier 6 patch and coordinator tests, and the transient-read rerun tests of every script family and of the package, run their cases in process, with a no-op pause in place of the real five-second wait before a rerun; `gh_call.executing` and `GhCli` take that pause, the real sleep by default (#3136)

## [0.361.0] - 2026-12-20

### Changed

- The test suite parses `src/shipmill` once per worker for more of its whole-package scans: the item graph, items show, take, model, dropped-command, label and state-dir scans read the cached tree in `tests/source_tree.py`, which now also lists `skills/` and all of `src/` once, over the same files as before (#3141)

## [0.360.0] - 2026-12-20

### Changed

- shipmill's own writes (decision answers, lifecycle moves, questions, readings, progress, waits, links, and the `GhCli` writes of operate, proposals, upgrades and the permission notice) now go through `gh api`, name what they changed, and update the item cache's row and the repo's kept listing from GitHub's answer instead of dropping them, so `items show` serves the write with no read of GitHub; a change the row can't take drops it as before, and settle opens the cache with the App's bot login (#3193)
- A `shipmill gh` route a session runs by hand now names its changes to the item cache, as an operation does: `issue edit` with label flags alone moves the item's row and the kept listing, `issue|pr close` and `pr merge` drop the row and take the item out of the listing, `issue|pr reopen` and `issue create` drop the listing, and a comment or any other `issue|pr` write drops the rows it touched; where the listing moved and no change says how (labels beside another edit, a pull request named by branch, a write gh reported failed, a comment on a text-wait issue), the listing is dropped. A `gh api` write names no change, a checkout with no item cache gets none, and none makes a request beyond the write (spec 158 S-158-37, D-217) (#3194)
- A real `shipmill gate` tick keeps its own list read as the item cache's listing, so `shipmill items show N` without `--fresh` answers as of the last tick with no list read of its own; a dry run keeps nothing, and a cache that can't be written fails no tick and is named in the tick's journal line (#3195)
- `items show --fresh` is now a debugging read that reads everything live: N's repo's list, N, its drill and the open set the start predicate counts with no kept row served, the hold and the triage rules' reads with no kept answer served, and a list read of every other repo the drill reaches; its help says so and names the default read as the one a workflow uses (#3197)
- The skills no longer name `items show --fresh`: a session the gate didn't start claims a build with `shipmill claim N --build`, a check run that waits writes its holds with `shipmill progress N --body-file F --holds`, and a move's result and a stored verdict are read with the default `items show N`; a test keeps `--fresh` out of `skills/` (#3198)

### Added

- `shipmill claim N --build` reads N's start live from GitHub (its repo's list, N and its drill, the release hold) and takes the claim only when the start's take is yes with the action build; otherwise it writes no claim and exits 1, printing each entry of what holds it, or with `--json` the take. The claiming holder's own claim holds nothing, so a renewal with `--build` is not held by itself, and a pull request exits 2 after the read (#3196)
- `shipmill progress N --holds` appends what still holds N to its status comment, each open blocker and member with its state, holder and needs, read live from GitHub at the write rather than from the item cache (#3196)
- `docs/v2-lift-findings.md`: what the modules v2's phase 4.0 lifts into its core break of the v2 layer rules (imports, refusal types, the gh path, the item cache as the one read path, marker text read outside the codec, the output rule), each with its fix and whether it belongs in 4.0 or a later command's move, linked from `docs/v2-architecture.md` section 4.0 (#3205)

## [0.359.0] - 2026-12-20

### Changed

- Specs 158 and 161 record #3193 to #3198 as the build issues of their D-217 amendment (#3187)
- `items show N` asks the triage rule about each item once: its detail, reading and verdict come from the graph pass's derivation instead of a second derivation of N's drill, and an issue's start record reads its derivation's reading and context instead of asking the rule again. The answer is unchanged; a warm call takes about 0.1 s less (#3192)

## [0.358.0] - 2026-12-20

### Fixed

- A parent's open sub-issue with an open closing pull request is no longer read as a stack base the parent could build on: the start record holds the parent on it by the blocker clause, so the gate no longer hands the parent as `UNBLOCKED stack on #P`, and `items show` keeps the sub-issue in the parent's `needs` and `take.because`, the same take the gate reads; an issue only blocked by that sub-issue still stacks on the pull request (#3176)

### Changed

- `items show` names no cache age: its answer drops the `cache` field in JSON and text (`model.CacheAge` and `model.RowAge` go), a cache that opened read-only is said on stderr instead, a closed node's text reads `closed` in place of `none none`, a pull request's null state prints no `none`, and `--view members` of a root with no member prints `members: none` (D-216) (#3177)
- `shipmill items show` no longer imports the gate, the walk, the claims, the App or GitHub's client: the gate's handed.json and tick.json readers move to `gate_files` and a triage line's `Issue` to `triage_line`, so the command loads 36 shipmill modules instead of 89 (#3178)
- Specs 158 and 161 amended so no workflow needs `shipmill items show --fresh` (D-217): shipmill's own writes update the item cache in place from what they wrote (write-through), so `items show N` shows them at once with no read; `shipmill claim N --build` checks a build's start live before a session outside the gate takes it, and `shipmill progress N --holds` writes a status comment's still-open list from a live read; each real gate tick keeps its list read as the item cache's listing, so `items show` answers as of the last tick; `--fresh` becomes a debugging read that reads everything live, and the skills stop naming it (#3187)

## [0.357.0] - 2026-12-20

### Changed

- `items show` no longer imports the watch script (`shipmill.state.watch`, about 46 ms a call) to name this shipmill in a pull request's verdict key: `plugin_version`, `shipmill_cli`, `package_command`, `gh_call_module`, `PLUGIN_JSON` and `PLUGIN_VERSION` move into `shipmill.plugin_pin`, which the watch re-exports (#3132)
- A claim, its lease bounds and the plain owner/name rule are model concepts now, in `claim_lease` and `model`: `start` and `agents` no longer import `claims` and `app`, so importing them loads 24 shipmill modules instead of 40; `claims` and `app` still export the same names (#3178)

### Fixed

- `items show N` answers on an empty item cache when the config has `[agents]`: the list read the rules' hold read runs gets the App bot's login before the rules are set, instead of exiting 2 with "items show read an item before its rules were set" (#3172)
- The item cache pages an issue's sub-issues and blockers past the first 50 and counts its children from GitHub's total, so a parent with more than 50 children keeps its closed ones and `child_count` is right; rows read with the capped read are read again once (#3173)
- `items show G-n --fresh` reads the open set within `[agents] cache_days`, as `items show N --fresh` does, so on a warm cache it reads no unchanged open row again instead of the whole open set (#3174)

## [0.356.0] - 2026-12-20

### Changed

- The item rules (`TriageRules`, `Setup`, `classify_open`, `read_state`, `facts_context`, `pull_row`, `held_by`, the state table and their helpers) move out of the triage read's script module into a model module, `shipmill.item_rules`, that runs no process and parses no command line: the readers that run gh (`LiveReads`, `Revisits`, `DirectionIds`, `DirectionHistory`) stay in `shipmill.state.triage` and are passed in through protocols, and input a rule refuses raises `RulesFailed`, which `state triage`, `state watch`, `items show` and the other commands report as before, `error: <message>` and exit 2 (#3114)

## [0.355.0] - 2026-12-20

### Changed

- The test suite runs fewer processes: the triage_state, decisions, shipped, landed, chains, suite_lock and pr_gate failure cases, the CLI's upgrade refusals and `--help` cases and the scripts loaded by path run in process; `triage_state`'s main takes the checkout it reads (`cwd=`) and what runs its gh (`execute=`), `landed` and `decisions` take `cwd=`, and `gh_call.executing` places a runner for every gh call, each defaulting to the real one (#3141)

## [0.354.0] - 2026-12-20

### Fixed

- An open issue whose own author's login the model refuses, by a trusted association the gate lets past, no longer aborts the triage read: that issue reads UNREAD (`REFUSED_UNREAD`) and every other issue reads as before (#3092)

### Added

- `shipmill items show N --view` and `items show G-n --view` print the part of the item graph that answers one question: `take` (will the gate take it), `waits` (what it waits on), `waited-by` (what waits on it) or `members` (what belongs to it), each a pure function from the graph to a graph that `--json` and `--text` print as they print the whole graph; `tree`, the whole graph, stays the default, so `items show N` prints what it printed before (spec 163, D-214) (#3122)

### Changed

- The changelog_guard.py and intake_state.py outcome tests and the `shipmill state`/`script` command tests run their cases in the test's own process, through the package function each shim calls, keeping each script's `--help` and run-as-a-program cases as processes for the shim and its guard (#3136)
- The rest of the tests that ran `git init` per test now copy a checkout built once per session: the `checkout` fixtures of `test_app`, `test_gate` and `test_gate_plugin` (imported by some 45 modules), `test_gate.gate_checkout`, `test_gate_plugin.linked`, `test_leak_push.box`, and the one-off checkouts in `test_gate_pause`, `test_gate_upgrades` and `test_contributors` (#3137)

## [0.353.0] - 2026-12-20

### Changed

- Spec 164 lists its four build issues, #3155 to #3158, in its Issues section (#3140)

## [0.352.0] - 2026-12-20

### Fixed

- `triage_state.py` reads a closed issue labelled `needs-decision` as it reads an open one, NEEDS_DECISION while its question waits on a reply, UNREAD while a trusted person's reply to it waits for a session's reading, and DECIDED once that reading records the answer, its comments read back to its readings comment, its line marked `"closed": true`, instead of VERIFY_CLOSED, so the gate no longer hands a closed issue whose check question waits on the maintainer to a session on every tick; with `--trusted-only` a closed issue an outsider opened reads as before, and a closed issue without the label reads as before (#2455)

### Changed

- `shipmill items show N` and `items show G-n` now print the item graph alone (spec 162, D-213): `--json` prints the graph's `root`, `as_of`, `nodes`, `edges`, `detail` and `cache`, `--text` its trees, and `-v` is gone. Each node carries the gate's take (`take`: `answer`, `action`, `when` and the `because` entries that hold it), and its `needs` and each edge's `clears` are read off that take. The old answer's `start`, `conditions`, `children`, `blocks`, `chain`, `plans` and `projects` are gone, the walk reading and stored verdict moved into `detail`, and a NEEDS_PR issue's linked pull requests no longer read as what clears it (#3119) (#3121)

## [0.351.0] - 2026-12-19

### Changed

- Spec 163 adds `shipmill items show N --view tree|take|waits|waited-by|members`, each a pure function from spec 162's graph to a subgraph that answers one question, printed by the graph's own `--json` or text format; `tree`, the whole graph, is the default (D-214, #3122)
- The base_red.py, intake_state.py and `shipmill settle-minutes` refusal tests run their cases in the test's own process, through the package function each shim calls, keeping one case per script as a process for the shim and its guard, and the delivery hook's rebase cases join the merge and cherry-pick matrix: the four modules' test seconds fall from 63 to 38 (#3136)
- Tests copy a repo built once per session instead of running `git init` and its commits for each test, in the shared `checkout` helper and in the lanes, land-as-App, headless gate, PR origin, and rebase-conflict modules (#3137)
- Spec 164 has shipmill's own pull-request CI run only the tests its change can reach, by a test map built on main from per-test coverage, file reads and spawns, plus a set that always runs; every push to main, every release and a run started by hand still run the full suite, and a failure the selection missed shows on main's full run as a `selection miss` (D-215) (#3140)
- The test suite runs fewer processes: the config refusal tables' process twins are gone, the whole-package scans share one parse of `src/shipmill`, `pr_gate`'s retry wait can be passed in (`pause=`, the real sleep by default) so its failure cases run in process, and the shard and eval-scaffold tests run their setup once (#3141)

### Removed

- Internal functions nothing called any more: the Python 3.10 config readers the package no longer uses (`config_values_310`, `deploy_autonomy_310`, `milestone_lanes_310`, `release_mode_310`, `landing_branch_310`, `plain_changelog`) and a few orphaned helpers (`_item_labels`, `_question_zone`, `by_bots`, `job_plist`, `runs_no_pr_ci`, `specs_at`, `window_hold`), with the tests that covered only them; no command's behaviour changes (#3134)

## [0.350.0] - 2026-12-19

### Added

- The item graph of spec 162, part 1, built beside `items show`'s answer and changing none of its output: `model.ItemGraph` with its `Node`s (each with its sorted labels), typed directed `Edge`s (`waits_on`, `stack`, `spec`, `hold`, `revert`, `veto`, `part_of`, `closes`) and the root's `Detail`, the take's types (`Take`, `Because`, `Answer`, `Action`), and `item_graph.edges_of`, the one place an edge is built, from the cache's rows, the comments' marks, the start records and the kept listing, never telling a sub-issue as a dependency; `item_graph.graph` walks what a root waits on, what waits on it and its members to a depth of 20, holds its ancestors, closers and the items a take names truncated, marks each cycle once and orders everything, so two builds print the same bytes; `present.json_of` prints a mapping keyed by refs with each ref's text (#3120)

## [0.349.0] - 2026-12-19

### Changed

- Spec 162 has `shipmill items show N` and `items show G-n` answer with one typed graph and print only that graph (D-213, amending spec 161): nodes keyed by ref, each with its labels and the gate's `take` (yes, no or unknown; build, review, land or none; when; because) computed by `start.py` alone, and typed directed edges (`waits_on`, `stack`, `spec`, `hold`, `revert`, `veto`, `part_of`, `closes`) that never tell membership as a dependency, printed by `--json` or as text trees; `conditions`, `chain`, `blocks`, `children`, `start`, a goal's `plans` and `projects`, the old text and `-v` go with no compatibility period, each mapped to its place in the graph and every reader switched (#3120)

## [0.348.1] - 2026-12-19

### Fixed

- github-pr-triage no longer fails a later session's review of a pull request with `fatal: refusing to fetch into branch 'refs/heads/review-N' checked out at <another agent worktree>`: the reviewer, verifier, and landing branches carry the first 8 characters of the session's id, `review-{N}-{session8}`, `review-{N}-{session8}-verify`, and `land-<N>-<session8>`, so no two sessions fetch into or reset one branch, and `shipmill worktrees --prune` reads the pull request's number from the new names as from the old ones (#2875)
- `shipmill link` and `shipmill unlink` pass chains.py the App's `--bot-login` where the checkout sets `[agents] app_id`, so only the App's own records of a wait count (D-62); `chains.py link --json` prints its `FAILED` object again when a comment page cursor doesn't advance; the gate's waits-on read stops at the newest comments when they hold the pair; and the pool reads 10 comments per issue up front again, paging only a longer thread back (#3110)

## [0.348.0] - 2026-12-19

### Changed

- shipmill's own `.github/shipmill.toml` sets `[agents] fanout_usage = 80`, so its sessions dispatch one agent at a time once a usage window reaches 80% (spec 157, S-157-10) (#2881)

## [0.347.0] - 2026-12-19

### Changed

- `shipmill items show` answers from the item cache as it is by default: no list read and no separate hold read, only a row or listing the cache doesn't have is read, and its `cache` names when the repo was listed and when each row was read, in JSON and text; `--fresh` reads the list, the item, its links and the holds from GitHub, and the skills pass it where they act on the answer (#3116, D-211)

## [0.346.1] - 2026-12-19

### Fixed

- The item cache records with each item's row the `--bot-login` its facts were extracted with and the extraction's version, and a reader of another login or version reads the item again rather than serving the row or following its links, so a row read with no App login, where an outsider's body pasted with shipmill's marker counts as shipmill's own, no longer gives the gate a dependency from it. The cache's schema is raised to 25, so it starts empty once (#3098)

## [0.346.0] - 2026-12-19

### Changed

- `items show` builds the triage rules' setup from the policy as typed values, with no `--role`, `--bot-login`, `--home` or `--parked-days` strings parsed back: `triage.rules_of` takes a `Setup`, which refuses an empty bot login, a malformed home and parked days out of range itself, and the flag parsing stays for the triage read's own flags (#3114)

## [0.345.0] - 2026-12-19

### Changed

- The watch's reader of `.github/shipmill.toml` (its environments, autonomy levels, `[agents]` table and `[product]` home and repos) moved as it was into `shipmill.config`, and `shipmill items show` reads `[autonomy] land` and `[product] home` through it without importing the watch; the watch re-exports every moved name (#3115)

## [0.344.0] - 2026-12-19

### Changed

- The item cache and the list read take an item's GitHub read and its facts from a new `shipmill.item_facts` module instead of importing the triage read, which keeps each moved name; a time GitHub gives without a timezone now fails that item's read with an error, so a batched cache read shows that item as unread with why instead of exiting (#3113)

### Fixed

- `shipmill items show` names what clears a NEEDS_PR issue as a pull request that closes it, no longer its linked pull requests' list, so a merged partial pull request no longer reads as what clears an open issue (#3119)

## [0.343.2] - 2026-12-19

### Fixed

- `shipmill items show` reads a start record's holds through the start predicate's own parser, so a hold the gate refuses (one with no `on`, say) is refused with exit 2 and its reason, not a `KeyError` traceback (#3065)

## [0.343.1] - 2026-12-19

### Fixed

- A comment whose author the model refuses (a login it doesn't take, or an author association GitHub doesn't give) no longer aborts the whole triage read: its issue reads UNREAD, naming the refusal, the comment holds nothing and gives no answer, verdict or check, and every other issue reads as before (#3092)
- The item cache reads the items it misses in batched GraphQL queries of 25, not one `gh` run each, so `items show N` on an empty cache with `[agents] wip` set no longer makes about 200 calls; an item GitHub can't give, or a batch that fails, reads as unread with why while the other batches go on (#3095)
- `shipmill items show` reads the direction its triage rules derive with in-process, from the `--repo` checkout's `origin/HEAD`, instead of a `uvx shipmill product show` run in the current folder on the plugin's pinned version; a missing or malformed direction now exits 1 naming the read, not 2 from inside the derivation (#3096)
- The item cache reads a row's item, links, texts and markers in one snapshot, so a write or a list read committed in between can no longer serve mixed facts or drop an item's holds and markers; and a list read that deletes a stale row leaves a tombstone, so another reader's write of facts read before it is refused instead of being served until the next list read (#3097)

## [0.343.0] - 2026-12-19

### Changed

- The merge gate allows an agent's pull request the files of the approved spec its issue builds only from shipmill's own `item builds=` pair or a `read builds=` reading of a person's body, no longer from any spec path a trusted author's issue body mentions (#3039)

### Fixed

- The pool review's full read and the gate's waits-on read now page an item's thread back past its newest comments, so a triage verdict or a wait buried under 50 newer comments still counts; a long thread's older page that GitHub answers without its page info or with a cursor that doesn't move fails the read naming the item; AGENT_AS_PERSON flags a person's body that a verdict pair opens, signed or not; the item cache checks the comments it reads back against the count its row records (its schema goes to 24); and the skills pass the App's `--bot-login` to every `chains.py` run, so another Bot's records never count as the App's own
- An open issue whose facts the model refuses (a login or value it doesn't take) now reads `UNREAD`, its note naming the refusal, instead of the state its text gives: its texts can't be read, so no lifecycle move acts on it while a legacy or unread text may wait (#3045). A person's hold and a build issue's veto window still rank above it
- `shipmill triage verdict --files` and `shipmill decide classify --files` collect every path when the flag is given more than once, instead of keeping only the last list (#3069)
- `shipmill queue`'s refusal names the checkout's own repo in `gate <owner/name> --dry-run --walk` when no slug follows `queue`, not the `owner/name` placeholder; the code `status --item` and `queue` left with no caller is gone
- `specs.py same-approval` keeps a spec approval when the spec reads byte for byte as it did at the answered head and main has since landed part of the same change, section by section, instead of asking the maintainer again (#3088, D-209)

### Removed

- `shipmill status --item`, `shipmill queue` and `shipmill status --summary` are gone (spec 161, D-205): each exits 2 naming what to run instead, `shipmill items show N` (or `items show G-n`), `shipmill gate owner/name --dry-run --walk` and `shipmill status`. `items show --compare` and `watch_state.py`'s `--item`, `--open-items` and `--triage-out` go with them, and the skills and docs read `items show` instead

## [0.342.2] - 2026-12-17

### Fixed

- `pr_gate.py` keeps a verdict into a base whose head carries a failed release job, keyed by GitHub's rollup of that head, and keys `--tool` in one normal form (`Shipmill == 0.342.0` and `shipmill@0.342.0` key as `shipmill==0.342.0`, a path as its absolute form), so two spellings of one tool no longer key two verdicts. `items show N` says what failed when the verdict store, a time in the cache or the base head's read fails, as `verdict_error`'s `unread at <sha7>: <why>`, rather than reading it as not judged, and its `--compare` text prints spec 161's not-judged line in place of the old `none stored` one. The watch's land queue reads the window through `model.queued`, the one window rule, with its rows unchanged; spec 159's Verification now says a draft or closed pull request is judged with no thread read and no base read (#3076)

## [0.342.1] - 2026-12-17

### Fixed

- `items show G-n` counts a goal plan's pair only from an author D-62 lets write shipmill's own text, as product intake does: where no App is set, a pair an outsider pasted with the agent line into a `goal-plan` issue is no plan. It reads the App's goal review only once a goal's horizon came (a passed date or a tagged release), clears the kept goal rows when the direction is gone entirely, and reads the kept direction SHAs and goals in one transaction, so a concurrent read of the direction can't pair them wrongly (#3074)

## [0.342.0] - 2026-12-17

### Changed

- Tests never monkeypatch (D-208): ruff's TID251 bans `pytest.MonkeyPatch` and `mock.patch` under `tests/` and a test fails on the fixture's name, and the last 19 uses now pass the environment, the folder or the gh read in, through new defaulted parameters of `status`'s git, `record_facts` and `run_chains` (#3049)

### Fixed

- `shipmill items show N` answers an issue whose parent has a parent of its own outside the drill, such as a project's check issue under a project head that sits under a goal's issue: it reads each open item's parents through the item cache within `[agents] cache_days`, rather than exiting 1 with "its parent's read and its facts' parent disagree"; a parent that can't be read is named with why, and a real disagreement names both parents (#3062)

## [0.341.1] - 2026-12-17

### Fixed

- An editable install of shipmill (each worktree's `uv run` or `uv sync`) builds a wheel of a few kilobytes instead of 2.2 MB: the skills, the plugin manifest and `land.yml` go into the published wheel only, through a build hook, since an editable install reads them from the checkout. uv keeps every worktree's editable build in its cache for good, so thousands of agent worktrees had left gigabytes there; `uv cache clean shipmill`, run while no shipmill process is active, removes the copies already in a cache (#3075)

## [0.341.0] - 2026-12-17

### Added

- `pr_gate.py` keeps each pull request's verdict in the item cache (`items-v23.db`, a new `verdicts` table) under a key of every input its judgment read, and `shipmill items show N` carries a still-matching stored verdict as its answer's `verdict` (`word`, `lines`, `refusals`, `judged_at`, the land window applied at your clock; `--json` and `-v`), or with none `verdict_error` `not judged at <sha7>`. Its output and exit codes are unchanged, the merge still judges fresh, and a run from a source checkout keeps and reuses none; spec 159 (#2918)
- `shipmill items show G-n` answers a goal of the direction from the item cache: its state, who holds it and what is needed, its horizon, and its open plans and projects one line each. The goal rows are kept while the direction files' blob SHAs on the default branch match, so a warm call makes one tree read and reads no direction file; a measure, or an id that is no goal, exits 2 (#3053)

### Fixed

- Product intake counts a goal plan's plan pair (`plan goal=G-n`) only in shipmill's own text (D-62, S-160-6), as `items show G-n` reads it from the item cache: a pair a person typed into a `goal-plan` issue is prose, so that issue is a request for a plan, not a plan. `goal-plan answer ... accept` and `link`'s goal-plan read follow the same rule

## [0.340.0] - 2026-12-17

### Changed

- A shipmill text with a bare agent marker reads as a legacy text only when it was written before 2026-12-17T15:18:24Z, the cutoff D-206 sets: the latest of 0.337.0's upload, the change that stops 0.336.0 writing (#3055), and the App's last 0.336.0 text. A later one reads `MARKER_MALFORMED`, and a legacy decision's veto window now ends 168 hours after the cutoff (#3044)
- `shipmill items show N` prints spec 161's one answer from the item cache: what the item is, who holds it, what is needed and by when, then its chain, the open items that keep it open (`conditions`), its hand-off's `step`, the start predicate's answer over the repo's open set (`start`, with a new `hold` clause for an open `shipmill-hold` issue) and the cache's ages; JSON off a terminal and text on one, `--json` and `--text` to force either, `-v` for every field of the text; it list-reads N's repo on every call, `--fresh` too, so a comment, push or finished check shows with no `--fresh`, and the hold that lowers the land level is read live, never from the cache's kept answers (#3046)
- The item cache moves to schema 22, with a table of the direction's goals and one of the direction files' blob SHAs they were read from, so an older cache is rebuilt once; a goal of the direction gets an item reference, `owner/name G-n`, and a state derived from the cache alone, ahead of `shipmill items show G-n` (#3053)

### Added

- `shipmill items show N` lists the issue's open sub-issues under `children`, one line each with its state, who holds it and what clears it, from its own reading; a closed sub-issue is left out and one that can't be read is named under `unread` (#3053)

### Fixed

- `shipmill items show N`'s start predicate counts the agents' work alone against `[agents] wip`, as the triage read's `--wip` does (a person's issue in progress no longer counts), and its `conditions` name the items a holding start clause names (a blocker, a release hold) and no longer the pull requests that close the issue; D-207 records the `hold` clause (#3058)

## [0.339.0] - 2026-12-17

### Added

- Spec 161's answer and presenter, not yet used by a command: `model.ItemAnswer`, what `items show N` will print (what the item is, who holds it, what is needed and by when, then its chain, `conditions`, `step`, `start`, walk reading, stored verdict and the cache's ages), the output model `src/shipmill/views.py` that declares which fields text shows, and the generic renderer `src/shipmill/present.py` (JSON off a terminal, text on one, `-v` for every field); the item cache's read takes a `list_age` apart from its `max_age` (#3046)

### Changed

- Spec 161 drops `shipmill status --item`, `shipmill queue` and `shipmill status --summary` rather than moving them onto the item cache (D-205, superseding D-200), with `items show`'s `schema` 1 output and its `--compare`: `items show N` becomes the one item command, with `start`, `conditions`, `step` and its open sub-issues; a goal of the direction becomes an item that `items show G-n` shows with its plan and projects; and the skills switch to them, to `gate --dry-run --walk` and to `shipmill status`. Spec 091 (`status --summary`) is stopped; the criteria of earlier specs that checked a dropped command are marked dropped when it is deleted (#3046)

### Fixed

- `decision answer` on an item whose question is a legacy text, written by a shipmill older than the marker grammar such as 0.336.0, names that comment and says to ask the question again through the current release, instead of pointing to `decision note`; shipmill's own config now requires 0.337.0, so an older shipmill stops before it writes another legacy text (#3054)

## [0.338.0] - 2026-12-17

### Changed

- Spec 160 (one marker grammar, prose read once, and readers that parse no prose) is `built`, its Verification naming how each criterion was checked on main (#2952)

## [0.337.0] - 2026-12-17

### Added

- `operate.yml` takes a `runs-on` input, a runner label or a JSON list of labels (default `ubuntu-latest`), and `shipmill init --operate --runs-on <runner>` writes it into the operate caller, so a repo with only self-hosted runners can run shipmill operate; without `--runs-on` the caller is unchanged (#2275)
- `docs/v2-architecture.md`: the proposed architecture of shipmill v2, its layers and output rule, every decision classified as kept, reworded or retired, the order commands move in, the estimate and the risks, for the maintainer to discuss (#2646)
- G-26 in `docs/product.md`: a gate's sessions spend less of the model for the same landed work, and shipmill shows the spend, by 2027-04-30 (#2699)
- `shipmill pr open` opens an agent's pull request as an operation (spec 156): it takes the plan's lines as flags (`--serves`, `--files`, `--order`, `--proof`, `--kind`, `--tests-changed`), checks every rule before any write with the new codes `PLAN_INCOMPLETE`, `SERVES_UNLISTED`, `DIRECTION_UNREADABLE`, and `ORIGIN_SESSION`, composes the body with its `## Plan` section and origin lines, and opens the pull request as `shipmill gh pr create` writes it, printing one object with `--json` (#2867)
- A gate session that the usage limit stopped leaves a record of its unpushed work: its line in `sessions.jsonl` keeps `unpushed`, each worktree of the checkout created between its launch and its end whose branch has commits not on `origin` (`path`, `branch`, `head`, `ahead`; an empty list when there are none), and `shipmill history` ends that session's line with `unpushed: <branch> @ <sha7> (<n> commits)`; the tick that releases its claims also writes each released item's status comment as the App through `shipmill progress`'s operation, naming the limit, the end time in UTC, the released claim, and the unpushed worktrees whose branch names the item; another end and a dry run write neither (#2882)
- Spec 161: `shipmill status --item`, `shipmill queue`, `shipmill status --summary` and `shipmill items show` answer from the item cache with their names and flags kept, each running its repo's list read first, reading the release hold live, and taking `--fresh` to read again; `queue` stops being the gate's dry-run walk's alias, a pull request's verdict comes from spec 159's store or a judgment of that pull request alone, and `--compare` sets the walk beside them for one release (D-200). Each builds one answer object; `src/shipmill/views.py` declares which of its fields text shows, and a generic renderer prints JSON, the full serialization, by default when stdout is not a terminal, and on a terminal text of those fields, every field under `-v`; `--json` and `--text` override (D-201, #2889)
- `model.MARKS`, the registry of every marker kind shipmill writes on GitHub with its typed keys, writers, meaning and visible line, and `marker_text.parse` and `render`, the one codec between a marker and its line; the Foundation lists the kinds. Nothing calls them yet: the writers and readers move onto them with spec 160's next pull requests (#2958)
- `shipmill readings record N --of ID --edited T key=value...` records how a session read a person's comment or body, once, as a `read` marker under its visible line in the item's one readings comment by the App, replacing the text's earlier reading and dropping those of deleted comments; `shipmill readings show N` (`--json`) prints each text owed a reading with its reading or `unread` (#2959)
- The model's prose rule gives an item `UNREAD`, held by the agent, for a trusted person's text with no reading bound to its edited time and version, and `MARKER_MALFORMED` for a malformed marker line of shipmill's own; it is not wired into the triage read until spec 160's third pull request (#2959)
- github-issue-triage, github-pr-triage and product-intake read every unread text once and record it, and an implement verdict carries its `verdict` marker beside its `Triage:` text (#2959)

### Fixed

- CI's lint step now runs actionlint on the local land job `init --caller --land-as-app` writes, `.github/workflows/shipmill-land.yml`, and a release workflow calling it, so the copy is linted on every pull request rather than only by a test that skips where actionlint isn't installed (#2472)
- A gate session handed only rows another skill owns, such as a DIRECTION_PENDING or UPGRADE_PENDING row whose fix is `/shipmill:github-ship-watch`, now starts with that row's own fix line in place of the repo's `[agents] prompt`, so a triage prompt no longer hands it to a session that refuses it; its Autonomy, role, and headless lines stay as they were (#2877)
- A warm `shipmill items show` no longer reads the host's login (`gh api user`) or the App's bot login (GET /app) each run: both are kept in the item cache's answers for D-196's hour, and `--fresh` reads them again (#2913)

### Changed

- The skills open an agent's pull request with `shipmill pr open`: github-issue-resolve writes the plan as its `--serves`, `--files`, `--order`, `--proof`, `--kind`, and `--tests-changed` flags instead of a `## Plan` section in the body file, passes `--session` outside a gate session for the origin lines, and the implementer brief, the replacement pull request of github-pr-triage's landing, and its CI notes (`pr open --label`) say the same (#2868)
- D-202 records the maintainer's answer on #2877: when every row the gate hands a session is owned by another skill than the one the `[agents] prompt` starts, the gate heads the session's prompt with the rows' own `fix:` command, so a ship-watch row under a triage prompt is taken up (#2877)
- Spec 160's `Adds:` line names `shipmill readings record --of --edited` and `src/shipmill/legacy_marks.py`, so `specs.py split 160` reads no contradiction and the spec can be split into its build issues (#2952)
- Spec 160's build plan moves S-160-5 to its fourth pull request, with `src/shipmill/legacy_marks.py` excepted from its check, and S-160-2 to its third, since both need code the later pull requests bring; the first pull request holds S-160-1, 3, 4, 6, 8 and 9 (#2952)
- Spec 160's build plan moves S-160-7 (every writer on the grammar) and S-160-13 (`UNREAD` wired into the triage read, the gate and `pr_gate.py`) from its second pull request to its third, so each writer changes with its reader and `UNREAD` is wired with the fixtures it rewrites; the second pull request builds reading once dormant (#2959)
- Spec 160's registry and spec take part 3c's decisions before any writer renders these kinds: `verdict kept=` is text, `item` gains `repairs=<path>` and `read repairs=` is a path, `goal-overdue` names `by=<date>` or `release=yes`, `plan-outcome`'s goal check is optional, the plan kinds are written by the product-intake session and `verdict` and `item` by commands and sessions; the spec adds `shipmill marker render` and `shipmill gh`'s malformed-pair check, retires `PLAN_MALFORMED`, names four pull request body readers that stay until #2983, and scopes S-160-25 (#2960)
- Spec 160's registry and spec take part 3d's decisions before any writer renders these kinds: sessions write the thread kinds (`still-waits`, `close-confirmed`, `handoff`, `check`, `veto-handled`), `base-red`, `rule-proposal`, `direction`, `project-stopped` and `intake-held`, so `shipmill marker render` prints them, `verified` is written by the App and sessions, and `upgrade`, a config upgrade's issue, by the App and the release workflow; `handoff` gains `step=<text>` and `waits=<refs>`, `waits-on` `turn=yes`, `veto-handled` a required `zone`, `project-stopped` a required `reason`, `check` needs `after` with state=after and takes `who` with state=waiting alone (a kind's new word rule), `incident` takes exactly one of `tag` and `commit`, a `to_commit` beside `to`, and `state` and `cause` as words, `pool-state` takes digests and an optional `direction`, `rule-proposal place` and `permission access` are words, and `writer session` has the commit trailer's shape; `available` is retired. The spec adds the writer guard, the lookups that find a legacy issue by label, the readers each new key replaces, and narrows D-29 to agent-marked text (#2960)
- Spec 160 takes part 3e's decisions before any writer renders the keys: `item` gains `part_of=<ref>`, written by the filing commands in place of a `Part of #N` line, and `read` takes a project's and an opportunity's typed answer (`answer=continue|stop`, `goal`, `new_goal` with `answer=accept` alone, and `why`, the reason as written); a pull request's dependency is `read depends=` or a `waits-on` pair, an issue's parent its sub-issue relation or a person's `read part_of=`, only GitHub's closing reference closes, so a closer in a pull request's title counts for nothing, and `UNFILLED` and `MALFORMED_DEPENDS` retire; spec 041 drops S-041-3 and S-041-5 and narrows S-041-13, S-041-16 and S-041-23 to match (#2960)
- Every body and comment shipmill writes ends with the line `Written by shipmill.` right above its agent marker, the marker's visible line in spec 160's grammar, and the relay and decision note readers read past it (#2960)
- An issue's assignee's comment after its newest hand-off is owed a reading whether or not the assignee is trusted, so an outside assignee's done report reads `UNREAD` and then `VERIFY_DUE`; a reading of an untrusted author's comment counts for `done=yes` alone (#2960)
- Spec 160 now owes a reading to an issue's assignee's comment after the newest hand-off, trusted or not, so an outside contributor's `done` report keeps making the issue VERIFY_DUE (S-017-12) through its reading's `done=yes` (#2960)
- A person's body is read by its reading, never its prose: a `## Check` section, a `Serves: G-n` line, a `Spec for #N` line and a `Repairs:` line count for nothing, and a session records `shipmill readings record <N> --of body ... check=yes`, `serves=G-n`, `spec_for=#N` or `repairs=<run URL>` instead, while shipmill's own body keeps its `item` pair and a spec pull request is opened with `shipmill spec open` (#2960)
- Product intake reads a maintainer's typed answer only once a session has read it and recorded the reading with `shipmill readings record`: a plan's `accept`, `decline`, `hold until`, `answer by` and `propose`, a project's `stop: <reason>` and `continue`, an opportunity's `accept G-n`, `accept new goal` and its decline reason now count through the reading's `answer=`, `works=`, `except=`, `until=`, `answer_by=`, `goal=`, `new_goal=` and `why=` keys, and the typed line alone answers nothing; a relayed answer reads as before (#2960)
- A config upgrade's issue, the direction question and the App owner's permission item now open with spec 160's `upgrade`, `direction` and `permission` pairs, read through one reader; an older one of shipmill's in the legacy spelling counts as existing and unread, so no second issue is filed beside it, and `shipmill gh` refuses the legacy `shipmill-upgrade:`, `shipmill-direction` and `shipmill-permission:` lines (#2960)
- A product-intake request held by a comment in the legacy `intake-held` spelling is no longer held, so intake may take it up again; hold it again with `shipmill marker render intake-held` if it should still wait (#2960)
- Spec 160 now says where an issue's dependency goes when GitHub can't hold the blocked-by relation (the forge refused it, or the issue waits on a pull request): `chains.py link` writes the `item depends=` pair on shipmill's own issue, or the App's `waits-on` comment on a person's, in place of a `Depends on` line, `text-wait` flags it, and `shipmill link --migrate` retires with nothing migrated (#2960)
- An issue's link no longer writes a `Depends on` line: `shipmill link` writes the blocked-by relation alone, and where the forge refuses it records the wait as the `item depends=` pair on shipmill's own issue or as the App's `waits-on` comment, posted through `shipmill wait`, on a person's issue; `shipmill unlink` takes that record off, `chains.py show` drops its `MALFORMED_DEPENDS` column and the `--json` rows' `malformed` key, and `shipmill link --migrate` is gone (#2960)
- A body shipmill files opens with its `item` pair (spec 160): `specs split`'s build issues (`builds`), `spec open`'s pull request (`spec_for`), `revert open`'s (`repairs`), `project check`'s check issue and the permission notice (`check`), and the bodies sessions file with `shipmill marker render item` (an opportunity's `serves` and `evidence`, a plan's filed item, a repair, a check). The readers read shipmill's own body by the pair alone, its `Builds part of spec`, `Spec for`, `Serves:`, Evidence, `## Check` and `Repairs:` lines counting for nothing; `marker render` and `shipmill gh` refuse `spec_for` by hand (`SPEC_FOR_BY_OPERATION`), and the item cache reads builds and evidence from its marks rows (#2960)
- `items show` gives an open goal plan its `PLAN_OPEN` or `PLAN_OVERDUE` row, its answer date and the maintainer as its holder from the cached plan markers and readings, by the same rule as `status --item` and product intake, so `items show --compare` reports `same` for it; a held plan and a reply no reading covers yet keep the triage reading (#2960)
- Product intake writes a goal plan's markers (`plan`, `plan-item`, `plan-revised`, `plan-replaced`, `plan-recheck`, `plan-outcome`, `goal-overdue`) as spec 160 pairs printed by `shipmill marker render`, and every plan reader reads them from the pairs alone: a plan's goal, revision and Work ids come from its `plan` pair, a relayed answer from the relay's keys (a send-back is always an edit), a person's answer from its reading when one is recorded, and a filed item from the plan's sub-issues, one filed and not yet linked from its `project` label and pair, so a cut-off pass links it rather than filing it twice; `PLAN_MALFORMED` is retired, and a legacy plan line counts for nothing (#2960)
- The pool review's record and run comments, a base-red ask and a rule proposal now open with spec 160's pairs (`pool-review`, `pool-run at=`, `pool-state open= direction=`, `base-red branch=`, `rule-proposal pulls= place=`), read through one reader, `pool_marks`; the skills render the asks with `shipmill marker render`, `retro.py proposal` reads the body file as it will be filed, and a record, ask or proposal in the old spelling is no longer read, so one more may be filed beside it (#2960)
- A pull request's dependencies come from its body's reading's `depends=` and the `waits-on` pairs shipmill posts on it, never a `Depends on #N` line: the gate's change check, the watch's `WAITS_ON` part, `shipmill status` and the item cache read them so, `shipmill link` posts the `waits-on` pair on shipmill's own pull request and refuses a person's, whose dependency its reading records, and `shipmill wait` links no pull request (#2960)
- A pull request builds part of an issue by the `item part_of=#N` pair opening shipmill's own body, which `shipmill pr open --part-of N` writes, or a reading's `part_of=` on a person's, and closes one by GitHub's closing references from its body; a `Part of #N` line and a body's closing keyword text count for nothing in triage, `pr_gate.py` and `shipped.py`, while `pr_gate.py` still reads a title's `Fixes #N` as the squash commit it becomes (#2960)
- Where the App is set, only the App's own text counts as shipmill's: a person's comment or body carrying the pasted agent line is a person's prose, its verdict, relay, hold, waits-on or readings pair counting for nothing in the triage read, the item cache and `items show` (which names an unknown marker of the App's text alone); intake reads a relayed decline, stop or accept from the relay marker's `reason` and `goal` keys, never a line of its text; `pr_gate.py` holds a pull request whose thread has more comments than the newest 100 it reads; and `shipmill doctor` warns of an open `shipmill-upgrade` or `shipmill-permission` issue whose body carries no pair of its kind (#2960)
- The tests build their needs-decision questions, decided lines, relays and decision notes through shipmill's own writers, from one set of helpers, instead of about twenty hand-written copies (#2960)
- `shipmill decision ask`, `decision decide` and `triage verdict plan` write the needs-decision, relay-refused and decided markers in spec 160's grammar, each one line under the visible line that says it in words: a question's zone, the login it asks, a pull request's head and a direction recheck are keys of one `needs-decision` marker, and a decided comment's head a key of its `decided` marker. Every reader takes them, and the withdrawn marker, through `marker_text.opening`, as the pairs that open shipmill's own text, so a comment quoting one is none of them; the old `zone`, `head`, `direction-recheck` lines and the first-line markers no longer count, until spec 160's migration converts them. The registry's `decided` marker carries a pull request's head, and a question's zone is optional, written only where the config has `[agents]` (#2960)
- shipmill's readers take the needs-decision question's markers, its zone, head and decided lines, a relay's first line and the agent marker from one module instead of each spelling them again, with no change in what they read (#2960)
- Spec 160's marker registry takes amendment #2973 before any writer uses it: a `text` key type that readers pass through, `relay` with an optional `question` and the plan, project and opportunity answer keys, `decision-note by= choice= until=` as the command was given them, and `needs-decision answer=` for the migration (#2960)
- An issue no longer waits on a `Depends on #N` line or counts a pull request by its `Part of #N` line or a closing keyword's text: the triage, upstream and `status --item` reads take GitHub's blocked-by and sub-issue relations, its closing references, shipmill's own `Part of` line, and the `depends=` and `part_of=` a session records from a person's line with `shipmill readings record`; `specs.py split` and filed plan items write no `Depends on` line, their dependencies being blocked-by relations alone (#2960)
- A relayed answer and a decision note are now one marker each under its visible line, `relay` and `decision-note` (spec 160 section 2): `shipmill decision answer`, `decision veto`, `goal-plan answer`, `project` and `opportunity` write the relay's keys from their flags in place of the `Decision by` header, the answer line, `Basis:` and the `answers` line, `decision note` writes `choice` and `until` as given, and the triage, intake, merge gate, retro, credit and metrics readers count a relay or a note from its marker alone, so a relay's option 1 is the recommended option (#2960)
- Close open incidents before upgrading: `shipmill operate` writes and reads its lane and deploy proposals and its incidents as spec 160 pairs (`propose`, a `tag name=` pair on both proposals, `incident` with `to_commit` and no `to=-`), and no longer reads an incident in the old `<!-- shipmill:incident ... -->` spelling, so one left open opens a second incident and may roll back again; `shipmill watch` notes `no incident pair` on such an INCIDENT_OPEN row and `shipmill doctor` warns of it. A proposal's marker line is spelled as before, so an open proposal is found and rewritten in place; `close-proposal` reads the version from its `tag` pair, never its prose, and a deploy proposal in the old spelling names no tag to `--approve` until the next operate run rewrites it. The decide record no longer stops on an incident line that doesn't read (a malformed pair is MARKER_MALFORMED). Product intake's stop record and held comment are `project-stopped reason=` and `intake-held` pairs the session prints with `shipmill marker render`, and the old spellings count for nothing. The `available` marker and the watch's REQUESTER_REPORT row are retired (#2960)
- An item's facts hold its comments' and body's markers, never a kind's payload: `model.Remark` keeps its native fields, whether it is shipmill's own, and its markers, `model.ItemFacts` its body's facts in place of its goal, depends, check, builds and evidence, and each reader reads a kind's keys from the opening marker; the item cache keeps texts and markers as rows (schema 21), a read that holds only an item's newest comments pages back or fails, and `items show` judges the App's own texts by its login (#2960)
- Spec 160 gives the `relay` marker the keys of a plan's, project's and opportunity's answer (`answer`, `works`, `except`, `until`, `item`, `release`, `reason`, `goal`, `new_goal`), gives `decision-note` the `choice` and `until` that `shipmill decision note` takes as given, through a new `text` key type that no reader decides on, and replaces a session's hand edit of a question's zone line to `answer=recommended|other` with the answer's `relay option=` or reading, keeping `needs-decision answer=` for migrated questions alone (#2960)
- The status comment, `shipmill wait`'s hold and `shipmill revert open`'s comment now open with spec 160's pairs (`status`, `waits-on item= turn=yes`, `reverted pull= by=`), read through one reader, `command_marks`; `shipmill wait --turn` writes `turn=yes` ("Waits its turn on #N."), which holds nothing, and `shipmill gh` refuses a hand-written waits-on, status or reverted pair anywhere in a text, and an edit that moves a quoted pair to the top of a body. Holds now come only from a `waits-on` pair and a reading's `holds=`, so hold prose ("On hold: waits on #12", "blocked by o/r#5") is no longer read, a person's included, until a reading records it. A legacy status comment is no longer found, so the next progress write opens a new status comment and the old one can be deleted; a legacy wait no longer wakes the gate and a legacy revert comment no longer holds its issue (#2960)
- An item whose only hand-off is a legacy one falls back to HANDOFF_DUE and its hand-off is posted again, which mentions the person a second time (#2960)
- `shipmill spec open` now posts, after the feature verdict, the hold comment `shipmill wait` posts, its `waits-on` pair naming the spec pull request, since the verdict's hold sentence no longer holds the issue (#2960)
- The item cache keeps each body and comment's native facts in a `texts` table and its markers in a `marks` table, read back through the marker registry, so a kind or key a newer shipmill adds raises no schema; `shipmill items show` names a marker of a kind or key it doesn't know (#2960)
- The tests build the thread kinds' comments (status, hand-off, verified, still-waits, close-confirmed, check-failed, check-waiting, check-after, veto-handled, waits-on and reverted) from one set of helpers, through shipmill's own composers where a command writes the text, instead of hand-written copies in about thirty test files (#2960)
- A session's hand-off, still-waits, verified, close-confirmed, check and veto-handled comments now open with spec 160's pairs (`handoff step= waits= check=yes`, `check state= after= who=`, `veto-handled zone=` and the bare kinds), printed by `shipmill marker render` and read through one reader, `thread_marks`; `status --item` warns from a hand-off's `waits=` rather than its prose, a check-after without a readable time is refused as malformed, and a maintainer's hand-typed line counts for nothing. A comment in the old spelling is no longer read: a legacy hand-off is owed again (HANDOFF_DUE), a legacy check-after or check-waiting leaves the check due (VERIFY_DUE), and a legacy veto-handled leaves the item VETOED until a new pair answers it (#2960)
- A trusted person's comment or body with no reading bound to it now holds its item as `UNREAD`, and a broken marker line of shipmill's own as `MARKER_MALFORMED`, both held by the agent: the triage read gives them ahead of every state the agent acts on (a person's hold and a veto window stay), the gate hands them to github-issue-triage first in tier 6, and `pr_gate.py` reads a pull request BLOCKED (`unread:`, code `UNREAD_TEXT`) while it or an issue it closes or is part of has such a text, so a typed "waits on #12", an answer or a veto is read before anything closes, merges or lands past it; a person's PR body is owed a reading too, and where the App is set a person who pastes the agent line is a person (#2960)
- Triage verdicts are written and read as spec 160's `verdict` marker: `shipmill triage verdict`, `spec open`, the pool review and the skills' templates open each verdict with its pair, every reader reads the pair and no longer the `Triage:` wording, a new `shipmill marker render <kind> key=value...` prints a pair for a session, and `shipmill gh` refuses a text holding a malformed pair with `MARKER_MALFORMED` (#2960)
- The tests build their triage verdicts and goal plan texts (plan bodies, filed items, revised, replaced, re-check, outcome and goal-overdue markers) from one set of helpers, through shipmill's own composers where a command writes the text, instead of hand-written copies in about sixty test files (#2960)
- Triage, the watch, the fleet queue, `pr_gate.py`, the veto windows, `shipmill gh`'s needs-decision label rule, `decision veto` and the retro read a maintainer's veto, done report and direct answer to a needs-decision question only through the reading a session recorded of it (`read veto=yes`, `read done=yes`, `read question= option=` or `own=yes`); a typed `veto`, `done` or reply alone counts for nothing, but a trusted person's comment no reading covers yet holds where it may be one: a veto window holds it as unread, a closed decided issue reads VETOED to start a session that reads it, and a person's item waiting after a hand-off reads UNREAD until its comment is read, and the retro and `pr_gate.py` take an answer's option from its reading or relay, never from the question's text (#2960)
- `shipmill gh` refuses a pair of a kind no session writes, opening a text or further down, on a new comment, issue, pull request or review, and an edit that adds or changes one against the body it replaces, with `WRITER_BY_OPERATION` naming the command that writes it; each operation's own route (`review record`, `--status` and `progress`, `wait`, the pool, `decision ask` and `decide`, the relays, `revert open`, `readings record`) passes only the kinds it composes, and the waits-on guard reads every line of a comment, not the first alone. `review record` writes its verdict, findings and writer as spec 160 pairs, and `pr_gate.py`, the metrics and the retro read them from the record's opening pairs alone, so a review record in the old `<!-- shipmill:review merge -->` spelling counts for nothing and its pull request reads UNREVIEWED until its head is recorded again; a session may write `withdrawn` (#2960)
- Spec 160 part 4 ends the legacy text: no parser of the old spellings remains, and a text of shipmill's own written before the marker grammar (the bare agent line, before the cutoff, which stays unset until the release that ships this change is on PyPI) reads as no marker and holds its item as the new `LEGACY` state until triage reads it afresh; `pr_gate.py` holds a pull request naming one (`LEGACY_TEXT`), and a veto of a legacy decision counts until the cutoff plus 168 hours (D-199, D-204) (#2961)
- Spec 160 drops its one-time `shipmill markers migrate` and the unmigrated repo's error (D-199): a legacy text of shipmill's own (its `agent` marker without a visible line, by the App, before `model.LEGACY_CUTOFF`) holds no marker, its open item is `LEGACY` and held until triage reads it again, `pr_gate.py` holds a pull request whose issue is `LEGACY`, and a legacy decision keeps a veto window open; part 4 deletes every legacy parser instead of keeping them in `legacy_marks.py`. S-160-26 to S-160-28 are dropped, S-160-29 and S-160-30 rewritten, and S-160-33 to S-160-36 added (#2961)

### Removed

- The readers' legacy text parsers are gone (spec 160 part 3e-3): the `Depends on`, revisit, `## Check`, verdict-word, decision-note, relay-grammar, plan-answer and `Spec for`/`Repairs:` regexes and their readers, with triage's UNFILLED and MALFORMED_DEPENDS states; a plan's accept or hold reads its relay's or reading's keys alone, and an AST check (S-160-21) keeps every reader's body read on the marker codec (#2960)

## [0.336.0] - 2026-12-15

### Added

- Spec 160 and D-197, D-198: one grammar for every shipmill marker with a visible line rendered from it, a person's prose read once by the triage agent and recorded as a marker, and deterministic readers that read only markers and GitHub's native fields (#2952)

## [0.335.1] - 2026-12-15

### Fixed

- `shipmill items show N` reads the items an issue's comments hold it on, and places a BLOCKED issue through what its note names, as `status --item` does: an issue held on an open pull request, or on an issue in progress through its pull request, gets that holder and chain, and an umbrella whose holds closed no longer reads them `unknown`. `--compare` reads `clears` past `status --item`'s state prefix (#2947)

## [0.335.0] - 2026-12-15

### Fixed

- A gate session that the usage limit stopped gives its claims back on the tick that records its end: the release now runs before the credential's pause ends that tick PAUSED, and it releases every live claim held as `gate <session id>`, the ones the session took itself included, leaving another holder's claim alone; a tick held by the bucket's or the host's pause still releases none (#2880)

### Added

- `shipmill usage` prints each Claude usage window's percent used, read by the `/usage` probe the gate runs for a paused credential, and `fanout: yes` or `fanout: no` (`--json` for one object with `windows`, `threshold`, and `fanout`); `fanout` is no once a window is at the new `[agents] fanout_usage` (a whole percent from 1 to 100, no default) or above, and yes without the key or when no window can be read, as with an API key; it exits 2 only when `claude` isn't on PATH. github-issue-triage and github-pr-triage run it before dispatching more than one agent, and dispatch one at a time when `fanout` is no (spec 157) (#2881)

### Changed

- `shipmill items show N` derives with this version's triage rules over the cached facts, set from the config as `status --item`'s triage read is, instead of refusing until they existed (#2913)

## [0.334.0] - 2026-12-15

### Added

- The production rules give a pull request its waiting row from its facts, as `status --item` reads the watch row that names it (UNTRUSTED, NEEDS_DECISION, AGENT_DRAFT_HELD, PRS_PARKED WAITS_ON, WITH_PERSON and TO_MERGE), so `items show` places S-149-3's fixture on `triage.rules_of`; a pull request's facts now hold its assignees and whether its head is a fork, and `item_cache.StoredReads` keeps GitHub's answers to the rules' repo reads (tags, compares, decided pull requests, the direction's history) in the cache for one hour (D-196), so a warm reader reads no GitHub for them (item cache schema 11) (#2939)

## [0.333.0] - 2026-12-15

### Added

- Item cache, part 1 of spec 158: `model.ItemFacts` (held by `model.Item` as `facts`), `model.LinkKind`, `model.Known`, `model.ItemSource` and `model.derive`, which derives an item's readings from its facts, the gate's own state and the clock; `model.GoalRef` moves from `item_status` (#2912)
- `shipmill items show N`, part 2 of spec 158: why an open item is not done and who moves it, from the item cache's facts and the items its links reach (one recursive query over the cache's links, to depth 20), derived with `model.derive` and placed with `model.chain`, with a `cache:` line naming the read's and the last tick's ages; `-R owner/name`, `--fresh` (read N and its drill from GitHub again), `--compare` (run `status --item N --json` beside it and print where the two disagree) and `--json`. It never runs `pr_gate.py` and prints no pull request verdict (#2913)
- Item cache, part 3 of spec 158: every operation's `Done` names the items it wrote on in a required `touched`, and the CLI's operation paths and `shipmill gh`'s `--status` route run `operations.settle` on it, which drops those items' rows from the item cache, so the next reader reads them from GitHub; no operation deletes a row itself (#2914)
- `model.derive` gives the triage read's states: `triage.TriageRules` is this version's `model.Rules`, the triage read's state rule over the facts a reader holds, with each open issue's state, note, holder and watch row as the triage read gives them, and `triage.rules_of` sets it from the triage read's own flags for a reader such as `items show`. The triage read's run calls the same rule (`triage.read_state`), and a verdict's first line's goals, its Won't fix hit and the items it was grouped into are facts of its remark, so the direction recheck, a request's closed opportunity and parking read no comment's text (item cache schema 10) (#2924, #2915)

### Changed

- Spec 158 amended on the maintainer's answer on #2919: S-158-6 names only the reads that read an item in full (`chains.py`'s write none), a relay's remark carries its refusal against each question before it, bound when its facts are extracted (S-158-22), and #2915's criteria move to #2924, its last slice (#2915)
- The triage read's gate (UNTRUSTED, UPSTREAM, NEEDS_DECISION, DECIDED, VETOED) reads each issue's `model.ItemFacts`, not its comments' text: the facts now carry a veto, a handled veto, a relay's login and whether it vetoes, whether an author is a Bot, and a config upgrade's id, and the item cache's schema is 2 (#2915)
- The triage read decides the states an issue's pull requests give (IN_PROGRESS, AGENT_DRAFT, AGENT_DRAFT_HELD, NEEDS_PR, DONE_NOT_CLOSED, SPEC_REFUSED, and BLOCKED on a standing revert) from the issue's facts: each linked pull request's link, spec line, author, draft, labels, merge and close, and the revert marks of its comments, none of their text; the item cache's schema rises to 3 (#2920)
- The triage read's `## Check`, check markers (check-failed, check-waiting, check-after), triage verdicts' `Revisit on:` lines and the postponed-label rule come from each issue's `model.ItemFacts`, not its body's or comments' text, and so do VERIFY_DUE, WITH_PERSON, CHECK_FAILED, a check-after's BLOCKED, POSTPONED, REVISIT, TRIAGED and NEEDS_PR; a hold's state and close time come from the hold's own facts, read through `model.ItemSource`, which now say how an item closed (completed, not planned, duplicate, merged or not); the item cache's schema is 5 (#2921)
- The triage read's holds (Depends on lines, trusted hold sentences, blocked-by relations and sub-issues, and the agent's newest hold that HOLD_UNLINKED reads) come from each issue's `model.ItemFacts`, not its body's or comments' text: the facts now carry the forge's blocked-by relations and a body's Depends on lines as references, malformed line numbers and unfilled placeholders' keys, and the item cache's schema is 4 (#2921)
- An issue's hold named in two spellings of one repo (`o/r#4` and `O/R#4`) is one hold, as GitHub's names ignore case: the text rule read the spelling it had no state for as open, and kept the issue BLOCKED once the hold closed (#2921)
- A closed issue's check rules (VERIFY_CLOSED) come from its `model.ItemFacts`, not its body's, comments' or closing commit's text: the facts of a closed issue now hold its last close (when, who, and the pull request or commit that closed it, by number or id) and its sub-issue count; the item cache's schema is 7 (#2921)
- The triage read's person's items (NO_ASSIGNEE, ASSIGN_DUE, OFF_MILESTONE, STALE_HANDOFF, HANDOFF_DUE, WITH_PERSON, VERIFY_DUE) and decisions (a goal's plan or proposal, the pool review's record, decision notes, and a relay counted or refused against its question, RELAY_REFUSED) come from each issue's `model.ItemFacts`, not its labels', assignees' or comments' text: the facts now carry an issue's assignees and milestone, a comment's done report and a plan verdict, and each relay's refusal reason against every question before it, never an option's or the answer's words; the item cache's schema is 6 (#2922)
- The triage read's cross-issue context comes from the facts of the items it needs, read through `model.ItemSource`, not from bodies' or comments' text: cycles (spec 041), the spec files of the build issues that veto windows hold (spec 067), held and started projects (spec 106, #1802), the requests an opportunity's Evidence section groups (#1643), the states and close times of holds on other items, and a parent's state, close time and milestone, now read from the parent's own facts; an issue whose facts are refused still takes part through its text. `model.ItemFacts` gains `builds` and `evidence`, and an open issue's `child_count`; the item cache's schema is 8 (#2923)

### Fixed

- The item cache's facts take every login GitHub serves: `model.LOGIN` now checks a login's shape loosely (1 to 39 characters, a Bot's with `[bot]`, no whitespace, control character, `@`, `/` or bracket), so an item a legacy login (a trailing hyphen, `--`) or an Enterprise Managed User's `<handle>_<shortcode>` wrote or decided on gets its cache row instead of being refused (#2926)
- Every login check reads a login as GitHub serves it, a legacy login's trailing hyphen or `--` and a managed user's `_shortcode` included: an `[agents.roles]` holder, `decision ask --to`, a bare `@login` mention `shipmill gh` refuses, a host's status login, a decision note's `Decided by`, the gate's host login and the walk's assignees; the item cache takes an unfilled placeholder only as the `#{Bk}` specs.py split writes (another `#{word}` makes its Depends on line malformed) and a revert marker only naming pull requests from #1; an operation that wrote and then failed drops its items' cache rows, and a cache that can't open after a write is said on stderr instead of reporting the write as failed (#2934)

## [0.332.0] - 2026-12-15

### Added

- `docs/foundation.md` is the short entry to shipmill's Foundation, its one model of the domain: the layers, where a concept belongs, and what has moved into it; D-195 records the rule that a concept seen outside the layer that uses it is declared once in the model, the operations, or the policy (#2646)

## [0.331.0] - 2026-12-15

### Changed

- `decision answer`, `decision note`, `goal-plan answer`, `project`, `opportunity` and spec 107's commands print the URL of what they wrote and no `state:` line after it: they read no item state after their writes, and exit 0 once those are done, so a written move no longer waits minutes on `status --item` or exits 1 when that read times out; ask `shipmill status --item <n>` for the state (D-192, #2889)

## [0.330.0] - 2026-12-15

### Changed

- Spec 154 (coded refusals for `shipmill gh`'s merge holds and `pr_gate.py --json`) is `built`: both build issues closed and every criterion names its tests (#2732)

## [0.329.1] - 2026-12-15

### Fixed

- A lifecycle move's `state:` line reads `status --item` without the gate's listing, whose `pr_gate.py` run on every open pull request took minutes on a busy repo and timed a written move out after 180 seconds; the line reads none of the listing, so it prints the same (#2898)

## [0.329.0] - 2026-12-15

### Changed

- Specs 134 and 135 read `approved`, as the maintainer's answers on #2558 and #2375 decided, so they can be split; spec 154's Issues section names its build issues #2810 and #2811

## [0.328.0] - 2026-12-14

### Changed

- Spec 149 (`queue` and the walk read one open item record with its chain) is `built`, its Verification naming how each criterion was checked on main (#2649, #2667)

## [0.327.0] - 2026-12-14

### Changed

- `queue` (the gate's `--dry-run --walk` listing) lists each open item under the holder placed through its chain, ends a line placed through it with ` via #<root>`, lists the goal plans waiting on your accept, and opens with what the gate takes next and what each of your answers frees (`after #9 moves, #11 and #4 move`); each `--json` record adds `since`, `title`, and a held item's `clause`, and the listing adds `next`. Every real tick writes the open items' records to `tick.json` as `items`, built from its own reads with `read_at`, and a walking tick adds `next` (spec 149) (#2839)

## [0.326.0] - 2026-12-14

### Changed

- Spec 141 (`queue` and `status --item` print the gate's own walk of every open item) is `built`, its Verification naming how each criterion was checked on main (#2407)

## [0.325.0] - 2026-12-14

### Changed

- Spec 151 is built: intake's and `chains.py`'s read of a person's item (`human`, `role:<name>`) and `metrics.py`'s read of an issue's `opportunity` and `planned` labels compare a label's name through `model.LabelName`, and a test reads every module under `src/shipmill/state/` and `src/shipmill/scripts/` to find none that lowercases a label's name itself, save setup's `runs-on` read, and no skill script naming a label; every reading and output is as before, except that a label named `role:` alone no longer makes an item a person's item, as the walk and triage already read it, and intake leaves an issue labelled `Postponed` in any case with a trusted triage comment to triage, as triage reads it, instead of grouping it (#2832)
- `queue` (the gate's `--dry-run --walk` listing) places each open item's holder through the open items it waits on with the model's one chain, so an issue blocked behind a pull request that waits on your answer reads `holder` `maintainer`, with or without a gate job or gate state on the host; each `--json` record adds `own`, `chain`, `root`, and `clears`, and `split` follows the placed holder. `status --item --json` carries the same four keys from the listing's record, and its `walk:` line ends `via #<root>` when the holder came through the chain (spec 149) (#2838)

## [0.324.0] - 2026-12-14

### Changed

- `status --item N` reads the item from the gate's listing, `gate --dry-run --walk --json` run in the checkout `queue` would choose: it prints a `walk:` line with the walk's status, reason, and holder, and a pull request's `verdict:` with pr_gate.py's lines; its `--json` is schema 2, with `walk`, `reason`, `until`, `session`, `holder`, `verdict`, `verdict_error`, `checkout`, and `walk_error`, and without `via`, `why`, and `clears`; and the `merge:` row reads the verdict to tell an ask zone that holds the merge from one that doesn't (spec 141, #2852)

## [0.323.1] - 2026-12-14

### Fixed

- Spec 151: the triage, upstream, pull request gate and setup readers compare a label's name case-blind through `model.LabelName`, as GitHub does: an issue labelled `Needs-Decision`, `Upstream`, `Decided` or `Postponed` by hand reads as the lowercase label does, the gate holds a pull request naming an issue labelled `Needs-Decision` whose question is open and its land window holds one labelled `Rollout:High` under `labels = ["rollout:high"]`, and `setup_state.py` no longer lists, or tries to create, a `needs-decision` label the repo holds as `Needs-Decision`; every output keeps the spelling it printed (#2831)

## [0.323.0] - 2026-12-14

### Added

- `chains.py show --json`, `impact --json`, `stalled --json` and `path --json` give each row the item's `kind` (`issue`, `pull`, or null for an unreadable item) and `trusted` (false for an item, issue or pull request, whose author `--trusted-only` doesn't trust, null for an unreadable one, else true), so an outsider's issue reads kind `issue` as `shipmill status --item` does; every other key, the table lines and the exit codes are as before, and the chain walk reads references and kinds as the domain model's `ItemRef` and `Kind` (spec 153) (#2835)

## [0.322.0] - 2026-12-14

### Changed

- The watch reads intake, upstream reports and chains in its own process, starting no child for them, and a read made in process keeps the lines its pool threads write, a failed read's `error:` line among them; intake's in-process run takes only its own thread's output, so the watch's other threads no longer mix into it (#2879)

## [0.321.1] - 2026-12-14

### Fixed

- The delivery hook's review-writer rule passes `shipmill review record --help` and `-h`, which only read the help, instead of refusing them without `--writer`; a `-h` after `--` or as `--writer`'s value is still refused (#2876)

## [0.321.0] - 2026-12-14

### Changed

- `specs.py`'s and `decisions.py`'s logic, shipmill's spec and decisions-log checkers, moves as it is into the package modules `shipmill.scripts.specs` and `shipmill.scripts.decisions`, typed under strict mypy (spec 148, S-148-8): each script under `skills/github-issue-triage/scripts/` keeps only the guard and a shim, so a script that loads it by its path gets the package module's names as the same objects; `shipmill script specs` and `shipmill script decisions` call their `main` in process, `decide.py` and `spec open` import the modules instead of loading the scripts, and the Python 3.10 readers of `[decisions]` and `[project.scripts]` go with the move (S-057-10's 3.10 clause is replaced); no argument, output, or exit code changes (#2770)
- `fleet.py`'s logic, the report, queue and overview over many repos, moves as it is into the package module `shipmill.scripts.fleet`, typed under strict mypy (spec 148, S-148-9), and with it every skill script is a guard and a shim: `shipmill script fleet` calls its `main` in process, its child reads run the package's `shipmill state watch`, `state triage`, `state intake`, `script metrics` and `script chains` commands rather than the scripts' files, the merge gate, `retro`, the watch, `shipped` and intake import `specs`, `decisions` and `triage_state`'s modules instead of loading the scripts, and the fleet file's Python 3.10 plain-form reader goes with the move; no argument, output, or exit code changes (#2771)
- The gate's tier reads and sweep call the watch in the gate's own process with the tick's read environment, rather than starting `watch_state.py` per read, and take its rows as typed findings; the watch calls chains and base_red in process too, and a read that raises still fails the tick naming its tier (#2772)
- `shipmill queue` is now an alias of `shipmill gate owner/name --dry-run --walk`: it runs the gate's own walk in this host's gate checkout of the repo (its launchd job's working directory), else in the `--repo` checkout, and prints its listing byte for byte with its exit code; `--view holder|tier` orders it. A dry run now writes nothing in the gate's state directory: its tier reads keep known.json and the patched snapshot.json in a scratch copy. `queue --fleet` is removed and exits 2: read each repo with its own `queue owner/name` (#2851)

### Added

- `pr_gate.py <n> --json` prints the gate's judgment as one object: each pull request's verdict, its lines byte for byte as printed without `--json`, and its `refusals`, each condition that keeps it from READY with a stable code, its rule, the command that clears it, and whose step it is (`you`, `maintainer`, or `gate`), so a session relaying an answer can tell a refusal that isn't its step. The prose, its stderr, and its exit codes are unchanged, and `shipmill gh pr merge` now reads the object, refusing a pull request the gate doesn't read READY as `GATE_NOT_READY` with its first refusal's fix and next (spec 154) (#2811)

## [0.320.0] - 2026-12-14

### Changed

- Spec 156 (opening an agent's pull request as an operation) lists its three build issues, #2867 to #2869 (#2800)

## [0.319.0] - 2026-12-14

### Changed

- `watch_state.py`'s and `precheck.py`'s logic moves as it is into the package modules `shipmill.state.watch` and `shipmill.scripts.precheck`, typed under strict mypy (spec 148, S-148-7): each script keeps only the guard and a shim, `shipmill state watch` and `shipmill script precheck` call their `main` in process, the watch's tier and report reads call `triage_state.py`'s `main` in process instead of starting it as a child, and `doctor.py`, `gate.py` and the moved modules import the package instead of loading either file; the watch's Python 3.10 branches go with the move; no row, output or exit code changes (#2769)

## [0.318.0] - 2026-12-14

### Changed

- `triage_state.py`'s logic moves as it is into the package module `shipmill.state.triage`, typed under strict mypy (spec 148, S-148-5): `skills/github-issue-triage/scripts/triage_state.py` keeps only the guard and a shim, so a skill script that loads it by its path gets the package module's names as the same objects, `shipmill state triage` calls its `main` in process, and `triage_states.script()` is gone: `walk.py`, `decision_label.py`, `answer.py`, `asking.py`, `link.py`, `pool.py` and `triage_states.py` import the module instead of loading the script; no state, note, output or exit code changes (#2767)
- github-pr-triage's eight scripts, `pr_gate.py`, `base_red.py`, `changelog_guard.py`, `test_proof.py`, `landed.py`, `failed_tests.py`, `release_ready.py`, and `shipped.py`, move as they are into the package modules `shipmill.scripts.<stem>`, typed under strict mypy (spec 148, S-148-9): each file under `skills/github-pr-triage/scripts/` keeps only the guard and a shim, so a reader that loads it by its path gets the package module's names as the same objects, `shipmill script <name>` calls the module's `main` in process, `shipmill gh pr create` and `revert open` import the modules instead of loading the scripts, and `shipmill gh pr merge` as the App runs the gate as `python -P -m shipmill.scripts.pr_gate`, its own process with the App's env as before; no argument, output, or exit code changes (#2771)

## [0.317.0] - 2026-12-14

### Changed

- `intake_state.py` and `plans.py` move as they are into the package modules `shipmill.state.intake` and `shipmill.scripts.plans`, typed under strict mypy (spec 148, S-148-6): each script keeps only the guard and a shim, so a script or test that loads it by its path gets the package module's names as the same objects; `shipmill state intake` and `shipmill script plans` call their module's `main` in process, `answer.py` imports the intake module instead of loading the script, and `product plans` and the project moves' heads read run intake in process, in the checkout and with the read token's environment, rather than as a child process (#2768)
- Spec 153: an issue or pull request is named by one reference, `model.ItemRef`, compared case-blind on its repo, and its kind by one `model.Kind`; `shipmill queue --json` lists an item it waits on once when a note names it under two spellings of its repo, and every other output, `link`'s and `unlink`'s refusals and the pool review's record among them, is unchanged (#2834)

## [0.316.0] - 2026-12-14

### Changed

- The logic of `chains.py`, `upstream_state.py`, `suite_lock.py` and `setup_state.py` moves as it is into the package modules `shipmill.scripts.chains`, `shipmill.state.upstream`, `shipmill.scripts.suite_lock` and `shipmill.state.setup`, typed under strict mypy (spec 148, S-148-9): each script keeps only the guard and a shim, so a script or test that loads it by its path gets the package module's names and docstring, `shipmill script chains`, `script suite-lock`, `state upstream` and `state setup` call its `main` in process, and `shipmill link` and `unlink` run chains' link in process rather than as a child; no argument, output, or exit code changes (#2771)

### Added

- Gate: `shipmill gate --dry-run --walk` lists every open issue and pull request with the walk's reading of it (status, reason, until, holder) and, for each pull request, pr_gate.py's verdict from one run; `--json` adds `"schema": 2`, `repo`, `checkout`, `totals`, `split`, and `items`, and `--view tier` orders the text by the walk's tiers (spec 141, #2850)

## [0.315.0] - 2026-12-14

### Changed

- github-ship-watch's `retro.py`, `metrics.py` and `trends.py` move as they are into the package modules `shipmill.scripts.retro`, `shipmill.scripts.metrics` and `shipmill.scripts.trends`, typed under strict mypy (spec 148, S-148-9): each script keeps only the guard and a shim, `shipmill script retro|metrics|trends` call the module's `main` in process, `shipmill goals report` and `retro.py gather` run the package module in a child process with the environment they passed before, and the metrics cache key hashes `src/shipmill/scripts/metrics.py`, so a closed week's cached measures are read once more after the upgrade; arguments, output and exit codes are unchanged (#2771)
- A goal's and a project head's holder are read as the model's `Holder` through `model.GOAL_HOLDER` and `model.HEAD_HOLDER`, and a holder word neither table knows is refused; every output stays as it was (spec 152) (#2833)

### Fixed

- Spec 151: a pull request labelled `Needs-Decision` by hand now reads as asked, in the gate's walk, the list read and `status`, and `Role:Maintainer` or `Shipmill-Ready` read as their lowercase labels: every label name in the package is compared case-blind through one type, `model.LabelName`, and each item declaration holds its labels as `model.Labels`, in GitHub's spelling, which every output keeps (#2830)

## [0.314.0] - 2026-12-13

### Added

- The model gains the walk's reading of an open item, `model.Reading` over the facts record, and `model.chain`, which places every reading's holder through the open items it waits on with spec 146's one rule (#2837, spec 149)

## [0.313.0] - 2026-12-13

### Added

- Spec 141: `shipmill gate --dry-run --walk` is to list every open item with the walk's reason, holder, retry time, and the merge gate's verdict, grouped by holder or in walk order (`--view tier`); `shipmill queue` becomes an alias of it, running the same walk with no gate job too, `status --item` prints its record, and `queue --fleet` is removed (#2407)
- Spec 149: `queue` and the gate's walk read one open item record, placing each item's holder through its chain with the model's one rule, and the walk's record says what the gate takes and what an answer frees (#2649, #2667)

## [0.312.0] - 2026-12-13

### Changed

- `gh_call.py`'s logic, the one way shipmill runs gh, moves as it is into the package module `shipmill.scripts.gh_call`, typed under strict mypy (spec 148, S-148-4): `skills/github-ship-watch/scripts/gh_call.py` keeps only the guard and a shim, so a skill script that loads it by its path gets the package module's names as the same objects and its rebindings, `shipmill.gh_call` imports the module instead of loading the script, and `shipmill script gh-call` calls its `main` in process; no retry, wait, or output changes (#2766)

## [0.311.0] - 2026-12-13

### Added

- `shipmill gate` names the candidates the start predicate held at the end of its decision line, `start held: #a (<clause>), ...`, carries them as `held` in `gate --json`, and keeps them in `held.json` in its state directory, a cache for people and the reports that decides no hand (#2658)
- `shipmill progress <n>` writes an item's one status comment, and `shipmill wait <n> --on <owner/repo#M>` links an issue or pull request to the item it waits on and posts the waits-on hold (`--turn` for a pull request's merge-order wait), each with `--json` and coded refusals; `shipmill link --json` and `chains.py link|unlink --json` give a link's refusal its code, and `shipmill gh` refuses a hand-written waits-on marker with `WAIT_BY_OPERATION` (#2730)
- `shipmill decision ask` posts a needs-decision question (or files it as a new issue with `--new`), `shipmill decision decide` a decided comment with its `decided` label, and `shipmill triage verdict` an implement verdict or a proposed plan with its `Files:` line, each with `--json` and coded refusals checked before any write; `shipmill gh` refuses these records written by hand (`QUESTION_BY_OPERATION`, `DECIDED_BY_OPERATION`, `VERDICT_BY_OPERATION`) and every relay header by hand, a veto's included (#2731)
- Every skill script runs as a command of the CLI: `shipmill state triage|upstream|watch|intake|setup` for the state readers and `shipmill script <name>` for the rest (`script pr-gate`, `script specs check`), each with the script's arguments, output, and exit code; a script run on an interpreter older than 3.14 or without the package beside it hands itself to `uvx shipmill==<plugin version>` and that command, and the skills, the gate's session prompt, and the docs name the commands (spec 148) (#2765)

### Changed

- `status --item N` and `shipmill queue` evaluate the start predicate themselves: `status --item` prints one condition per clause that holds a build candidate, with its holder and what clears it, and `--json` carries `start` with `candidate` and `holds`; `queue` places a held candidate on its first clause's holder with that clause's reason, never on `needs attention`, and its `--json` adds `clause` to such an item; an item `[agents] wip` holds reads as waiting for room under `wip` on the agent's line in `status --item`, `status --summary` and `queue`, naming the in-progress issues whose landing frees it (spec 130, #2659)
- github-issue-triage leaves the start of build work to the gate's start predicate: a gate session stacks only on a base its prompt's `Stack on:` lines name and counts no `[agents] wip` room itself, and a session the gate didn't start builds only when `shipmill status --item N --json` reads an empty `start.holds`; spec 130 is built (#2660)
- Spec 150 (asking, deciding, and the allowing verdict as operations) lists its five build issues, #2793 to #2797 (#2731)
- `shipmill gh`'s merge holds refuse with a code, as spec 143's operations do: the line reads `shipmill: <CODE>: <message>`, the message unchanged. A short head is `SHORT_HEAD`, a method the repo doesn't allow `METHOD_NOT_ALLOWED`, levels that can't be read `LEVELS_UNREADABLE`, another repo's pull request `MERGE_OTHER_REPO`, the `needs-decision` label `DECISION_LABELLED`, a never zone `ZONE_NEVER`, and the merge gate's outcomes `GATE_NO_VERDICT`, `GATE_NOT_READY`, `GATE_QUEUED` and `HEAD_MOVED`; each names its rule, its fix and whose step it is. A bot login that can't be read is `FAILED` (spec 154, #2732)
- `shipmill status --item` (its text form), `status --summary`, and `queue` run triage_state.py once: they take the open issues from the read `watch_state.py` makes anyway, which it writes to the file `--triage-out` names, instead of running triage_state.py again with the same flags; on shipmill/shipmill one `status --item` made 60 gh calls, 37 of them GraphQL, where it made 82 and 52, with the same output. With `[agents] wip` the read is made with `--wip`, as status reads it. `status --item --json` and a repo with `[product]` keep their own read (#2789)
- `pr_gate.py --wait` polls cheaply between its judgments: conditional reads (`If-None-Match`) of each pull request, its head's check runs and commit statuses, and each base branch head's, which GitHub answers `304 Not Modified` while nothing changed, spending no rate limit; the full judgment (`gh pr view`, the thread and review GraphQL reads, the base's checks, the reviews, the compare: 4 GraphQL and 12 REST calls) runs again only once one of them moved, or at the timeout, so the verdict it prints is still a full judgment's (#2790)

### Fixed

- Spec 130's S-130-19 Verification line names the pull request that built it, #2784, as the other lines do (#2660)
- A person's read command that reads as the App (`shipmill status`, `queue`, `goals report`, `product plans`, spec 112) runs its gh reads, its scripts' included, through spec 114's budget at `report` priority on the App's installation, as D-124 says the reports do: they stop at the 20% reserve (waiting out a reset at most 5 minutes away, else exiting 75), so interactive reads can no longer spend the installation down to 0 and stall the gate's ticks, claims, pushes and merges; reads as the host keep the person's environment (#2801)

## [0.310.0] - 2026-12-13

### Changed

- Spec 119 (every merge carries its origin as Shipmill-Session and Shipmill-Origin trailers, and the metrics split merges by origin) is `built`, its Verification naming how each criterion was checked on main (#2039)
- github-issue-resolve and the implementer brief tell a session to open its pull request with the `Shipmill-Session:` and `Shipmill-Origin:` lines (a person's session writes `${CLAUDE_SESSION_ID}` with `steered`; in a gate session shipmill gh writes them), the spec gate, the CI-failure revert and product intake's project stop run `shipmill spec open` and `shipmill revert open` with `--session ${CLAUDE_SESSION_ID}` outside a gate session, and github-ship-watch names Merges by origin among metrics.py's measures (spec 119) (#2206)
- A session's end is read from its result: a network failure it retried on its way to an ok result reads `ok`, not `error`; a session whose result is an error, or that has none, after network failures in its `gh` or `shipmill` calls, git's own error in a `git` fetch, pull, or push, or Claude's own API error (never a test run's or a git hook's output) ends `network`, which counts toward no `DEAD_STREAK` and pauses the host until GitHub answers; Claude's API 403 refusing the account ends `auth` and pauses the host until one probe session, started by one gate at most every 30 minutes once `claude auth status` passes, ends ok (D-183) (#2493)
- Spec 148 (the skill scripts' logic moves into the package, each script a CLI command) lists its eight build issues, #2765 to #2772 (#2645)
- The gate's walk hands a build row (ISSUES NEEDS_PR or UNBLOCKED) only when the new start predicate, `src/shipmill/start.py`, holds nothing for it: an open blocker on the list read or in its start record, an open spec pull request, a standing revert, an open veto window or unanswered veto, another holder's live claim, or the `[agents] questions` limit. A held candidate is neither handed nor recorded, and the walk names each held candidate with its clauses (D-186, #2656)
- The gate's start predicate gains the `stack` and `wip` clauses (spec 130): a candidate whose only open blockers are issues in progress through one open pull request is handed as `ISSUES UNBLOCKED #N stack on #P`, its session's prompt naming `Stack on: #P (branch <head>)`, unless that pull request or its issue waits on the maintainer's answer; with `[agents] wip = N`, the walk hands no build row once N of the agents' issues are in progress, counting the ones it hands, and still hands triage, decided and pull-request work, with a `WIP limit:` line in the prompt of a session started while the limit holds every candidate (#2657, #2312)
- `shipmill gh` reads a relay's needs-decision question before its grammar: a relay on an item with no question is refused once, for the question, and the refusal names `shipmill decision note` (#2726)
- `shipmill gh` refuses a relay posted by hand (`Decision by ...` with an answer line) with `RELAY_BY_OPERATION` before any read, naming the command that writes it; a veto relay after a decided marker still posts (D-120), and one under a question alone is refused (#2729)
- A relay command's refusal line starts with its code (`shipmill: NOT_MAINTAINER: ...`), and `decision answer` reports a `--by` that isn't the maintainer and a missing question together (#2729)
- Spec 145: a pool review never proposes as a duplicate a pair where either issue is an accepted opportunity (`planned`) or a goal plan, since the request intake grouped under it, or the plan written for it, is intended work (#2740)
- One domain model module, `shipmill.model`, holds the one `Holder` (with spec 091's summary line as `Holder.line`), the open item record and the rules that place an item on its holder through its chain; `status --summary` folds that `Holder` instead of keeping a second one, and every output stays the same (spec 146, #2773)

### Added

- With `[agents] app_id` set, `shipmill gh pr create` and the API's pull request create read the body's `Shipmill-Session:` and `Shipmill-Origin:` lines before any token: outside a gate session a body missing either, giving one twice or out of form, or naming origin `gate` exits 2; in a gate session a body with neither gets both above the agent marker from `SHIPMILL_SESSION`, which `shipmill gate` now sets in each headless session's env; a pull request's body edit keeps its current lines (spec 119) (#2202)
- `shipmill spec open` and `shipmill revert open` open their pull request with its `Shipmill-Session:` and `Shipmill-Origin:` lines: in a gate session the gate's, from `SHIPMILL_SESSION`, and elsewhere from a new `--session <uuid|none>` (`steered` for a session's id, `hand` for `none`); outside a gate session without it they exit 2 before any push or write (#2205)
- `triage_state.py --json` gives each candidate for build work (NEEDS_PR or UNBLOCKED, or BLOCKED that would read so without its holds) a `start` record naming the state it reads without its holds and each blocker, spec pull request, revert, and veto window that holds it, with the stack base's pull request on a blocker in progress; its states and notes are unchanged. `watch_state.py`'s tier 6 read carries the record for every candidate and lists the BLOCKED ones in an `ISSUES_OPEN` row that is no action (#2655)
- `shipmill decision note <n> --by <login> --text "<choice>" [--until "<condition>"]` records a maintainer's choice made in a session on an item with no needs-decision question, under its own `<!-- shipmill:decision-note -->` marker; `triage_state.py` and `intake_state.py` give the item's row `decided`, so triage and intake don't propose its declined or deferred work again before its condition holds (spec 144, D-181) (#2726)
- Spec 143: a layer of domain operations with one JSON refusal shape (a stable code, the rule's source, the fix as a command, and who takes the next step), the relay family first: `--json` on every relay command, a `decision veto` command, and `shipmill gh` refusing a relay composed by hand in favour of its operation (#2727)
- `--json` on `shipmill decision answer`, `decision note`, `goal-plan answer`, `project` and `opportunity`: one JSON object on stdout, the result (`comment`, `dry_run`, `label_removed`) or every refusal at once, each with a stable `code`, its `rule`, the `fix` command and who takes the `next` step, and `written` when a step after the relay failed (spec 143) (#2729)
- `shipmill decision veto <n> --by <login> [--text "<what instead>"]` relays the maintainer's veto of a decision taken at notify, read back as their veto first (D-103, spec 143) (#2729)
- Spec 145: a pool review that reads a repository's open issues and pull requests as a whole and proposes duplicates to close, root-cause clusters a session judges from its seeds, a focus move, and the goals and pull requests out of step with the direction; it takes links and duplicate closes as the App under the repository's policy, leaves focus and holds to the maintainer, and keeps its record of what was proposed, taken and declined in one issue on the forge (#2740)
- `shipmill pool review`, `pool propose cluster` and `pool take` read a repository's open issues and pull requests as a whole and propose duplicates to close, root-cause clusters a session judged, focus moves, pull requests serving no open goal and open goals no work serves; the record lives in one issue labelled `shipmill-pool-review`, a decision note declines a proposal until its evidence changes, `pool take` writes a cluster's links or closes a duplicate under `[autonomy] triage`, and github-issue-triage's "Review the pool" workflow runs them from github-ship-watch's Weekly retro (spec 145) (#2740)
- Docs: `docs/domain-inventory.md` gains a Layers section naming shipmill's four layers (the model, the operations, the guardrails, the policy) beside the reconciler and the adapters, the rule that a guardrail lives inside the operation it guards, where each layer lives, a table placing every module under `src/shipmill/` and every skill script in one place, and the places that break the rule today, each linked to its issue (#2742)

### Fixed

- Decisions: the merge gate, `status --item`, and `decision answer` skip a withdrawn needs-decision question; the gate reads a question that asks again what the maintainer already answered by that answer while it covers the head, `shipmill gh` refuses such a repeat at the same head, and `decision answer` answers an open question without the `needs-decision` label (#2737)
- `shipmill pool propose cluster` refuses a `--case` holding a carriage return or any other line break the record's reader splits at, not only a newline, so the run comment keeps that event's kind and items (#2740)
- A pull request's body edited through `gh api -X PATCH repos/<owner>/<repo>/issues/<n>` keeps its origin lines as an edit on the pulls path does; the remaining skill steps that open a pull request name the origin lines or `--session`; `shipmill verify`'s headless env carries `SHIPMILL_SESSION` as a gate session's does (spec 119) (#2744)

## [0.309.0] - 2026-12-13

### Added

- Every command form a skill prescribes to a headless gate session, each line of a `bash` or `sh` block and each `gh`, `git`, `uv`, `uvx`, or `shipmill` code span, now passes the gate's allowlist and the delivery hook, checked in CI and never run (spec 132): the skills now write `shipmill gh` for the writes they named as plain `gh`, run their scripts with `uv run --no-project python`, and drop the `cd`, `test`, `awk`, and `for` lines a headless session can't run; `skills/command-forms.toml` lists the forms the text forbids, a person runs, or writes as a synopsis (#2643)

## [0.308.0] - 2026-12-13

### Changed

- `shipmill status --summary` and `shipmill queue` read the open issues past the first page of 20 by number, beside each other, instead of one page after another: triage_state.py's new `--open-by-number` lists the open issues' numbers beside its first query (its oldest page beside its newest, so up to 200 issues in one round) and reads the rest in chunks of 20 at once, the same issues in the same order, so the printed lines are unchanged; a list that fails, or a read GitHub's resource limits reject, falls back to the paged read. On shipmill's 129 open issues, triage_state.py's read took about 11 s where the paged read took 26 to 44 s; the gate's walk and the full report page as before (#1995)

### Added

- Docs: `docs/structure-reads.md` measures, over one week of shipmill's own gate sessions, how much of the `Read` and `Grep` output went to finding shipmill's structure rather than to code the session then changed, per session kind (triage, implement, review), with the method, its limits, and a sample of classified calls (#2723)

## [0.307.1] - 2026-12-13

### Fixed

- An opportunity the maintainer answered "keep it open until ..." no longer reads as waiting on their accept or decline: a `Kept open until: <condition>` line in its newest trusted triage comment makes `shipmill status --item` and `shipmill queue` read it as waiting until that condition, off the maintainer's lists, until its body is edited after that comment (product intake grouping a request into it), which brings it back (#2266)
- The merge gate no longer reads a relay about something else, such as the lifting of a hold, as the newest answer to its open question, so it no longer asks a question the maintainer already answered (D-180). `shipmill decision answer` ends each relay with a hidden `<!-- shipmill:answers <id> -->` line naming the question comment it answers; `pr_gate.py`, the retro's count, and `status --item` skip a relay naming another comment, and the relay grammar leaves the line out. A relay without the line reads as before, and `status --item` names the answer the merge gate counts on a pull request's question (#2625)

## [0.307.0] - 2026-12-12

### Added

- Docs: `docs/domain-inventory.md` lists every declaration of shipmill's domain concepts (an item, a pull request, a holder, a state, a step, a blocker, a hand, a claim, a session, a decision, an opportunity, a plan) in `src/` and the skills' scripts, who reads and writes each, where two declarations of one concept disagree with the case that shows it, the declarations that only share a name, and a proposed order for a domain types module (#2647)

## [0.306.0] - 2026-12-12

### Security

- A headless gate session is denied the Claude token file (spec 035) wherever it lives: the path `--claude-token` names and the file it resolves to join `sandbox.filesystem.denyRead` and the `Read`/`Edit` rules of `permissions.deny`, sandboxed or not, after every `[agents.sandbox] read` entry and grant, as a Console API key file already was; before, a token outside `~/.config/shipmill`, or `~/.config/shipmill/claude-token` linked to a file elsewhere, stayed readable (#2572)

### Changed

- `shipmill gate` runs the change check on the tick whose pre-check sees a move, with no `--every` window between two change checks (spec 138, D-179, superseding D-146): no tick decides QUIET `change seen at …; the change check runs at …` any more, and D-146's attribution read is gone. A tick whose change check failed, or whose walk stopped before it settled, keeps in `precheck.json` the reads it started with, so the next tick reads the same move again; `precheck.json` keeps no `pending`, `tried` or `writer` (one written with them still loads), `tick.json`'s `precheck` has no `due`, and a LAUNCH tick's `seen` ready time is the tick's start. `shipmill gate --every` is still accepted and read by nothing, so a launchd job written before it keeps running; `shipmill launchd` writes no `--every` into a job, accepts and ignores its own, and takes `--interval` (`--check-every`) from 1 to 1440 minutes, and the fix that writes a job again drops `--every` and keeps its interval (#2635)

## [0.305.0] - 2026-12-12

### Added

- A repository whose owner isn't `shipmill` can land as the App: `shipmill init --caller --land-as-app` writes it a local land job, `.github/workflows/shipmill-land.yml`, generated from the `land.yml` the wheel now ships, and points the release workflow's `land` job at it, where `secrets: inherit` reaches the environment's `SHIPMILL_LAND_KEY`. `shipmill doctor`'s `landing` row fails on a stale or hand-edited copy, naming the refresh, `shipmill init --caller --land-as-app --force`, and warns on a copy from a newer shipmill; the `workflow`, `ci`, and land-grant rows and `shipmill ruleset` take the local land job as the land job (spec 121) (#2272)

### Fixed

- `pr_gate.py` no longer reads `requirements.txt`, `constraints.txt`, `CMakeLists.txt`, or a markdown file under a `tests`, `test`, `fixtures`, or `fixture` folder as documentation: a `.txt` counts only under `docs/`, so such a PR needs its review record and a base that gained such a file keeps the `behind:` line; a base that set a spec to `status: built` keeps that line too, as a docs-only PR setting one needs a record (#2406)
- Specs 030, 055, 056 and 119 and the landing reference no longer describe the merge API's `PUT` as a merge route of `shipmill gh` as the App: S-030-13, S-030-23, S-055-1 and S-055-2 now say S-119-9 replaces their `PUT` part, and spec 119 names them (#2627)
- A repo name ending in a newline, in a `shipmill states --add` file or a fleet file, now exits 2 naming it instead of passing as another repo and splitting the table's row (#2705)

## [0.304.0] - 2026-12-12

### Changed

- Spec 138's QUIET `handed:` part names the date of a time on another UTC day than the tick's, and `tick.json`'s `handed` entries carry `waits`, so `shipmill status` prints the same `until <owner/repo>#<N> changes` as the gate (#2641)
- shipmill's own repository works only on what its maintainer filed or accepted: an issue an agent finds itself in shipmill's code, which no connected repository's gate is blocked on, goes under the held project #2683 and no session starts on it; in the week to 2026-12-12 such issues were about 90 of the 216 the App filed (#2683)

## [0.303.2] - 2026-12-12

### Fixed

- In a repository with no workflow on `pull_request`, `pull_request_target`, or `merge_group`, a reviewed pull request that ran no checks no longer reads `needs attention` while the gate hands it to sessions with nothing to do: `pr_gate.py --park` parks it for the maintainer as it parks exit 7, its `parked:` line naming the missing pull-request CI and its verdict still PENDING, so `status --summary` and `queue` count it under `waits on you`, and `status --item` names the cause in `doctor`'s words with both clears, add pull-request CI or merge it by hand (D-178) (#2712)

## [0.303.1] - 2026-12-12

### Fixed

- A headless gate session no longer loads the user's own `CLAUDE.md` files or auto-memory: the gate's `--settings` sets `claudeMdExcludes` for the home's `.claude/**` and `CLAUDE*.md` and `autoMemoryEnabled: false`, since a gate's workspace under the home reached `~/.claude/CLAUDE.md` through the parent-folder walk and `--setting-sources` doesn't switch auto-memory off (#2702)

## [0.303.0] - 2026-12-12

### Added

- `docs/state-model.md` section 1.2 records how often each triage state was read and handed across the connected repos' gates over 30 days, as `shipmill states` counted it, with private repos summed into one column and a `merge into` or `keep:` verdict for every state no gate handed (#2654)

### Fixed

- The skills' `fleet.py` and `specs.py split --repo` refuse a repo name with a trailing newline, such as `repo = "owner/name\n"` in a fleet file, as they refuse any malformed owner/name, instead of accepting it (#2707)

### Changed

- `shipmill gh` refuses, with exit 2 before gh runs, a `Triage: **implement**` or `Proposed plan:` verdict whose `Files:` line `pr_gate.py` can't read for the issue's allowed files (no path in backticks, as a list under a bare `Files:` line, or an empty, absolute, or `..` path), in a repo whose config has `[agents]`, so the gate no longer holds the pull request on it after review and CI pass (D-177) (#2708)

## [0.302.0] - 2026-12-12

### Added

- `shipmill states --json` prints each host's counts apart, holding only repo and host names, windows, and each kind's hand, subject, read and peak counts, never an issue number, title, note, item text, session id or path; `--add FILE`, repeatable, sums another host's `--json` output into the table, naming each repo's hosts, and a file that isn't `--json` output exits 2 naming it, as spec 129 says (#2653)

## [0.301.0] - 2026-12-12

### Changed

- A headless gate session loads the repo's settings alone (`--setting-sources project,local`), and the gate carries from the user's `~/.claude/settings.json` only its `hooks` and `permissions.deny` rules, `model`, and the `shipmill@shipmill` entry, with its `env` in the session's process environment and never in an argument `ps` shows (D-176), so no main or subagent thread loads the person's own skill listing, `CLAUDE.md` or memory; `shipmill verify` counts the user's deny rules and no longer its allow rules (spec 139, #2690)

## [0.300.0] - 2026-12-12

### Added

- `shipmill states [--since 30d] [--repo owner/name ...] [--fleet FILE] [--host]`: a read-only table of how often each triage state was handed and read on this host's gates, one row per triage state and tier 6 kind with its hands, the hands without subjects, subjects, reads and peak, counted from each gate's `ticks.jsonl` and `sessions.jsonl` (with the current `snapshot.json` readings as one marked sample when no tick line kept `states`); a repo with no gate state directory here is listed under "no records on this host", and a window above the journals' 30-day retention or a malformed journal line exits 2 (spec 129) (#2652)
- Spec 139 and D-175: a headless gate session loads the repo's settings alone (`--setting-sources project,local`), and the gate carries the user's hooks, deny rules, model, env and `shipmill@shipmill` plugin entry into its own `--settings`, so no thread loads the person's own skills, `CLAUDE.md` or memory (#2690)
- Spec 140: the subagents github-issue-triage and github-pr-triage dispatch run as the plugin's lean `shipmill:worker` agent (`Bash Read Edit Write Grep Glob Skill`) in place of `general-purpose`, so each starts with about half the fixed context (#2692)

### Fixed

- The three github-issue-triage references split out in #2688 pin the plugin's release, 0.299.1, like the rest of the skills (#2688)

### Changed

- github-issue-triage keeps step 7's per-flag handbook, Chains, and Reports from other repos in `references/flags.md`, `references/chains.md`, and `references/upstream.md`, read only when a session acts on them, so every gate session loads about 10k fewer tokens of skill text (#2688)
- D-176 supersedes D-175 and amends spec 139: a headless gate session gets the user's `env` in its process environment, never in the `--settings` argument `ps` shows, and an unreadable user settings file stops the launch with exit 2 (#2690)
- Spec 140 (shipmill's subagents run as the lean `shipmill:worker` agent) is `built`, its Verification naming how each criterion was checked (#2692)
- The subagents github-issue-triage and github-pr-triage dispatch (implementer, reviewer, second look, spec reader) run as the plugin's `shipmill:worker` agent, with the tools `Bash Read Edit Write Grep Glob Skill` and a short prompt, in place of `general-purpose`: each starts with about 18k tokens of context instead of about 37k (spec 140, #2692)

## [0.299.1] - 2026-12-12

### Fixed

- A write that failed on a transient error through `shipmill gh` in a gate session says once that it may have gone through: `shipmill gh` leaves its own line out when the session's gh helper already said it for that command (#2681)

## [0.299.0] - 2026-12-12

### Added

- A gate tick whose walk read tier 6, in full or patched, now keeps under `states` in its `ticks.jsonl` line how many open issues each triage state held, counts alone with no issue number, title or note; `shipmill history` reads lines with or without the key (#2651)

### Fixed

- A headless session's bare `gh` follows the retry policy as `shipmill gh` does: the session's gh helper (and a tick's gh shim) runs a read that meets a 5xx or a cut connection once more after 5 s and prints its output once, and a write that fails on a transient error runs once and says it may have gone through, naming the read to check first; a `--paginate` or `--watch` read, a read of stdin, and a command from a terminal run as before (#2670)

## [0.298.0] - 2026-12-12

### Fixed

- `shipmill gh` follows the retry policy: a read that meets a 5xx or a cut connection runs once more after 5 s and prints its output once, a rate-limited single-page `gh api` read waits up to 60 s, and a write that fails on a transient error runs once and says it may have gone through, naming the read to check first; from a terminal, and for a `--paginate` or `--watch` read, gh runs as before (#2490)
- The gate's decision line names the tiers a walk actually read: a walk that skipped tiers 4 and 6 by its list read now says `read tiers 1-3, 5, 7`, not `read tiers 1-7` (#2665)

### Added

- `shipmill history --follow` prints the history since `--since`, then each tick line and session end the journals gain, each once, as they come, a journal the retention step rewrote printing nothing again; `--json` prints one object per line and `--fleet` starts each line with its repo; it reads no GitHub, writes nothing, exits 0 on SIGINT or SIGTERM, and refuses `--chart`, `--waits` and `--until` (spec 138) (#2634)

### Changed

- `shipmill history`, its pause lines and `--waits` print every time in UTC, as the gate's log and decision text do, and `--since`/`--until` read `today` and `YYYY-MM-DD` as UTC midnight; `--json` keeps each time's offset, and `--chart` keeps the host's local zone and local midnight (spec 138) (#2634)

## [0.297.0] - 2026-12-12

### Changed

- Specs 129 and 130 list their build issues: spec 129 (how often each triage state is read and handed) in #2651 to #2654, spec 130 (the gate's start predicate) in #2655 to #2660 (#2352, #2356)

### Fixed

- product-intake's opportunity reference no longer says `shipmill opportunity accept` refuses a measure: the triage line still names only an open goal of kind goal, and the maintainer's accept may name a standing measure, which becomes that measure's plan request (D-152) (#2429)
- A gate tick no longer ends `ERROR` on one dropped connection: shipmill's `git fetch` and `git ls-remote` run once more after 5 s when git reports a transient network failure (an unresolved host, a reset, refused, or timed-out connection, the remote hanging up, a 5xx), and still fail at once on refused auth or a missing ref, as `docs/retry-policy.md` says; the page now also says what a gate does when `uvx` can't reach the package index (#2491)

## [0.296.0] - 2026-12-12

### Added

- `docs/retry-policy.md`: one retry policy for every command, tick, and session, with the failure classes by operation kind, the retries, waits and longest wait for each, what follows when they run out, how a session's end maps to a pause or backoff, and where each rule is built, each gap linking its issue; D-174 makes it binding, and the gate walk, install, README, the skills, and `shipmill.gh_call` point at it (#2489)

## [0.295.0] - 2026-12-12

### Changed

- Spec 132's Issues section names its build issue, #2643 (#2041)
- Spec 130 is approved and follows spec 131: its build no longer touches `[agents] state_labels` or a labels read, `queue` evaluates the start predicate from its own read, and the spec names D-149 and D-154 where it named the decisions they superseded (#2352)
- Spec 129 names the gate's records under its state directory (`<state>/ticks.jsonl`), so `specs.py split` no longer reads them as missing repo paths
- A gate's sweep now deletes the lapsed claims of closed items: each `refs/shipmill/claims/<N>` whose lease has passed on a number its walk's list read doesn't name among the open issues and pull requests, from the claims and the list the tick already read, with GraphQL `updateRefs` at the tip read, so a ref moved since is kept; a live claim and a lapsed claim of an open item are kept, a failed delete is a line in `sweep.json` and fails nothing, and the claim reads no longer grow with every claim ever written (#2495)

### Added

- Spec 135: `[agents] wip` is deprecated in favour of `[agents] questions` and the gate's start predicate: `doctor` warns, a `drop-agents-wip` upgrade removes it, the `--wip` flags of `triage_state.py` and `intake_state.py` name the gate on stderr, the skills stop telling a session to read room, and a goal plan's `no-work` and `stalled` triggers wait on the questions limit instead; refusing the key stays its own later decision (#2354)
- `shipmill history` says what each gate session did: the headless prompt asks a session to start its final message with one line naming each item by `#N`, and its `sessions.jsonl` line keeps that line as `summary` and, as `touched`, the numbers of the repo's issues and pull requests its successful `shipmill gh` writes named. A session's end reads `ended 07:45 after 22 min, ok, $15.70: Landed #2522; also #2526`, a LAUNCH tick that started several sessions prints a line for each with its own end, and `--json` adds `session_ends`, one per session in launch order. Lines written before read as before (#2632)
- `shipmill gate`'s QUIET line says which of the pull requests it lists as failing CI, conflicting, or waiting to land the gate holds a hand on, and until when: `handed: #2521, #2523 until 06:08 UTC; #2540 while its session runs; #2541 until other/lib#5 changes`, grouped and ordered by when each hand falls due (its backoff's until, else its handing plus `retry_hours`; an idle one's handing plus `idle_days`, or `until it changes` once handed on time). `tick.json`'s `in_flight` carries `handed`, each pull request's `number`, `until` and `why` (`retry`, `running` or `idle`). The tick reads them from `handed.json` and the config alone, with no GitHub read (#2633)

### Fixed

- `shipmill opportunity accept <n> G-<n>` takes a standing measure the direction lists, whose accept is that measure's plan request (D-152, D-173), instead of exiting 2; a met, dropped, or unlisted goal and a goal of no kind are still refused (#2404)
- The gate wakes an open issue parked on another issue of its repo on the first change check after that issue closes, instead of on the next sweep: the change check lists the issues closed since its cursor in its one query, and one that an open issue's kept tier 6 reading links is a change, so the walk reads the parked issue again (S-092-19, S-092-20) (#2457)
- `shipmill status --item` under `[autonomy] land = "observe"` no longer tells the maintainer to wait for the `shipmill-ready` label before merging: no session reviews or labels a pull request there, so `merge:` names the maintainer and the merge command alone (#2548)
- `shipmill queue --json` (with `--fleet` too) and `status --item N --json` give a record placed through another item the clears its text line shows, naming the item at the end of its via links (`answer the question on #M`) instead of the carrier's literal `on it`; `why` and `via` keep their values (#2551)

## [0.294.0] - 2026-12-11

### Added

- `shipmill gate` names the open issues its walk can't take: a QUIET or UNCHANGED decision line ends with `waiting: 2 on you (#12, #15), 1 blocked`, `tick.json` and `--json` carry `not_taken` with each issue's state, holder, and step, and every walk's `ticks.jsonl` line keeps the rows it read and that list (its first 50 issues). The list is the newest tier 6 read's, kept in `snapshot.json`, so a tick that skips tiers 4 and 6 says how old it is (`waiting, read 3 h ago: ...`) and makes no GitHub read for it; it never decides a hand (#2486)

### Changed

- `shipmill gate` runs the config-upgrade proposal on the first tick after its version or the default branch's `.github/shipmill.toml` changed, and the App permission notice on the first tick after its version changed, each once, instead of on every sweep; `proposed.json` in the gate's state directory records what each last ran at, and a failed one runs again on the next sweep (D-171) (#2503)
- product-intake's command blocks run shipmill as `uvx shipmill==<version>`, the plugin's pin, never a bare `shipmill` the delivery hook refuses, and a test keeps every skill's command blocks that way; `docs/direction.md`, `docs/goals.md`, `docs/leaks.md`, `docs/release-lanes.md`, `docs/flow.md` and `docs/state-model.md` give the CLI as `uvx shipmill==<plugin version>` (D-160), and specs 026 and 031 mark S-026-19 and S-031-30 amended by it (#2530)
- Spec 138 lists its four build issues, #2632 to #2635, in its Issues section (#2568)

### Fixed

- The S-128-5 label scan splits a comma-separated flag value given as the next argument-list item (`"--label", "blocked,needs-decision"`), reads a quoted flag value in a gh command string and every code span of a list before the word "labels", and no longer reports a line past a one-line string with an escaped newline (#2596)

## [0.293.1] - 2026-12-11

### Fixed

- A credited `shipmill gh pr merge --squash` or `--merge` whose default body already names every decider reads the repo's commit-message setting and the pull request's commits once, not twice, to write the merge's origin lines (#2626)

## [0.293.0] - 2026-12-11

### Changed

- With `[agents] app_id` set, `shipmill gh pr merge --squash` or `--merge` writes the pull request's `Shipmill-Session` and `Shipmill-Origin` into the merge commit's trailer block, after any `Co-authored-by` credit, with or without `[agents] author` or `credit`: the pair its body carries, else `hand` for a person's pull request with no agent marker and `unknown` for any other, said on stderr and never refused; the merge API's `PUT` through shipmill gh is refused whenever `app_id` is set, naming `shipmill gh pr merge <n> --<method>` (spec 119) (#2203)

## [0.292.1] - 2026-12-11

### Fixed

- Assisted mode's `shipmill gh pr merge` names the App's bot in a `Co-authored-by` trailer whenever it merges with a merge commit (`--merge`, or a stack's base), whoever opened the pull request, since GitHub makes the person merging that commit's author; a squash of a pull request the App opened still names it nowhere, as the App is its author (D-170) (#2254)

## [0.292.0] - 2026-12-11

### Removed

- shipmill writes and reads no state labels (spec 131, D-154): `shipmill labels` is gone, no gate tick reconciles the `holder:`, `step:` and `zone:` labels or reads or writes `labels.json`, and the label registry and the docs' label tables no longer list them; delete those labels from a repository by hand once this release is out (#2419)

### Deprecated

- `[agents] state_labels` is read by nothing: a config that sets it still loads, `shipmill doctor` warns naming the key and to delete it, `shipmill deprecations` lists each repo that still sets it, and a value that isn't a boolean is still refused (#2419)

### Added

- `shipmill launchd --interval N` names what the option sets, the job's `StartInterval` in minutes (1 to `--every`, default 5); `--check-every` stays an accepted alias of the same option, and `--help`, the install guide, the setup skill, and the fix lines `doctor` and `status` print name `--interval` (#2571)

## [0.291.0] - 2026-12-11

### Changed

- A running tick's claim renewal reads with the cached read token, minting none while it has 30 minutes left; spec 103 (S-103-32) and the gate walk say so (D-169) (#2482)

## [0.290.1] - 2026-12-11

### Fixed

- Product intake reads an `accept G-<n>` or `accept new goal` answer given as the numbered option of the question it answers, such as the relayed ``1. `accept G-15` `` or a bare `1`, so the accepted opportunity reads into the goal it names instead of NEEDS_GOAL; a number and a text naming different options, or words past the option, still name none (#2620)

## [0.290.0] - 2026-12-11

### Added

- Spec 133: a `## Check` that can run only after a time it names waits for that time, recorded in a check-after comment, and the gate reads it again then (#2453)
- `triage_state.py` reads a trusted check-after comment (`<!-- shipmill:check-after <YYYY-MM-DDTHH:MM:SSZ> -->`) on an issue whose `## Check` is due: until that time it reads BLOCKED `check waits until <time>`, not an action, and VERIFY_DUE after; an unreadable time adds `check-after unreadable` to the VERIFY_DUE note, and github-issue-triage says to post one only for a time the check names and the session worked out (#2615)
- `triage_state.py --patch` keeps a BLOCKED `check waits until <time>` reading with that time as its `due` (the earliest of it, a veto window's end and `parked_at`), so the gate's first patched read at or after it reads the issue again as VERIFY_DUE, with nothing changed or written on GitHub; spec 133 is built (#2616)

## [0.289.3] - 2026-12-10

### Fixed

- `shipmill factory`'s gate check reads an UNCHANGED walk whose every handed item holds on the maintainer (a waits-on hold, a needs-decision pull request, a merge only the maintainer makes) as it reads a QUIET tick: ok, naming what each one waits on, with no "read that session" fix; the gate's line names them, and its idle line names the session handed the item last, not first (#2602)

## [0.289.2] - 2026-12-10

### Fixed

- `shipmill unlink` posts the comment that takes the hold up before it reads whether `text-wait` comes off, so a failed read of a listed blocker through its product token no longer leaves the unlink without its comment (#2605)

## [0.289.1] - 2026-12-10

### Fixed

- The gate never reads a pull request that conflicts with the default branch as idle: it hands it to a session again once `[agents] retry_hours` pass after its hand, whatever happened on it, instead of waiting `idle_days`; `status --item` names that hand and its time, and github-pr-triage's session rebases a conflicting pull request or writes on it why it can't (D-168) (#2590)

## [0.289.0] - 2026-12-10

### Changed

- The gate's launch preflights pause the host for a cause that isn't the repo's: the first gate a `HOOKS_FAILED`, `CLAUDE_AUTH`, or `GITHUB_AUTH` outage refuses writes one record under `$XDG_STATE_HOME/shipmill/host/`, and every gate's tick reads it before any GitHub read and ends `PAUSED`, naming the pause and what lifts it (a changed plugin version, `claude auth status` passing, GitHub answering, asked at most once every 5 minutes across the host), instead of walking 100-150 s to be refused again; `shipmill status` names it and `shipmill doctor` gets a `host pause` row (D-167) (#2492)

### Fixed

- `shipmill unlink --blocked-by` reads a home issue's private listed blocker through its product token, as `link` does, so `text-wait` comes off once every line left is recorded; spec 126 says either issue of a link can be the one the writing token can't read (#2603)

## [0.288.0] - 2026-12-10

### Changed

- `watch_state.py --sweep`, and `--tier 5` and `--tier 7`, run only the reads their timed rows come from (`SWEPT_READS`, listed beside `SWEPT`): the release workflow's runs and plan, the open `shipmill-upgrade` issues, the upstream reports, the direction's state, and product intake's run, never the whole report's triage, pull request, tag and PyPI, milestone, incident, or hold reads. The rows are the same the full report gives in those states, and `sweep.json` keeps its format (#2494)

## [0.287.0] - 2026-12-10

### Changed

- No gate tick builds the goal report any more (D-165): the sweep runs product intake without the goal triggers, so it runs no `retro.py gather --goals`, takes no `report.lock`, and keeps no `goal-report.json`. Only what needs the report leaves the gate: DIRECTION_DUE leaves tier 7 and the sweep, and the sweep's PLANS row carries no goal's PLAN_DUE or GOAL_OVERDUE; the PLANS row stays in tier 7, so the gate still takes up an answered plan, files an accepted plan's items, and starts or stops a project. The new trigger is github-ship-watch's weekly retro: it runs the full report, opens each due `Direction:` proposal, and has product intake propose each due goal's plan; schedule it for a repo whose direction lists goals, which `shipmill doctor`'s new `goals` line says. `status --summary`'s GOALS line and `shipmill goals report` still compute the report themselves (#2488)

### Added

- `shipmill factory --only <check>` runs one factory check alone; `--only gate` (with `--json` too) reads the gate's launchd job and tick.json and nothing of GitHub, and the `gate` entry of `factory --json` carries a typed `state`: `on`, `off`, `missing`, `failing`, or `stalled` (#2592)

### Fixed

- Spec 005 marks S-005-3 as amended by D-162 and names the `HEADLESS_DENIED` deny list where it named `--disallowedTools AskUserQuestion` alone, and shipmill-setup's headless paragraph keeps its wrap width (#2593)
- The gate's launch now times out its `claude plugin list --json` reads (the plugin check, the hook self-test, and the `[agents] verify` check) and its marketplace read after the same 120 s the switch's plugin read and uvx probe get, so a hung `claude` is reported as a failed plugin read instead of holding the tick; spec 031 marks S-031-24 dropped by D-164, with its `--plugin-dir` part kept as S-031-31 (#2594)
- Links: a blocked-by write's NOT_FOUND names the issue the writing token couldn't read, the waiting one when the blocker resolved through that token, and both (`text only: the writing token can't read <M> or <N>`) when it can't tell; a home issue's `text-wait` comes off when a private listed blocker records its line, read through that blocker's product token; and `shipmill link --product`'s help names `--blocked-by` too (#2595)

## [0.286.0] - 2026-12-10

### Changed

- shipmill's own repository turns `[agents] state_labels` off again: since the gate, `queue` and `status` read the repo's facts in every repo (spec 131), the key only drove the display-only label reconcile, whose writes made each sweep hand idle items again (#2417)
- Every gate reads tiers 4 and 6 only when its list read shows an item due, whatever `[agents] state_labels` says: a repo with the key off or unset no longer reads both tiers on every walk. An item written on since `listed.json`'s `at` is due whoever wrote, a `labels.json` in the state directory no longer exempts the label reconcile's own write, the idle test reads each item's raw `updatedAt`, the list read gives no item a holder, step kind or zone, and a `holder:`, `step:` or `zone:` label on a pull request changes the change check's signature as any other label does (#2417)
- `queue` and `status --summary` read the repo's facts in every repo, whatever `[agents] state_labels` says, so an answered item no longer reads as the maintainer's until the next sweep; `--full` still parses on both and changes nothing, `queue --json` carries neither `read` nor `unlabelled`, `status --summary --json`'s `split` carries no `unlabelled`, and `schema` stays 1. `decision answer`, `goal-plan answer`, `project` and `opportunity` print `status --item N`'s state line and write no state label, and `status --item N --json` drops `labels` and carries `zone`, its open question's zone or `null`, read only on an item labelled `needs-decision` (spec 131) (#2418)
- Labels: every module of the package takes a label's name, color and description from the label registry instead of a constant of its own, and `github.py`'s own table of label descriptions is gone; the labels shipmill creates and reads are the same (#2440)
- Links: `chains.py link --product` (and `shipmill link --product`) takes `--blocked-by`, so the coordinator links a wait across the product's repos through the product token; a blocked-by whose write answers NOT_FOUND after both issues resolved goes text only with `text-wait` (`text only: the writing token can't read <M>`) instead of exiting 2 with nothing written; a component's refusal names the coordinator's link, and the docs drop the cross-owner refusal GitHub never returned (D-163) (#2477)
- A headless gate session, sandboxed or not, now denies `AskUserQuestion`, `CronCreate`, `CronDelete`, `ScheduleWakeup`, `RemoteTrigger`, `PushNotification`, and `Workflow` through one `--disallowedTools` list, `HEADLESS_DENIED`, which `shipmill verify`'s check reads too, so a user scope that allows them no longer lets an unattended session schedule, trigger, or notify; `SendMessage` and `ListAgents` stay allowed (D-162) (#2496)
- `shipmill gate` runs on the version of the plugin its sessions load: a tick that starts on another version (the launchd job's `shipmill@latest`) re-executes once as `uvx shipmill==<plugin version>` with the same arguments before it reads GitHub, and records it in `tick.json`, its journal line and `gate --json` under `switched`; a re-exec uvx can't run is reported and the tick runs on its own version, and so is a plugin below 0.286.0, which the gate never re-executes into; from this release on `tick.json`'s read ignores a key it doesn't know, so a gate on an older release than the one that wrote it still reads it. No launch reads PyPI any more: the `PYPI_WAIT` decision, its status row and `gate --json`'s `pypi` are gone (D-164) (#2497)

### Added

- A test reads every label name in `src/`, `skills/*/scripts/` and the skills' prose (label constants, `--label`/`--add-label`/`--remove-label` values of a gh command, `label:` qualifiers, GraphQL `labels: [...]` filters, and a code span next to the word label) and fails, naming the file and line, for one the label registry doesn't cover by name, prefix or example (spec 128, S-128-5) (#2444)

### Removed

- The gate's desktop notification: no code path runs `osascript` or `notify-send` any more, for a waiting interactive session, a `needs-decision` item without `app_id`, a failing Claude Code login or refused credential, a failing `[agents] verify` check, a denied tool, or a lagging plugin install (D-161). `waiting.json`, `needs-decision.json`, `denied.json`, `claude-auth.json` and `verify.json` keep their shapes, with `notified` null; `gate --json` drops `plugin_notice` and the `notified` and `error` keys of its `waiting` and `decisions` items, and a newly denied tool prints `recorded denied: ...` (#2487)

### Deprecated

- `[agents] notify` and `remind_hours`: they still load and are checked, but nothing reads them, and `doctor` warns while a config sets them; delete them. `doctor` also warns that `[agents] max_wait_minutes` does nothing under `mode = "headless"`, and `shipmill-setup` writes none of the three keys into a headless section (#2487)

## [0.285.0] - 2026-12-10

### Changed

- `shipmill gate`: a tick reads `.github/shipmill.toml` once, from git at the landing branch it has current, writes it to `config.toml` in its state directory, and hands it to the walk's `watch_state.py` runs with the new `--config FILE`, which read it in place of the checkout's and pass it on to `intake_state.py --config`, whose copy of the direction then takes it instead of reading the config at `origin/HEAD` from git; a missing or malformed `--config` file exits 2, and a session's own run, without the flag, reads the checkout's config as before (#2502)

## [0.284.0] - 2026-12-10

### Changed

- The plugin's delivery hook refuses a bare `shipmill` in every repo, with or without a config, and gives the line to run instead, `uvx shipmill==<plugin version>` with the same arguments; a new SessionStart hook says when the `shipmill` on PATH is another version than the plugin's; the README, `docs/install.md`, and `docs/gate-walk.md` run the CLI as `uvx shipmill==<plugin version> <command>` with no global install, keeping `uv tool install shipmill` for use without the plugin (D-160) (#2498)

## [0.283.0] - 2026-12-10

### Changed

- `shipmill gate` hands an open pull request again without waiting `retry_hours` on the first walk after every item its `Depends on` lines name merged or closed after its hand, or after a push to it finished its checks once its session ended `ok`; while that push's checks run, the `UNCHANGED` line adds `(or once the checks on <sha7> finish)`, and a hand with neither keeps `retry_hours` and the idle rules as before (#2579)

### Added

- `shipmill history --waits` prints, per gate, how long each ready item waited for its session (count, nearest-rank p50 and p90, max, count by the read that gave the ready time, then one line per wait) and the sessions running at once (the peak and the time at each count), with `--json` and `--fleet` forms; `--until WHEN` ends the window of every `history` form, and `--until` or `--waits` with `--chart` is refused (#2582)

## [0.282.0] - 2026-12-10

### Added

- `shipmill link #P --blocked-by #Q` (and `chains.py link`) takes a pull request Q when P is a pull request too: it appends the strict `Depends on Q` line to P's body, writes no relation and no label, and refuses a link that closes a cycle through open pull requests' lines; `unlink` takes Q off P's lines. An issue waiting on a pull request is still refused (spec 137) (#2577)
- A gate's LAUNCH tick line in `ticks.jsonl` keeps `waits`: for each subject it handed (or each item handed without subjects), when it became ready (its `updatedAt`, a blocker's close, the replaced hand's session end, the time that hand fell due, or when the gate first saw the move), which read gave that time, and the whole seconds from then to the session's start, read from what the tick already read; `shipmill history` reads them strictly, and a line without them as one with none, as spec 136 says (#2581)

### Changed

- The gate's change check reads when each item an open pull request's Depends on line names, or an idle hand waits on, closed (its `closedAt`, a merged pull request's merge time) in the same query per 100 items as its `updatedAt`, and refuses a closed item GitHub answers without one; tests prove a pull request waiting on an open pull request reads `WAITS_ON` in PRS_PARKED and `waits on <owner/repo>#N (open)` in `shipmill status --item` until that pull request merges or closes (#2578)

## [0.281.1] - 2026-12-10

### Fixed

- The install guide, the agent-modes design note and spec 100 say `shipmill launchd` writes a `--claude-token` or `--anthropic-api-key` path made absolute with a symlink in it kept, not resolved, as it does since #2560; a spec 100 test no longer fails on a host whose home folder is a symlink (#2560)
- `shipmill launchd` writes the path `--claude-token`, `--app-key` or `--anthropic-api-key` names into the job as the link it is, made absolute but not resolved, so a maintainer who switches a gate's account by repointing a symlink keeps the switch when the job is regenerated; a path with no link in it is written as before, and a key gate's sessions are denied the key file by the link's path as well as by the file it resolves to (#2560)

## [0.281.0] - 2026-12-10

### Added

- Spec 138: `shipmill history` ends each session with the one line it said it did and the items it wrote on, names every session a LAUNCH started, follows the journals live with `--follow`, and prints every time in UTC; a QUIET line names the in-flight pull requests the gate handed and until when; and a pre-check move runs the change check on the same tick, with no `--every` window (a new decision superseding D-146 and D-118's window) (#2568)

## [0.280.0] - 2026-12-10

### Changed

- Spec 134, amended to the maintainer's answer: a `waits-on` outcome that names a pull request wakes its hand only when that pull request merges or closes, not on a push, review or check, while one naming an issue still wakes on any update; and the spec no longer excepts the label reconcile's write from a change, since shipmill writes and reads no state labels (D-154) (#2353)
- shipmill-setup's `setup_state.py --fix` creates the `revert` label with the label registry's description, "Backs out merges that turned the default branch red (spec 079)", as `shipmill revert` does; a label it created before keeps its old description. A test now holds every skill script's label constants and `--…-label` defaults, and the labels `setup_state.py` creates with their colors and descriptions, to the label registry (spec 128) (#2441)
- The label tables in `docs/state-model.md` and the list of labels setup creates in `docs/install.md` are generated from the label registry by `python -m shipmill.label_registry docs`, and a test fails, naming the file and the command, when a block differs from what the registry writes (spec 128, S-128-9) (#2443)

### Added

- `shipmill doctor` has a `labels` block driven by the label registry: it warns about each label the registry wants under the repository's config that the repository lacks, with the command that creates it in the registry's color and description; about a label still described as a released shipmill once described it, with the edit command; and about open issues and pull requests carrying a deprecated label, naming its spec and up to ten of them (spec 128) (#2442)
- Spec 137: a pull request that waits on another pull request is linked with `shipmill link` (its strict `Depends on` line, no label), and the gate hands it on the first walk after the last item it names merges or closes; a pull request pushed to by a session with no wait is handed for another session's review on the first walk after its new head's checks finish, not after `retry_hours`; spec 134's `waits-on` outcome is refused on a pull request, whose link is its wait (#2556)

## [0.279.0] - 2026-12-10

### Added

- Spec 136: the gate journals how long each ready item waited for its session, and `shipmill history --waits` reports the waits and the sessions running at once per gate over any window (#2038)
- Spec 134: a session that leaves its subject unmoved ends with an outcome marker in its status comment (`waits-on owner/repo#N`, `held <clause>`, or `nothing`), written by `shipmill gh ... comment --status --outcome`; the gate wakes the hand from it (the item changing, the start predicate clause clearing, or a change then `idle_days`), `handed.json` drops `idle` and `waits`, `outcomes.json` caches the markers read, and an unparsable one is a `shipmill doctor` FAIL (#2353)
- `shipmill.label_registry` holds one record for every label shipmill reads or writes, from spec 128's survey of main, with each record's meaning, writer, readers, whether `docs/install.md` names it, color, description, former descriptions, when a repository wants it, and whether it is deprecated, plus `rollout:high` and `full-ci` as examples of a repository's own labels; lookups go by name, prefix and config key. Nothing reads it yet, so no label on GitHub changes (#2439)

### Fixed

- `intake_state.py` keeps a symlinked file under `docs/product/` a symlink when it copies the direction from origin/HEAD, so a moved section kept as a link reads there as it does in the checkout instead of malformed; a file whose path reaches such a link, or leaves the copy's folder, exits 2 naming it instead of being written outside the copy (#2270)
- `shipmill decide classify --pr` reads a pull request that adds or changes a draft spec under `docs/specs/` as `scope`, or `accepted-spec` for accepted work, so `pr_gate.py` holds it until the maintainer's answer (or, at `notify`, the App's decided comment) instead of reading it READY; a spec built or stopped with no approval at the merge base reads `scope` too, while one already approved, built, or stopped there, and `TEMPLATE.md`, stay out of it (#2479)
- A gate tick reuses its App read token while it has at least 30 minutes left, minting anew only then or when GitHub refuses it, so a quiet tick no longer spends most of its time minting and the pre-check's `If-None-Match` reads answer 304 again; the pre-check's reads run concurrently (#2482)

### Changed

- At `[agents] max_sessions` 1, a `shipmill gate` tick whose session still runs decides `RUNNING` before the pre-check: it reads no pre-check and no hold, and mints the tick's read token only when the session's claims are due for renewal, to read them before renewing; a held repo whose session runs now reads `RUNNING` (a stalled one still reads `HELD`), and the first tick after the session ends runs the change check (D-157, S-103-31 to S-103-33) (#2499)
- A `shipmill gate` tick fetches the default branch at most once, shared by the refresh, the walk's `watch_state.py` runs (new `--fetched <branch>`), the sweep's config reads, the prune, and the catch-up, and not at all when the pre-check saw its head unmoved; `origin`'s default branch is asked with `git ls-remote` once a tick, and the catch-up fast-forwards from `origin/<branch>` with `git update-ref` or `git merge --ff-only` instead of a fetch or a pull (D-158) (#2502)
- github-pr-triage's `pr_gate.py` takes its arguments, a runner for its gh and `uvx shipmill` calls, its checkout, and its output streams as `main(argv, execute=..., cwd=..., out=..., err=...)`, so its tests run the gate in-process with a stand-in gh instead of starting the script and a Python gh per call; run from the command line it reads and prints as before (#2513)

## [0.278.1] - 2026-12-09

### Fixed

- product-intake reads when an opportunity was accepted from its newest 100 label events, and pages an issue's older ones back when none of those is the accept label, so state-label churn no longer hides the accept and passes an opportunity to the spec gate as plain ACCEPTED instead of by its goal (#2554)

## [0.278.0] - 2026-12-09

### Added

- Gate history: `tick.json` and `ticks.jsonl` say why a tick's change check ran (`precheck.why`, which the decision line ends with as `; checked: <why>`), whether it swept (`sweep`), the seconds of each phase that ran (`phases`), and its `prune` and `catch_up`; a session's `sessions.jsonl` line counts its `seconds` from its own start, not its LAUNCH tick's, and says how it ended as the gate reads it (`end`, `stopped` for one stopped as stalled) and its result's `is_error`, which `shipmill history` and its chart name; lines written before read as before (#2484)

## [0.277.0] - 2026-12-09

### Added

- The list read (spec 123) now reads the waits of issues labelled `text-wait`: their bodies and the items their strict `Depends on` lines name that no blocked-by relation records, in one query per 100 of each and only when such an issue is listed, giving each a `Blocker` with source `line`, so the walk's due test wakes an issue when its text-only blocker closes as it does for a relation; an unfilled `{Bk}` or malformed line waits on an unknown item that never reads closed (S-126-10, S-126-11, S-126-12) (#2378)

### Fixed

- A parent's check run that neither passes nor fails no longer lists closed holds as still open: github-issue-triage's comments give it a status-comment template, edited with `--status` so it changes no state, that names a hold's state only as `shipmill status --item <n>` prints it in the same pass, never from the issue's prose or an earlier comment, and the rubric's VERIFY_DUE row points at it (#2474)

## [0.276.0] - 2026-12-09

### Changed

- Spec 116, a gate running more than one session at a time, is built: each criterion is checked on the code and named in its Verification section (#1520)

### Fixed

- `intake_state.py` reads the direction as the default branch has it, at the checkout's origin/HEAD, and the working tree's only without one. A main checkout whose working tree lagged the default branch read an older `docs/product.md`, so a goal plan of a goal added since (G-9 to G-12) read PLAN_MALFORMED, dropped out of the watch's PLAN_STATE row, and `shipmill status --item` read it as waiting on the maintainer's answer with no date, before and after their accept (#2270)
- `shipmill history --chart` draws a session bar for every session a LAUNCH tick started above `[agents] max_sessions` 1, each from its own end, and counts each session and its cost once, where it drew and counted only the tick's first (#2361)
- The setup skill's gate section says the sweep is the change check's floor, with the 60-minute check only while the last change check found a wait on another repo's item, as D-156 decided, instead of the 60-minute floor #2520 removed (#2533)

### Security

- `watch_state.py` reads an outsider's hold sentence on the App's draft pull request as no hold: a comment naming an open item keeps the draft AGENT_DRAFT_HELD only when an OWNER, MEMBER, or COLLABORATOR or the `--bot-login` wrote it (D-16), so an outsider can no longer stop the gate from resuming the draft (#2534)

## [0.275.1] - 2026-12-09

### Fixed

- `triage_state.py` reads an outsider's hold sentence or `Spec for #N` pull request as no hold on a trusted issue: a pull request's spec-gate hold and its SPEC_REFUSED close, a hold sentence, and an agent-marked comment asking for a link count only from an OWNER, MEMBER, or COLLABORATOR or the `--bot-login` (D-16), and the timeline query reads each cross-referenced pull request's author association; an outsider's pull request that closes the issue still reads it IN_PROGRESS (#2478)

## [0.275.0] - 2026-12-09

### Changed

- `shipmill gate` no longer runs the change check every 60 minutes on a quiet repo: it runs only for a pre-check move, a pending one, or a gate-side change, and the sweep (`[agents] sweep_hours`) is the floor; a gate whose last change check found a pull request or an idle hand waiting on another repo's item keeps the 60-minute check while it waits, recorded as `outside` in `precheck.json` (D-156) (#2483)
- `triage_state.py --json` gives a WITH_PERSON issue assigned to the resolved maintainer (the `--role maintainer=` logins or teams) the holder `maintainer`, not `people` (S-094-4), and `queue` and `status` read that field instead of deciding the holder themselves, so they agree with the gate's reading on every open issue (#2485)

## [0.274.1] - 2026-12-09

### Fixed

- The projects run test dates its fake heads a day before the real clock, so it no longer reads them idle once its fixture date is 14 days old (#2518)

## [0.274.0] - 2026-12-09

### Changed

- `shipmill gate` reads the checkout's git common dir once per tick instead of on every state-folder access, so a tick no longer starts a `git rev-parse --git-common-dir` process for each read or write of its state (#2512)

## [0.273.0] - 2026-12-09

### Added

- A gate with `[agents] max_sessions` above 1 pauses for every live session: the `limit`, `auth`, `github_limit`, or `disk` end of any launch in `gate.json` writes its credential's, host's, or bucket's pause on the tick that records it; a tick under the cap decides PAUSED while a pause holds, naming the live sessions and stopping none; and each live session's claims are renewed while it works and released when it ends (#2213)

### Changed

- CI: the suite runs as 4 groups at once, `check` holding the first beside the lint and type check and `pytest-2` to `pytest-4` the rest, chosen by a new `pytest --shard N/M` option, with xdist's `worksteal` scheduling, and a newer push to a pull request cancels its older run (#2510)

## [0.272.0] - 2026-12-09

### Fixed

- A failed deploy run that `land` dispatched for an `[environments.<name>]` table no longer reads as a red default branch: `pr_gate.py` holds no merge on it and `base_red.py` neither counts nor re-runs it, as for a lane's release workflow; the same workflow on a push, a pull request, or a schedule still reads red (#2198)
- `shipmill status --item` on a held project head with an open, non-draft pull request that closes it names that pull request and what holds its merge (checks, mergeability, a question, land at propose) in place of the slot, overdue-plan, or held-label hold, from the read `--item` already makes; with only a draft, only a `Part of` pull request, or none open, the hold reads as before, and `queue` and the summary are unchanged (#2309)
- In a headless gate session, the delivery hook refuses a subagent's git write (switch, checkout, commit, cherry-pick, push, reset, rebase, merge, pull, revert, am, restore) in the gate session's own checkout, and tells it to leave that checkout alone so a fresh agent does the work in its own worktree; the gate session itself, a subagent's own worktree, and git reads are unchanged (D-155) (#2345)
- The Operate section of `docs/release-lanes.md` no longer tells you to change `contents: read` to `contents: write` by hand: `init --operate` writes `contents: write` itself where a push environment sets `health`; doctor and init now read that condition from one place (#2410)

### Added

- `metrics.py` measures Merges by origin right after Decided work written as the decider: the share of the pull requests merged in the window whose merge commit message carries one `Shipmill-Origin: gate` trailer in its trailer block, with the detail `<gate> gate, <steered> steered, <hand> by hand, <unknown> unknown of <merges> merges`; anything else counts `unknown`, the pull request's body never read. `--json` adds the counts and a `pulls` list of each merge's number, sha, origin, and `Shipmill-Session` value, read from the merge commit messages the decider read already fetches, so no extra GitHub call (#2204)

## [0.271.1] - 2026-12-09

### Fixed

- A `shipmill gate` tick reads the claim refs with its read token, within the read budget, and mints the App's write token for claims only when it creates, renews, takes over, or releases a claim, so a tick that writes no claim mints none (#2201)

## [0.271.0] - 2026-12-08

### Added

- `shipmill link --migrate [--dry-run]`: gives each strict `Depends on` line of the repo's open issues the blocked-by relation it lacks, through `chains.py link`, prints `linked:`, `text only:`, `skipped:` and `prose only:` lines and a summary, and sets `text-wait` on each issue from the lines no relation records (spec 126) (#2377)

## [0.270.0] - 2026-12-08

### Added

- `docs/gate-walk.md`: how one `shipmill gate` tick decides, step by step: the checks before the walk, the pre-check and the change check, the seven tiers and how each reads its rows, the order inside a tier, the decision and its line, the launch and what the session receives (#2480)

## [0.269.1] - 2026-12-08

### Fixed

- `pr_gate.py` carries an answer over a rebase that only renumbered the `D-n` the pull request claims when main also changed a file citing it: git's merge of the answered head may conflict only in the decisions log, and a file differing from it only where the pull request's own lines cite the moved id, written as the id it moved to, reads the same; a changed line beyond the id, a line citing another decision, or one of main's lines renumbered still asks again (#2389)

## [0.269.0] - 2026-12-08

### Changed

- Spec 126 names its build issues: #2376, #2377, #2378, #2379, and #2380 (#2351)
- `triage_state.py` holds a triaged feature issue on its spec pull request by that pull request's first body line, `Spec for #N`, with or without a hold sentence naming it: BLOCKED while it is open (no longer IN_PROGRESS when it also says "Part of #N"), and SPEC_REFUSED once it closes unmerged until a triage comment posted after its close decides again; the triage skill and `docs/flow.md` mark a hold with `shipmill link`, no longer the `blocked` label (S-126-13, S-126-14, S-126-17) (#2379)

### Added

- Spec 126: `chains.py link --blocked-by` (and so `shipmill link`) adds the `text-wait` label to an issue when it prints `text only:`, and removes it when the relation it adds leaves no `Depends on` line that no blocked-by relation records; `chains.py unlink` removes it when the line it takes off was the last such line, each in the same call through the same `shipmill gh`; `setup_state.py` checks the label, and `shipmill labels` and the gate's reconcile never touch it (#2376)
- `shipmill doctor` lists the open issues labelled `text-wait`, each with the items its Depends on lines name that no blocked-by relation records, in an OK row (`text-wait: none` when none is), and warns on each open issue or pull request labelled `blocked`, the deprecated way to mark a hold, naming `shipmill link #N --blocked-by <owner/repo#M>` as the fix; both read in one GraphQL query (#2380)

## [0.268.1] - 2026-12-08

### Fixed

- A workflow's `on:` written as a block sequence at the key's own column (`on:` then `- pull_request`), which GitHub runs, reads its events as the indented list does, so merge-checks and doctor's `ci` row no longer read it as running on nothing; the sequence still ends at the next top-level key (#2471)

## [0.268.0] - 2026-12-08

### Added

- `shipmill doctor` FAILs a `ci` row in a repository whose `.github/shipmill.toml` has `[agents]` when no workflow under `.github/workflows/` runs on `pull_request`, `pull_request_target`, or `merge_group`, naming the fix: a pull-request CI workflow, on a self-hosted runner for a private repository; `shipmill-setup` names that step and doesn't count the agent side connected until it passes (#2269)

### Fixed

- `shipmill status --item` and `decision answer`'s state line read a spec pull request whose answer doesn't take every recommendation as the spec revised in the pull request and asked again, held by the agent (`to build`), as `pr_gate.py` judges it (D-49), not `to land` (#2271)

## [0.267.1] - 2026-12-08

### Fixed

- A gate tick whose change check saw new work but whose launch stopped before a session started (`HOOKS_FAILED`, `PYPI_WAIT`, a Claude Code or GitHub auth failure, or a launch withdrawn or lost to another holder's claims) keeps that change pending in `precheck.json`, so the next tick runs the change check once `--every` is due and the ticks between read `change seen at <time>; the change check runs at <time>`, instead of staying QUIET with `no change since <old cursor>; pre-check unchanged` for up to 60 minutes (#2200)

## [0.267.0] - 2026-12-08

### Added

- `shipmill doctor` warns in a `sessions` row when `[agents] mode = "interactive"` sets `max_sessions` above 1, which the gate reads as 1 there, and the setup skill and the install guide describe `max_sessions`: default 1, 1 to 8, headless mode only, a worktree per session above 1, and a usage limit that drains up to M times faster (spec 116) (#2215)

## [0.266.2] - 2026-12-08

### Fixed

- `status --item --json` and `queue --json` on a closing project head whose check issue waits on an open item, such as another repo's open issue, list that item's reference in the head's `waits_on`, each one when there are several, as its `why` names them, instead of `[]`; the list is empty again once they close, and every other item's `waits_on` reads as before (#2188)

## [0.266.1] - 2026-12-08

### Fixed

- A headless gate session whose every `gh`, `shipmill gh`, or `uvx shipmill gh` call answered was refused or failed now ends `no_github` instead of `ok`: the gate reads it from the whole session log, records it in `handed.json`, and the tick, `shipmill history`, `shipmill status`, `shipmill queue`, and the watch's new `GATE_NO_GITHUB` row name it as a dead end whose fix is the gate's allowlist, `[agents.sandbox]`, or GitHub token. Such a session whose failed GitHub calls read GitHub's rate limit, in the log's tail or out of it and whatever its result says, ends `github_limit` and pauses the host. Spec 095 is built (#2090)

## [0.266.0] - 2026-12-08

### Changed

- Specs: spec 127 (one state table gives each triage state its tier, place, holder, step, fact and writer) is built, each criterion verified on `main` (#2350)

## [0.265.0] - 2026-12-08

### Changed

- The gate's walk and the watch read triage states from `triage_state.py`'s one state table, `STATES` (spec 127), instead of hand-kept copies: `triage_state.py`'s `ACTION` and `ORDER`, `watch_state.py`'s `TRIAGE_ACTION`, `DECIDED_STATES` and `BY_PULL_REQUEST`, and the walk's tier 4 and tier 6 issue kinds, in the table's place order. PARKED_DUE, DECLINE_RECHECK and OPPORTUNITY_CLOSED, which no tier named, are now handed at their places in tier 6: DECLINE_RECHECK after VERIFY_CLOSED, OPPORTUNITY_CLOSED after DONE_NOT_CLOSED, and PARKED_DUE after REVISIT, no longer last by number. `--tier 4` and `--tier 6` print the same rows as before (#2431)
- shipmill reads `triage_state.py`'s state table through one loader and refuses a row whose holder or step it doesn't know (spec 127). An open issue's `status` line and `status --item` bucket now come from its state's holder and step, with the same buckets as before; an issue reading AGENT_DRAFT is in the land stage, the gate's turn on it shown unless `[autonomy] land` is observe; and an issue reading UNTRUSTED names a condition the maintainer clears by triaging it in an interactive session, so `queue` lists it under waits on you (#2432)

## [0.264.0] - 2026-12-08

### Added

- `triage_state.py` holds one table of its states, `STATES` (spec 127): each state's walk tier and place, the watch row that hands it, its holder and step, whether its holder is refined, the fact on GitHub that produces it and who writes that fact. `triage_state.py --states` prints it with no repo and no GitHub read, with `--json` one object per state, and each `--json` issue line now carries its state's `tier`, `place`, `holder` and `step` (#2430)

## [0.263.1] - 2026-12-08

### Fixed

- The delivery hook refuses `git merge --continue` and `git cherry-pick --continue`, as it does `git rebase --continue`, while one stopped with a resolution not yet committed with the session's `Shipmill-Session:` trailer where app-writes is on, so the session that resolved the conflict reads as a writer of the head (D-150); it names the `git commit --no-edit --cleanup=strip --trailer ...` to run first, and reads a `GIT_DIR=` prefix on the command when it locates the git folder (#2405)
- The issue-triage, PR-triage, and ship-watch skills quote the gate's snapshot line as the prompt now names it, `watch_state.py <owner/repo> --snapshot <path> <flags>`, and spec 103's Verification names the repo in S-103-13 and the test that proves S-103-24 (#2415)

## [0.263.0] - 2026-12-07

### Fixed

- A gate session's `watch_state.py --snapshot` line now names the gate's repo, `watch_state.py <owner/repo> --snapshot <path> <flags>`, so it runs as written instead of exiting 2 with `the following arguments are required: repo` (#2124)
- A pull request parked for the maintainer's merge (labelled `role:maintainer` and assigned the maintainer, so the watch lists it as WITH_PERSON) reads under `waits on you` in `status --item`, `status --summary` and `queue`, with the merge as its clear, instead of `needs attention` because the gate once handed it to a session that wrote nothing on it (#2313)
- github-pr-triage parks a pull request only the maintainer may merge (`pr_gate.py` exit 7, a `never` zone): `pr_gate.py --park` labels it `role:maintainer` and assigns the maintainer role's users through `shipmill gh`, so the watch lists it as WITH_PERSON and the gate stops handing it to sessions that can only leave it (#2341)

### Changed

- `base_red.py`, `intake_state.py` and `triage_state.py` start their independent `gh` reads together and take each answer where the serial run read it, so their output, exit code and a failed read's message stay the same: `base_red.py` reads the open items beside the head's checks, each failed job's run, a walked commit's two reads and each candidate's pull requests at once; `intake_state.py` starts each connection's next page as soon as its page is in hand and its thumbs queries together; `triage_state.py` starts the direction's history, an older tags page and the compare it leads to ahead (#2287)
- Product intake reads an accepted opportunity whose `accept G-<n>` names a standing measure as that measure's plan request: it reads ACCEPTED_INTO the measure and the measure's plan takes it, where it read NEEDS_GOAL; a measure only the `Serves:` line names, and a measure nobody asked about, still get no plan (#2324)
- Spec 131 and D-154 (superseding D-142): shipmill is to write and read no `holder:`, `step:` or `zone:` state labels, drop `shipmill labels` and the sweep's reconcile, deprecate `[agents] state_labels`, and have every gate skip tiers 4 and 6 by the list read (#2395)

## [0.262.0] - 2026-12-07

### Changed

- Specs: spec 125 (a push deploy is watched and rolled back like a tagged one) is built, each criterion verified on `main` (#2274)

### Fixed

- `shipmill init --operate` writes `contents: write` on the operate job where a push environment (`deploy = "push"`) sets `health`, whose rollback moves `shipmill/rollback/<env>`, so `shipmill doctor`'s `operate` row no longer warns about the file init just wrote; every other config keeps `contents: read` (#2323)

## [0.261.0] - 2026-12-07

### Changed

- `pr_gate.py` reads a green pull request behind its base only by commits that change documentation as READY, so it lands without a rebase and a new CI run; one code path among the base's new files, or a compare GitHub cuts at 300 files, keeps the `behind:` line (D-151) (#2342)
- Where app-writes is on, the delivery hook refuses `git rebase --continue` while a rebase stopped with a change not yet committed, such as a resolved conflict, and names `git commit -C REBASE_HEAD --trailer "Shipmill-Session: <id>"` then `git rebase --continue` (`--skip` under the apply backend), so the session that resolved a conflict reads as a writer of the head and its own review record reads UNREVIEWED (D-150) (#2344)
- The decisions log records four rules settled on 2026-12-07: a session that resolved a rebase conflict counts as a writer of that pull request (D-150, #2344), a green pull request behind only by non-code commits lands without a new CI run (D-151, #2342), an accept naming a standing measure is that measure's request for a plan (D-152, #2324), and a pull request parked for the maintainer's merge reads as waiting on him (D-153, #2313)

## [0.260.0] - 2026-12-07

### Fixed

- `shipmill doctor` reads a push environment's `on:` block past a comment at column 0 and a list written at the key's own indent (`on:` then `- push`), so it no longer warns that a valid workflow has no `push` trigger (#2318)

### Changed

- G-15's main lever is reading only what changed, from one list query of the open items' `updatedAt` and blocked-by relations, with nothing written to GitHub for display alone; it no longer names the state labels, which #2395 removes (#2395)

## [0.259.0] - 2026-12-07

### Added

- A push environment (`deploy = "push"`) is rolled back after `[operate] rollback_after` failed checks: `shipmill operate` opens one incident per bad commit, its hidden line naming `commit=`, moves shipmill's own branch `shipmill/rollback/<env>` to the newest earlier commit that reached `success` there, and starts the environment's workflow on that branch with `environment=<env>` alone, under the rollback autonomy and the hold as for a tag, with `--approve-rollback <env>` for a proposed one; when GitHub refuses the branch move or the dispatch, the incident opens as `failing` and the run exits 2 once every environment is reported (#2317)
- `shipmill doctor` reads a push environment's workflow by its own contract: it FAILs the `environment` row without a job setting `environment:`, WARNs without a `push` trigger or without `workflow_dispatch` taking an `environment` input, which a rollback on `shipmill/rollback/<env>` runs on, and asks for no `tag` input or ref guard; its `operate` row asks for `contents: write` only where a push environment sets `health`, and `operate.yml` mints the App's token with `contents: write` only then. `docs/release-lanes.md` documents `deploy = "push"`, its workflow, the rollback branch and its deployment branch rule `shipmill/rollback/*` (#2318)

### Fixed

- An answer that holds an item on other items now has its link written before the answer is relayed or the `needs-decision` label comes off, so a held pull request never reads `to land` in between, and a question naming a departure from a spec, a criterion, or a `D-n` is placed in `rule-departure`, with `unknown` kept for a decision no zone fits (#2388)

## [0.258.0] - 2026-12-07

### Changed

- shipmill's own repository drops `[agents] wip` and sets no `[agents] questions`: on 2026-12-07 the full `wip = 8` held eight ready issues for two days while the sessions the gate handed wrote nothing, so the gate now takes every item it can (#2336)
- Spec 126: the `text-wait` label is written and removed only with the link change itself (`shipmill link`, `unlink`, `--migrate`), never by the sweep's reconcile; a hand edit of a body leaves it stale, a stated limit; D-149 supersedes D-148 (#2351)

### Fixed

- The gate's idle test now reads an item's `updatedAt` that the label reconcile's own write left (its `labels.json` `written` entry) as no change on the subject, as the due test already does (S-123-4), so a reconcile that rewrites an idle subject's labels no longer hands it again; a write by anyone else still does (#2349)
- Spec 130 relies on D-149, which superseded the D-148 it named when spec 126 merged beside it, so `specs.py check` passes on `main` again (#2352)

### Added

- Spec 127: one table in `triage_state.py` gives each triage state its tier, place, holder, step, producing fact and writer, read by the walk, `status` and `watch_state.py` (#2350)
- Spec 126: every issue-on-issue wait becomes GitHub's blocked-by relation where the forge allows it (`shipmill link --migrate`); a wait left only in a `Depends on` line keeps the line as its source and its issue carries the code-written `text-wait` label, so the list read reads only those bodies; the spec gate hold reads from the spec pull request's `Spec for #N` line; the `blocked` label is deprecated; `docs/state-model.md` corrected to match (#2351)
- Spec 130: the gate's walk alone decides whether build work starts, from one start predicate in code with a clause per hold (blocker, spec gate hold, revert hold, veto window, stack, claim, `wip`, questions); `queue` and `status --item` name the clause that holds an issue, a stack starts only on a base that waits on no answer, and the list read runs whatever `[agents] state_labels` says; `docs/state-model.md` 3.2 corrected to match (#2352)
- Spec 128: one registry in code defines every label shipmill reads or writes; setup, the writers, `shipmill doctor` and the docs' label tables take their labels from it, and a test checks every label name in the code, the skill scripts and the skills' prose against it (#2355)
- Spec 129: `shipmill states` counts how often each triage state is read and handed across a host's or fleet's gates, from the gate's own journals, and `docs/state-model.md` gets the table with a verdict for every state no gate handed (#2356)

## [0.257.0] - 2026-12-07

### Changed

- The direction gains G-23: every fact the gate starts work from has one source in code, read alike by the gate, the skills and status, by 2027-01-31; it is the goal of the state-model opportunity #2363 (#2365)

## [0.256.1] - 2026-12-07

### Fixed

- A gate tick that launched more than one session above `[agents] max_sessions` 1 now gets a `sessions.jsonl` end line for each of them, read from its `ticks.jsonl` line's `launches`, not only for the first; a line written before `launches` reads as before (#2340)
- `specs.py split` splits the spec as merged at `--base` (default `origin/main`), read through `git show`, and runs its `contradictions` check on that text: a spec not merged there, or a working copy that differs from it, exits 2 naming the file and prints no build issue, so an edit in the checkout no longer reaches build issues nobody approved (#2343)
- `shipmill doctor` warns, in a repo whose `[agents]` run headless, when a pull-request workflow's test command runs a program a gate session's `uv run` won't start (D-82), such as `node --test`, and names the `[hooks] uv_run` line to add; before, the maintainer met the refusal of `test_proof.py` only in a session (#2346)

## [0.256.0] - 2026-12-07

### Changed

- A triage or landing pass leaves a pull request its own agents opened or pushed to for another session's review, the gate's next PRS_OPEN hand: since D-132 `review record` refuses that session as the writer, so it dispatches no reviewer for it and ends its pass with the pull request's status comment; pull requests other sessions opened are still handed over and reviewed (#2334)

## [0.255.0] - 2026-12-07

### Added

- Docs: `docs/state-model.md` maps every dependency form, state and label shipmill reads or writes, where one fact is stored twice or lives only in skill prose, and proposes one source per fact and one place that decides whether an item may start, with a migration plan for the next version (#2337)

## [0.254.0] - 2026-12-07

### Added

- Above `[agents] max_sessions` 1, the reports name every live gate session: `tick.json` and `shipmill gate --json` carry `live`, one object per session with its `session`, `item`, `minutes`, `log_grew`, and `worktree`, newest first, beside `max_sessions`; `shipmill status --summary`'s gate line says `<n> of <M> sessions: session <id8> on <item>, ...` and its `--json` gate record carries the same `live`; `shipmill factory`'s sessions check lists each live session with its item, minutes, and worktree; a LAUNCH tick's `ticks.jsonl` line lists under `launches` each session it started with its item; and the gate keeps the log of every session `gate.json` names, `live` included, past 30 days; at the default of 1 nothing changes (#2216)

## [0.253.0] - 2026-12-07

### Added

- Above `[agents] max_sessions` 1, each gate session runs in its own worktree, `<gate checkout>/.claude/worktrees/gate-<session id>`, created detached at the commit the tick's refresh checked out, and a sandboxed session may write it in place of the gate's checkout; the tick that finds the session ended removes the worktree with `git worktree remove`, never `--force`, only when it is clean (untracked files count), holds no other worktree, and its `HEAD` is on a local branch or in `origin/<default>`, else keeps it and says why, each prune step tries it again, and `shipmill factory` lists it as `kept: gate session <id8>: <why>`; at the default of 1 nothing changes (#2214)

## [0.252.0] - 2026-12-07

### Added

- `shipmill gate` runs up to `[agents] max_sessions` headless sessions at once: at the cap a tick decides RUNNING naming each live session and makes no change check; under it the walk holds as many untaken items as there is room and the tick starts one session per item in walk order, each claimed and recorded in `handed.json` before it starts, one subject each, never handing a live session's work again; at the default of 1 nothing changes (#2212)

## [0.251.0] - 2026-12-07

### Changed

- `pr_gate.py` counts an agent's `merge` review record only when it names its writer (`<!-- shipmill:writer <id> -->`) and that session pushed none of the pull request's commits: a record naming no writer, a pull request of 250 commits or more, a writer a commit's `Shipmill-Session` trailer names, or a commit naming no session reads UNREVIEWED, exit 9, with its own `unreviewed:` line, unless a trusted person's approval covers the head; records written before this release name no writer, so an agent's open code pull request needs a new record of its head. The skills commit with `--trailer "Shipmill-Session: <session id>"`, record with `shipmill review record --writer <session id>`, and leave a pull request's review record to a session that pushed none of its commits (#2193)

### Added

- `[agents] max_sessions`, an integer from 1 to 8 that defaults to 1, and `gate.json` gains `live`, the launches besides the newest whose end isn't recorded, each with its `worktree`, written only above 1; each tick checks every launch on its own, stopping a stalled one and recording an ended one's end on its own hands and releasing its claims, while a gate at 1 records and checks one launch as before (spec 116) (#2211)

## [0.250.0] - 2026-12-07

### Changed

- shipmill's own repository turns `[agents] state_labels` back on, so its open issues and pull requests carry their state labels again and its gate reads their state from them in one list query (spec 123) (#2310)

## [0.249.0] - 2026-12-07

### Changed

- `shipmill gate` takes up a maintainer's answer within `--check-every` minutes, not up to `--every`: when the pre-check sees the newest issue or pull request move inside the `--every` window and no session of the gate works, one REST read of the repo's newest comment tells who moved it, and a comment by an owner, member, or collaborator other than the gate's writer runs the change check on that tick; every other move keeps the window. `precheck.json` keeps the gate's `writer`, and one written before loads without it (D-146, S-103-25 to S-103-30) (#2209)

### Security

- A gate takes a Console API key file only with `--sandbox` (D-144): `shipmill gate --anthropic-api-key <path>` without it reports `CLAUDE_AUTH` with the fix `shipmill launchd <owner/repo> --sandbox --anthropic-api-key <path>`, starts and stops no session, and never opens the file; `shipmill launchd` exits 2 before writing the job, and `shipmill doctor` and `shipmill status` show the refusal, since an unsandboxed session's Bash (`git diff --no-index`, `gh --body-file`, `uv run python`) could read the key. A gate already installed with the key and without `--sandbox` stops until it is reinstalled with it. Spec 100 is built (#2253)

## [0.248.0] - 2026-12-07

### Added

- `shipmill status --summary` now says why the gate stopped. A `SESSION_DEAD` gate line ends with `; cause: <cause>`: the outside cause the dead session's log shows, or else its log's last line, cut to 80 characters with an ellipsis and with anything that looks like a secret redacted. A `PAUSED` line names the pause's cause, its end and which gates it holds, for example `PAUSED 12 min ago by a usage limit until 2026-11-26 14:50 UTC, or once /usage shows room (every gate on this host on this credential)`. `--json` adds `gate.cause` and `gate.pause`, both null when there is nothing to say, and every existing key stays as it was (#1672)

### Changed

- Spec 103 (a gate acts on a change within minutes) is amended so that a comment by an owner, member, or collaborator other than the gate's writer, seen by the pre-check while no session of the gate works, runs the change check on that tick instead of waiting out the `--every` window; every other move keeps the window, one REST read tells who commented, and D-146 refines D-118 (S-103-25 to S-103-30) (#2209)
- Spec 095 (outside failure ends) reads the `no_github` end after the `github_limit` cause and before `disk` and the network's `error`: a headless session whose every GitHub call failed and whose failed GitHub calls read GitHub's rate limit, anywhere in its log, ends `github_limit` and pauses the host, and every other all-failed log ends `no_github`; S-095-1 and S-095-9, and D-147 superseding D-134 (#2262)

### Fixed

- `status --item` no longer warns of a loop when the item's hand-off or body names a waiter only as its parent (`Part of #N`), as what waits on the item (`#N waits on its answer`, `#N then takes it up`), or in its check; any other mention of the waiter still warns (#2259)

## [0.247.0] - 2026-12-06

### Changed

- Spec 125 names its build issues: #2316, #2317, and #2318 (#2274)

### Added

- `deploy = "push"` in `[environments.<name>]` declares an environment whose workflow deploys each push: `shipmill operate` checks its health on the current deployment's commit, reports it as `<ref>@<sha7>`, and records the same health statuses as for a tagged environment, while nothing is promoted to it or caught up; a tag environment whose deployment runs a branch now suggests the key (#2316)

## [0.246.1] - 2026-12-06

### Fixed

- An accepted goal plan's item still under its closed goal proposal no longer reads as `another parent` and queues last: product intake reads it owed, `move from #<proposal>: #n`, unlinks it from the proposal and links it under the plan; an open proposal or any other parent stays as D-114 says (D-145) (#2300)

## [0.246.0] - 2026-12-06

### Changed

- With `[agents] state_labels = true`, a gate tick reads the open items' labels, `updatedAt` and blocked-by relations in one list query and reads tiers 4 and 6 only when an item is due, the state labels are corrected once per `sweep_hours` instead of on every tick, and `queue` and `status --summary` read each item's state from its labels (`--full` reads the facts as before; spec 123) (#2208)
- Spec 100 (a gate's API credit) adds S-100-21 to S-100-24 and D-144: `shipmill gate` and `shipmill launchd install` refuse `--anthropic-api-key` without `--sandbox`, since an unsandboxed session's Bash can still read the key file; the spec is `approved` again until they are built (#2253)

### Added

- Spec 125: an environment whose deploy runs on a push to the default branch (`deploy = "push"`) is health-checked, rolled back to the last commit that deployed `success` through shipmill's own rollback branch, and gets one incident per bad commit; D-143 records the rollback branch (#2274)

## [0.245.0] - 2026-12-06

### Changed

- shipmill's own repository turns `[agents] state_labels` off until #2208 lands: spec 117's labels only display a state the full read already computed, and their reconcile and writes spent the App installation's hourly GitHub limit on 2026-12-06; #2208 makes the gate read state from them and turns them back on

## [0.244.0] - 2026-12-06

### Changed

- With `SHIPMILL_OPERATE_KEY` and `[agents] app_id`, `operate.yml` mints the App's token with `actions: write` beside `issues: write`, still limited to the repository, and operate starts every deploy and rollback with it (a promotion, a missed deploy, a rollback, `--approve`, `--approve-rollback`), so the deploy run's triggering actor is `<app-slug>[bot]` and a production guard can admit the App and no other workflow; the App needs Actions: write on the repository; without the secret every dispatch stays on `github.token` (#2276)
- Decisions: D-141 records that `operate` starts every deploy workflow as the App when the caller passes `SHIPMILL_OPERATE_KEY`, so a production guard can admit the App alone (#2276)

## [0.243.1] - 2026-12-06

### Fixed

- Product intake: the opportunity verdict's `Serves: G-n` names only an open goal of kind goal, and its accept is `shipmill opportunity accept <n> G-<n>|new --by <login>` and its decline `shipmill opportunity decline <n> --by <login> --reason "<why>"`, in place of the bare `planned` label, which read NEEDS_GOAL; an opportunity that serves no such goal is accepted with `new` (#2008)

## [0.243.0] - 2026-12-06

### Added

- `[agents] questions = N` holds a gate's new build work while N or more items wait on the maintainer's answer (the issues and pull requests in `watch_state.py`'s NEEDS_DECISION row): the walk hands no issue that reads NEEDS_PR or UNBLOCKED, goes on with landing, answers, and triage, and its line says `the questions limit holds build work ...` with how many answers free it; a session started at the limit carries a `Questions limit:` line, `gate --json` gains `questions`, and `status` and `queue` show the count against the limit. Without the key nothing changes (spec 120, #2181)

### Changed

- `shipmill gate`'s change check also reads the items that open non-draft pull requests' `Depends on` lines name, in any repo, in the same GraphQL query as the items idle hands wait on, so a pull request parked on another repo's item, or on an issue of its own repo closed by hand, wakes on the first change check after that item changes, within 60 minutes, not on the next sweep (#2244)
- Fewer repeat `needs-decision` questions (spec 122): an accepting answer, `security` and `protected` included, carries to a new head when the change since is main's change plus `uvx shipmill==` pins moved to the base's plugin version; a spec approval and a departure from an approved spec carry while the spec's change is the same, a renumbered criterion included; `PRS_OPEN` lists answered pull requests first; a spec of work the App filed under an accepted plan or opportunity reads `accepted-spec`; and a build may change the files its approved spec names (#2258, #2257)

## [0.242.0] - 2026-12-06

### Changed

- Spec 122 (fewer repeat questions) specifies five separable ways fewer `needs-decision` questions reach the maintainer without lowering D-48's floors: an accepting answer, `security` and `protected` included, carries to a new head when the change since is main's change plus `uvx shipmill==` pins moved to the version the base's `.claude-plugin/plugin.json` names; a spec approval and a departure from an approved spec carry while the spec's change is the same; an answered pull request is reviewed and landed first; a spec of work the App filed under an accepted plan or opportunity reads `accepted-spec`; and a build may change the files its approved spec names (#2258, #2257)

## [0.241.0] - 2026-12-06

### Changed

- `shipmill spec open` no longer refuses to amend an approved or built spec over findings the default branch's copy already has: it runs the new `specs.py contradictions --new-only`, which also checks the spec's copy at REF and drops each finding with the same kind, name, and other side, at any line, so an amendment exits 2 only on the findings it adds; a new spec reports every finding as before, `specs.py split` still reports every finding, the spec gate's contradictions step runs `--new-only` for an amendment, and spec 099 is built (#2127)

## [0.240.0] - 2026-12-06

### Added

- `shipmill status --item --json` carries what its text shows since spec 104: `warnings` (each loop's source, waiter, and path to the item), `pulls` (each open closing pull request's title, checks, merge state, and who may merge it as `merger`, or why that is unread as `merger_error`; a pull request item has one entry for itself), and `blocks_unread` (why the product's search stopped); `"schema"` stays 1 and every earlier key is kept (#1987)

### Fixed

- `triage_state.py` no longer reads an issue with a `## Check` VERIFY_DUE once only its spec pull request merged: a merged pull request whose body starts with a `Spec for #N` line naming the issue ends the spec hold as before, but is no build of it, so the issue reads by its newest triage verdict (NEEDS_PR for an **implement**) until another pull request merges (#2248)

## [0.239.0] - 2026-12-06

### Changed

- `shipmill status --summary`, `shipmill queue`, and `status --item` start base_red.py's read of the default branch beside the landing branch's fetch instead of after it, about 0.6 s off their longest read; the rows and which failure stops the read are unchanged (#1995)
- A test now proves that an assisted merge falling back to the App (S-051-9) drops the pull request's opener from its `Co-authored-by` trailers, as autonomous mode does, though assisted mode's read kept the opener among the deciders, so removing that filter fails the suite (#2254)

### Fixed

- The gate's prompt names `watch_state.py` and `triage_state.py` as full `uv run --no-project python <absolute path>` command lines in the plugin install the session loads, so headless sessions stop shortening the path with a shell variable Claude Code denies; the headless paragraph says to leave `tmp/` files in place, create files with Write rather than `mkdir`, and wait with one blocking command or `run_in_background` rather than Monitor or a shell loop, and in a product's repo it names `shipmill gh --product` for reads of the product's other repos; github-pr-triage's CI advice no longer suggests Monitor (#2219)

## [0.238.0] - 2026-12-06

### Changed

- `shipmill status --json` and the gate's sweep read faster: the full report runs triage_state.py from its start and intake_state.py (with spec 027's goal report) once the landing branch is fetched, beside its other sections, and metrics.py reads the releases in the window, the merged pull requests, the batches of deciders, and the counted issues' comments six at a time, with the deployments and the incident and blocker issues beside them, and the goal report reads the merged pull requests beside the issues; the rows and their order are unchanged (#2256)

## [0.237.0] - 2026-12-06

### Changed

- Spec 121 (land as the App from a repository outside shipmill's owner) specifies a local land job: `shipmill init --caller --land-as-app` writes `.github/workflows/shipmill-land.yml`, a marked copy of `land.yml`, for a repository whose owner isn't `shipmill`, so it lands as the App with the key still in `land-environment`, and `doctor`'s `landing` row fails when the copy's `land.yml` digest or text no longer matches (#1968)
- Spec 103 (a gate session starts from the gate's read) has the prompt's `watch_state.py --snapshot` line name the gate's repo before `--snapshot`, so the line run as written no longer exits 2 on the missing positional; S-103-13 is amended and moves to #2124 with S-103-24 added (#2124)
- Spec 092 (parked work wakes) also wakes a pull request parked on a `Depends on` line: the change check reads the items those lines name, in the same GraphQL queries as idle hands' `waits`, so the pull request is handed within the change check's 60-minute floor after its hold closes, not on the next sweep; S-092-17 and S-092-18, and D-135 refining D-111 (#2244)

### Added

- `shipmill status --item N`'s `blocks:` lists the open issues of the product's other repos (`[product] repos`, or the home's config read once in a component) that wait on the item, or on a waiter of it, through a strict `Depends on` line by a trusted author, found by at most 10 issue searches a command; a capped or failed search keeps what it found and adds `blocks:  other repos unread: <why>` (#1983)
- `shipmill queue --json` and `shipmill status --item N --json` carry `answer_by` on each record: an open or overdue goal plan's answer date as `"YYYY-MM-DD"`, from its PLAN_STATE row, and `null` on every other record, so a reader no longer takes the date out of `why`; the schema stays 1 (#2225)

### Fixed

- An issue or pull request the gate handed to a session that ended ok and wrote nothing on it now reads, in `shipmill queue`, `status --summary` and `status --item`, as an idle subject under needs attention ("the gate handed it to a session that wrote nothing on it; it waits for a change") as soon as the session's end is recorded, instead of "the gate takes it up on a coming tick" until `retry_hours` ran out: the watch lists such a hand as `GATE_IDLE` when GitHub shows its subject unchanged since the hand (its `updatedAt`, and a pull request's head and check rollup), with one query per 50 such hands and none without one. A hand whose session still runs, whose subject changed since, or whose session ended error reads as before, and the gate hands nothing earlier (#2085)

### Security

- An incident's quoted health body no longer shows a bearer or basic token that follows an unquoted `Authorization:` header: the header's scheme was taken as the secret and the token after it stayed (#2260)

## [0.236.1] - 2026-12-06

### Fixed

- In assisted mode (`[agents] author = "decider"`), `shipmill gh pr merge` written as a person now always names the decider in a `Co-authored-by` trailer, whoever opened the pull request, since GitHub makes a squash merge's author the pull request's opener, and names the App's bot only when the App did not open it, so a merge of the App's pull request no longer credits the App as co-author of its own commit and a pull request its decider opened no longer merges with no decider (#2077)

### Security

- A gate run with `--anthropic-api-key` denies its headless sessions the key file: the file's path joins each session's `sandbox.filesystem.denyRead` and `permissions.deny` as `Read` and `Edit` rules, sandboxed or not, wherever the file lives, and no `[agents.sandbox] read` entry or `sandbox:read` grant takes it out. Only a gate run with `--sandbox` keeps the file from the session's Bash: without it, the deny rules hold the Read and Edit tools, but `uv run python -c` and `uvx`, which D-82 leaves open, can still read the file; a gate without the flag starts its sessions with the same settings as before (S-100-20) (#2108)

## [0.236.0] - 2026-12-06

### Changed

- The decisions log records D-133, which supersedes D-73: assisted mode's merge keeps the author GitHub writes (the pull request's opener) and always names the decider in a `Co-authored-by` trailer (#2077); spec 100's S-100-20 now covers a key file inside `~/.config/shipmill` too (#2086)
- The decisions log records D-134, which supersedes D-113: a gate session whose every GitHub call failed ends `no_github`, and spec 095 gains S-095-9 for it (#2090)

## [0.235.0] - 2026-12-05

### Changed

- A headless `shipmill gate` empties its checkout's `tmp/` before it launches a session, while no session of the gate runs, so the comment drafts sessions can't remove no longer pile up; a session's worktree there stays for the prune, and a symlink is removed without touching its target (#2221)
- The test that gh_call skips its own wait on a read the gh budget shim already ran again (S-011-23) now takes the shim's line from the shim's own retry instead of a hand-typed copy, so a change to that line's wording fails the test (#2234)

### Fixed

- Parallel tick reads no longer fail with `FileNotFoundError` writing the `gh` shim, and the GitHub ledger no longer reports itself unusable when threads of one process save a record at once: each write now goes through a temporary file of its own instead of one per process (#2235)

## [0.234.0] - 2026-12-05

### Changed

- `shipmill gate --sandbox` and `shipmill launchd --sandbox` say the flag is experimental, since a session under it can't reach GitHub yet (#2079, #2080): in their help, in one stderr line when the flag is passed, and on doctor's `sandbox` row, with `docs/install.md`, the setup skill and spec 087's Rollout saying the same; the flag works as before (#2082)
- Spec 099 (a spec's contradictions) adds `specs.py contradictions --new-only`, which `shipmill spec open` runs, so amending an approved or built spec reports only the findings the amendment adds over the default branch's copy; S-099-14 to S-099-16 are added on #2127, and the spec is `approved` again until they are built (#2127)
- Spec 094 (each open item's holder, why, and what clears it in one JSON) gives a goal plan's record in `shipmill queue --json` and `status --item --json` its answer date as a key of its own, `answer_by` (`YYYY-MM-DD`, or `null` on any other record), so a reader no longer takes it out of `why`'s prose; S-094-17 is added on #2225 and the schema stays 1 (#2225)

## [0.233.0] - 2026-12-05

### Added

- The reports say how parked work wakes (spec 092): github-ship-watch's GATE_IDLE row ends `waits on <owner/repo>#<N>` for a subject that waits on another item, `waits for a change, or is handed again <YYYY-MM-DD HH:MM> UTC to name what it waits on` for one the gate hands once more after `[agents] idle_days`, and `session <id>, handed it after <n> d idle, wrote nothing on it; waits for a change` once it was; `shipmill status --item` says when the gate hands an idle item again, and for an issue triaged with nothing pending the day it goes back to triage under `[agents] parked_days`; the setup, watch, triage, and pr-triage docs describe both keys (#1659)

### Changed

- Docs: shipmill-setup, the install guide, github-ship-watch, github-issue-triage, github-pr-triage, and specs 046 and 061 describe the gate's pre-check every `--check-every` minutes, the change check at most once in any `--every`, the kept hold between change checks, `watch_state.py --snapshot` and `--patch`, and that a launchd job written before spec 103 speeds up once `shipmill launchd` writes it again; spec 103 is built (#1952)
- A `gh api` read GitHub refuses for a rate limit now waits as its `Retry-After` or `X-RateLimit-Reset` header says, up to a minute, and runs once more, and a longer wait fails naming it (`rate limited: resets in <n> s`) instead of gh's bare error; single-page reads run with `--include` and take their status and headers from the response, their stdout unchanged (#2119)

## [0.232.0] - 2026-12-05

### Changed

- The watch's notes, the PLACED comment in `status.py`, and S-098-13's and S-106-25's Verification lines say the `--open-items` read carries the `PLAN_HELD`, `PLAN_STATE`, and `PROJECT_STATE` rows too (#2224) and name the tests that prove `queue` reads them; the S-098-13 test once named `..._read_for_an_item_only` now says what it proves (#2227)

## [0.231.2] - 2026-12-05

### Fixed

- `shipmill queue` and `status --summary` read a goal plan and a project head as `status --item` does: a held plan is postponed `held until <condition>`, not the maintainer's, an open plan says `answer by <date>` and an overdue one `answer due <date>, overdue`, and a head reads by its project state. The watch's `--open-items` read now carries the `PLAN_HELD`, `PLAN_STATE`, and `PROJECT_STATE` rows from the intake read it already makes, still no goal's; a plan line whose hold or answer date can't be read is left out of them with a note on stderr instead of stopping the read (#2224)

## [0.231.1] - 2026-12-05

### Fixed

- An accepted opportunity that became a started project head (labelled `project`, not `held`, with its open check issue) no longer reads ACCEPTED_INTO for good: `intake_state.py` reads it ACCEPTED, noted `project started: hand it to triage's spec gate`, so the watch's SPEC_DUE row hands it to triage until triage's newer verdict reads it HANDED_OFF, and its goal's plan is not asked again for it (S-106-32) (#2161)

## [0.231.0] - 2026-12-05

### Changed

- Spec 116 names its build issues: #2211, #2212, #2213, #2214, #2215, and #2216 (#1520)

## [0.230.0] - 2026-12-05

### Changed

- Specs: spec 102 (an issue is never worked by two sessions at once, through claims as refs on GitHub) is built, each criterion verified on `main` (#1511)
- Spec 119 names its build issues: #2202, #2203, #2204, #2205, and #2206 (#2039)
- shipmill's own repository turns on `[agents] state_labels`, so each of its open issues and pull requests carries its state as `holder:`, `step:`, and `zone:` labels (spec 117, #2157)

### Added

- Spec 119 sets how every change carries its origin (a gate session, a person's steered session, or by hand) as `Shipmill-Session` and `Shipmill-Origin` lines that `shipmill gh pr create` requires and `shipmill gh pr merge` writes as trailers of the merge commit, and how `metrics.py` splits each repository's merges by origin in a Merges by origin measure (#2039)

## [0.229.0] - 2026-12-05

### Added

- `shipmill gate` honours the issue claims of spec 102, written as `shipmill claim` writes them (as the App, or the host's login where `[agents] identity = "host"`; a repo with neither reads and writes none): its walk takes a subject another holder's live claim holds, naming the claim on an UNCHANGED tick; a launch claims each subject as `gate <session id>` before the session starts, and with every subject claimed meanwhile decides QUIET; the session's env carries `SHIPMILL_CLAIM_HOLDER`, a still-working tick renews the claims, the first tick that walks after its end releases them, and `cursor.json`'s `claims_until` makes a lapsed claim a change (#1703)

## [0.228.0] - 2026-12-04

### Changed

- Spec 118 names its build issues: #2191, #2192, and #2193
- `shipmill review record` takes a required `--writer <session id>`, checked before any GitHub read, writes it as `<!-- shipmill:writer <id> -->` after the verdict's marker and the findings line, and exits 2 writing nothing when a commit of the pull request names that session in a `Shipmill-Session:` line, when its commits can't be read, or when they reach GitHub's cap of 250 (spec 118) (#2191)

### Fixed

- `status --item` on a closing project head whose check issue waits on an open item, such as a `Depends on` another repo's open issue, names that item (`check #N waits on <ref> (open)`) and leaves the step to an event, held where the check is, instead of saying the check waits to be run by a person; a check with nothing open under it reads as before (#2188)

### Added

- Delivery hook: two rules of spec 118, on exactly where app-writes is: `session-trailer` refuses a `git commit` without `--trailer "Shipmill-Session: <id>"` naming the hook input's session, and `review-writer` refuses `shipmill review record` without `--writer <id>`; an input with no session id refuses both. `shipmill doctor`'s hooks block prints both, and its hook self-test now also expects `git commit -m x` refused under a config with `app_id` and the App available (#2192)

## [0.227.1] - 2026-12-04

### Fixed

- A check issue's `## Check` that runs `triage_state.py`, `intake_state.py`, `watch_state.py` or `upstream_state.py` now writes `--bot-login '<slug>[bot]'` in its command when the repo sets `[agents] app_id`, so the check shows the App's verdicts it describes (#2154)
- `shipmill status --item N --json` for an item that counts with other open items reads the open items' rows, as `queue` does, in place of the full report, so it answers in seconds rather than minutes and within the 180 s a move under `[agents] state_labels` waits for it; its record still equals `queue --json`'s (#2156)
- A started project's head no longer reads BLOCKED on its own check issue when `shipmill project check` or `chains.py link --child` also named the check on the head's `Depends on` line or a hold sentence named it: the head and its check stopped waiting on each other, and the head still waits on the check once its work is done (#2162)

## [0.227.0] - 2026-12-04

### Changed

- A gate's walk reads tier 6 patched by the issues that changed, not every open issue each time: its tier 6 read runs `watch_state.py --tier 6 --known <known.json> --patch <snapshot.json>`, and `triage_state.py --patch` keeps each open issue's reading in `snapshot.json` (`triage`, with its `links`, `due`, and `updated`, beside `inputs`, `reconciled`, and `read`) and reads again, by number, only the issues updated since its last read, those whose links name an issue or pull request updated since (a closed blocker reads its dependents again), and those whose `due` passed. No `triage`, other flags, changed inputs (the newest stable tag, the milestones, the roles), more than 100 changes, a merged pull request labelled decided updated since (its veto window may hold build issues), or a full read 24 hours or more ago read every open issue; such a full read compares its readings with the patched ones, prints `tier 6 patch drift: #<N> <patched> != <read>` to stderr for each that differs, and `tick.json` records them as `patch_drift`. The rows printed are a full read's either way (spec 103) (#1951)

### Fixed

- `watch_state.py` takes `--now`, an ISO-8601 time in UTC that replaces the wall clock in every mode, so the tests comparing a full report with an `--item` or `--open-items` run no longer fail when the runs straddle an item's age turning over (#2023)
- `shipmill history` shows how long a session ran as its wall-clock span, from its launch to its log's last write, instead of the last `result` event's `duration_ms`, which a multi-turn session's last turn counts alone (`ended 11:36 after 0 min` for a session of 110 min); lines already in `sessions.jsonl` keep their seconds (#2116)
- `shipmill queue`'s text names the item a line counts with (`#2127 issue: via #2128: ...`) and the item its clears acts on (`answer the question on #2128`) instead of printing a pull request's question as each issue's own; each section lists first the items others count with or wait behind, with `[2 wait behind it: #2127, #2035]`, and the waits on you label counts the things to act on beside its items (`waits on you: 19 to act on, 47 items`); `--json` is unchanged (#2133, #2139)

### Added

- Spec 117 sets how each open issue and pull request carries its state as labels: `holder:<holder>` in `queue`'s terms, `step:<kind>` for the kind of its next step, and `zone:<id>` for an open question, written by `shipmill labels`, by the gate's tick on the items somebody changed, and by the moves that change the state, behind `[agents] state_labels` (default false, nothing changes without it) (#2147)
- `queue --json` and `status --item --json` carry `step_kind` on every condition and on each item's record: the kind of the step that clears it, one of `decide`, `accept`, `land`, `build`, `intake`, `triage` or `person`, or `null` for an item that waits on an event or that the gate's record holds. The schema stays 1 and the text of both commands is unchanged (spec 117, #2149)
- `shipmill labels` sets each open issue's and pull request's state labels from the record `queue` builds: `holder:<holder>`, `step:<kind>` for the kind of its next step, and `zone:<id>` for an open needs-decision question. It reads the repo once, writes only where an item's state labels differ, as `shipmill gh` writes, and creates a label the repo lacks; `--item N` sets the items named, `--dry-run` prints without writing, `--clear` takes the state labels down, and `--json` prints one object. It writes only with the new `[agents] state_labels = true` (default false: nothing changes without it), and `status --item --json` carries the item's `labels` (spec 117, #2150)
- With `[agents] state_labels = true`, the labels keep themselves: a gate tick sets the state labels of the open items somebody changed since its last walk, after its decision, and `decision answer`, `goal-plan answer`, `project`, and `opportunity` set their item's with the state line they print. The gate writes on no item nobody changed and leaves out the subjects it just handed to a session; its last run is `labels.json` in the state directory, and a reconcile that fails prints one line and fails no tick. A `holder:`, `step:`, or `zone:` label on a pull request is no change of the change check's signature (spec 117, #2151)

## [0.226.0] - 2026-12-04

### Changed

- Landing: an answered `files:` question of spec 085 is no longer asked again when a pull request's head moves and the file's own change is unchanged; `pr_gate.py` lifts each `files:` line whose file's lines added and removed match the answered head's, keeps a file new or changed since with `, and changed since the answer at <sha7>`, and still asks about security and protected paths at every new head (D-131, supersedes D-109) (#2134)

## [0.225.0] - 2026-12-04

### Changed

- github-issue-resolve claims an issue with `shipmill claim` before any code, stops naming the holder when another holds it, renews before each push, and releases once the pull request is open; github-issue-triage dispatches an implementer only for an issue its claim took and lists the others as claimed; shipmill-setup and the install guide document `[agents] claim_minutes` and that gates and sessions started by hand share the claims (#1704)

### Added

- Status: `shipmill status --item` prints a `warning:` line between `step:` and `blocks:` for each waiter of its `blocks:` chain that the item's newest trusted hand-off, its body by an OWNER, MEMBER, COLLABORATOR, or the `--bot-login`, or its own open hold names, with the path of holds from that waiter to `this`, a loop where neither can move; the body comes from the item's one GraphQL read, and an unread `blocks:` or a reference to the item itself warns nothing (#1984)

## [0.224.0] - 2026-12-04

### Added

- `shipmill claim <N>` claims an issue or pull request for a session started by hand, as the claim ref on GitHub: it takes a free or lapsed number, renews the holder's own live claim (`--holder`, else `SHIPMILL_CLAIM_HOLDER`, else a new id it prints), and exits 1 naming the holder of another live claim; `--release` ends the holder's claim, `--list` (with `--json`) prints the live and unreadable claims, and writes go as `shipmill gh` writes them. `[agents] claim_minutes` (15 to 1440, default 60) sets the lease, and `shipmill doctor` warns when it isn't more than the launchd job's `--every` (#1702)
- Status: each `blocks:` entry of `shipmill status --item` prints its waiter's title in double quotes, cut at 80 characters with control characters dropped, from the reads already made, and `status --item --json` and `queue --json` carry it as `title` on each `blocks` entry, null when none was read (#1982)

### Changed

- `intake_state.py --plans` reads the accepted plans' filings (their items, the existing items' parents, and how the items closed) beside each other, up to four at once, and still builds the rows in the plans' order, so its output and a failed read's message are as before; on a repo with three filed plans it takes 5.1 s instead of 8.2 s, and `shipmill status --summary`, which waits on it through `watch_state.py --open-items`, 6.1 to 6.6 s instead of 9.3 to 9.8 s (#1995)

### Fixed

- Triage: a request grouped into an opportunity that has since closed reads `OPPORTUNITY_CLOSED` in `triage_state.py`, an action whose triage pass closes it as completed (the opportunity closed `planned`) or as not planned quoting the decline, and `shipmill status --item` says it waits on that pass instead of on a product intake pass that never runs (#2054)

## [0.223.2] - 2026-12-04

### Fixed

- The gate's QUIET line counts a pull request labelled `needs-decision` as waiting on a decision instead of waiting to land, and one that conflicts with the default branch as conflicting with it, by its name, instead of waiting on CI; the change check's one query reads each open pull request's `mergeable` state for it, and `shipmill gate --json` and tick.json's `in_flight` add `decision`, `conflicting`, and `default_branch` (#2131)

## [0.223.1] - 2026-12-04

### Fixed

- `shipmill queue` and `status --item` read an item the gate marked idle whose hand waits on another open item (its newest waits-on marker by the bot, D-111) as waiting on that item, and through it on whoever holds it, instead of "a session that wrote nothing on it"; only an idle hand with no such item still reads so, and a pull request the landing path holds for an answer on another item carries the waits-on marker (#1981)
- A command's first gh read no longer fails with `module 'shipmill_gh_call' has no attribute 'run'` when two threads load shipmill's gh runner at once: the loader runs one load at a time and registers the module only once it ran to the end (#2129)

## [0.223.0] - 2026-12-03

### Added

- `shipmill doctor` and `shipmill factory` name a gate's `--anthropic-api-key` file, read from its launchd job: doctor passes `claude auth` as `API key file <path> (--anthropic-api-key)` with its fingerprint and pause record, never the login's or the token's age warning, and fails with the gate's own refusal and fix for a file the gate would refuse, unopened when its mode is wrong, or for a key on an interactive gate; `docs/install.md`, `docs/design/agent-modes.md`, and the setup skill describe billing a headless gate to a Console API key (#2107)

## [0.222.0] - 2026-12-03

### Added

- `shipmill launchd install --anthropic-api-key <path>` writes the flag and the key file's absolute path (never the key) into the gate's launchd job, checks the file as the gate reads it and exits 2 before writing the plist when the gate would refuse it, and the job's rewrite fix keeps the flag (#2105)
- A gate on `--anthropic-api-key` pauses its key when a session's key is refused or the API's credit runs out (`credit balance is too low` now ends `limit`, counting no attempt): the pause is named by the key file's hash, an `auth` pause lifts once the key file changes and reads `until the key changes`, and the tick, `shipmill status`, and the watch give the key's fix (create a Console API key) instead of the token's; a `LAUNCH` line on a key says `as API key file` (#2106)

## [0.221.0] - 2026-12-03

### Added

- `shipmill status --summary --json` carries `text`, the exact output `status --summary` prints for the same read at the same time (its trailing newline included), so a tool that shows the summary and acts on its state runs the command once; every other key keeps its shape (S-091-13) (#1885)

### Fixed

- A transient GitHub error (a 5xx, a timeout, a cut connection) on a `gh` read in any of shipmill's scripts, child scripts such as `intake_state.py --plans` included, is run once more after 5 seconds instead of ending the gate's tick with ERROR: every skill script and the package now run `gh` through one module, `skills/github-ship-watch/scripts/gh_call.py`, which holds the rerun `watch_state.py` and `status.py` kept to themselves; a mutation is still never run twice (#2117)

## [0.220.0] - 2026-12-03

### Changed

- Spec 100 (a gate's headless sessions billed to a Console API key) records its build issues #2104 to #2108 (#1478)

### Added

- The spec gate reads a spec for contradictions before its spec PR opens: `specs.py contradictions` and a fresh reader on the new spec reader brief, which reports each criterion that disagrees with another criterion, a `D-n`, another spec, or the code as `C-n` with both lines quoted; each finding is fixed in the spec, and one only the maintainer can settle goes under the spec PR's "Decisions for you". Spec 099 is built (#1700)
- The host journals each pause, a GitHub limit of a bucket or a full disk, to an append-only `$XDG_STATE_HOME/shipmill/host/pauses.jsonl`, a `start` line when it is written and a `lift` line when it lifts, each with its time, cause, bucket, and reason, kept 30 days; `shipmill history` reads it beside the gate's ticks, the pauses that hold that gate (every disk pause, and a GitHub limit of the `host` bucket or of an App bucket on the gate repo's owner): `--chart` draws them on the pause lane and counts them in the `paused` share, so a pause that starts and lifts between ticks shows, the text view prints each start and lift as a line of its own in time order, and `--json` carries them under `pauses` (#2050)
- `shipmill gate --anthropic-api-key <path>` bills a gate's headless sessions to a Console API key read from a file of mode `600` or `400` (no default path; with it the token file and the login are never used, and a refused key never falls back to them): the key goes into the `claude -p` process's environment alone as `ANTHROPIC_API_KEY`, with `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1` and without `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_AUTH_TOKEN`, or the Bedrock, Vertex, and Foundry switches, and the preflight and the usage probe run in that environment; a file that is missing, a folder, another user's, readable by group or others, malformed, or holding a subscription token is refused as `CLAUDE_AUTH`, exit 2, naming the path and never the key; an interactive gate with the flag is refused the same, and `--anthropic-api-key` with `--claude-token` is a usage error for `shipmill gate` and `shipmill launchd` alike; the tick's `--json` names the credential `"auth": "api-key"` (#2104)

### Fixed

- Gate: a launched session's prompt names `watch_state.py --snapshot <path>` followed by the flags the gate's snapshot was read with (the role flags, `--trusted-only`, `--bot-login`), each shell-quoted, so a headless session's first read uses the snapshot instead of falling back with `snapshot not used: it was read with other flags` (#1994)
- `shipmill history --chart` no longer counts hours with no journal as idle: a span before the gate's first tick, or a gap over 1 hour between one tick's end and the next one's start, is drawn as no data (a dashed outline whose tooltip says `no data`) in the lanes, the fleet rows, and the heatmap, named in the legend, and left out of every share, so the shares sum to 100% over the journalled span; the totals line ends `; shares over <start> to <end>` when that span is shorter than `--since`, and reads `<gate>: no journal in this window` when there is none. In the fleet rows a tick under 60 seconds that launched nothing and read no error is drawn at a third of the opacity (it still counts as reading), the row-end shares are named in words, and a mark that starts and ends in the same minute names one time in its tooltip (#2049)

## [0.219.4] - 2026-12-03

### Fixed

- Goal plans: `shipmill link` (`chains.py link`) on a goal plan, labelled `goal-plan` or opening with the plan marker, writes the relation alone and keeps its accepted body, a refused relation exiting 2; triage reads no `HOLD_UNLINKED` on a plan; a plan edited after its accept counts its answer date from that edit, so it no longer reads overdue at once and stops the product's project starts; and `shipmill status --item` on a plan names `edited after accept` and its answer date beside triage's conditions (#2100)
- `shipmill status --item` names who holds three items it read wrong: an active project with no part filed and no pull request linked (its check issue noted `no part filed, 0 PR merged`) reads `nothing is being built yet` and names triage's next step, not `its parts are being built`; a plan the watch's PLANS row lists under PLAN_ANSWERED (a decline or an unclear accept, a relayed answer among them) waits on product intake to take up the answer, an agent, with the time of the gate's next PLANS hand when a GATE_RETRY row gives it, not on the maintainer; and a request grouped into an opportunity reads that opportunity's own state (accepted, by the spec gate, its goal, or its project; declined; or still unanswered), still counted once through it; for it the watch's `--item` read keeps the SPEC_DUE row and OPPORTUNITY_STATE parts of the opportunities the request is grouped into, reading the plans when it read the project heads alone, and every `--item` read keeps the gate's PLANS hand in backoff (#2101)

## [0.219.3] - 2026-12-03

### Fixed

- `shipmill queue` and `status --summary` read an opportunity under the App's goal proposal as accepted for a new goal only when product intake reads it answered `accept new goal`, as `status --item` does: the watch's `--open-items` read now carries the accepted opportunities' `OPPORTUNITY_STATE` row from the intake read it already makes, so an unaccepted opportunity, or one accepted into a goal, linked under the proposal keeps its own reading (#2098)

## [0.219.2] - 2026-12-03

### Fixed

- `shipmill queue` and `status --item` read an opportunity under an open goal proposal as accepted for a new goal only when the App (`--bot-login`) opened that proposal, as product intake reads it: one a person filed under their own proposal keeps its own reading (waits on the maintainer to accept or decline it, or on a session to open its goal proposal once accepted with `accept new goal`), and both reads agree on it. `triage_state.py` notes the App's goal proposal as `goal proposal: waits on the maintainer; opened by the App` (#2073)

## [0.219.1] - 2026-12-03

### Fixed

- With `[land.window]` open, the watch now reads the head of the land queue `LAND_DUE` when the spacing has passed, is 0, or has no held merge to count from: it judges `last_held_merge` plus `spacing_minutes` on its own clock instead of comparing its now with `next_merge`, which `shipmill window` stamps with its own later now in each of those cases, so the head no longer reads `LAND_QUEUED` forever. A `shipmill window --json` without `spacing_minutes` or `last_held_merge`, or with either malformed, stops the watch (#2089)

## [0.219.0] - 2026-12-03

### Added

- `shipmill spec open` runs `specs.py contradictions` on the spec against origin's default branch before its first write: a finding exits 2, prints each finding, and pushes, opens, and comments nothing. `specs.py split` gains `--base REF` (default `origin/main`) and runs the same check before it prints any build issue, since the code may have moved since the spec merged: a finding prints each on stderr, no build issue, and exits 1, and a REF git can't read exits 2 (spec 099, #1699)

## [0.218.0] - 2026-12-03

### Fixed

- A gate tick whose change check finds nothing changed now saves the end it records on each hand of a session that is gone, so the hands of a session that ended having written nothing carry `ended` in `handed.json` at once, not only after `retry_hours` forced a walk (#2085)

### Changed

- github-pr-triage rebases only the next pull request in its merge order when it is behind its base, instead of every pull request behind each time the base moves, since only one lands before the base moves again; the others wait their turn unrebased and are reported as waiting, not as refused or blocked, one still waiting when a pass ends gets a waits-on marker naming the pull request ahead of it so the gate hands it again once that one changes, a pull request held for another reason too is worked on as before, and the oldest answered decision lands first when nothing else orders them (#2087)

## [0.217.0] - 2026-12-03

### Added

- Spec 116 sets how a gate runs more than one session at a time: `[agents] max_sessions` (default 1, nothing changes without it), `gate.json` listing every live launch, each classified on its own, a worktree per session, and the usage-limit and GitHub-budget pauses holding every live session (#1520)
- Spec 087's sandbox probe records ssh, Docker's socket and a Linux gate's local port (S-087-29): ssh opens to an allowed domain's port 22 through the `ProxyCommand` the sandbox's `GIT_SSH_COMMAND` carries, with any key the session may read; `allowUnixSockets` (macOS) and `allowAllUnixSockets` (Linux) open the whole Docker API; on Linux `"127.0.0.1:<port>"` in `allowedDomains` opens that port only through the proxy, and `allowLocalBinding` opens none (Claude Code 2.1.330 on macOS, 2.1.335 on Linux) (#1652)

### Fixed

- `shipmill gate --sandbox` and doctor's sandbox row: a `permissions.defaultMode` other than `default`, `plan`, or `dontAsk` in the checkout's `.claude/settings.json` or `.claude/settings.local.json` or in `~/.claude/settings.json`, such as `bypassPermissions` or `acceptEdits`, now fails the tick as a widening settings key, where it passed before (#2028)
- A review record and the maintainer's answer on a `files:` hold keep covering an agent's pull request after a rebase or a merge of the base that git did on its own across a main that changed one of its files. `pr_gate.py` compared each file's patch byte for byte, with its `index` line, its hunk positions, and its context lines, so the gate read UNREVIEWED and asked the same `files:` question again after every landing that touched a shared file. It now also covers a head that is what git itself makes of the reviewed or answered head on its new base: `git merge-tree --write-tree` (git 2.38 or newer) merges without a conflict and gives every file as the head has it. A conflict someone resolved still needs a new review and keeps the `files:` line, as S-055-20 says (#2074)

### Changed

- Spec 115 (`history --chart`) journals each host pause's start and lift in `host/pauses.jsonl` so the pause lane and the paused share show a pause no tick saw, and draws a span the gate's journal doesn't cover as no data, left out of the shares; S-115-9 to S-115-11 on #2050, S-115-12 to S-115-14 on #2049 (#2049, #2050)

## [0.216.0] - 2026-12-03

### Changed

- Spec 087's S-087-14 and S-087-16 name the host a sandbox refused, and a path only where the sandbox's own refusal text marks it, as the tick and the verify check do since #1665
- Spec 103 (a gate session starts from the gate's read) has the prompt's `watch_state.py --snapshot` line carry the flags the snapshot was read with, each shell-quoted, so a headless gate's session reads from the snapshot instead of always falling back; S-103-13 is amended and S-103-23 added, both on #1994 (#1994)

### Fixed

- `shipmill status --summary` no longer pairs a `SESSION_DEAD` verdict with the session the gate started after it: the gate line names the dead session by its own id, then the one started since, and `--json` carries the dead one as `dead` (#1668)
- `shipmill leaks push` reads only what a push that names a URL sends: the commits the destination already has, by a configured remote with that URL or by the destination's own refs, are no longer read again, so an old finding on the default branch no longer blocks every later push by URL (#1931)
- Landing as the App from a repository whose owner isn't `shipmill` is caught at setup instead of at release: `shipmill doctor`'s `landing` row fails when the release workflow sets `land-environment` on a job calling `shipmill/shipmill`'s `land.yml` from another owner, since GitHub passes `secrets: inherit` only within the caller's own organization or enterprise; `shipmill init --land-as-app` exits 2 for such a repository and writes nothing; and `land.yml`'s empty-key error names that owner rule as a likely cause (#1967)

### Added

- `specs.py contradictions [--base REF] [--decisions F] [--json] SPEC` reports what a spec's Behaviour and Acceptance criteria name in code spans that the code at REF (default `origin/main`, read through git only) or the decisions log lacks: a missing path, command, flag, or decision, a superseded decision, and, while the spec is not on REF, a name its `Adds:` line declares that REF already has; one `<spec>:<line>: <kind>: <name>: <other side>` line each, exit 1 with findings, 0 with none, 2 on bad input. `specs.py check` and CI don't run it (spec 099, #1698)
- `metrics.py --json` lists the merges behind Decided work credited and Decided work written as the decider: each measure carries `pulls`, one entry per decided pull request merged in the window, sorted by number, with its merge commit's sha and whether it was credited and written as the decider, so a checker can compare the counts with GitHub merge by merge; the table and markdown output are unchanged (#1875)
- `shipmill status --item` prints a `merge:` line under each `pr:` line, and a pull request item its own, saying who may merge it: its author for a draft, the maintainer with their own `gh pr merge` command where no gate runs, a zone is at `never`, or land waits on `shipmill-ready`, a gate session once its question is answered, or a gate session when land is `act`; the zones are `decide classify --pr`'s at `origin/HEAD`, never the pull request's (D-48), and a checkout that can't read them prints `merge: unread: <why>` with the fix (#1986)
- Status: `shipmill status --item N` on a closed issue names the merged pull request that closed it and the first release whose tag carries its merge commit (with the first stable one when that release is a pre-release), or says no release carries it yet, or that the issue closed without a merged fix (not planned, a duplicate, or no merged pull request); a closed pull request names its own merge's release, or that it closed without merging. `--json` gives the same as one record with `bucket: "closed"`. It reads the closer once and fetches origin's tags, and posts nothing (D-69). A number with no issue or pull request still exits 2 (#2001)

## [0.215.0] - 2026-12-03

### Changed

- `shipmill factory`'s worktrees row is one line of counts: removable, kept, and of the kept shipmill worktrees those with commits not landed, with uncommitted changes, and over 7 days old, with one fix pointing at `shipmill worktrees` instead of a line and a fix per stale worktree; `--json` carries the counts in the check's value and the one fix in its fixes (#1674)
- In a repo whose `.github/shipmill.toml` has `[agents]`, `shipmill gh` refuses with exit 2, before gh runs, a comment, issue, pull request, or review body whose first line is the needs-decision marker and whose marker lines at the top carry no `<!-- shipmill:zone <id> -->` line naming a known zone id (`zone unknown` passes, D-130); every needs-decision template in the skills now carries its zone line (#1922)
- Record D-127 to D-130, the maintainer's answers on #1926, #1940, #1870, and #1922: the worktree prune keeps a finished pull request's branch and removes its directory, placeholder URL passwords pass the leak check, the Claude Code line marks an agent's record only on the host's login, and `shipmill gh` refuses a needs-decision question with no zone line (#1926)
- github-issue-triage takes up an answer that holds an item until the maintainer says so by filing a `role:maintainer` step whose `## Check` states the condition and linking the item `--blocked-by` it, never by building it (#2065)

### Fixed

- `shipmill status` and `doctor` no longer flag a collaborator's own Claude Code pull request or comment as `AGENT_AS_PERSON`: the `Generated with [Claude Code]` line alone counts only on the host's own `gh` login (every such record stays flagged when that login can't be read), the `Triage:`, needs-decision, and agent markers still flag any person, and the warning names each record's author as `<url> (by @login)` (#1870)
- `shipmill worktrees --prune` no longer keeps for good a clean worktree whose branch was rewritten after it committed before its pull request merged: such a worktree loses its directory and keeps its local branch, its note naming the commits not proven landed; one with uncommitted changes, an open pull request, or a live session stays kept (#1926)
- The leak check no longer refuses a documentation URL whose password is a placeholder: one that is, in any case, exactly `password`, `passwd`, `changeme`, `secret`, or `example`, or only `x` characters, passes like `${TOKEN}` and `<password>`; any other literal URL password of 8 characters or more is still refused (#1940)
- `shipmill worktrees --prune` no longer keeps for good a clean worktree whose pull request closed unmerged: it loses its directory and keeps its local branch, the only copy of its commits, its note naming them; one with uncommitted changes, an open or reopened pull request, or a live session stays kept, and the closed pull requests come in the same GraphQL read as the merged ones (#2062)
- github-ship-watch's config-upgrade question carries its `<!-- shipmill:zone upgrade -->` line, so `shipmill gh` no longer refuses it in a repo with `[agents]` (#2063)
- `shipmill gh` writes no longer print a `gh: Not Found (HTTP 404)` line for each path in their text the leak check reads as an owner/name reference, such as `tests/test_x.py`: that read's 404 is an expected answer and stays off stderr, while any other failure of it, and a 404 on the write's own repo, still print as before (#2067)
- `shipmill queue` and `status --summary` read an opportunity accepted for a new goal as `status --item` does: one whose goal proposal is open waits on your answer to that proposal, with `accept` unset, and one whose proposal is still to open, or that names no open goal, is a session's; an opportunity still waiting for its answer keeps `accept: opportunity`. They read it from the facts they already hold, its parent goal proposal and the PLANS row, with no read per item (#2068)

## [0.214.1] - 2026-12-02

### Fixed

- A proposed goal (an issue labelled `goal-proposal`, spec 106) is no longer read as feedback by product intake, and one opened by a trusted author or the App reads TRIAGED from the start instead of NEW, so the gate no longer hands it to triage and it never reads PARKED_DUE (#2047)

## [0.214.0] - 2026-12-02

### Added

- `shipmill gate --sandbox` reads a headless launch's item's `sandbox:<kind>` labels at each launch and opens a kind `[agents.sandbox.grant]` declares for that launch alone, only when the label's newest `labeled` or `unlabeled` event added it and is by a user with write access or above, never a bot or the gate's App; the tick's line and `tick.json` name each label as `sandbox grant #<n>: <kinds> by @<login>`, `sandbox grant refused: <label> by <actor>` (`by unknown` for an unread event), or `sandbox grant: <label> declares nothing`, and nothing of the grant is kept in the state directory (#1650)

### Fixed

- `shipmill gate --sandbox`: a sandboxed session can't create the gate's state files that don't exist yet at its launch, such as `sweep-failed.json`, `denied.json`, `precheck.json`, `known.json`, `snapshot.json`, `goal-report.json`, the metrics cache, the history journals, and the tick's `budget-bin` gh shims, which the next tick would have read; a test now fails when the code joins a name onto the state dir that `STATE_FILES` leaves out (#2029)

## [0.213.0] - 2026-12-02

### Added

- Claims: an issue or pull request is claimed by a ref, `refs/shipmill/claims/<N>`, pointing to a claim commit on the empty tree that names its holder and lease; a take creates the ref, and a renewal, take-over, or release moves it with GraphQL `updateRefs` from the tip read, so of two writers exactly one wins and the other reads it as taken, with no issue, comment, label, or pull request written (#1701)

### Fixed

- `shipmill history --chart`: where the clock changes, the time axis labels an hour the clock repeats once, not twice over each other, and labels the hour after a skipped one, instead of leaving a gap of two steps, and after a clock moves by half an hour, as on Lord Howe Island, still labels whole hours, not half hours (#2025)
- `shipmill history --chart`: a window across a change of the clock shows each time at its own offset and names both on the axis, instead of using the offset in force now for the whole window (#2025)

## [0.212.0] - 2026-12-02

### Added

- Before a sandboxed headless launch the gate fails the tick, and starts no session, when a `.claude/settings.json`, `.claude/settings.local.json` or `~/.claude/settings.json` would widen the session's sandbox or a Linux host can't confine (no `bwrap` user namespace, or no `socat`); `shipmill doctor` gains a `sandbox` row in headless mode listing what the sandbox opens and grants, and `doctor --sandbox` checks it for a gate that isn't a launchd job (#1534)
- Gate sandbox: the first tick after a sandboxed session ended names what the sandbox refused in it, `sandbox refused <n>: <first words> (<host or path>)` with the `[agents.sandbox]` entry that allows it, in its line and `tick.json`; with `--sandbox` the `[agents] verify` check runs each command through `srt` with the session's rules and reads `refused by sandbox`, or `not checked` without `srt` on the gate's PATH; and the needs-decision protocol tells a sandbox refusal from a denial, a hook refusal, and a missing program (#1535)
- `[agents.sandbox] local_ports = true` opens every local port to a sandboxed headless session on a macOS gate, and `[agents.sandbox.grant]` declares what a trusted person's `sandbox:<kind>` label may open for one launch; on Linux `local_ports` and tunnels are dropped and named until the Linux probe, a grant's `read` or `write` entry may not reach a credential store, no key opens a Unix socket, and `decide classify` asks for a pull request that adds a grant entry or sets `local_ports` to true (#1649)
- An issue triaged with nothing pending on which nothing happened for `[agents] parked_days` (default 7, 0 never) goes back to triage: `triage_state.py --parked-days N` reads it as PARKED_DUE, `triaged <YYYY-MM-DD>, nothing since (<n> d): plan, postpone, or close`, save a goal plan, an opportunity, or a request handed to product intake (its newest trusted triage verdict **opportunity**), which wait on the maintainer, and the gate hands it in tier 6, since `watch_state.py` passes the key (spec 092) (#1658)
- `shipmill history --chart FILE [--since WHEN] [--fleet]` writes a gate's load as an SVG from the journals spec 113 keeps: lanes for tick reads, sessions, and pauses up to 2 days, one row per gate with `--fleet`, a gate-by-hour heatmap over 2 days, coloured by state, with a totals line per gate, tooltips, and light and dark fills (spec 115) (#2025)

## [0.211.0] - 2026-12-02

### Changed

- Gate: tier 4 and tier 6 reads no longer build the goal report (`retro.py gather --goals`), which they ran only to learn which plan issues are untrusted; the sweep alone builds it, and a sweep whose gather fails reads the last good report kept in the state folder, saying `goal report stale:` in the gate's log, instead of failing the tick (D-125, #2021)

## [0.210.1] - 2026-12-02

### Fixed

- Gate: every tick mints its own read token at its first GitHub read instead of reusing a cached one with 10 minutes left, so a tick of 20 minutes or more no longer fails with `Bad credentials` when the token expires partway; a person's read command keeps the 10-minute reuse (S-093-6, #1980)

## [0.210.0] - 2026-12-02

### Changed

- Specs: spec 112 (a goal report reads each closed week once, and a person's read commands read as the App) is built, each criterion verified on `main` (#1516)
- A gate sweeps at its repo's phase points, once per `sweep_hours` at a time its repo's name sets, so the gates of one host no longer sweep together; a failed sweep keeps `sweep.json`, writes `sweep-failed.json`, and backs off (none after one failure, 30 minutes after two, doubling up to `sweep_hours`), and a tick that skips a due sweep for it says until when in its line and in `--json`'s `walk.sweep_backoff` (#1933)
- Gate: GitHub's rate limits are kept per bucket on a host, an App's installation on an owner or the host's gh login, in a ledger under `$XDG_STATE_HOME/shipmill/host/github/` read with the free `gh api rate_limit`. Every gh call shipmill makes or hands out (the session's gh helper, `shipmill gh`, a tick's reads through a `gh` shim, the reports) goes through it: a call at its priority's reserve (writes 0, sessions 5%, ticks 10%, reports 20%) waits out a reset up to 5 minutes away or exits 75, writes run one at a time a second apart under a lock per bucket, and a read or a single-request `gh api` write that the secondary limit refused runs again after 60 and 120 seconds. The `github_limit` pause is per bucket (`host/github_limit/<bucket>.json`), lifts on that bucket's own probe, and while it holds, or the bucket is at the tick's reserve, a tick makes no GitHub read (spec 114) (#2014)

## [0.209.0] - 2026-12-02

### Changed

- Retro: `retro.py gather` holds the host's report lock (`$XDG_CACHE_HOME/shipmill/locks/report.lock`, else `~/.cache`'s), so one goal report runs at a time on a host; a second waits for it and, after 10 minutes, exits 2 naming the holder's repo and pid. A `gh` read of `retro.py` or `metrics.py` that GitHub refuses with its secondary rate limit waits 60, 120, then 240 seconds before failing, while a primary-limit refusal still fails at once (spec 112) (#1935)

### Fixed

- `shipmill status --item` on an opportunity accepted into a goal (spec 106) reads the state its accept names: ACCEPTED_INTO `G-<n>` waits on the goal's next plan, GOAL_PROPOSAL_DUE on a session to open the goal proposal, GOAL_PROPOSED on your answer to the proposal, NEEDS_GOAL on a session's question, where it read as waiting on the maintainer to accept or decline it; so `opportunity accept`'s closing `state:` line names it too. The watch's `--item` read gives it as a new OPPORTUNITY_STATE row (#2009)

## [0.208.0] - 2026-12-02

### Changed

- Retro: `retro.py gather`'s weeks start at a UTC midnight (this week runs from the midnight `--days` before today's to now), `metrics.py` gains `--since`, and a closed week's metrics are kept in the checkout's `<git-common-dir>/shipmill/metrics/` and read from there instead of from GitHub again, pruned after 60 days (spec 112) (#1932)

## [0.207.0] - 2026-12-01

### Changed

- A gate session starts from the gate's read: a walk that launches a session first writes `snapshot.json` in the gate's state directory (the walk's start, the state read's flags, the pre-check's reads, the tiers it read, and the rows they and the sweep printed), and the prompt says `Run watch_state.py --snapshot <path> for the details` in place of "Rerun watch_state.py for the details". `watch_state.py --snapshot FILE` prints those rows, with `read from the gate's snapshot of <at> (tiers <span>)` on stderr, when the snapshot is under 15 minutes old, was read with the same `--role`, `--trusted-only`, and `--bot-login`, and the pre-check, read again, shows nothing moved; otherwise it reads the state as without it, after `snapshot not used: <why>`. No other state script takes `--snapshot`, so a read before a write stays fresh (spec 103) (#1950)
- `shipmill status --summary` and `shipmill queue` read product intake faster: `intake_state.py --plans --projects` starts the reads that take no other read's result (the open issues, the opportunities, the direction, the accepted opportunities, the open pull requests, the plan issues, the heads, the open plans) at once, beside each other, and reads them in the order it did, so its rows, its exit code, and a failed read's message are unchanged (#1979)

### Added

- Status: `shipmill status --item` on an issue prints a `pr:` line for each open pull request that closes it, with its title, its checks (`passing`, `failing: <names>`, `pending: <names>`, or `none`), and its mergeability from `mergeStateStatus`, all from the item's one GraphQL read, with no `gh pr view` (#1985)

## [0.206.0] - 2026-12-01

### Changed

- Spec 104 (`status --item` says why an item can't move) lists its build issues, #1982 to #1987 (#1627), and decision D-123 records that under `[agents] parked_days` a request triage handed to product intake keeps reading TRIAGED like a goal plan and an opportunity, as the maintainer chose on #1970 (#1658)
- `shipmill gate` first runs a cheap pre-check, conditional REST reads (ETag or a kept digest) of the newest updated issue or pull request, the default head, the latest release, each watched workflow's newest 10 runs, and the repo's newest 10 Actions runs, kept in `precheck.json`, and runs the GraphQL change check only on a move or a change due on the gate's side, or 60 minutes after the last one, at most once every `--every` minutes (default 15); a tick that runs none decides from the hold it last read. `shipmill launchd` gains `--check-every` (default 5), the job's interval, and passes `--every` to the gate, so a job written again notices a change within minutes at no more GraphQL points; `tick.json` and `shipmill gate --json` record the pre-check (spec 103) (#1949)

## [0.205.2] - 2026-12-01

### Fixed

- `shipmill status --summary` and `shipmill queue` start the intake read of their open items beside the repo view and the landing branch's fetch instead of after them, about a second off each run; a goal id's `status --item` still waits for the fetch (#1975)
- `triage_state.py` no longer reads a relayed decision as the agent's hold: a relay's `Basis:` and `Note:` name no hold, so a Note mentioning another item's `Depends on` line neither asks for a link (HOLD_UNLINKED) nor blocks the issue, while a relayed answer that says the issue waits still holds it (#1976)

## [0.205.1] - 2026-12-01

### Fixed

- History: a `PRS_OPEN` finding keeps its pull requests' numbers in `ticks.jsonl`, and a launch's line in `shipmill history` names the numbers its findings name, such as `LAUNCH PRS_OPEN owner/repo #8 #9: session ...` (#1972)

## [0.205.0] - 2026-12-01

### Added

- `shipmill gate` hands an idle subject that names nothing to wait on once more after `[agents] idle_days` (default 3, 0 never): its new hand records `"wake": "idle"` in `handed.json` and is never due again until the subject changes, and the session's prompt names it with `, idle <n> d` and a line asking it to act, post its hold with the waits-on marker, or ask one needs-decision question; the gate itself writes nothing on GitHub to wake it (spec 092) (#1657)

### Changed

- With `[agents] app_id`, the read commands you run yourself (`shipmill status` in every form, `shipmill queue` without `--fleet`, `shipmill goals report`, and `shipmill product plans`) read GitHub as the App with spec 093's read-only token, passed to their own reads alone and cached with the gate's in `app-token-tick.json`, and say so on stderr: `reads as app <app_id>`, or `reads as host: <why>` when the token can't be minted, with the same report on stdout (#1936)

## [0.204.0] - 2026-12-01

### Added

- A gate keeps its history (spec 113): each tick appends its record, end, launched session, and findings to `ticks.jsonl`, each launched session's end, duration, subtype, and cost go in `sessions.jsonl`, `shipmill history [--since] [--json] [--fleet]` prints one line per tick, and each line of the gate's text log starts with its UTC time; both journals keep 30 days, and a session log not written for 30 days is deleted, save those `gate.json` and `handed.json` name (D-122) (#1965)

## [0.203.0] - 2026-12-01

### Added

- `shipmill goals report <owner/repo>` prints spec 027's goal report, as the wheel's `retro.py gather --goals --json` prints it, and `shipmill product plans <owner/repo>` the plan and goal rows, as its `intake_state.py --plans --goals --json` prints them; each passes `--checkout` and its script's flags, and exits with the script's code, so a session or a `## Check` names no script path (spec 112) (#1934)

### Fixed

- `pr_gate.py` reads a pull request NEEDS_DECISION, `needs-decision: #N waits on its question`, while an issue it closes or names as `Part of #N` carries the `needs-decision` label and its newest trusted question has no answer, so a pull request can no longer settle in code the question put to the maintainer (#1942)
- `pr_gate.py` also takes the allowed files of an agent's pull request (spec 085) from the issue its head branch names, `<prefix>/<N>-<slug>`, whatever its body links, so a body edited to drop its `Part of #N` no longer clears a `files:` hold (#1943)
- product-intake relays a maintainer's answer on a goal plan with `shipmill goal-plan answer`, no longer by a hand-written `shipmill gh issue comment` that `shipmill gh` refuses on a plan, which carries no needs-decision question; that refusal now names `goal-plan answer` beside `decision answer` (#1962)

### Changed

- github-pr-triage's `pr_gate.py` reads a pull request that would otherwise be READY as BLOCKED, exit 4, with a `behind: the head lacks origin/<base> at <sha7>` line, while its head lacks the current head of the branch it targets, so a pull request merely behind is rebased and its CI runs before it lands, and two pull requests green on stale bases no longer turn the default branch red together (#1944)
- `shipmill gh issue comment`, `pr comment`, a close's `--comment`, and `gh api` on an item's comments refuse with exit 2 a relayed answer (`Decision by ...` with an answer line) on an item that carries no needs-decision question by the App or an OWNER, MEMBER, or COLLABORATOR, naming `shipmill decision answer` and saying to post the question first: pr_gate.py counts only an answer after its question, so such a relay made the gate ask again. A veto relay after a decided marker still posts, and the relays `shipmill decision answer`, `goal-plan answer`, `project`, and `opportunity` compose go through as before (#1947)

## [0.202.0] - 2026-12-01

### Added

- Decision D-117 records that `[agents] idle_days` and `parked_days` apply their defaults, 3 and 7, to a config that sets neither key, an exception to D-63 the maintainer chose on #1663, so parked work wakes in every connected repo on the upgrade alone (#1656)
- Gate: an idle hand records the item its subject's newest waits-on marker by the bot names as `waits` in `handed.json`, and the change check reads those items (one GraphQL query per 100, none when no idle hand has `waits`), so an idle subject is handed again on the first tick after what it waits on changes, in any repo; `[agents]` reads `idle_days` (default 3) and `parked_days` (default 7), each 0 to 90, which later builds of spec 092 act on (#1656)

## [0.201.0] - 2026-12-01

### Fixed

- `shipmill status --summary`, `shipmill queue`, and `shipmill status --item <number>` no longer run the goals' report (`retro.py gather --goals`), which took minutes on a repo with open goals that have no plan: `intake_state.py`'s new `--no-goal-triggers` skips each goal's PLAN_DUE and PLAN_WAITS rows and with them the report, `watch_state.py --open-items` and an `--item` read of a number pass it, and `queue` reads `--open-items` as the summary does. Their output is unchanged; `watch_state.py --open-items`'s PLANS row no longer names goal ids, and only `status --item G-<n>` reads the goals whole (#1866, #1924, #1921)
- `shipmill status --item` of a goal plan the maintainer sent back with an edit, newer than its last revision, names product intake as the holder (`waits on product intake to revise it`), from a `#N PLAN_ANSWERED answer=edit` part of the watch's `--item` PLAN_STATE row; once intake posts the revision it names the maintainer again. Before, it read the generic plan row, so the maintainer's edit looked uncounted (#1925)

### Added

- `shipmill decision answer --basis item|round|standing` writes the relay grammar's `Basis:` line after the answer line, so a relay of an answer given in a review round or by a standing approval records it; a plan, project, or opportunity answer refuses it (#1920)

## [0.200.2] - 2026-11-29

### Fixed

- `intake_state.py --goals` reads a written goal as the agent's (`a plan is due`) only when the same run's plan rows read a PLAN_DUE row for it, `a plan waits: <note>` on a PLAN_WAITS row, and otherwise `no plan is due` with no holder, which `shipmill status --item G-n` explains as owing no plan; before, a goal served by open work read as an agent owing a plan nobody would write (#1905)

## [0.200.1] - 2026-11-29

### Fixed

- product-intake's `plans.py` reads a goal recorded as met or dropped (`. Met: <date>`, `. Dropped: <date>: <reason>`, spec 106) as a goal of kind goal, as `shipmill product check` does, instead of stopping on its horizon (#1903)

## [0.200.0] - 2026-11-29

### Changed

- `shipmill status --summary` says why no tick is recorded, from this host's launchd as `shipmill factory` reads the gate's job: no launchd or no launchd job on this host (the gate may run on another host), the job installed but not loaded, or the job loaded and never ticked, with `factory`'s fix on a line under the gate line; `--json`'s `gate` carries `no_tick_reason` and `no_tick_fix` (spec 091) (#1900)

## [0.199.0] - 2026-11-29

### Added

- `intake_state.py` reads the direction once a run, when the checkout has `docs/product.md`, and reads an open or accepted opportunity whose `Serves:` names a goal the direction no longer lists or records as dropped as GOAL_GONE, and a declined one whose reason names a non-goal it no longer lists as DECLINE_RECHECK, both exit 1 until the App's `<!-- shipmill:direction-recheck <id> -->` comment asks about it; a declined opportunity's requests still read as declined, and `--plans` shares the one `product show --json --local` read (spec 111) (#1891)
- A direction change now reaches the sessions too (spec 111): github-issue-triage triages a REVISIT with a direction note again against today's direction with a new verdict comment, and reopens a DECLINE_RECHECK issue, its own won't fix, to triage it again; product intake rewrites an open opportunity's `Serves:` line on GOAL_GONE and asks the maintainer, never reopening, on an accepted GOAL_GONE or a DECLINE_RECHECK opportunity, with the direction recheck question and its `<!-- shipmill:direction-recheck <id> -->` marker line in both skills' references; the gate hands intake's two states in tier 7 with the plans (#1892)

## [0.198.0] - 2026-11-29

### Added

- A verdict the direction no longer supports comes back to triage: in a checkout with `docs/product.md`, `triage_state.py` reads an open issue REVISIT where it would read NEEDS_PR, UNBLOCKED, TRIAGED, or POSTPONED when its newest trusted triage comment serves a goal `shipmill product show --json --local` no longer lists (`serves G-n, which the direction no longer lists`) or records as dropped, or is a won't fix hitting a non-goal it no longer lists (`hits N-n, which the direction no longer lists`), and reads a closed, not planned issue declined on such a non-goal as DECLINE_RECHECK, `N-n is no longer a non-goal`, an action found with one search per run; product intake's own plan and opportunity verdicts aren't read this way, and a checkout without the direction reads as before (spec 111) (#1890)

## [0.197.0] - 2026-11-28

### Added

- A postponed issue whose `Revisit on:` line names `docs/product.md` or `docs/product/**` comes back as soon as the direction changes on the default branch, not at the next stable release: in a checkout with `docs/product.md`, `triage_state.py` reads it REVISIT, `direction changed in <sha7> after the postpone`, when the default branch's newest commit changing `docs/product.md` or a file under `docs/product/` is newer than the newest trusted triage comment, read with one GraphQL query per run and only when such a line is read; the line's other paths read by the stable tags as before (spec 111) (#1889)

### Fixed

- `shipmill status --item` says a postponed issue waiting on `docs/product.md` or `docs/product/**` moves on a commit to the direction on the default branch, in a checkout with `docs/product.md`, as triage reads it since spec 111, and a stable release that changes its other paths as before (#1895)

## [0.196.3] - 2026-11-28

### Fixed

- `retro.py gather --goals` and `--decisions` read the direction, the specs, and the config at the checkout's `origin/HEAD` commit, so a shared main copy that lags a fetch no longer fails `status` with exit 2 (#1876)

## [0.196.2] - 2026-11-28

### Fixed

- A person's item whose steps merged pull requests already did no longer waits on its people: `triage_state.py` reads it STALE_HANDOFF, an action, where it would read WITH_PERSON, once a pull request linking it (a closing keyword or `Part of #N`, not reverted per spec 079) merged after its newest hand-off, its note `#M merged after the hand-off`; a session posts the done report naming those pull requests, so it reads VERIFY_DUE and its `## Check` runs, or the still-waits comment naming the steps left, which ends the state until a newer such merge. A STALE_HANDOFF line no longer fails the script's sort, which lacked the state (#1871)
- A session landing or triaging PRs messages about a pull request only the session that owns its branch, the one in the worktree that has it checked out or the agent it dispatched to open it, naming the branch and the commit; when no session matches, it writes the note in the PR's status comment instead of messaging every session listed, so an offer to hold a PR or a note about a late push no longer reaches a session that never touched it (#1872)

## [0.196.1] - 2026-11-28

### Fixed

- A comment that reports on another item's hold no longer holds the issue carrying it: `triage_state.py` reads a hold phrase in quotes or a code span as quoted words, and a sentence that names an item before its hold phrase as that item's hold, so a check result quoting a label's "put on hold" beside another item's link reads as no hold (#1868)

## [0.196.0] - 2026-11-28

### Changed

- github-ship-watch's DIRECTION_DUE session opens each due goal's `Direction:` proposal as the App after `retro.py dedupe`, citing the goal's reading and the command the maintainer would run, and writes nothing else; the watch now opens the direction proposals without a scheduled weekly retro, whose other parts stay an option you schedule, and `docs/flow.md` gives the GOALS and DIRECTION_DUE rows (spec 110) (#1840)
- A project's `## Check` is written to run by reading alone; a check whose only form is a write asks the maintainer at once, and a check that didn't run is never closed at a `decided` comment, only on the maintainer's "close it unchecked" answer (D-116) (#1852)

## [0.195.0] - 2026-11-28

### Added

- The registry metrics `decided_credited` and `decided_written_as_decider` (unit `ratio`, target `<n>%`): a measure in `docs/product.md` can hold on the share of the decided work GitHub credits to every decider, or written as the decider with the agent as co-author; `shipmill product check` refuses an `h`, `d`, or `/week` target for them, the weekly retro reads them from metrics.py's Decided work credited and Decided work written as the decider, and shipmill-setup offers them (#1835)
- `watch_state.py`'s full report prints a report-only `GOALS` row with each goal's measure reading (status, value, weeks met, its spec 106 state, stalled weeks), and a `DIRECTION_DUE` action for a goal met for 4 weeks or stalled whose `Direction:` proposal isn't open or declined by a trusted author; the gate hands it in tier 7 right after PLANS, from the sweep, and a malformed `goal-report` line stops the watch with exit 2 (spec 110) (#1839)

### Fixed

- Tests: the pinned-CLI test of `retro.py` loads `watch_state` itself, so it passes run alone and under xdist (#1844)
- `decision answer` on a `goal-plan` issue with no open needs-decision question names `goal-plan answer <n> accept|decline|hold|send-back --by <login>` in its refusal, and the `[autonomy]` comment `init` writes says intake is observe or propose, never act, and that under propose it still groups and files, leaving only the maintainer's accept or decline to a person (#1850)
- github-ship-watch's description names the status questions ("what's the status", "what's open", "who holds what", "why is an issue not moving") and `shipmill status` (`--summary`, `--item N`), so an agent asked for the status routes to the skill that knows the command instead of assembling it from `gh issue list` (#1854)
- `shipmill status --summary` reads only the sections its lines come from: watch_state.py's new `--open-items` reads the sections `--item` reads, for every open item at once, and skips the releases, deployments, postmortems, chains, drift, active runs, and the host's rows, so the summary no longer waits as long as the full report; its output is unchanged (#1855)

## [0.194.1] - 2026-11-28

### Fixed

- Projects: `intake_state.py --projects` gives an open head whose check issue closed the holder `agent`, matching `status --item`, and docs/flow.md names both cases of closing (#1851)

## [0.194.0] - 2026-11-28

### Changed

- Gate: with `[agents] app_id` set, a tick's own GitHub reads (the hold check, the change check, the subjects' reads, and each tier and sweep of `watch_state.py`) run as the App with the tick's read token, in each read command's environment, so they draw on the App's rate limit, not the maintainer's; `gh api user` and the sessions never get it. A failed mint reads as the host and the tick's line ends `; reads as host: <why>`; `tick.json` and `shipmill gate --json` record `reads_as` (#1654)

### Added

- `metrics.py` measures whether GitHub credits the work a person decided: right after Agent share, Decided work credited (the decided pull requests merged in the window whose merge commit credits every decider spec 049 names) and Decided work written as the decider (those whose merge commit's author is a decider with an App's bot as co-author), each "no data" without a decided merge, with a per-login `people` list in `--json` only (#1834)
- `intake_state.py --plans --goals --json` prints a `goal-report` line per goal of the direction, in its order, with the goal's kind, its measure's status and value, the weeks met in a row, whether it stalled, and whether it ended, read from the one spec 027 report its plan triggers read; a report that can't be read exits 2 (spec 110) (#1838)

### Fixed

- `chains.py link --child` (and `shipmill link --child`) works again: a second `PARENT` constant had replaced the parent read's GraphQL query with a field list, so every sub-issue link failed with a GraphQL parse error (#1836)
- Status: `status --item` on a project head whose check issue is closed says the check ran and a gate session closes the head, not that the check waits to be run (#1845)

## [0.193.6] - 2026-11-27

### Fixed

- `shipmill status --item <n>` reads no plan, goal, or retro for an item that isn't a plan, a goal proposal, or an opportunity: `watch_state.py --item` runs `intake_state.py` with `--projects` alone, and starts its intake and triage reads before the default branch's fetch. On a repo with 120 open items a project head's answer took 17 to 19 seconds and about 22 GraphQL points instead of 405 seconds and 398 (#1831)

## [0.193.5] - 2026-11-27

### Fixed

- `intake_state.py --projects` reads a project head with more than 20 sub-issues, or a check issue with more than 10 parts, in full with a follow-up query on that issue, instead of failing the whole repo's read (#1827)
- `shipmill project add`, `focus`, and `hold`, and `opportunity accept`, create the label they add when the repository lacks it, before the relay, so a missing `project`, `focus`, `held`, or `planned` label no longer leaves a posted relay with its label step failed, and a rerun no longer posts a second relay; a label that can't be created exits 2 with nothing written, and `--dry-run` names it as its own step (#1828)

## [0.193.4] - 2026-11-27

### Fixed

- `intake_state.py --plans` reads spec 027's goal report (`retro.py gather --goals`): a goal the report reads stalled gets a `stalled` plan, waiting for room under `--wip` like `no-work`, a goal whose measure it reads met gets no `no-work` plan, and a report that can't be read exits 2 (#1764)

## [0.193.3] - 2026-11-27

### Fixed

- `shipmill status --item` no longer reads a started project's head as waiting on its own check issue: the check issue waits on the head's work, then the head on its due check, and `intake_state.py --projects` reads a head whose `Part of #<head>` pull requests merged as closing, so it stops counting against `[agents] projects` (spec 106, S-106-30)
- `shipmill status` gives every state the watch prints a deliberate place: the App's held drafts leave the "other" line for the drafts line, the `--item`-only rows are silent, and the rows it still shows under "other" (a plan due, a red default branch, a land window's queue, and the rest no other line says) are named on a list with why, which a test checks against `watch_state.py`'s rows (#1824)

## [0.193.2] - 2026-11-27

### Fixed

- `shipmill status` no longer lists the watch's report-only PLAN_FILED row under "other": an accepted plan waiting on its items with another parent stays silent in the summary, since it waits on its work rather than on you, and `shipmill status --item` still says what it waits on (#1787)

## [0.193.1] - 2026-11-27

### Fixed

- `shipmill status --item` and `shipmill queue` no longer show the maintainer as the holder of an accepted goal plan whose kept items all have another parent: the watch carries such a plan in a report-only PLAN_FILED row, `#N(another parent: #a, #b)`, that starts no session, and the plan reads as waiting on those open items, then on product intake once its work has closed (PLAN_DONE) (#1724)
- A started project's head is no longer held on its own check issue: a head with no parts is built like any issue, its pull requests saying `Part of #<head>`, and once its work is done it reads BLOCKED on its check; the check issue reads BLOCKED until then and VERIFY_DUE after, never NEW, and product intake reads no check issue as feedback (spec 106, S-106-29, #1802)

## [0.193.0] - 2026-11-27

### Added

- `shipmill project check <head> --title "<what will be true>" --check-file <path>` files a project's check issue (`Check: <title>` with its `## Check`, and `## Cleanup` from `--cleanup-file`) and links it as the head's sub-issue; it refuses a head that has an open check issue already (spec 108, #1811)
- `shipmill opportunity decline <n> --by <login> --reason "<why>"` records the maintainer's decline as a relay, then closes the opportunity as not planned, and `shipmill opportunity accept <n> G-<n>|new --by <login>` on an opportunity not yet `planned` adds `planned` after its relay (D-115); product intake reads a relayed decline's reason from its line, and the credit names the maintainer a relayed accept names (spec 108, #1812)
- Each lifecycle command (`shipmill project`, `opportunity`, `goal-plan answer`, `decision answer`) prints the item's state after the move's URL, as `shipmill status --item` reads it, and product intake, the needs-decision protocol, and the flow name spec 108's commands as the way a session makes each move (spec 108, #1813)

## [0.192.0] - 2026-11-27

### Fixed

- `retro.py dedupe` also searches the closed issues by each title's words, and a proposal whose title matches one closed as not planned reads `DECLINED` (a `declined` field in `--json`, exit 1) so the weekly retro no longer reopens a declined `Direction: G-n met` or `stalled` proposal; one closed as completed still reads NEW (#1765)
- An issue labelled `postponed` with no `Triage:` comment by an OWNER, MEMBER, or COLLABORATOR or the `--bot-login` reads NEW in `triage_state.py`, its note `postponed label without a triage comment`, so a session triages it instead of skipping it for good; `intake_state.py` reads the label the same way, and an issue postponed with a trusted triage comment reads POSTPONED or REVISIT as before (#1766)

### Changed

- `pr_gate.py` refuses an agent's pull request whose plan's `Serves:` names none of the goals the newest trusted `Triage:` verdict of an issue it closes or is `Part of` names (`Serves: quality bar` included), read from the issue threads it already reads; a verdict naming no goal accepts the plan as before. github-issue-resolve, triaging an issue itself, reads the direction's Goals and Non-goals and applies triage's rule (#1767)

### Added

- Commands that write the maintainer's answer a session heard, in the form its reader counts, as `shipmill gh` writes, and remove `needs-decision`: `shipmill decision answer <n> <option>|--own`, `shipmill goal-plan answer <n> accept|decline|hold|send-back`, `shipmill project continue|hold|stop <n>`, and `shipmill opportunity accept <n> G-<n>|new`, each with `--by <login>`; each refuses before writing any answer its reader wouldn't count (spec 107, #1783)
- `shipmill project add|focus|unfocus|resume <n> --by <login>` record the maintainer's move on a project as a relay, then move its label (`project`, `focus`, `held`), and `shipmill project hold` now labels the head `held` after its comment; each refuses a move the head's reader wouldn't count, and `resume` waits for a free slot under `[agents] projects` (spec 108, #1810)

## [0.191.0] - 2026-11-27

### Changed

- Setup and docs: `shipmill-setup` asks whether each goal ends on a check or is held at a threshold and writes it with `product goal` or `product held`, offering a registry measure only for a standing measure; `docs/direction.md`'s example has one goal and one standing measure; the new `docs/goals.md`, linked from the README and `docs/install.md`, walks one goal from written to met (#1788)

## [0.190.1] - 2026-11-27

### Fixed

- Product intake no longer lists a filed plan item, or an issue labelled `project`, as NEW_FEEDBACK until triage gives it a verdict: an issue whose body's first line is the plan-item marker, written by the `--bot-login` or an OWNER, MEMBER, or COLLABORATOR, is the maintainer's accepted work, and an outsider's copy of the marker changes nothing (#1774)

## [0.190.0] - 2026-11-27

### Added

- `shipmill status --item G-3` names a goal's state, who holds it, and what moves it, and `--item N` does so for a goal plan (`answer due <date>, overdue` past its date) and a project's head (a held one names what it waits for: `plan #P overdue`, `a free slot: K of N active`, or `held by the maintainer`); the watch runs product intake with `--goals` and `--projects` and lists GOAL_OVERDUE, PLAN_REPLACED, PROJECT_START_DUE, PROJECT_IDLE, PROJECT_STOP_DUE, GOAL_PROPOSAL_DUE, and NEEDS_GOAL on the PLANS row, so the gate starts a session for each, trusting an accepted opportunity by its opener (intake's lines for those states now carry `author` and `association`) and a replaced plan only for a trusted newer one; intake's `--json` first line names the product's overdue plans (`overdue`) while any is; `fleet.py queue` shows an overdue plan as an overdue `PLAN` row and an opportunity that names no goal as an `OPPORTUNITY` row; docs/flow.md gives the states, labels, and markers, and spec 106 is built (#1743)

## [0.189.0] - 2026-11-26

### Added

- An accepted opportunity names its goal (spec 106): with `--plans`, one accepted from this release on reads ACCEPTED_INTO the goal a trusted `accept G-<n>` reply or its one-goal `Serves:` line names, GOAL_PROPOSAL_DUE (an action) for `accept new goal` until the App's `goal-proposal` issue is its parent, then GOAL_PROPOSED, or NEEDS_GOAL for no goal still open; one accepted before keeps its path to the spec gate. A goal reads PLAN_DUE for a request or an accepted opportunity even with an open plan, the older open plan reads PLAN_REPLACED (an action) by the newer, and a replaced plan is no decline. A plan's `feature` item naming an accepted opportunity files no issue: the opportunity, labelled `project` and linked as the plan's sub-issue, is its head (#1742)

## [0.188.0] - 2026-11-26

### Changed

- `pr_gate.py` prints a `no checks: none ran on <sha7>` line under a PENDING PR whose head ran no checks at all, so a repository that runs no CI on pull requests no longer reads as CI still running; the verdict and its exit code are unchanged (#1776)

## [0.187.0] - 2026-11-26

### Added

- A goal plan's answer date (spec 106): a PLAN_OPEN plan's note ends `answer by <date>`, seven days after its newest revision or its re-check after a hold, or the date the newest trusted `answer by YYYY-MM-DD` reply sets (a reply that answers nothing), and `--json` gives it as `answer_by`; past that date in UTC the plan reads PLAN_OVERDUE, no action. The ship watch accepts PLAN_OVERDUE and still lists the plan as waiting on the maintainer (#1738)
- Projects start in turn (spec 106): `intake_state.py --projects` reads PROJECT_START_DUE, an action, for the product's held heads while the room under `[agents] projects` is above 0 (without the key, every held head), a filed plan item's first by its plan's accept time and Work order, then heads with no plan by when they were labelled; product-intake's skill gives its step, the check issue filed first. While a plan of any repo of the product reads PLAN_OVERDUE, no head starts and every `no-work` plan of the product reads PLAN_WAITS `plan <owner/repo>#P overdue`; a requested plan is still proposed (#1740)

## [0.186.0] - 2026-11-26

### Changed

- Spec 105 (a goal or a standing measure) is built and verified, and `docs/direction.md` lists `shipmill product goal` and `shipmill product held` beside `product measure` (#1691)

### Added

- A goal or a standing measure (spec 105): `shipmill product goal G-n --check <check> --by <horizon>` rewrites a goal in the working tree as `<outcome>. Check: <check>. By: <horizon>`, keeping its outcome, and `shipmill product held G-n --threshold <threshold> --source <source>` rewrites it as `Held: <statement>. Threshold: <threshold>. Source: <source>`, keeping its statement and its measure line; each prints the line, edits a Goals section moved to `docs/product/` where it lives, and exits 2 writing nothing for the other kind (naming `product edit`), a horizon that is neither a date nor a version, or, for `goal`, a goal with a measure line (naming `product measure G-n --clear`). `product add` and `product edit` now refuse a text that would leave the direction failing `product check`, such as a malformed goal, with exit 2 and the lines `product check` gives, writing nothing (#1730)
- A goal plan follows its goal's kind (spec 105): `plans.py check` reads each goal's kind from `docs/product.md` and wants `Check:` and `By:` in the Goal section for a goal, `Threshold:`, `Source:`, then `Measure:` for a standing measure, and `Measure:` alone for a goal in neither form, exiting 2 naming a missing line, a line of the other kind, or one given twice; `Follows:` comes after the last of them. `intake_state.py --plans` reads a goal's `kind` from `product show --json` and proposes no `no-work` plan for a measure, which is planned only on request (`requested in #N`) (#1731)
- Product intake holds a new outcome while `[agents] outcomes` has no room: `intake_state.py` reads a request with intake's held comment HELD, `held since <date>`, which never sets exit 1; once room comes back held requests read NEW_FEEDBACK first, oldest held first, and the maintainer's `propose` reply asks for one by name past the limit; the skill gains the HELD state, the hold in its workflow, a hard rule, the room in its report, and the held comment's template (spec 101) (#1733)
- A goal of kind goal ends met or dropped (spec 106): the direction records `. Met: <date>` or `. Dropped: <date>: <reason>` after its horizon, `product check` refuses either on a measure or a goal of no kind, a bad date, an empty reason, or both, `product show --json` gives every goal `state` and `ended`, and `shipmill product met G-n [--on DATE]` and `shipmill product drop G-n --reason TEXT` write the sentence. A met or dropped goal reads no plan trigger, and `specs.py check` refuses a draft or approved spec that serves one. A spec's new `stopped` status needs no Verification section, and `specs.py split` refuses it (#1736)
- Goal states (spec 106): `intake_state.py --goals` reads GOAL_PROPOSED (a trusted `goal-proposal` issue), then for each goal of kind goal GOAL_MET, GOAL_DROPPED, GOAL_PLANNED (an accepted plan open, or a project head of one of its plans), or GOAL_WRITTEN, with `state`, `holder`, and `by` in `--json`, and GOAL_OVERDUE, an action, for a written or planned goal past its date or with its release tagged, until the App's `goal-review` issue names that goal and horizon. product-intake's skill gives GOAL_OVERDUE's question (extend, rewrite, or drop, the edit a pull request only the maintainer merges) and PLAN_DONE's `Goal check:` line with the pull request proposing the goal met (#1737)
- Projects (spec 106): `intake_state.py --projects` reads each head issue labelled `project` (a trusted author's, or labelled by someone other than its opener) as PROJECT_HELD, PROJECT_ACTIVE, PROJECT_FOCUS, PROJECT_CLOSING (its note the check issue's unchecked `## Cleanup` lines), PROJECT_CLOSED, or PROJECT_STOPPED, from its `Check: ` sub-issue and its parts, with `state`, `holder`, `check`, and `parts` in `--json`. `[agents] projects = N` caps the product's projects active or in focus at once (1 to wip's ceiling, set in the home only, a component that sets it refused naming the home), counted across the product's repos through `shipmill gh --product`, one call per owner, and printed as `projects active: K of N (product <owner/home>)`. An accepted plan's filed `feature` and `fix` items are labelled `project` (#1739)
- Projects (spec 106): `intake_state.py --projects` reads PROJECT_IDLE, an action, for an active, in-focus, or closing head whose tree (its comments, check issue, parts, and the pull requests closing them) has had no update for 14 days and no needs-decision question by the `--bot-login` since, and PROJECT_STOP_DUE, an action, on a trusted `stop: <reason>` reply or a `stop` answering that question; a stopped project's row names the reason from its stop record. `triage_state.py` reads a held project's head and its open sub-issues as BLOCKED `project #<head> held`, so nothing is split or built for it. product-intake's skill gives the idle question, the stop's steps, and matches a new request against a stopped project as against a declined opportunity (#1741)

### Fixed

- `shipmill product measure` checks the direction it would leave, as `product add` and `product edit` do: a measure line under a goal of kind goal is refused with exit 2 and `product check`'s lines, writing nothing, instead of leaving `docs/product.md` failing `product check` (#1759)

## [0.185.0] - 2026-11-26

### Changed

- Spec 098 (the maintainer holds a goal plan until a condition they name) is marked built, its Verification naming the tests that check each criterion on the code (#1683)
- `shipmill status --item` follows a held goal plan: while held, its holder is `postponed`, waiting on the event `held until <condition>`; once the hold is met, product intake's re-check holds it; once re-checked, it waits on the maintainer's answer again. `shipmill status` adds no WAITS ON YOU reason for a held plan or one whose re-check is due. The watch's `--item` read gains a `PLAN_HELD` row naming each held plan's condition, which the full report doesn't list (spec 098) (#1734)

### Added

- The direction tells a goal from a standing measure (spec 105): `shipmill product check` reads each goal of `## Goals` as a goal, `<outcome>. Check: <check>. By: <YYYY-MM-DD or X.Y.Z>`, a measure, `Held: <statement>. Threshold: <threshold>. Source: <source>`, or neither, and refuses a malformed one, or a `  measure:` line under a goal, naming the file, the line, the goal, and the form it takes; `shipmill product show --json` gives every goal its `kind`, `outcome`, `check`, `by`, `past`, `held`, `threshold`, and `source`, and a component reads its product's goals the same way (#1726)
- product-intake's `intake_state.py` counts the product's outcomes in flight under `[agents] outcomes`: every open opportunity of the repo, or of the product's home and its listed repos (read through `shipmill gh --product`, one call per owner; a component reads the limit from its home's config), printed as `outcomes in flight: K of N` and as an `outcomes` key on `--json`'s first line; without the key its output is unchanged, and the watch accepts the new key and makes no FEEDBACK_DUE row for a held request (#1728)

## [0.184.0] - 2026-11-26

### Changed

- `fleet.py queue` times a goal plan re-checked after its hold was met from the later of its newest revision and the hold's `met_at`, so a plan held for a month doesn't come back as the oldest item; a held plan, and one whose re-check is due, stay off the queue. product-intake's skill and the plan's triage line give the `hold until <a date, #N, or release>` answer, and the ship-watch skill's Fleet section says a held plan is no `PLAN` row until its condition is met (spec 098) (#1732)

## [0.183.0] - 2026-11-26

### Changed

- Specs 098, 101, 105 and 106 name their build issues: #1729, #1732 and #1734 for holding a goal plan (#1683), #1727, #1728 and #1733 for limiting the outcomes that wait on the maintainer (#1510), #1726, #1730 and #1731 for telling a goal from a standing measure (#1691), and #1736 to #1743 for the states of a goal, a plan, and a project (#1688)
- `doctor`'s `claude auth` row names the token file's fingerprint (the name of its pause record), the date the file was written and its expiry a year later, and whether a pause record holds for it, naming a still-held record for the fingerprint the gate's last launch ran with, which the file no longer holds, as stale; it reads the records and writes none, and the row now FAILs once the token is past a year, with the same fix as its WARN at 330 days (#1725)

### Added

- `[agents] outcomes` in `.github/shipmill.toml`: the most outcomes (open opportunities) the product keeps in flight at once, from 1 up to `[agents] wip`'s ceiling; a bad value is refused naming the key, and a component (`[product] home`) that sets it is refused naming the home, where the product's limit is set (spec 101) (#1727)
- Product intake: the maintainer holds a goal plan with `hold until <YYYY-MM-DD | #N | owner/repo#N | release>`; `intake_state.py --plans` reads it PLAN_HELD, no action, and once the condition is met PLAN_HOLD_MET, an action the watch's PLANS row lists, until the App's `<!-- shipmill:plan-recheck -->` comment returns it to PLAN_OPEN `hold met: ...`; `--json` rows carry `hold` (`until`, `met_at`), and `--stable-tag-regex` sets which tags are a release (spec 098) (#1729)

## [0.182.0] - 2026-11-26

### Changed

- Spec 097 (a finished plan says whether the goal moved) is marked built, its Verification naming the tests that check each criterion on the code (#1682)
- A goal plan whose filed work has all closed now reads TRIAGED in `triage_state.py`, with the note `work closed; product intake reports the outcome`, instead of UNBLOCKED, so triage leaves it to product intake to close with its outcome rather than closing it with the parent's close comment (spec 097) (#1711)

### Added

- Decision D-114 records that an accepted goal plan's existing items of this repository become its sub-issues, so a plan of existing work waits on its items and closes like any plan, refining D-38 and spec 028 (#1706)
- `intake_state.py --plans` reads a partial accept of a goal plan (spec 096): `accept W-1, W-3` keeps the items named and `accept except W-2` drops them, directly or relayed (D-68); an accepted row's `--json` line has `kept` and `dropped`, the filing reader looks at the kept items alone and the note names `dropped: <ids>`, any other first line starting with the word `accept` reads PLAN_ANSWERED `unclear accept: <rule>` until the --bot-login's needs-decision question makes it PLAN_OPEN `unclear accept asked`, and a PLAN_DUE row's `dropped` lists the items the goal's earlier plans dropped (#1708)
- Product intake files only the items a partially accepted goal plan kept (`accept W-1, W-3` or `accept except W-2`), names the dropped ones in its filed line, asks once about an unclear accept, and never proposes a dropped item again unless the maintainer asks; the watch leaves a plan whose unclear accept was asked to its needs-decision question (#1709)
- `intake_state.py --plans` reads a finished goal plan (spec 097): an open accepted plan whose filed items and `existing` items of this repository have all closed reads PLAN_DONE, an action, its note naming each item, its issue, and how it closed, and a goal's newest plan closed as completed with no trusted `<!-- shipmill:plan-outcome -->` comment after its last close reads PLAN_DONE `closed without an outcome`, with no `no-work` row for its goal meanwhile; once the outcome is posted, the goal's PLAN_DUE and PLAN_WAITS notes end `; follows #P` and their `--json` rows carry `follows` and `missing`, the outcome's `Still missing:` items (#1710)
- A finished goal plan reports its outcome (spec 097): the watch lists PLAN_DONE in the PLANS row as an action, so `shipmill gate` starts product intake for it; product-intake's skill and plan.md give its step, checking the Order's end state against trusted text, closing an open plan as completed, and posting the `<!-- shipmill:plan-outcome -->` comment with its `Holds:` and `Still missing:` lists; the goal's next plan writes `Follows: #P` after `Measure:`, which `plans.py check` accepts once there and refuses anywhere else, and answers each missing line (#1712)

### Fixed

- An accepted goal plan whose items are all existing issues no longer stays on the maintainer's list: product intake links each existing item of the repository as a sub-issue of the plan (one with another parent is named instead) and posts the filed line, so the plan waits on its items and closes with its outcome once they close (#1706)
- `shipmill status --item`, `shipmill queue` and `status --summary` read a goal plan the maintainer accepted, with items still to file (`PLAN_ACCEPTED`), as product intake's: it waits on an agent to file its items, not on the maintainer's answer (#1707)

## [0.181.0] - 2026-11-26

### Changed

- Specs 096 and 097 name their build issues: #1708 and #1709 for accepting part of a plan (#1681), and #1710 to #1712 for a finished plan's outcome (#1682)

## [0.180.0] - 2026-11-26

### Changed

- Specs 099 and 102 name their build issues: #1698, #1699, #1700 for finding a spec's contradictions (#1146), and #1701 to #1704 for claiming an issue (#1511)

## [0.179.3] - 2026-11-26

### Fixed

- `shipmill status` now reads WAITS ON YOU for a goal plan waiting on the maintainer's answer: each plan `intake_state.py --plans` reads PLAN_OPEN, opened by the App or by an owner, member, or collaborator, is a reason naming its link with the fix `fleet.py queue` gives, "answer the goal plan", on a new goal plan line, so a repo whose only open work is such a plan no longer reads IDLE or WORKING. The watch reports these plans in a new report-only PLAN_OPEN row, never an action, an agent's row, or a tier's or the sweep's, so the gate starts no session for a plan only the maintainer answers; `intake_state.py --json`'s plan lines also name the opener's author association (#1680)

## [0.179.2] - 2026-11-26

### Fixed

- A shipmill command run while the host's directory service fails to resolve the account's uid now stops with one `shipmill:` line naming the uid and saying to retry, and exits 2, instead of a `KeyError` traceback; the private file's home still never falls back to `$HOME` (#1673)
- github-issue-triage's `triage_state.py` now links a pull request to an issue as covering part of it only by a "Part of #N" in its title outside code spans, or at the start of a line or a sentence of its body outside code spans and fences; a "Part of #N" quoted mid-sentence, in backticks, or in a fence no longer makes a merged pull request the issue's own work, so an issue with a `## Check` no longer reads VERIFY_DUE dated against a pull request that only mentions it (#1678)

## [0.179.1] - 2026-11-26

### Fixed

- Triage: an open issue with a `## Check` and no sub-issue reads by its check once its own pull request merged, as a parent does: VERIFY_DUE, CHECK_FAILED after a trusted check-failed comment, or WITH_PERSON after a trusted check-waiting one, when a merged pull request links it (a closer, or `Part of #N`, not reverted); it read UNBLOCKED, DONE_NOT_CLOSED, NEEDS_PR, TRIAGED, or NEW. Without such a pull request, its holds all closed, it still reads UNBLOCKED, work to build (a feature issue whose spec pull request merged is split first), and a `postponed` one reads POSTPONED (#1671)

## [0.179.0] - 2026-11-26

### Fixed

- `shipmill queue`, `status --item`, and `status --summary` no longer hold a user's request triaged as an opportunity as the maintainer's: one no open opportunity issue names yet is the agent's, waiting for product intake to group it, and one an open opportunity issue's Evidence section names waits on that opportunity (`waits_on`), so it counts once, through its opportunity; only issues labelled `opportunity` or `goal-plan` keep holder `maintainer` and `accept`, from triage_state.py's new `proposal` and `grouped` keys, read with no new query (S-094-6 and S-088-8 amended) (#1643)

### Changed

- The hand-off of a `role:maintainer` (or `human`) item names `claude "/shipmill:github-issue-resolve <owner>/<repo>#<n>"`, the command that opens an interactive session on it in the repo's checkout, since the gate hands such an item to no headless session to work it (#1651)

### Added

- App: the gate tick's read token, an installation token asking only reads over the gate's repo and its product's repos of the same owner, scope-checked and cached apart in `app-token-tick.json` with mode 0600; a dry run caches none (#1653)

## [0.178.0] - 2026-11-25

### Changed

- A gate session that ended `ok` although an outside cause stopped its tool calls no longer turns its subject idle (spec 095): the tick reads the session's failed tool results first and records `github_limit` (GitHub's rate limit), `disk` (`No space left on device`), or `error` (a network failure). The first two drop their hand and count no attempt; `github_limit` and `disk` pause every gate on the host through `$XDG_STATE_HOME/shipmill/host/<cause>.json` until `gh api rate_limit` shows room (else its reset, or an hour on) or the checkout's file system has 2 GiB free, shown as `GATE_PAUSED` in `shipmill status` and the watch; a tool a headless session was denied sends one notification per tool, its command's first line cut at 120 characters, recorded in the gate's `denied.json`, and changes neither the session's end nor the gate's launches (#1644)

## [0.177.0] - 2026-11-25

### Fixed

- `shipmill queue` and `status --summary` put a person's item assigned to the maintainer (spec 036's `maintainer` role: its listed users and teams, else the host's `gh` login) under `waits on you`, with why `assigned to you: ...`, instead of `waits on people` and `waits on nobody` (#1641)

### Added

- `shipmill link` and `shipmill unlink` record and remove a hold between issues and pull requests: on an issue GitHub's native relation and a strict `Depends on` line, on a pull request the line in its body (spec 041 amended). The gate doesn't hand a pull request whose `Depends on` names an open item, `queue` and `status --item` hold it by its target, and triage reads HOLD_UNLINKED for an agent comment that names a wait with no link (#1645)

## [0.176.0] - 2026-11-25

### Changed

- Spec 087 widens the headless sandbox per item: a narrow grant (`[agents.sandbox.grant]`, switched on by a `sandbox:<kind>` label a trusted person set, never the App) opens a domain, a path, local ports or a tunnel for one launch and is named on the tick; tunnels reach their port through `local_ports` (`allowLocalBinding`), since one `127.0.0.1:<port>` serves only a proxy-aware HTTP client (#1588); full access (ssh with a key, Docker) never runs headless and goes to its people as a `role:maintainer` item with the command that opens an interactive session (#1610)

### Fixed

- `shipmill status --item` and `status --summary` read an opportunity the maintainer accepted (labelled `planned`, named on the watch's SPEC_DUE row) as waiting on triage's spec gate, an agent's, no longer on the maintainer's accept (#1611)

### Added

- Each record of `shipmill queue --json` carries `blocks`, the open issues that wait on the item, in the shape `status --item --json` gives them (`ref`, `bucket`, `waits_on`), and `parent`, the open issue it is a sub-issue of as `owner/name#N` or `null`; `queue --fleet` adds the waiters of every repo it read, `status --item --json` carries `parent` too, `triage_state.py --json` gives an issue's open `parent`, and the schema stays 1 (#1639)

## [0.175.0] - 2026-11-25

### Added

- `.github/shipmill.toml` takes `[agents.sandbox]`, the hosts, paths, and tunnels a repo declares for spec 087's sandboxed headless sessions: `domains`, `read`, `write`, and `[[agents.sandbox.tunnels]]` are read and checked now, and a malformed key is dropped, so sessions run without it, with a `refused` row in `shipmill doctor`, a `refused:` note on the gate's tick line and in `tick.json` (its record gaining a `why`), and a stderr line from every command that loads the config; `shipmill decide classify --pr` reports a pull request that adds an entry under `[agents.sandbox]` as `security` at `ask`, whatever `[decisions] security` sets and whatever level `[decisions.earned]` would earn (D-110) (#1528)
- `shipmill gate --sandbox` runs each headless session in Claude Code's sandbox (spec 087), and `shipmill launchd --sandbox` writes the flag into the job: the launch's one inline `--settings` JSON gains `sandbox` and `permissions.deny`, so a session's commands and file tools can't read the host's keys and logins (`~/.ssh`, `~/.aws`, `~/.config/gh/hosts.yml`, other Apps' keys, other projects' transcripts, and the rest of the spec's list, less each `[agents.sandbox] read` entry), write only its checkout, the git common dir, the main working tree's `.claude/worktrees`, its own uv cache at `~/.cache/shipmill/<owner>-<repo>/uv` and each `[agents.sandbox] write` entry (never git's `config` or `hooks`, the gate's records, or a settings file), and reach only GitHub, PyPI, astral.sh, and each `[agents.sandbox] domains` entry read from origin's default branch; its env sets `UV_CACHE_DIR` and `GH_CONFIG_DIR`, the allowlist's `Edit` and `Write` are narrowed to the write scope, and a `--claude-arg` of `--settings` or `--add-dir` exits 2. Without `--sandbox` a launch is as before (#1531)

## [0.174.0] - 2026-11-25

### Changed

- `docs/design/agent-modes.md` records the Linux half of spec 087's sandbox probe, run on Claude Code 2.1.332 on Ubuntu 24.04, beside the macOS half, with where Linux differs: a refused path reads `No such file or directory` or `Read-only file system` instead of `Operation not permitted`, `gh api` ran, and git warns it can't read `.gitmodules` (#1524)
- `shipmill status --item --json` carries `"schema": 1`, a `holder` on each condition, and the same `holder`, `via`, `accept`, `why`, `clears`, and `waits_on` as `shipmill queue`'s record of the item; `status --summary` reads the open pull requests' checks in one read rather than one per pull request (spec 094) (#1620)

### Added

- `shipmill queue [--json] [--fleet]` says who holds each open issue and pull request of a gated repo, why, what clears it, what it waits on, and whether it is an opportunity or plan to accept, built from one read of the repo's facts by the same code as `status --item`; holders are finer than `status --summary`'s four lines (waits on people, waits elsewhere, postponed), the JSON carries `"schema": 1`, and `--fleet` reads every gate job on this host one repo at a time, stopping once GitHub's rate limit is reached (spec 094) (#1620)

### Fixed

- The triage skill drops the `postponed` label whenever a postponed issue is decided again as anything but a postpone, not only as implement, so one re-decided as opportunity or feature no longer reads POSTPONED in triage and stays out of product intake (#1630)
- `shipmill doctor` says when the checkout it reads is behind origin's default branch: a new `checkout` row, after the policy row and before the rows read from the working tree, WARNs with the branch or detached HEAD, how many commits it is behind `origin/<default>`, and the fix, since the workflows, `.github/shipmill.toml`, and `pyproject.toml` rows describe that older commit (#1632)

## [0.173.1] - 2026-11-25

### Fixed

- product-intake's `intake_state.py` no longer reads an issue labelled `postponed`, `human`, or `role:<name>` as NEW_FEEDBACK, whatever its comments say, matching how `triage_state.py` reads it (POSTPONED, or a person's item), so github-ship-watch's FEEDBACK_DUE stops launching intake on it (#1628)

## [0.173.0] - 2026-11-25

### Added

- `shipmill review record` ends the review it posts with a `## Landing` section: the landing level and one line per piece of evidence (`checks`, `size`, `record`, `kind`) that `decide classify --pr N` gives at the recorded head, by origin/HEAD's levels; the verdict's marker stays the body's first line, and when that classify fails, or reads the pull request at another head, `review record` exits 2 and posts nothing. The "Who decides" docs name the `area-record` zone, `[decisions.earned]`, the four pieces of evidence, and the three ceiling kinds (spec 083) (#1549)

### Changed

- `pr_gate.py` carries the maintainer's answer over a rebase that only brought main's changes: when every approved spec the pull request edits passes `specs.py same-approval` between the answered and the judged head, and the change between those heads is exactly main's change between their merge-bases, file by file on the lines `git diff` removes and adds, the answer covers the judged head and the gate prints `accepted: answer carried over from <sha7>: only main's changes since`, lifting every ask but an agent's `files:` lines (D-109); any other difference asks again (S-055-20, D-108) (#1587)
- The decisions log records D-107 to D-109 from the maintainer's answers: the private terms file names private repositories for the leak check, superseding D-102 (#1595); an answer on a pull request carries over a rebase that only brought main's changes (#1587); an answer given before an agent's pull request opened never widens its files (#1604)

### Fixed

- `shipmill gh` now refuses a write to a public repo that names a private repo listed under the new `repos` key of `~/.config/shipmill/private.toml` (`owner/name`, or `owner/*` for a whole owner, in any case), whatever any token reads: a gate session writes with the App's installation token, which reads another installation's private repo as a 404, so the `private-repo` detector caught nothing there; the token's read still adds what it can see, a malformed entry fails every write naming its place, never its text, and `shipmill doctor` warns while the file lists no repos (D-107, S-081-20) (#1595)
- `pr_gate.py` no longer lifts an agent's `files:` lines on the maintainer's answer on an issue given before the pull request opened; that answer still lifts the other asks, and only an answer whose question names the judged head, or a head with the same change, lifts a `files:` line (S-085-14, D-109) (#1604)
- `shipmill spec open` no longer commits a `--with` file, or the spec itself, over a change the default branch gained since the working tree was made: it exits 2 naming the file and asking to rebase first, before anything is written (#1623)

## [0.172.0] - 2026-11-25

### Added

- `shipmill decide classify --pr N` lowers `protected` or `security` to the bound the base's `[decisions.earned]` sets when every piece of evidence holds: the default branch requires a check that proves (a rules read that fails holds nothing), the pull request's added plus deleted lines are at most `max_lines`, it touches no raised area, and it changes no path of a ceiling kind (shipmill's controls, workflows and actions, infrastructure, dependency manifests and lockfiles); a lowered zone gains `"earned": {"from", "to"}` and its reason ends `(earned <to> from <from> by [decisions.earned])`, and the output gains a `landing` object with the level, `earned`, and the four evidence entries (`landing:` and one line each in text); a `never` path, a level below the zone's floor, and `--files` never earn, and the required checks are read only when the base has the table (spec 083) (#1548)
- Spec 087's sandbox probe records how a sandboxed command reaches one local port: `"127.0.0.1:<port>"` in `sandbox.network.allowedDomains` opens that port alone, only through the sandbox's proxy, and `allowLocalBinding` opens every local port (Claude Code 2.1.330, macOS) (#1588)

## [0.171.0] - 2026-11-25

### Added

- `shipmill status --summary [--json]` says in a few lines whether the gate works (its last tick, the session running now, the last result, the last landed pull request) and who holds the open work: you, the agent, needs attention (a session that ended in error, a paused credential, an idle hand), or nobody, each item counted once from the conditions `status --item` gives it (spec 091) (#1522)
- `fleet.py queue --order impact` lists what waits on the maintainer by how many open issues each item holds back, most first, then oldest first: one `chains.py impact` walk over every fleet repo gives each row its `holds`, printed on its line and in `--json` with the object's `order`; a walk that fails keeps the oldest-first order, prints `IMPACT_ERROR`, and exits 2. Without `--order` the queue is unchanged. github-ship-watch's Fleet section documents it, and github-issue-triage's Chains section documents `chains.py impact`, `stalled`, and `path` (spec 086) (#1533)
- `shipmill decide classify` reports the `area-record` zone for a changed path whose area a failed release raised, with the reason `<area> is raised: <tag> failed in <env> (#N), K of M clean releases since`, at the base's `[decisions] area-record` level; it reads the production record only when the base sets `area-record` above `act` or has `[decisions.earned]`, so a repo that sets neither makes no new GitHub read, and a record read that fails exits 2 naming what couldn't be read, so `pr_gate.py` fails closed; `decide record` names the issues or deployments read that failed (spec 083) (#1546)

### Fixed

- `pr_gate.py` reads a `Proposed plan:` written under its `<!-- shipmill:needs-decision -->` and zone lines, as `fix = "propose"` writes it, as the issue's allowed files: the leading `<!-- shipmill:... -->` lines are skipped, so an agent's pull request changing a file outside the plan's `Files:` line is held instead of reading READY (#1594)
- `shipmill gate` drops a hand whose session ended `limit` or `auth` on every tick, not only on the tick that records the end, so the hands 0.167.0 saved with their end after a capped run of usage limits no longer hold their pull requests until `retry_hours` (#1602)

## [0.170.0] - 2026-11-25

### Fixed

- `shipmill gh` no longer lets every write to a public repo through on a machine without `~/.config/shipmill/private.toml`: a write naming an `owner/name` repo the token at hand reads as private exits 2 (`private-repo`), with or without the file, and in a checkout with `[agents]` a write to a public repo exits 2 until the file exists, an empty one being enough; doctor's `terms` row names the `touch` step (D-102, S-081-18, S-081-19) (#1480)
- `pr_gate.py` stops with exit 2 when it can't read the permission of the maintainer a relayed veto names (no `[agents.roles]` maintainer listed), instead of dropping the veto and letting the pull request land; a 404 still reads as no maintainer, and an answer's failed read keeps its safe side (#1569)
- `pr_gate.py` no longer lets an issue's allowed files widen after an agent's pull request opened: a `Triage: **implement**` or `Proposed plan:` comment edited since holds the pull request with `files: the allowance on #N changed after this pull request opened` until the maintainer's answer lifts it (#1570)
- Spec 090's S-090-7 names S-085-13 (D-106) as the one read of a comment's `lastEditedAt`, the allowed-files hold in `pr_gate.py`, so the two specs agree and `main` is green again (#1597)

### Changed

- A person's item links each precondition of its step as a hold (`chains.py link <item> --blocked-by <precondition>`, filing the precondition first when it has no issue) and never states one in prose, so it is handed off only once every precondition holds (#1487)
- Spec 087 follows the macOS sandbox probe (D-105): a sandboxed session gets its own `GH_CONFIG_DIR` while `~/.config/gh/hosts.yml` stays denied, its uv cache moves outside the git dir, a `permissions.allow` entry widening Edit or Write fails the launch (S-087-13), and tunnels (S-087-10, #1589) wait for a probe of local ports (#1588) (#1524)
- The skills write and keep to an issue's allowed files: triage's Implement verdict carries a `- Files:` line with paths in backticks (a spec's build issue lists its spec file), a `Proposed plan:` writes its `Files:` paths in backticks, the implementer brief passes the allowed files and calls a file outside them a decision for you, github-issue-resolve's plan stays within them, landing asks a `files:` hold with the needs-decision question naming each file outside, and `pr_gate.py`'s docstring names the `files:` lines, their exit 5, and how the answer lifts them (#1527)

### Added

- The maintainer's accepting answer lifts `pr_gate.py`'s `files:` lines under spec 055's rules for the head it covers, so CI decides; a head whose own change differs since keeps them, a new verdict on the issue after the pull request opened doesn't widen them, and `shipmill gh pr merge` on a pull request they hold exits 2 before gh runs, now proven by tests (#1525)
- `chains.py impact`, `stalled`, and `path`, three read-only views of `show`'s one walk: `impact` prints the items open work waits on, most held first; `stalled` prints the heads of chains idle for `--days N` or more (7 by default) and exits 1 when it prints one; `path --repo R --milestone T` prints a milestone's open issues and every open item they wait on, `decision` and `maintainer` items first. `impact` and `stalled` take `--repo OWNER/NAME` to start from every open issue of a repo, paged past 100, and each view takes `--json`, `--trusted-only`, and `--bot-login` (spec 086) (#1529)
- The watch's full report gives each chain's head idle 7 days or more (an open issue that holds 1 or more and waits for neither `items` nor `cycle`) a report-only `CHAIN_STALLED` row, `holds K open issue(s), no event for D day(s), waits for <waiting_for>`, with `chains.py show` on it as its fix, from the walk it already makes; no `--tier` or `--sweep` read prints it, it changes no exit code, and `shipmill status` lists it on a `stalled chains` line without changing the verdict (spec 086) (#1530)
- `shipmill decide record [--json]` prints the production record of each area (a changed path's parent directory) that a failed release touched: an incident `shipmill operate` opened, by a bot or a trusted author, raises the areas of the failed tag's diff from its rollback's tag (or, for `to=-`, the newest earlier tag by version), and the area reads `RAISED` until `[decisions] clean_releases` later tags that reached `success` in the same environment, had no incident, and touched it clear it; a read that fails, a tag the checkout lacks, or a trusted incident whose hidden line doesn't read exits 2 and prints no area (spec 083) (#1545)
- `src/shipmill/earned.py` holds spec 083's earned landing level as a pure function: a path that puts `protected` or `security` in takes the zone's `[decisions.earned]` bound when the four pieces of evidence (a required check that proves, at most `max_lines` changed, no raised area, no path of a ceiling kind: `controls`, `infrastructure`, `dependencies`) hold, never for a path at `never` or below the zone's floor; `tests/landing/seeded.toml` holds 18 seeded cases the rule is scored on, and a miss fails CI naming `MISS L-n: expected <level>, got <level>`; nothing calls the rule yet (spec 083) (#1547)
- `shipmill gh issue comment <n> --status` and `pr comment <n> --status` write a session's progress into the item's one status comment, creating it once and editing it after, so a maintainer a question subscribed gets no email per step; `triage_state.py` reads no hold from a status comment, and the four skills post their progress this way (spec 090) (#1591)

## [0.169.0] - 2026-11-25

### Added

- Spec 087's sandbox probe, macOS half: `docs/design/probe-087/` starts a real `claude -p` with the spec's `sandbox` and `permissions` settings and a canary in `~/.ssh`, and `docs/design/agent-modes.md` records on Claude Code 2.1.330 what it refused, the refusal text the tick reads, and four departures from the spec that wait on a decision (`gh` and a denied `hosts.yml`, user `permissions.allow` widening Edit and Write, no local port, the uv cache under the git dir) (S-087-1) (#1524)

## [0.168.0] - 2026-11-25

### Fixed

- `pr_gate.py` no longer lands an agent's docs-only pull request that sets a spec's `status:` to `built` without a review: that line claims a feature finished, so the PR reads UNREVIEWED until a review of its head is recorded, read from the patches of the files API call the docs-only check already makes; every other docs-only change keeps its verdict (#1486)
- An `upstream` report with no link to an issue in another repo and no assignee no longer waits on nobody: without a coordinator, `triage_state.py` reads it `UPSTREAM_UNOWNED` (not an action), `fleet.py queue` lists it as an `UPSTREAM` row for the maintainer to report it where it belongs until it is linked or assigned, and `shipmill status --item` says so; the queue now passes the clone's `[product] home` to `triage_state.py` as `--home`, as the watch does, and in the home repo (its config has `[product] repos`) both pass the repo itself, whose coordinator routes its reports (#1487)
- The watch's `GATE_PAUSED` reads the gate's token file as the gate does: a `--claude-token` file that is missing, or a token file the gate refuses (not a regular file, another user's, readable by group or others, not a token), prints no row instead of the login's pause and its `claude auth login` fix; a `gate.json` that isn't a JSON object stops with exit 2, as the gate refuses it (#1583)

### Added

- The gate takes what holds the most first: `watch_state.py --tier 4` and `--tier 6` run one `chains.py show` over the repo's open issues and give each ISSUES row `"impact": [[number, held], ...]` (its issues other open issues wait on, most held first), the walk orders the rows of tiers 4 and 6 by their highest `held` after the expedite rows and before the kind's place, and a LAUNCH of such an item names its issue of highest `held` and its count in the decision's reason and the prompt; `impact` joins no fingerprint, a malformed one fails the read, and a failed walk adds its CHAIN_UNREADABLE row and leaves the tier in its old order (spec 086) (#1532)
- Gate: a headless session that ended on a usage limit (`limit`) or a refused credential (`auth`) pauses the credential it ran with, in `$XDG_STATE_HOME/shipmill/claude/<credential>.json` (`~/.local/state` without `XDG_STATE_HOME`), `<credential>` the first 16 hex digits of the token file content's SHA-256, or `login`, never the token. Every gate on the host reads its credential's pause before it launches and, while it holds, starts no session and reads `PAUSED`, naming the cause and when it ends; neither end counts toward `DEAD_STREAK`. A `limit` pause lifts at the log's newest `resetsAt`, or after `retry_hours` without one; an `auth` pause lifts once the token file's content changes, or, without a token file, once `claude auth status` reports a login, and sends one notification. `gate.json` records the credential each launch ran with (#1552)
- Gate: while a usage limit pauses the sessions' credential, each tick runs `claude -p "/usage"`, which calls no model, with that credential (the token file's token as `CLAUDE_CODE_OAUTH_TOKEN`, never the host login), and lifts the pause on the first tick whose output shows every window under 100% used; one showing a window full holds it. When the probe exits non-zero, doesn't answer in 60 s, or its output names no window, the pause lifts at the log's `resetsAt`, or after `retry_hours` without one (#1553)
- Gate: a subject a session left unchanged because it waits on another item is handed again once that item changes. The session names the item in a comment on the subject whose first line is `<!-- shipmill:waits-on owner/repo#N -->`, posted as the App; a walk that would mark the subject idle reads its newest such marker by the `--bot-login` and, when the named item's `updatedAt` is later than the hand, hands it again. A marker by anyone else counts for nothing. github-issue-triage's and github-pr-triage's hold comments now start with the marker (#1555)
- `shipmill status` and the watch name why the gate waits: `GATE_PAUSED <limit|auth> until <when>` while the credential its sessions use is paused, with the token's fix for `auth`, and `GATE_RETRY <item> after <time>: <n> error ends in a row` for each item in backoff; `shipmill status --item N` says the pause or the backoff for an item the gate would take up, instead of "the gate takes it up on a coming tick". Spec 089 is built (#1556)

### Changed

- Gate: an item whose headless session ended `error` is handed again 15 minutes after the death, then 1 hour after the next, then 4 hours after the third; the fourth `error` end in a row holds it for `retry_hours` and reads SESSION_DEAD, where three dead sessions in a row held it before. The run is kept on the item's hand in `handed.json` (`errors`, and `until` while it waits), so it survives another item's session in between, an `ok` end resets it, and a hand whose session ended `error` never turns idle (#1554)

## [0.167.0] - 2026-11-24

### Changed

- D-102 to D-104 record the maintainer's answers: a public write is checked for private repositories by name and an `[agents]` repo refuses public writes while the private terms file is missing (#1480), a relayed veto counts as the maintainer's own (#1482), and an agent never decides on its own on an item naming a CVE or GHSA id (#1483)
- Gate: a headless session is dead when its log's end is anything but `ok` (a usage limit, an authentication failure, or no result without an error), however long it ran, instead of when it ended within 60 s of its launch; a session a STALLED tick stopped is dead too. A hand whose session ended `limit`, `auth`, or `error` drops from `handed.json` on the tick that records the end, whichever session `gate.json` names by then, so its item is handed again, and only a hand whose session ended `ok` turns idle: hands already stuck idle behind sessions a usage limit stopped return to the queue on the first tick after the upgrade. A capped dead session's hands still hold its item for `retry_hours` until spec 089's backoff replaces that hold (#1551)

### Fixed

- A maintainer's veto relayed by a session through the App now stops a merge: the App's relay after an item's decided marker, in the relay grammar, naming the maintainer, whose answer line is `own: veto [<text>]` or starts with `veto`, reads as that maintainer's veto, so `triage_state.py` reads the item VETOED (naming the maintainer, read from the `--role maintainer` flag) and `pr_gate.py` holds the pull request until a veto-handled comment follows it; a relay naming anyone else, out of the grammar, or answering an option is no veto (#1482)

### Security

- `shipmill gh` refuses with exit 2 a comment holding the `shipmill:decided` marker on an issue or pull request whose body or comments name a CVE or GHSA id, or whose thread can't be read, and points to the needs-decision question instead, so a decision on a known vulnerability is asked whatever its zone's level (D-104, S-030-25) (#1483)

### Added

- `pr_gate.py` holds an agent's pull request that changes a file outside what its issues allow: the `Files:` lines of each named issue's newest `Triage: **implement**` or `Proposed plan:` comment by the `--bot-login` or a trusted person, written before the pull request opened, read with spec 061's grammar, the default branch's `[changelog] fragments` folder always allowed; such a pull request reads NEEDS_DECISION, exit 5, with `files: <path> is outside what #<n> allows` lines, and fails closed on a `Files:` line it can't read or a thread cut off at 100 comments (#1523)
- `chains.py show --json` says, on each row, how much open work waits on the item and what it waits for itself: `held` (every open issue that waits on it, directly or through others, across repos, each once, never itself), `held_direct`, `milestones` (the waiters' `owner/repo title`, sorted, each once), `waiting_for` (the first that applies of `decision`, `cycle`, `items`, `upstream`, `postponed`, `maintainer`, `person`, `pull request`, `no gate`, `agent`), and `idle_days` (whole days since the newer of the issue's `updatedAt` and its open closing pull request's); an untrusted, unreadable, or closed issue adds nothing to any count, and the table lines and exit codes are unchanged (spec 086) (#1526)
- `.github/shipmill.toml` takes an optional `[decisions.earned]` table (the lowest level a pull request may earn in `protected` and `security`, never below the zone's floor, and `max_lines`, 1 to 10000, default 200) and `[decisions] clean_releases` (1 to 20, default 3), and the zone table gains `area-record` after `protected`, defaulting to `act` with no floor; `shipmill decide levels` shows each zone's bound (`"earned"` in each JSON row, `null` without one), and a config without either key reads as before; nothing earns a level or reads an area's record yet (spec 083) (#1544)
- Gate: once a headless session is gone, each of its hands in `handed.json` records how it ended as `ended`, read from its stream-json log: `ok` (its last `result` has `is_error: false`), `limit` (an `api_error_status` of 429 or a rejected `rate_limit_event`), `auth` (an `api_error_status` of 401 or an authentication failure), or `error` (anything else, a session that ran past 60 s with no result included); a log whose events don't have the types Claude Code writes fails the tick instead of guessing, and a `handed.json` written before keeps loading; the watch reads the new field too. The end changes nothing yet: spec 089's later issues act on it (#1550)

## [0.166.0] - 2026-11-24

### Changed

- Specs 083 and 089 list their build issues, and D-101 records that a pull request in `protected` or `security` may earn a lower level within `[decisions.earned]` (#1305, #1512)

## [0.165.0] - 2026-11-24

### Changed

- Specs and tests describe their cases without naming private repos (#1480)

### Fixed

- Merge gate: a failed run of a lane's `dispatch` or `after_publish` workflow, dispatched on the default branch for a tag, no longer reads the branch red in `pr_gate.py` and `base_red.py`; every other failed run on the head still does (#1485)

## [0.164.1] - 2026-11-24

### Fixed

- The delivery hook's leak check no longer claims a leak when it refuses a `git push` of a branch the same Bash command creates, such as `git switch -c new && git commit -m x && git push -u origin new`: `shipmill leaks push` refuses a source ref that doesn't exist with an error naming it, and the hook, which reads the whole command before any part of it runs, says the ref doesn't exist yet and to run the commands before the push first; only a refusal with findings says to rewrite the unpushed commits, any other check that can't read the push says why, and the push stays refused with exit 2 either way (#1542)

## [0.164.0] - 2026-11-24

### Added

- A merge that completes an expedite outcome (the pull request that closed the last open sub-issue of an accepted opportunity whose `expedite` label a person added) makes the stable lane due at once with the reason `expedite #N complete`, or the rc lane when stable promotes, without waiting for `quiet_minutes` or a schedule window; every gate still applies, an outcome a release already shipped makes nothing due again, and a config without `[agents]` reads nothing new (spec 070) (#1253)

### Changed

- `shipmill decide classify --pr` puts a pull request that raises an `[autonomy]` stage's level (observe < propose < act, resolved as `shipmill autonomy` resolves it) in `decision-policy`, so it is `never` and the maintainer merges it by hand, whatever `security` is set to; a change that only lowers or keeps the levels stays `security` (D-99) (#1457)

### Fixed

- `move-major-tag.yml` no longer fails a release whose version PyPI's index lists a few minutes after the upload, with an error blaming `SHIPMILL_LAND_KEY`: before the App's token check it resolves the release's shipmill past uv's cache every 20 s for up to 10 minutes, and out of time fails naming PyPI's index, with nothing pushed; the token check's helper refreshes uv's cache too, and its error no longer names PyPI (#1470)
- `shipmill gh`: three posts the gate would discard exit 2 before anything reaches GitHub, each naming the fix: adding `needs-decision` to a pull request whose newest question doesn't name its current head on its `<!-- shipmill:head <sha> -->` line, a needs-decision question on a pull request without that line, and a relay out of the relay grammar (D-93), read by `pr_gate.py`'s and `retro.py`'s own readers, so the maintainer no longer answers a question twice (#1484)
- Triage: a hold that closed before an issue's newest triage comment no longer reads the issue UNBLOCKED on every pass; that comment decided it again, so it reads by its verdict and labels, while a sub-issue's close always counts (#1493)

## [0.163.2] - 2026-11-24

### Fixed

- github-pr-triage no longer leaves detached worktrees that `shipmill worktrees --prune` keeps forever: the second-look verifier checks out its own `review-<N>-verify` branch, with the PR's head branch as its upstream when it is in the repo, and a landing worktree, the stacked-branch recipe's included, holds a `land-<N>` branch, so the gate's prune removes them once their PRs land (#1513)

## [0.163.1] - 2026-11-23

### Fixed

- `test_proof.py` reads a plan's `Tests changed: none` (any case, alone or followed by prose such as `none; only new tests`) as naming no file instead of exiting 2; `none` on a line that also holds a backticked path, with or without its reason, still exits 2, and its message now says the line may be `none` (#1507)

## [0.163.0] - 2026-11-23

### Fixed

- A deploy proposal from `operate.yml` reaches the maintainer queue: given the App's private key as its new optional `SHIPMILL_OPERATE_KEY` secret, with `[agents] app_id` set, operate opens and updates the "Ready to promote" issue as the App, with a token limited to the repository and `issues: write`, instead of as `github-actions[bot]`, which the queue leaves out; without the secret nothing changes (#1371)
- An unknown key in `~/.config/shipmill/private.toml` is named by its line and the keys the file takes, never by its text: a table or key named after a private term no longer reaches a refused write's message, a refused push, or `shipmill doctor`'s `leaks` FAIL (spec 081, S-081-4 amended) (#1416)
- The setup checklist and github-ship-watch read the agent identity the owner recorded (D-98): with `[agents] identity = "host"` neither asks for an App any more, and `AGENTS_OK` names the host's login the gate's sessions write as; with `identity = "none"` and a gate prompt, setup reads a new `AGENTS_NO_WRITE` action and the watch's `GATE_NO_APP` says the same, since those sessions stop at their first write, so the agents row no longer contradicts the identity row (#1429)
- The merge gate holds a pull request as `BLOCKED`, naming the incident, while an open incident is on an environment's latest deploy; a revert or a hotfix still reads `READY`, and an incident from an earlier deploy holds nothing (#1481)
- `shipmill gh`: a comment whose first line relays a decision naming its person bare (`Decision by @<login>, relayed by <agent>`) exits 2 before anything reaches GitHub, its error showing the line with the login in a code span, so a relay no longer emails the person who already answered (D-61); readers still take both forms (#1491)
- Triage: a merged closing pull request no longer reads an issue DONE_NOT_CLOSED while one of its holds is still open; it reads BLOCKED, and a parent with a `## Check` reads VERIFY_DUE once its last child closes (#1492)

### Added

- `fleet.py overview` prints the fleet report's rows and the maintainer's queue in one pass: each repo is cloned once and the repos are read concurrently, at most `--jobs N` at once (default 4), in the fleet file's order (#1479)

## [0.162.2] - 2026-11-23

### Fixed

- `shipmill prune` and the gate no longer fail with `Fragment merged was defined, but not used` when a batch of merged pull requests holds only numbers: such a query now leaves out the fragment it does not use, so stale worktrees are cleaned up again

## [0.162.1] - 2026-11-22

### Fixed

- The gate's change check pages its open issues, pull requests, and incidents at 20 instead of 100, so each tick costs GitHub 1 rate-limit point instead of 6: GitHub charges a query by its worst-case requests, its nested labels, assignees, and links times their pages; `issue_updates` keeps its page of 100 (#1458)

## [0.162.0] - 2026-11-22

### Added

- Status: `shipmill status --item REF` prints the holder's step from the item's newest trusted hand-off (`step:`), every open issue that waits on it across repos with its bucket (`blocks:`), and the issues its open pull requests close (`closes:`), read beside the other reads so it is no slower; `--json` carries them as `step`, `blocks`, `blocks_error`, and `closes` (#1473)

## [0.161.2] - 2026-11-22

### Fixed

- `shipmill status --item REF` for an open issue or pull request takes about 13 to 14 s on shipmill/shipmill, from about 14 to 15 s: the App's bot login is read beside the item's own state, the item's own checks and review beside `watch_state.py` and `triage_state.py`, and `triage_state.py` and `watch_state.py` start as soon as the login is in hand; a closed or missing number still exits 2 at once, waiting on none of the other reads, and the output, stderr, and exit codes are unchanged (#1469)

## [0.161.1] - 2026-11-22

### Fixed

- `triage_state.py` takes about 12 s on shipmill/shipmill, from about 21 s, and `shipmill status --item REF` for an open issue or pull request about 14 to 17 s, from about 24 s: each answer's follow-up calls (an issue's older comments and cross-references, the postponed issues' tag compares, the decided pull requests) start on threads while the open issues are still paged, and the run reads every answer in its own order, so its output, stderr, and exit code are unchanged (#1469)

## [0.161.0] - 2026-11-22

### Added

- `watch_state.py --item N` prints only the full report's rows `shipmill status --item N` reads (HOLD, NEEDS_DECISION, PRS_OPEN, PRS_PARKED, and the agent and GATE_IDLE rows naming #N), exactly as the full report prints them, skipping the sections none of them can come from and reading the rest at once (#1469)

### Fixed

- `shipmill status --item REF` for an open issue or pull request takes about a third of the time it did (about 23 s, from about 62 s, on shipmill/shipmill): it passes `--item` to `watch_state.py`, so the chains, the deployments, the active runs, the work branches, the tags, and the other sections no row of the item comes from are no longer read; its output is unchanged (#1469)

## [0.160.1] - 2026-11-22

### Fixed

- `shipmill status --item REF` answers a closed or missing number at once from the item's own state, and for an open item reads only what its explanation uses: no launchd job, App check, gate CLI, prune or tick record, host sections, or agent-as-person search, with triage_state.py, the open pull requests, and the upgrades read beside watch_state.py; its output is unchanged (#1469)

## [0.160.0] - 2026-11-22

### Added

- Status: `shipmill status --item REF` says why one open issue or pull request is not closed, given by number or by its GitHub URL: the bucket the picture lists it on and every condition that keeps it open, each with who clears it (the maintainer, an agent, a person, or an event) and how; `--json` prints one object. A triaged issue on the `parked` line now shows what it was triaged as, such as `triaged: opportunity` (spec 088) (#1461)

### Fixed

- `land` on a lane with `after_publish` no longer exits 2 when GitHub answers 404 for the publish run it named on dispatch seconds before: it reads the run again every poll until the publish deadline, then fails naming the run GitHub never served, with the after_publish workflows left unstarted and the commands that start them; any other error reading the run still stops it at once (#1467)

## [0.159.0] - 2026-11-22

### Changed

- Product intake's `intake_state.py` reads its issues 70 to a page, its discussions, open pull requests, and comments 100 to a page, so a run on shipmill/shipmill costs GitHub 5 rate-limit points instead of 8, each query still 1: GitHub charges a query by its worst-case requests, one per connection times the nodes of the connections it sits in, so a smaller page only adds queries; every item, closed discussions and declined opportunities among them, is still read (#1459)
- `triage_state.py` reads open issues 20 a page instead of 100 on the first page and 50 on later ones, and the first query's closed decided issues 20 instead of 50, so its first query costs GitHub 2 rate-limit points instead of 8 and each later page 1 instead of 3: GitHub charges a query by its worst-case requests, an open issue's six nested connections times the page; every issue is still read, over more pages (#1459)

## [0.158.1] - 2026-11-21

### Fixed

- `setup_state.py`'s Identity row no longer stops setup with exit 2 when one sibling's config read fails with anything but 404 (a 5xx, a rate limit, SAML): it names that repo as `owner/name (unread: <reason>)` and the run goes on; the Product row, read with `[agents] app_id`, still exits 2 on such a failure (#1375)

## [0.158.0] - 2026-11-21

### Added

- A stable release by a lane with `close_milestone = true` closes the open milestone titled its version once tagged and published, first moving its open issues to the open milestone titled the lowest stable version above it; with open issues and no such milestone it writes nothing. A new `milestone` job in `land.yml`, after the land job, does it with `shipmill close-milestone`; it sets no permissions, so it runs with the caller's grant, and a lane without the key calls GitHub for nothing there. The Release run's summary says `milestone 1.5.0 closed; #12, #14 moved to 1.6.0`, and a milestone write that fails fails the `milestone` job after the release, naming the `shipmill gh api` command that does it (spec 068) (#1335)

### Security

- `shipmill gh` checks a write it can't place on a repo (a gh alias, an extension, an `--org`, `--owner` or `--user` form) as public, so a private checkout no longer lets a private term through to it (#1372)

## [0.157.1] - 2026-11-21

### Fixed

- `shipmill operate` comments a compare incident healthy again in an environment with probes and no `health`: once the environment's newest successful deployment runs a tag other than the one that answered differently, the incident reads healthy, where before it stayed open until a person closed it. A deployment still in progress ends nothing, and the incident's body says what ends it there (#1451)
- A compare incident in a repository whose environments declare probes but no `health` URL now holds the lanes in `[gates] blocker_lanes` as a health incident does, and `shipmill doctor` wants the operate caller, with `issues: write`, and a deploy workflow that starts it once an environment declares probes; a repository with neither reads as before (#1453)

## [0.157.0] - 2026-11-21

### Added

- `docs/release-lanes.md` documents comparing a deploy's answers: the `[[environments.<name>.probes]]` table and its limits, the deploy job's `environment: { name, url }` that GitHub Actions records as `environment_url`, the `Changes answers:` line, the three `shipmill compare:` statuses, and that an unexplained difference opens an incident at once and rolls back under `[autonomy] rollback`; `shipmill operate --dry-run` is tested to report the compare outcome it would write (`would mark`, `would open an incident`, the rollback) while writing nothing, and github-issue-resolve tells an implementer to add `Changes answers: <probe names>` to a pull request that alters an answer a declared probe covers (spec 084) (#1437)

## [0.156.0] - 2026-11-21

### Added

- A difference `shipmill operate`'s compare finds now counts: a `Changes answers: <probe>, <probe>` line in the body of a pull request merged between the two tags (named by its first-parent commit subject, read only when a difference holds) explains it with a `shipmill compare: differs from <tag> on <names>, explained by #N` success status; an unexplained one opens the environment's incident at once (`Incident: <env> answers differently on <tag> than <previous tag>`, naming each probe, its path without the query, both HTTP statuses, and at most ten differing JSON pointers, never a value), rolls back under `[autonomy] rollback` as a failed health check does, and writes a `failure` compare status that keeps the deployment from promotion and from being a rollback's target, while leaving the health count and the bake as they were; the incident reads healthy again only once another tag passes (spec 084) (#1436)

## [0.155.0] - 2026-11-21

### Added

- An environment in `[environments]` may declare up to 20 `[[environments.<name>.probes]]` (`name`, `path`, `ignore` JSON pointers); after a deploy passes its health check, `shipmill operate` sends each probe as a plain GET twice to the previous release's address and once to the new one's (each the newest `environment_url` its deployment statuses carry), compares the answers with the ignored pointers and the previous release's own noise removed, sends a difference once more, and writes one `shipmill compare: same answers as <tag> on <n> probes` success status when every counted probe reads the same; an environment without probes makes no request beyond its health check (spec 084) (#1435)

## [0.154.1] - 2026-11-20

### Fixed

- `shipmill gate`: a `needs-decision` question a session asked on a pull request and the maintainer answered while that session still ran is handed on the first tick after the session ends, instead of waiting out `retry_hours`; the tick drops the ended session's hand of each pull request the change check reads labelled `needs-decision` and updated since the hand, and leaves every other hand as it was, so a labelled pull request the session left untouched still waits (#1447)

## [0.154.0] - 2026-11-20

### Added

- A session handed the watch's BASE_RED row under `[autonomy] revert` propose or act follows four steps in github-pr-triage's `ci-failures.md`: re-run the failed run once, re-run the unjudged candidates' cancelled runs, `shipmill revert open` for a culprit or at most three revertable candidates, and otherwise ask on one `<!-- shipmill:base-red <branch> -->` issue per branch, closed once the branch reads green; under observe it only reports (spec 079) (#1296)

## [0.153.0] - 2026-11-20

### Added

- The watch reports a red default branch: a `BASE_RED <branch>@<sha7>` row, first in tier 2, for every reading of `base_red.py` but GREEN, and `green again, close #Q` while its question is open, each with a fix and an agent's row only under `[autonomy] revert` propose or act; the gate's change check reads the default head's check rollup in its one query, so a check failing on an unchanged head makes the tick walk (spec 079) (#1292)
- `shipmill revert open <PR>... --run <URL>` backs out the merges that turned the default branch red (spec 079): it checks first and writes nothing when `[autonomy] revert` is `observe`, the App isn't available, `--run` names no failed check of the default head, a pull request isn't the App's untagged merge, or an open pull request already repairs the run; then, as the App, it pushes `revert/<N>-<sha7>` with one revert per pull request, newest first, opens its pull request labelled `revert` with `Reverts #N`, `Repairs:`, and a plan, and reopens each issue a reverted pull request closed with one `<!-- shipmill:reverted #N by #R -->` comment (#1294)

## [0.152.0] - 2026-11-20

### Added

- An expedite outcome is taken first (spec 070): with `[agents]`, `watch_state.py --tier 3` and `--tier 6` mark as expedite the rows naming an accepted opportunity whose `expedite` label a person added, one of its sub-issues, or a pull request closing one, and the gate's walk takes them before every standard row of the tier; `triage_state.py --wip N` lists those issues first among the ready ones and counts them in progress like any other (#1250)
- Merge gate: `skills/github-pr-triage/scripts/base_red.py` reads a red default branch from GitHub and the merges that may have turned it red: GREEN, RERUN_DUE with each first-attempt run to re-run, CULPRIT or CANDIDATES from each failed check's last green and first red on the first-parent history (each candidate's pull request and whether it is revertable: merged by the `--bot-login` and in no tag), or NO_GREEN, then the open repair pull requests and the question issue; a check rerunning after a failure reads PENDING, never GREEN, as `pr_gate.py` reads it (#1288)

## [0.151.0] - 2026-11-19

### Changed

- Docs: spec 082 (whom agents write to GitHub as is chosen once per repo, at setup) is built, each criterion verified on the default branch (#1235)

## [0.150.0] - 2026-11-19

### Added

- `fleet.py queue` lists an open spec pull request that nothing lands by itself as a `SPEC_TO_MERGE` row, read with `pr_gate.py`'s readers: no question waiting, no trusted answer taking every recommendation, and no App decided comment at `accepted-spec`, or one that edits the product's direction; github-ship-watch's Fleet section documents the queue, its rows, and a `/schedule` routine for it; spec 069 is built (#1246)
- In a component (`[product] home`), triage, product intake, and the PR reviewer treat a non-goal of the product as the component's own: a request that hits one is **won't fix** citing `<owner/home> N-n`, an opportunity says `hits <owner/home> N-n` on its `Serves` line and is never proposed on demand, and a change that hits one is a review finding; while `shipmill product show` can't read the home's direction, none of them gives a verdict, opportunity, or finding on new behaviour (#1256)
- A PR reviewer's REFUSE gets a second look before it is recorded or handed back: the reviewer lists each unfixed finding as `F-n`, `blocking` or nit; a fresh agent, given the blocking findings and not the verdict, marks each `confirmed` with a failure scenario, `rejected` with the code that handles it, or `minor`; the PR is refused only on a confirmed finding, the record carries a "Second look" part and `--findings` counts, and the weekly retro passes `--reviews` (#1279)
- `shipmill doctor` prints one `identity` row in every repo: with `[agents] app_id`, a PASS naming the App's id, `<slug>[bot]`, and the repo when the token minted for the repo reads it, a FAIL naming the installation page and `shipmill app-install <owner/repo>` when it can't, and a WARN when the key isn't on this host; without it, a PASS for `identity = "host"` or `"none"`, a WARN naming the three choices and the setup line when nothing is recorded in an `[agents]` section, and a PASS without one. Doctor writes nothing (#1281)
- The weekly retro proposes a review finding that recurs across two or more pull requests once, as a rule or check in the strongest place the repo's CI can hold it, shown failing in a throwaway worktree and checked with `retro.py proposal`, filed as the App with the `rule-proposal` and `needs-decision` labels (new `skills/github-ship-watch/references/rule-proposal.md`); triage takes up the answer as a person's item or a decline, shipmill writes none of the rule, and `setup_state.py --fix` creates the `rule-proposal` label for a repo with `[agents]` (S-077-10 to S-077-14) (#1284)
- The watch's full report, for a config with `[trends]`, runs `trends.py` and adds a DRIFT row for each series at the `report` tier, with its diagnosis and the `trends.py` command as its fix; the row is reported and never acted on: it leaves the exit code as it was, no `--tier` or `--sweep` read prints it or runs `trends.py`, and `--no-trends` leaves the read out. `fleet.py report` lists it among a repo's report-only rows, and github-ship-watch's skill documents the four agent quality measures and a new Trends section (S-078-16 to S-078-18) (#1295)
- `shipmill doctor` prints the `merge-checks` lines as a row in a repo with `[agents]`, judged at the configured `[autonomy] land`: the status checks a merge to the default branch requires and what each one's jobs prove, a WARN under `act` when none proves anything, which never changes doctor's exit code; shipmill-setup's Autonomy step shows `merge-checks --land act` beside the `land` choice and its warning beside every option that sets `land = "act"` (spec 080) (#1299)
- Leak check: `shipmill leaks check [--repo DIR] [--to owner/name] [--field NAME] [FILE]` runs the detectors over a file or stdin and exits 2 with the findings, 0 with any warnings otherwise; `shipmill spec open` and `shipmill review record` check their `--body-file` before their first write, and `spec open` checks the commit it pushes, which no hook sees (#1318)

### Fixed

- `fleet.py report` and `queue` read a `PRS_OPEN` row that carries its pull requests' heads instead of refusing it as not a row (#1246)

### Changed

- shipmill-setup asks "Whom do agents write to GitHub as in this repo?" once, only while the Identity row reads `IDENTITY_UNCHOSEN`: the App (recommended, the row's App or `shipmill app-create`, written as `app_id` only after `shipmill app-install <owner/repo> --app-id <id> --check` exits 0), the owner's login with its warning, or nobody, and installs no gate for `host` or `none`. The "Write as the App" rule of the six skills now runs every write as `shipmill gh` and `shipmill app-token --check` before the first write in every repo, whatever the config sets; on the owner's choice (`identity = "none"`) a skill stops, says so, and hands over each write's text with its target, never passing `--as-host`; no instruction file's prose decides the identity. `docs/install.md` documents the three values, the setup question, that `identity = "none"` refuses `--as-host` too, and what an App on All repositories reaches and grants (#1282)

## [0.149.2] - 2026-11-19

### Fixed

- A component whose product home can't be read no longer stops the weekly retro or product intake's plans: `retro.py --goals` and `intake_state.py --plans` read the repo's own goals with `shipmill product show --local`, as they only ever used those, and every failure of `product show` still exits 2 (#1417)

## [0.149.1] - 2026-11-19

### Fixed

- In a headless gate session the delivery hook's uv-run rule also refuses a `test_proof.py` call whose command after `--` runs a program the headless allowlist doesn't (`gh`, `git`, `uv`, `uvx`, as written), so `-- sh -c ls`, `-- env X=1 uv run pytest`, and `-- npm test` no longer start a program past the allowlist; `-- uv run pytest tests/test_a.py` and `-- git status` still pass, and an interactive session is unchanged (S-076-11) (#1406)
- A `~/.config/shipmill/private.toml` that isn't valid TOML no longer prints a private term: the error every refused write, push, and `shipmill doctor`'s `leaks` FAIL show names the file's line and column instead of the parser's message, which quoted the file's keys, and a file that isn't UTF-8 names only the byte offset (#1407)
- The watch checks a component's direction with `shipmill product check --local`, its own `docs/product.md` only, so a product home it can't read no longer stops the whole watch (#1408)
- `fleet.py queue` passes each clone's roles, as `shipmill roles --flags` prints them, to `triage_state.py` and `intake_state.py --plans`, so a goal plan the maintainer answered through a relayed decision (D-68) leaves the queue; a failed roles read is that repo's REPO_ERROR line (#1409)
- github-pr-triage's reviewer brief rebases a pull request onto its own base branch (`{base}`, its `baseRefName`) and runs `test_proof.py` with `--base origin/{base}`, so a pull request stacked on another is read from its own commits and its base pull request's first commit is no longer taken for its test commit; an unstacked pull request's base is the default branch, as before (#1410)

## [0.149.0] - 2026-11-19

### Added

- `fleet.py queue` lists a person's item handed to the reader (`--login`, else `gh api user`'s login) as a `YOUR_ITEM` row from `triage_state.py`, and an opportunity waiting for accept or decline, an open goal plan, and an opportunity declined with no reason as `OPPORTUNITY`, `PLAN`, and `NO_REASON` rows from `intake_state.py` (with `--plans` when the repo has `docs/product.md`), each with how long it has waited; the kind column is one character wider to fit `OPPORTUNITY` (#1245)
- In a component (`[product] home`), `shipmill product show` adds the product's goals and non-goals from the home's `docs/product.md` on its default branch, under `## Product goals (<owner/home>)` and `## Product non-goals (<owner/home>)` and as a `product` key in `--json`, and `shipmill product check` refuses a serves line naming a goal the home's Goals don't list; both read the home through spec 065's read token and exit 2 naming the home and the fix when they can't, `--local` reads only the checkout as before, the delivery hooks run `product check --local`, and shipmill-setup asks which product goal each component goal serves (spec 071) (#1251)
- `shipmill review history <N>` lists settled decisions and incidents too: the needs-decision questions answered by a trusted person (the answer cut at 600 characters) and the decided comments, with whether a veto followed, on the pull requests that touched a touched file, and the issues labelled `[operate] incident_label` and the postmortems under `docs/postmortems/` changed in the window that name a touched file or its directory (#1254)
- The PR reviewer's brief carries the touched area's history from `shipmill review history <N>`: for each `H-n` the reviewer says `contradicts`, `consistent`, or `unrelated`, reports a `contradicts` the PR doesn't explain as a finding citing it, and adds a History part to its final report; a pack with nothing in it drops all three (#1257)
- github-ship-watch runs `intake_state.py --json` once per repo, with `--plans` only when the checkout has `docs/product.md`, and reports two new rows (spec 074): SPEC_DUE names every accepted opportunity for triage's spec gate, and FEEDBACK_DUE names the requests triage handed to product intake at least 24 hours ago, for one intake pass. Both are in the gate's tier 7 and its sweep, so `shipmill gate` starts those sessions; FEEDBACK_DUE is report-only under `[autonomy] intake = "observe"`, an outsider's request or opportunity goes to UNTRUSTED under `--trusted-only`, and `shipmill status` lists both rows with their fix (#1258)
- `retro.py gather --reviews` counts the `--bot` logins' review records of the window, read from GitHub alone: the refusals `verified` by a second look (a findings line right after the marker) or `unverified` (with their pull requests), the merges with a findings line as `overturned`, the confirmed, rejected, and minor totals, and `first_reviewer_wrong`, the percent rejected, rounded down, or `no data`; `--json` holds them under `reviews` (#1275)
- `retro.py proposal <body-file> --repo <owner/repo>` checks a rule proposal's body before the retro files it: exit 2 naming the first fault of its format (the marker, the Rule, Raised in, and Place sections, and for a check place the check, its failing run, and the default branch; for prose, Why prose), exit 1 with `DUPLICATE #N (<state>)` when the rule was proposed before in any state, declined included, or `FULL: K proposals wait on an answer` when `--max-open` (3) proposals wait on the maintainer, exit 0 printing the title (#1280)
- In a headless gate session the delivery hook reads the command after a `test_proof.py` call's `--` (run directly, through `python`, or through `uv run`) as a call of its own and refuses the whole call when the uv-run rule (D-82) would refuse that command, so `test_proof.py fix ... -- uv run sh` is refused and `-- uv run pytest tests/test_a.py` passes; an interactive session is unchanged (S-076-11) (#1285)
- A pull request's `## Plan` may say `Kind: fix` or `Kind: refactor` and name the existing test files it had to edit on a `Tests changed:` line; github-issue-resolve commits a `Kind: fix` change's test first and alone and leaves existing test files alone in a `Kind: refactor` change, and github-pr-triage's reviewer runs `test_proof.py <kind>` on a plan with a `Kind:` line, reporting `UNPROVEN` and a `NO_TEST` fix as findings, `BASELINE_RED` as the base's failure, and a "Test proof" line in its report; `pr_gate.py` reads neither line (spec 076) (#1286)
- A goal can be measured by the agent quality measures: `first_pass_merge_rate` and `plan_match` with a `%` target, `review_time_median` and `review_time_p90` with an `h` or `d` target; `shipmill product check` refuses each in another unit, the weekly retro reads them from `metrics.py`, and shipmill-setup offers them (#1291)
- A drift report for CI and review (spec 078): the github-ship-watch skill's new `trends.py <owner/repo> --repo-dir <dir> [--until TIME] [--json]` compares the newest bucket of each series in a new `[trends]` section of `.github/shipmill.toml` (`ci_pass_rate`, `flaky_reruns`, `review_time`, `lead_time`) with the buckets before it, and reads `no data`, `ok`, `log`, or `report` by its distance from their mean in sample standard deviations, naming the workflows or pull requests behind a drift; the config reads `[trends]` strictly and `shipmill doctor` prints one line for it. Off without the section (#1293)
- `shipmill merge-checks [--land observe|propose|act] [--json]` prints the status checks a merge to the default branch waits for, from its rulesets (by name) and classic protection, each matched to the pull-request workflow jobs that report it and with what their commands prove (tests, type check, lint, import boundaries, or only a build); under `land = "act"` its last line warns when no check is required or none that is required proves anything, naming the unrequired jobs that would, and a rules or protection read that fails is a warning at every level; a step under `continue-on-error` or in a shell other than bash or sh proves nothing (spec 080) (#1298)
- `shipmill gh`'s leak check also runs the outgoing text through `gitleaks stdin` when gitleaks 8.19 or newer is on PATH, with its default rules alone, in an empty folder of its own and with `--ignore-gitleaks-allow`, so a `gitleaks:allow` comment, the checked repo's `.gitleaks.toml`, or a `GITLEAKS_CONFIG` variable passes nothing, and refuses each of its findings as `secret-format`; without it the built-in formats alone decide. A string of 32 or more characters that looks random (a letter and a digit, not hex only, 4.0 bits per character or more) outside a lock file prints a `shipmill leaks: warning:` line, at most 5 and then `and N more`, and the write goes on (#1316)
- `shipmill leaks push --repo <dir> [--all|--branches|--tags|--mirror] [<remote> [<refspec>...]]` exits 2 naming each finding in what a `git push` would send: each commit reachable from the pushed refs and from no remote-tracking ref of the remote, read by itself against its first parent (its message, the paths it adds, changes, or renames to, and its added lines, binary files left out), and the destination ref names; a private term counts only when the remote's repo is public, and a secret's value or a known format is still refused when a later unpushed commit removes its line. The plugin's delivery hook gains the `leaks` rule: a `git push` in a repo with `[agents]` that the other rules allow runs the pinned `uvx shipmill==<version> leaks push` with the push's remote, refspecs, and flags, and is refused with its findings when it exits 2, and also when it can't run or doesn't finish in 45 seconds; no other command starts it, and the Bash PreToolUse hook's timeout rises from 10 to 60 seconds (#1317)
- `shipmill doctor` prints a `leaks` block in a repo with `[agents]`: `terms` with how many private terms `~/.config/shipmill/private.toml` lists (never a term), or off, a WARN when the repo is public; `secrets` with each secret file and how many values it gave (never a name or a value); `scanner` with gitleaks' version or its absence; and a FAIL naming the fix for a private file that doesn't load. `docs/leaks.md`, linked from `docs/install.md`, documents the private file, the four detectors, and both refusals (spec 081) (#1319)
- `shipmill doctor` prints a `merge` row in a repo with `[agents]`, naming the method a pull request lands with and where it comes from (`default` or `[agents] merge`), and warns naming the repo setting when GitHub doesn't allow that method, when merge commits are off under `"squash"`, or when the settings can't be read; its `hooks` block gains a `merge-method` line and its `rebase-merge` line names D-96. github-pr-triage's landing rules, `docs/flow.md`, and `docs/release-lanes.md` name `[agents] merge` and D-96, and a method the repo doesn't allow is reported, never swapped for the other (spec 072) (#1345)

### Changed

- `pr_gate.py` says which refusal it reads: a refuse record whose line right after its marker is `<!-- shipmill:findings confirmed=N rejected=N minor=N -->` reads `unreviewed: ... refuses it on N confirmed finding(s)`, and one without that line, or with one it can't read, reads `refuses it on findings no second reviewer checked`; both stay UNREVIEWED with exit 9, and a merge record reads READY with or without the line (#1274)
- `shipmill gh`, `shipmill spec open`, and `shipmill app-token --check` read `[agents] identity = "none"`: a write exits 2 saying the repo's owner chose that agents don't write to GitHub here and to hand the text to a person, `--as-host` included, while a read still runs as the host's `gh` login; a write in a repo that chose no identity names the three choices (`app_id` from `shipmill app-create`, `identity = "host"`, `identity = "none"`) and `/shipmill:shipmill-setup <owner/name>`; and `app-token --check` without `app_id` exits 0 for `identity = "host"` (spec 082) (#1278)

## [0.148.2] - 2026-11-19

### Security

- `intake_state.py` reads a `Triage:` comment only from an OWNER, MEMBER, or COLLABORATOR or the `--bot-login` in its other readers too, so anyone else's `Triage: **feature**` no longer makes an accepted opportunity read HANDED_OFF, their `Triage: ... Serves: G-n` no longer marks a goal served and holds back its PLAN_DUE, and a decline reason skips only a trusted triage comment (#1384)

## [0.148.1] - 2026-11-19

### Fixed

- Delivery hooks: a `gh api graphql` `mergePullRequest` or `enablePullRequestAutoMerge` mutation is held to the merge method too, its `mergeMethod` read from the query, a `-f`/`-F` variable, an `-F @file`, or an `--input` body: `REBASE` is refused always, `SQUASH` under `[agents] merge = "merge"`, and a mutation or query the hook can't read, such as one on stdin, is refused (#1373)
- `retro.py findings` reads the reviews, review threads, and conversation of up to 50 closed pull requests per GraphQL query instead of two or three REST reads per pull request, paging on alone only a connection longer than its page, so a 28-day window over hundreds of pull requests takes a handful of queries, not hours; the findings it lists are unchanged (#1376)
- `watch_state.py --sweep` and `--tier 5` or `--tier 7` no longer read the accepted opportunities' classes of service, whose rows none of them prints; the full report and `--no-host` still read them once (#1377)

### Security

- `intake_state.py` counts a `Triage:` comment only from an OWNER, MEMBER, or COLLABORATOR or the `--bot-login`, which it now takes without `--plans` too, so anyone else's `Triage: **postponed**` no longer hides a request from intake and their `Triage: **opportunity**` no longer marks one `handed` (#1374)

## [0.148.0] - 2026-11-19

### Added

- github-ship-watch's `fleet.py queue --fleet <file>` lists what waits on the maintainer across the fleet in one list, oldest first: unanswered `needs-decision` questions (`QUESTION`), pull requests labelled `shipmill-ready` to merge (`TO_MERGE`), and "Ready to promote" proposals (`PROMOTION`), each with its repo, `#N`, what is asked, and how long it has waited, with the watch's trust (`--bot-login`), `--json`, a REPO_ERROR line for a repo it can't read, and exit 0 when empty, 1 with a row, 2 on a failed read; it reads only (spec 069) (#1244)
- An accepted opportunity has a class of service, read from the `expedite` or `fixed-date` label a person added to it (one the App added counts as none), and with `[agents]` `watch_state.py` reports `CLASS_CONFLICT` for one labelled both, `FIXED_DATE_AT_RISK` for a fixed date due in 2 days or less with work open, and `FIXED_DATE_NO_DATE` for one whose milestone has no due date; `shipmill status` lists them as waiting on you, and the gate starts no session for them (#1247)
- A component's goal names the product goals it serves on a `  serves: G-n[, G-n ...]` line under its item or measure line: `shipmill product check` refuses a misplaced or malformed one, and any in a repo whose config sets no `[product] home`; `product show --json` gives each goal a `serves` list; `shipmill product serves G-n <ids>` writes it and `--clear` removes it; `product check` and `product show` take `--local`; and the skill scripts read a direction holding the line as before (spec 071) (#1248)
- `shipmill review history <N>` prints the history of the files a pull request touches: reverts on the default branch within `--days` (commits that revert a commit, and merged pull requests with a `Reverts #M` line) and the other open pull requests sharing a file, each with an id `H-n`, at most `--limit` per kind, `--before <sha>` to read it as it stood at a commit, `--json`, and an untrusted author's text left out (#1249)
- With `[agents]`, shipmill-setup's `setup_state.py` wants the `expedite` and `fixed-date` labels, the classes of service the maintainer adds to an accepted opportunity, so `LABELS_MISSING` names them until they exist and `--fix` creates them; product intake's opportunity comment names them beside `planned`, and the spec gate files build issues with no class label (#1255)
- `shipmill review record --findings confirmed=N,rejected=N,minor=N` writes the second look's finding counts on the line after the verdict's marker, and refuses a refusal with nothing confirmed or a merge with a confirmed finding; without the flag the record is as before (#1272)
- `[agents] identity` takes a third value, `"none"`: agents don't write to GitHub in this repo, refused beside `app_id` as `"host"` is; shipmill-setup's `setup_state.py` reads the same three values and prints one Identity row (`IDENTITY_APP`, `IDENTITY_HOST`, `IDENTITY_NONE`, or `IDENTITY_UNCHOSEN`, which names the Apps the host already has: a key file in `~/.config/shipmill/`, never opened, and the owner's other repos' `app_id`), an action only with an `[agents]` section (#1273)
- `shipmill app-install <owner/repo> --app-id <id> --check` opens no page and waits for nothing: it mints the token the gate's preflight mints for the repo and reads the repo with it, exiting 0 with `App <id> (<slug>[bot]) can read <owner/repo>`, 1 naming the repo, the App's installation settings page, and `shipmill app-install <owner/repo>` when the App isn't installed or can't read it, and 2 for a missing or open key or GitHub out of reach; the token is neither printed nor cached, and `--json` prints `app_id`, `slug`, `repo`, `reads`, and `page` (#1276)
- `retro.py findings <owner/repo>` lists what reviews raised on the pull requests closed in the last `--days` (28 by default): the App's review records, trusted people's change requests and inline comments, and the comment that closed an unmerged pull request, each with an `F-n` id, its head, and the rule ids it cites, then every `rule-proposal` issue as open, accepted, or declined; outsiders' and agent-marked text is left out (#1277)
- github-pr-triage's `test_proof.py` reads a fix's or a refactor's proof from its pull request's history: a fix's test committed first and alone fails on its own commit and passes on the head with its lines kept, and a refactor leaves the base's test files as they were on a green base; it runs only git and the test command given after `--`, in a temporary detached worktree it removes on every outcome (spec 076) (#1283)
- Autonomy: `[autonomy] revert` (`observe` by default, `propose`, or `act`) sets how far shipmill backs out a merge that turned the default branch red; `shipmill autonomy`, `shipmill doctor`, and `shipmill status` print it, an open `shipmill-hold` reads `act` as `propose`, setup's checklist wants the `revert` label once it isn't `observe`, and `pr_gate.py` holds the App's revert pull request (a `Reverts #N` and a `Repairs:` line) as BLOCKED for a person to merge below `act` (#1287)
- `metrics.py` measures how agent pull requests land: Rework cycles, First-pass merge rate, Review time, and Plan match follow Agent share, over the agent pull requests merged in the window, each "no data" when there is nothing to measure (#1289)
- `triage_state.py` reads an issue a revert reopened as work again: with the `--bot-login`'s `<!-- shipmill:reverted #N by #R -->` comment, the merged #N no longer makes it DONE_NOT_CLOSED while #R stands; it reads BLOCKED while #R is open and its other state, with `#N:reverted` in its note, once #R merged (#1290)
- A workflow job's `run:` commands are read and sorted into tests, type check, lint, import boundaries, build, or unknown, past `uv run`, `npx`, and the other wrappers and through a `package.json` script, the reading `shipmill merge-checks` builds on (spec 080) (#1297)
- `shipmill gh` refuses a write, with exit 2 before gh runs, whose title, body, field, or file names a private term from `~/.config/shipmill/private.toml` and goes to a public repo, or holds a secret's exact value from the checkout's untracked `.env` files or the file's `secret_files`, or a GitHub, Anthropic, AWS, or Slack token, a PEM private key, or a URL with a password, in any repo; the refusal names a term, but a secret only by its variable and file or its format and first 4 characters, and nothing turns the check off. A text gh would read from stdin is read and checked first, then fed to gh's stdin with its arguments as given, per spec 081 (#1315)
- A lane with `milestone = true` may set `close_milestone = true` in `.github/shipmill.toml`, `false` when absent; a value that isn't a boolean, or `true` on a lane without `milestone = true`, stops the config naming the key and the lane, and `shipmill doctor` warns when a lane sets it and the caller's land job grants no `issues: write` (spec 068) (#1332)
- `shipmill milestones` reports MILESTONE_RELEASED for an open milestone its tagged release shipped, with the command that closes it, and MILESTONE_MISSING when no open milestone is above the newest stable tag, naming the next version and the command that creates its milestone; a milestone whose open issues each carry `shipmill-hold` or `needs-decision` reads MILESTONE_WAITING with one reason per issue, and `shipmill plan` names them (spec 068) (#1333)
- shipmill-setup's `setup_state.py` wants the `opportunity` and `planned` labels for a repo with `[agents]`: LABELS_MISSING names them and `--fix` creates them, and the setup skill's Milestones row offers `close_milestone = true` with `milestone = true` (#1334)
- github-ship-watch reads spec 068's milestone rows from `shipmill milestones`: MILESTONE_RELEASED, an action whose close a watch pass runs once as the App, and MILESTONE_MISSING, reported with the create for the maintainer and never run (D-32); `shipmill status` waits on the close and lists both on its milestone line (#1336)
- `[agents] merge` in `.github/shipmill.toml` picks the method a pull request lands with, `"squash"` (the default, and with no key) or `"merge"`; any other value fails to load. `shipmill gh pr merge` (and the merge API through it) reads the repo's `allow_squash_merge` and `allow_merge_commit` before a merge that names `--squash` or `--merge`, and exits 2 naming the repo setting, and the key when it names that method, rather than landing with the other method; under a trailer setting, the refusals that name a merge command name the setting's method, and `--merge` writes the body of GitHub's `merge_commit_message` before the Co-authored-by trailers (spec 072, D-96) (#1343)
- The plugin's delivery hook reads `[agents] merge` and gains the `merge-method` rule: under `"merge"` it refuses `gh pr merge --squash` (or `-s`, bundled too, through `shipmill gh` as well) and a `gh api` merge with `merge_method=squash`, naming D-96 with the `--merge` command to run instead; under `"squash"` or no key both methods pass, so a stack's base still takes `--merge`. The `rebase-merge` rule cites D-96 and its `Instead:` line takes the setting's method, and a malformed `[agents] merge` refuses every guarded command with the config's error (spec 072) (#1344)

### Changed

- product-intake's `intake_state.py` no longer reads an issue triage postponed as a request to group, until a newer triage verdict hands it over, and each NEW_FEEDBACK and ACCEPTED line of its `--json` output now carries the opener's `author` and `association` and `handed`, when triage handed the issue over (#1252)

## [0.147.2] - 2026-11-19

### Fixed

- `shipmill gh issue|pr edit` reads the App's relay against the needs-decision question it guards, a person's when an OWNER, MEMBER, or COLLABORATOR asked after the App, so a counted relay to that question lets `--remove-label needs-decision` run and refuses `--add-label`, and an uncounted one is refused with its `Relay not counted` reason (#1340)

## [0.147.1] - 2026-11-19

### Fixed

- Merge gate: a thread cut off at its newest 100 comments no longer reads READY when they hold a trusted veto whose decided marker is older than them; the pull request reads BLOCKED with a `decided: the thread of #N is cut off at 100 comments: a veto in it can't be ruled out handled or not, so a person looks` line, while a complete thread, or a cut-off one with no unanswered veto in the window, reads as before (#1330)
- `shipmill gh issue edit` and `shipmill gh pr edit`, as the App, refuse with exit 2 to add the `needs-decision` label when a person's reply, a relay by the App (counted or not), or a `<!-- shipmill:withdrawn -->` comment already follows the item's newest needs-decision question, naming what came and asking for a new question first, so after a relay that isn't counted the label goes back on only with the re-ask D-93 requires (#1331)

## [0.147.0] - 2026-11-19

### Fixed

- Merge gate: a trusted veto of a decision taken at notify, on the pull request or on an issue it closes, reads BLOCKED with a `decided: vetoed by @<login> at <time>, not handled` line until a veto-handled comment answers it, read as triage_state.py reads VETOED (#1309)
- Merge gate: a base check rerunning after it failed on the base's head reads PENDING with a `base: pending: <check> rerunning on <base>@<sha7>` line instead of letting a pull request read READY, so landing resumes only once the rerun is green (D-75); the base's check runs are read with every attempt, in the same one read (#1310)
- `pr_gate.py` compares every `approved` or `built` spec a pull request modifies with `specs.py same-approval`, base against head, so a code pull request that changes an approved spec's Behaviour reads NEEDS_DECISION with `spec: <file> changes approved Behaviour` until the maintainer's answer; a change to its format, `status:` line, Issues, or Verification alone keeps the verdict (#1311)
- `shipmill roles` and `shipmill status` work in a gate session on a repo whose `[agents.roles]` lists no maintainer: they read the gate's `SHIPMILL_MAINTAINER` before `gh api user`, which answers 403 under the App's installation token, and a malformed value exits 2 naming the variable; outside the gate the host's `gh` login is read as before (#1314)

### Changed

- `shipmill gh issue edit` and `shipmill gh pr edit`, as the App, refuse with exit 2 to add the `needs-decision` label to an item carrying no needs-decision question, and to remove it before a person's reply, a relay the relay grammar counts, or a `<!-- shipmill:withdrawn -->` comment follows the newest question, each naming the comment that would satisfy it; a maintainer's "not now" is a postpone with the `postponed` label (#1312)
- `pr_gate.py` refuses a pull request whose title, commit, or body has a closing keyword naming another open pull request (`closes #N, an open pull request`), or whose title or a commit writes a Dependabot alert as `#N` (`writes Dependabot alert #N: write alert N or its URL`), since GitHub reads that `#N` as the repo's own issue or pull request and its merge closed unrelated ones; github-issue-resolve and the implementer brief tell agents to write `alert N` or the alert's URL (#1321)

### Added

- `triage_state.py` reads an open person's item (labelled `role:<name>` or `human`) whose sub-issue parent closed as STALE_HANDOFF, an action noted `parent owner/repo#N closed`, until a trusted `<!-- shipmill:still-waits -->` comment after the close; `watch_state.py` lists it in an ISSUES row whose fix is "close it or say why it still waits on the maintainer"; and `shipmill gh issue close`, as the App, refuses with exit 2 to close an issue with an open person's sub-issue, naming it (#1313)

## [0.146.2] - 2026-11-18

### Fixed

- Triage: a relayed answer out of its grammar on an item with the `needs-decision` label off reads RELAY_REFUSED, an action the gate hands in tier 6, so a session asks again; the watch's upgrade and direction rows say `relay not counted: <reason>; ask again` instead of taking it as answered (#1302)

## [0.146.1] - 2026-11-18

### Fixed

- Every reader of a relayed answer now follows the relay grammar: triage reads a relay out of its grammar as NEEDS_DECISION with the note `relay not counted: format` instead of DECIDED, product intake stops reading a plan relay at its `Note:` line, and the format check compares the words after an option's number with punctuation stripped, so `1. <option>: more` and `1. <option> and more` get the same reason (#1261)
- The github-pr-triage gate's `pr_gate.py` keeps a maintainer's answer, and the decided comment of an accepted spec, on a spec pull request rebased with the `D-n` it claims renumbered: it reads the decisions log by entry against each head's own merge-base, with the claimed ids mapped old to new as `specs.py same-approval` maps them, and the lines in the PR's other files citing them too, so it no longer asks `answered at <sha7>, and the change differs since` again; a changed entry, an edit to an existing one, a second new entry, or a line citing another decision still differs (#1265)

## [0.146.0] - 2026-11-18

### Changed

- A relayed answer is read by one relay grammar: lines after a `Note:` line are not read, a `Basis:` line is recorded only, and `own: <text>` is the maintainer's own words; a relay with any other line past its answer is no longer read as the maintainer's own words but refused with `needs-decision: relay not counted: format`, and the session that asks again says why under the question's zone line. A direct reply and a one-line relay take the same options as before (#1222)

## [0.145.0] - 2026-11-16

### Changed

- Spec 054, landing as the App on a protected default branch, is built: shipmill's own v0.144.0 landed, tagged, and published as the App past a ruleset requiring a pull request and the `check` status, and a test pins the ruleset `shipmill ruleset` prints for this repository (#1082)
- github-issue-triage holds an issue on another issue with `chains.py link --blocked-by` before it posts the hold sentence, for an accepted opportunity's request, a hold "decided in" an issue, a postpone that waits on an issue (in place of a hand-written `Depends on` line), and a DECIDED reply that says the item waits on an issue, so the blocked-by relation and the body's `Depends on` line show the hold in GitHub's dependency view and to tools outside the gate; a hold on or naming a pull request stays the sentence alone, a link refused for closing a cycle (a part held on its own parent) posts no hold line either, and in a component a wait on another repo's item still goes through a local stand-in (#1205)

## [0.144.0] - 2026-11-16

### Changed

- shipmill's own releases land through the `shipmill-land` environment as the App, so `main` can be protected by a ruleset whose only bypass actor is the App (spec 054, #1180)

### Fixed

- A release workflow opted in to landing as the App now passes its `land` job `secrets: inherit`, so `land.yml` reads the `shipmill-land` environment's `SHIPMILL_LAND_KEY`: without it a called workflow saw the secret empty and no stable release landed. `shipmill init --caller --land-as-app --force` writes it; a caller written before needs the line added (#1180)
- `shipmill worktrees --prune` no longer keeps a merged pull request's worktree forever when its branch is a local `review-<N>`, `push-<N>`, or `land-<N>` with no upstream, or when its commits are a local rebase of the pull request's that was never pushed: it finds #N by the number in the name and matches each commit by patch id against the pull request's commits, so a commit with a change the pull request never had still keeps the worktree, per D-91 (#1207)
- `shipmill worktrees --prune` and the gate's prune no longer remove a worktree whose unpushed commit differs from a landed one only in whitespace, such as re-indented Python lines: patch ids are computed with `git patch-id --verbatim`, and on a git older than 2.40, which lacks it, no commit counts as landed by patch id, so those worktrees are kept (#1213)
- github-pr-triage's `landed.py` no longer reads a commit as landed when it differs from a landed one only in whitespace, such as re-indented Python lines: patch ids are computed with `git patch-id --verbatim`, and on a git older than 2.40, which lacks it, no commit counts as landed by patch id, so such commits read NOT LANDED and their worktrees and branches are kept (#1215)

## [0.143.0] - 2026-11-15

### Fixed

- `move-major-tag.yml` with `land-environment` set proves the App's token with a dry-run push to the default branch before the major tag moves, so a bad `SHIPMILL_LAND_KEY` or an App that can't push fails with nothing pushed instead of leaving the major tag on the new release and the marketplace on the old one; a missing `.github/shipmill.toml` fails with an error naming the fix, not a traceback, the App's credential helper quotes the key's path so one with a space works, and a release that isn't the newest stable one no longer reads the key at all (#1188)
- The merge gate reads the newest trusted answer to a needs-decision question, not the first: a bare `1` after a reply with words takes the recommended option, and a reply with words after a bare `1` holds the item again; the retro's answer count keeps reading the first answer (#1199)

### Added

- `shipmill app-token <owner/name>` takes a repeatable `--permission <name>=<read|write>`: given, the token asks GitHub for exactly those permissions (metadata read comes with every token), each one the App's table has at no more than its access there, else it exits 2 before any request; the narrowed token is cached apart in `app-token-<permissions>.json`, never in the session's `app-token.json`, and the flag goes with `--git-credential` but not `--check` or `--product`. `move-major-tag.yml`'s marketplace push now mints its token with `--permission contents=write`, so it no longer carries issues and pull requests write it never used; without the flag nothing changes (D-90) (#1189)

## [0.142.0] - 2026-11-15

### Added

- `shipmill decide classify --pr N` reports `accepted-spec` in place of `scope` for a spec whose status line becomes `approved` when every `Spec for #N` issue of the pull request's body is open and either an accepted opportunity (`opportunity` and `planned`) or filed by an OWNER, MEMBER, or COLLABORATOR with no agent marker in its body; the reason names the issues, and anything else, an issue that can't be read included, stays `scope` (#1191)
- `triage_state.py` reads a build issue of a spec approved at `notify` (zone `accepted-spec`, spec 067) BLOCKED, noted `veto window of #<spec PR> until <time>`, until `veto_hours` after the spec pull request's merge, and noted `#<spec PR> vetoed by @<login>` while a trusted veto of it is unanswered; then as before. The skills take up such a veto by reverting the spec to `draft` in a pull request, closing its build issues as not planned, and asking on the feature issue in `scope` (#1192)
- `pr_gate.py` lands a spec pull request in `accepted-spec` at `notify` (the base's `[decisions]`, never the PR's) on the `--bot-login`'s newest decided comment naming the zone and the judged head, or a head whose spec change `specs.py same-approval` reads as format only; until then it reads NEEDS_DECISION with a `needs-decision: accepted-spec: <why>` line, which the maintainer's answer also lifts. The skills say how a session decides such a spec pull request: take every recommendation and post the decided comment with its `<!-- shipmill:head <sha> -->` line. Spec 067 is built (#1193)

## [0.141.0] - 2026-11-15

### Fixed

- `move-major-tag.yml` takes a `land-environment` input, as `land.yml` does: set, it pushes the marketplace commit to the default branch as the App, with the environment's `SHIPMILL_LAND_KEY`, so a ruleset whose only bypass actor is the App no longer leaves the marketplace on the previous release; the major tag's force-push stays with the workflow token, as land's tags do (spec 054); empty, the default, both push with the workflow token as before (#1179)

### Added

- The decision policy gains the zone `accepted-spec`, right after `scope`: approving the spec of work the maintainer already accepted, default `ask` and floor `notify`, so `[decisions] accepted-spec = "notify"` is accepted while `"act"` exits 2 naming the floor, and `[decisions.paths.accepted-spec]` exits 2 as the zone takes no paths; `shipmill decide levels` lists it and `retro.py gather --decisions` counts its questions and decided comments in its own row; the default stays `ask`, so no repository changes behaviour on upgrade (spec 067) (#1190)

## [0.140.0] - 2026-11-15

### Removed

- github-pr-triage: `pr_gate.py --maintainer-accepted` exits 2 before any GitHub read, saying the maintainer's acceptance is read from their answer on GitHub; an `ask` zone, a Protected areas glob, or a direction edit is lifted only by an accepting answer to the needs-decision question that covers the judged head, and a `never` zone stays MAINTAINER_ONLY (#1095)

## [0.139.0] - 2026-11-15

### Added

- github-pr-triage: `pr_gate.py` reads a pull request whose body carries the agent marker on a line of its own as an agent's, whoever opened it, and an agent's pull request that changes code and would read READY reads UNREVIEWED, exit 9, until a review record covers its head: the App's review whose first line is `<!-- shipmill:review merge -->`, or a trusted person's approval, at that head or one with the same own change; `shipmill review record <n> --head <sha> --verdict merge|refuse --body-file <file>` posts that record as the App, and the skills record the reviewed head with it, read the maintainer's answer instead of passing `--maintainer-accepted`, and open a pull request with its plan in the body (#1090)

## [0.138.0] - 2026-11-15

### Added

- github-ship-watch's `watch_state.py` lists each issue or pull request the gate keeps idle as a GATE_IDLE row, read from `handed.json` in the gate folder's state directory: `idle since <time> UTC (<age> ago): session <id> wrote nothing on it; waits for a change`, oldest first, in the full report and `--no-host`, never an action or an agent's row, and a malformed `handed.json` exits 2 naming its path; the postpone templates carry a `Revisit on:` line, and the triage, setup, and watch docs say how the gate hands subjects one by one (spec 061 is built) (#1167)

## [0.137.0] - 2026-11-15

### Added

- `docs/release-lanes.md` has a Protected default branch section: how to land as the App on a protected default branch (`[agents] app_id`, the `shipmill-land` environment limited to the default branch with its `SHIPMILL_LAND_KEY` secret, `land-environment` on the land job, and `shipmill ruleset`), the workflows an App push starts, doctor's `landing` row, and its limits; its Limits, `docs/install.md`'s prerequisites, and shipmill-setup's Branch protection check name the opt-in (#1082)
- `shipmill doctor`'s hooks self-test, and the headless gate's before a session, run the install's Stop hook too: on a final message asking the maintainer with no request on GitHub it must refuse (exit 2), and with `stop_hook_active` true let the session end (exit 0); either failing, or an install with no Stop hook, is a FAIL naming the plugin update, and a headless gate starts no session (#1097)
- Each optional permission of the App now says which config needs it: Deployments: read is needed by a config that declares `[environments]` (spec 060). `shipmill doctor`'s `app` row and the gate's `warning:` line still name every optional permission the installation lacks, needed or not, and `setup_state.py` wants the `shipmill-permission` label in a repo whose config sets `[agents] app_id` (#1160)
- `triage_state.py`: a postpone comment's `` Revisit on: `<path>` `` line keeps its issue POSTPONED (`waits on <paths>`) until a file a path matches changes between the newest stable tag before the comment and the newest one, then reads REVISIT naming the file, instead of REVISIT on every stable tag; one compare per base tag, and no base tag, a compare at GitHub's 300-file cap, or no line read REVISIT as before, an unreadable line at once (spec 061) (#1163)
- The `deploy-step` zone (default `ask`, no floor): `shipmill decide classify --pr N` names each changed job of a deploy workflow (one an `[environments]` table names, or with an `environment:` key) that no run on the pull request's `Proof:` line ran at the head's content of the file, and `--files` names each deploy workflow, so `pr_gate.py` reads such a pull request as NEEDS_DECISION until the maintainer accepts it; classify only reads the runs, with GETs (spec 063) (#1164)
- `shipmill doctor` warns, in a `deploy runner` row, of a job whose `actions/checkout` sets no `path:` and runs on a self-hosted runner a deploy job deploys from, since its checkout cleans the workspace the deploy left; a PASS row names the deploy jobs checked, and a repo with no deploy job on a self-hosted runner sees no row (#1165)
- The gate tells the App's owner when a release adds a permission to grant (spec 060): on a sweep, when a repo of the App's installation needs an optional permission the installation lacks (Deployments: read, for a config with `[environments]`), the gate of one repo of it, the carrier (a product's home first, else the first by name), files one `shipmill-permission` issue labelled `role:maintainer` and assigned to the maintainer, with the two steps and their links. No second one is filed while one exists in any repo of the installation, so closing it as not planned declines it; once the installation grants the permission, the gate of the repo holding it closes it as completed. It reads the installation with a token of its own asking only metadata, contents, and issues read, writes only in its own repo with its own token, and its decision line and `sweep.json` say what it did (`permissions: ...`) (#1166)

### Changed

- The decision retro (`retro.py gather --decisions`) proposes a zone from `ask` to `notify` on a rate: at least `--lower-rate` (90) percent of at least `--lower-min` (10) answered questions over the `--lower-after` windows took the recommended option, so one departure no longer resets it and a question still open no longer blocks it; it counts the questions with no zone line under `unzoned` and every question under `all`, and per zone what became of each decided item, vetoed, reverted (its issue reopened, or its merged pull request reverted, within `--revert-days`, 14), or held, which no proposal reads (spec 058) (#1159)
- Gate: a tick hands an item of tier 3, 4, or 6 by its subjects, one hand per `#N` in `handed.json` (a pull request's with its head and check rollup), cuts the item and its prompt to the subjects not taken, keeps a subject whose session wrote nothing on it idle past `retry_hours` until GitHub shows it changed (UNCHANGED names it), and reads an `ISSUES HANDOFF_DUE` item again before its session starts, QUIET when none is still due (spec 061) (#1161)
- Under `[autonomy] land = "propose"`, `watch_state.py` lists an open pull request labelled `shipmill-ready` in PRS_PARKED as `TO_MERGE #N` (`WITH_PERSON #4 (@a); TO_MERGE #12`), not in PRS_OPEN, in `--tier 3` and the full report, so the gate starts no more sessions on a pull request that waits on the maintainer's merge; under `act` and `observe` nothing changes, and `shipmill status` reports it to merge as before (#1162)

## [0.136.0] - 2026-11-15

### Added

- `land.yml` takes a `land-environment` input: set, its `land` job runs in that environment, writes the environment's `SHIPMILL_LAND_KEY` secret, masked, to a mode 0600 file, and runs `shipmill land --app-key` with it, failing before land when the secret is empty; empty, it lands as before. `shipmill init --land-as-app` writes `land-environment: shipmill-land` on the release workflow's `land` job, and exits 2 when the config sets no `[agents] app_id` (#1079)
- Delivery hooks: a `Stop` hook refuses, once per session, a headless gate session's end whose final message asks the maintainer for something while the session filed no issue and labelled nothing `needs-decision` (spec 062) (#1094)

## [0.135.0] - 2026-11-15

### Changed

- shipmill-setup and `docs/install.md` put a gate's checkout at `~/.local/share/shipmill/gates/<owner>/<repo>`, a detached worktree outside the repo, so a cleanup of the repo's `tmp/` no longer deletes it. A gate under `tmp/shipmill-gate` keeps working and reading as before; setup_state.py warns about it as `GATE_IN_TMP` and shipmill-setup offers to move it once you agree. github-ship-watch reads a gate checkout at the new place as the gate's, and its `GATE_CHECKOUT_MISSING` fix adds one there back as a worktree of your checkout (#1156)

## [0.134.2] - 2026-11-15

### Fixed

- github-ship-watch reports a gate job on this Mac whose checkout is gone as `GATE_CHECKOUT_MISSING`, an action for a person with the fix that adds the folder back and restarts the job: launchd stops such a job before `shipmill gate` runs, so it had stopped unreported. Every watch on the host reads every gate job, and `shipmill factory`'s sessions check fails on it (#1155)

## [0.134.1] - 2026-11-14

### Fixed

- An answer that names the recommended option as listed, its number and its text together (`1. Take every recommendation`), now takes it, so `shipmill gh pr merge` lands a spec pull request the maintainer approved that way and the retro counts it as recommended (#1150)

## [0.134.0] - 2026-11-14

### Changed

- `pr_gate.py` binds the maintainer's answer to the full head SHA its question names on a hidden `<!-- shipmill:head <sha> -->` line under `CI on <sha7>`, never to a commit's date, a force-push's `beforeCommit`, or a 7-character prefix, and asks again when the question has no such line; it reads the whole reply, so `1` followed by a request is the person's own words; and an answer on a linked issue counts only for a pull request the App or an OWNER, MEMBER, or COLLABORATOR opened (spec 055, S-055-5, S-055-7, S-055-8 revised) (#1122)

## [0.133.0] - 2026-11-14

### Changed

- The reviewer brief names a service's risks too: charges and refunds, status transitions, several writes without a transaction, repeated requests and retried jobs, and access to other users' records and migrations; and it asks the reviewer to find where the code holds each invariant the plan or issue lists (#1143)

## [0.132.0] - 2026-11-14

### Added

- `docs/software-factory.md` maps shipmill to the terms of the in-progress `software-factory` skill at commit `5863806` (each slot and example task to the part that fills it, the stages after the merge, the terms it has no word for, and the three brakes), linked from the README and the site (#1141)

## [0.131.0] - 2026-11-13

### Added

- `shipmill doctor`'s decisions block prints one PASS line per `[decisions.paths.<zone>]` part, naming its zone, glob, and level, and WARNs for a part set below its zone's default; the "Who decides" docs say which zones take parts and that the strictest level among a change's paths wins (#1076)
- `shipmill doctor` prints one `verify command` row per `[agents] verify` command from the gate's last check: PASS for `ok`, FAIL with its result, detail, and fix (a missing program's fix is installing it on the gate's PATH, never an allow rule), and WARN `not checked yet` until the gate checks the current list (#1077)
- `docs/release-lanes.md` documents `[gates] veto_lanes`: what a release ships, the wait for each `notify` decision's veto window, a person's hand start that releases anyway, and the hourly tick it needs; the needs-decision protocol says such a lane holds a `notify` decision's release until its window ends (#1086)
- `shipmill gh pr merge` of a pull request `pr_gate.py` reads QUEUED adds the land window's `queued_label` to it as the App and exits 2 without merging, and a merge that exits 0 removes that label from the pull request carrying it (S-056-8) (#1102)
- The skills name the land window: github-pr-triage's hard rule 1 and landing reference say what a QUEUED pull request (`pr_gate.py` exit 10) means and that the gate lands the queue as LAND_DUE once the window opens, github-ship-watch lists the LAND_DUE and LAND_QUEUED rows, and shipmill-setup writes `[land.window]` to hold merges of labelled classes to hours, with its `queued_label` label; spec 056 is built (S-056-14) (#1104)

## [0.130.0] - 2026-11-13

### Added

- `shipmill decide classify` sets each changed path's level from the strictest `[decisions.paths.<zone>]` part on the base whose glob matches it, else its zone's level, and takes a zone's level as the strictest among its paths'; its JSON lists them in a new `paths` key per zone (`path`, `level`, `source`, `glob`), and a text reason names the part that set a level, so `pr_gate.py` holds or notifies by the part (spec 057) (#1071)
- `shipmill gate` checks `[agents] verify` on a real headless launch, after the hook self-test and the preflight, when the state directory's `verify.json` holds no result for the fingerprint of the list, the tool flags, the settings files, the PATH, and the plugin's version, or holds a failing one `retry_hours` old; the decision line ends with `; verify: ...`, the session starts whatever the result, and with `notify = true` a failing result sends one desktop notification per fingerprint (#1074)
- A lane in `[gates] veto_lanes` now waits for the veto windows it would ship: `shipmill plan` reads the merged pull requests in the candidate's base and not in the lane's newest tag (the last 168 hours with no tag yet; the newest stable tag to the rc's base for a promotion) and the issues they close, and skips the lane while a trusted decided marker's `until` is ahead or a veto of it is unhandled, naming each item, its zone, and when its window ends; a person's hand start (`--actor <person>`) releases anyway, a bot's or an unnamed one waits, and a trusted marker whose `until` isn't a UTC time or lies more than 168 hours after its comment exits 2 naming the item (spec 059) (#1084)
- A component's triage reads a hold on its product's other repos (spec 065, D-84): `triage_state.py --home OWNER/NAME` in a component reads again, through `shipmill gh --product`, one call per owner, each hold on another repo's item that plain gh couldn't read, so a hold on a home item it reads is BLOCKED or UNBLOCKED like any other; a read that fails leaves the hold unknown with D-60's note, as before; without `--home`, or in the home, no `shipmill gh` runs. github-issue-resolve says a component reads a spec or item of its product's other repos with `shipmill gh --product`, writes nothing there, and asks through needs-decision, writing no substitute, when a reference it builds from can't be read (#1087)
- Goals: the twelve stage metrics (`issue_to_agent_comment_*`, `issue_to_pr_*`, `issue_to_pr_person_*`, `issue_to_pr_agent_*`, `pr_to_merge_*`, `merge_to_release_*`, each `_median` and `_p90`) join the goal-measure registry with `<n>h` or `<n>d` targets, and the weekly retro reads their status; a missed `issue_to_release_*` or `lead_time_*` goal gains `grew_most`, the stage that grew most from the week before, shown as `grew most:` on its Goals row (#1092)
- `pr_gate.py` reads the land window on a base whose config has `[land.window]`: a green pull request carrying a held label and no bypass label reads QUEUED, exit 10, with a `queued:` line naming the next opening while the window is closed, or the spacing while the next held merge is still to come; a red, pending, refused, or held-for-a-decision one keeps its verdict, and a `shipmill window` that fails exits 2 (spec 056) (#1101)
- The land window's queue drains when the window opens: `watch_state.py` reports the oldest open pull request carrying `[land.window]`'s `queued_label` as `LAND_DUE` while the window is open and the spacing allows a held merge (an action whose fix is `/shipmill:github-pr-triage <repo>`), and every other one as `LAND_QUEUED` with why it waits, outside `PRS_OPEN`; the gate hands `LAND_DUE` in tier 3 before `PRS_OPEN` where `[autonomy] land` isn't `observe`, and its change check reads the window opening, or the spacing passing, as a change while a pull request is queued (spec 056) (#1103)

### Changed

- `shipmill gh pr merge <n>` and `shipmill gh api -X PUT repos/<o>/<r>/pulls/<n>/merge`, as the App, run the wheel's `pr_gate.py` on the pull request (the checkout's repo, the checkout, and the App's bot login) after the never-zone and needs-decision holds, and exit 2 without running gh unless it reads READY, printing `is refused: pr_gate.py reads #<n> <VERDICT>` with the gate's verdict and reason lines; a READY merge runs pinned to the head the gate judged (`--match-head-commit H`, or `sha=H` for the API), a merge pinned to another head exits 2 naming both, and a gate that exits 2, can't start, or prints no verdict refuses the merge, as do an unreadable bot login and the merge API's `--input`, as spec 055 says (#1093)

## [0.129.0] - 2026-11-13

### Added

- Decisions: `.github/shipmill.toml` accepts `[decisions.paths.<zone>]`, a level by glob for part of the `direction`, `security`, or `protected` zone, refused with exit 2 below the zone's floor or outside its paths, and `shipmill decide levels` lists each part under its zone (`"paths"` in `--json`); `decide classify` doesn't read parts yet, spec 057 (#1070)
- `[agents] verify` lists the commands a headless session relies on for verification, and `shipmill.verify` checks each one as such a session would meet it: the allowlist, the delivery hook, and a run through `$SHELL -c` with the gate's PATH, in a worktree at `origin/<default>` that it removes when it ends; the gate and doctor read the result in later changes (#1072)
- Decisions: `decisions.py`'s `policy()`, which `retro.py gather --decisions` and `decisions.py add --zone` read, accepts `[decisions.paths.<zone>]` with the package's refusals and leaves every zone's level as it is; on Python 3.10 it refuses the table with its "use 3.11+" message, spec 057 (#1073)
- `shipmill land --app-key <path>` pushes the release commit to the default branch, a hotfix to `release/X.Y`, and the sync commit as the App in `[agents] app_id`, with one token limited to the repository and `contents` and `workflows` write, minted before any push; the tag and the work branch keep the workflow token, and a push a branch's rules refuse (`GH013`, `protected branch`) names `shipmill doctor` and the docs as the fix (#1075)
- Doctor: a `landing` row reads the default branch's rulesets and classic protection (and `release/<series>` with a hotfix lane) and reports a rule that refuses land's push, naming the ruleset, its rules, the landing identity, and the App opt-in as the fix; a tag ruleset that would refuse the release tag is a warning (#1080)
- `shipmill ruleset` prints a branch ruleset for `gh api -X POST repos/<repo>/rulesets --input -`: the default branch (and `release/*` with a hotfix lane) needs a pull request and a check per job of the CI workflow the release workflow calls, with `[agents] app_id` as its one bypass actor; it exits 2 without `[agents] app_id` (#1081)
- `[gates] veto_lanes` in `.github/shipmill.toml` names the lanes whose release will wait for the veto window of each notify decision it ships (spec 059, empty by default; `hotfix` is refused); a lane it names gets the hourly tick, so `shipmill doctor`'s `schedule` check warns when `release.yml` lacks it, and doctor prints a `gates` line naming the lanes, a warning without `[agents] app_id` (#1083)
- A component's session reads its product's other repos (spec 065, D-84): in a checkout whose config sets `[product] home`, `shipmill gh --product OWNER/NAME` runs gh with a read-only App token (`READ_PERMISSIONS`: contents, issues, pull requests, and metadata read) over the home and every repo of OWNER the home's `[product] repos` lists, save the component, read from the home's `.github/shipmill.toml` with a token over the home alone; it exits 2 naming D-84 and the fix when the home doesn't list the component, refuses a token GitHub scopes otherwise, caches it in `app-token-read-<owner>.json`, and refuses every command that writes before gh runs; `shipmill gh -R` and `shipmill app-token` for another repo still exit 2, now naming D-84 (#1085)
- github-pr-triage: `pr_gate.py` reads the maintainer's answer to the needs-decision question from GitHub, on the pull request or, without one there, on the issue it closes or is part of, and lifts an `ask` zone or a Protected areas match to CI alone only for a head the answer covers: the head it was given at, or one whose own change is the same (`specs.py same-approval` for a spec pull request); otherwise it prints why the question stays open (#1088)
- Metrics: issue to release by stage. Right after Issue to release, `metrics.py` measures Issue to first agent comment, Issue to PR opened (also split person-filed and agent-filed), PR opened to merged, and Merged to release, each a median and p90 in hours over the same issues, the last three summing to Issue to release per issue (#1089)
- `shipmill gh pr create`, with `[agents] app_id` set and `docs/product.md` on the default branch, checks the body it would send with `pr_gate.py`'s plan rule and exits 2 without running gh when the plan doesn't hold, printing each problem; a body with a `Spec for #N` line needs no plan, a repo without `docs/product.md` on its default branch isn't checked, the default branch is `origin/HEAD` or, where that is unset, the branch `git ls-remote --symref origin HEAD` names, and `--fill`, `--fill-first`, `--fill-verbose`, `--template`, and `--recover` are refused there, as spec 055 says (#1091)
- Gate: a headless session's `--settings` env holds `SHIPMILL_MAINTAINER`, the login its prompt names, beside `SHIPMILL_GATE=1`, and the headless paragraph ends asking that every request to that login in the final message is an issue or a needs-decision question on GitHub (spec 062) (#1096)
- `[land.window]` in `.github/shipmill.toml` sets the hours, in one time zone, when pull requests of held label classes may merge, read strictly (a malformed section exits 2 naming the key, and `doctor` fails on it); `shipmill window --json` prints whether the window is open, when it opens or closes next, the last held merge and when the spacing allows the next; shipmill-setup's checklist wants the section's `queued_label` (spec 056) (#1100)

### Changed

- needs-decision: a headless session's question about a failed command tells a denial, a delivery hook refusal, and a not-found (exit 127) apart, each with its own fix; a not-found's question names the program missing from the gate host's PATH and never proposes widening the allowlist (#1078)

### Fixed

- `shipmill gh api repos/<owner>/<repo>/pulls` as a POST, named with `-X`/`--method` or implied by a field, checks the pull request's body for its plan as `shipmill gh pr create` does and exits 2 without running gh when the plan doesn't hold, a body read from `-F body=@<file>` or stdin and a create with no body included; a GET listing pull requests and an edit of one run as before (#1121)
- `shipmill.verify` now meets a verification command as a headless session does: the commands inside `$(...)` and backticks are judged against the allowlist too (one it can't read is denied, never run), `settings.local.json` is read from the checkout the sessions start in, the wrappers `timeout`, `nohup`, `nice`, `command`, and `xargs` are stripped before a rule matches, the delivery hook gets each part in the directory a `cd` before it set, and a run never waits on a child holding stderr and leaves no child behind (#1123)

## [0.128.4] - 2026-11-13

### Fixed

- Docs: `docs/release-lanes.md` (Limits), `docs/install.md` and shipmill-setup no longer tell an organization repository to let `github-actions[bot]` bypass the branch rules, which GitHub refuses there (a ruleset rejects it as a bypass actor, classic protection drops it); they say a rule requiring a pull request or a status check on main blocks landing, that the release commit's CI reports as `ci / checks` rather than `checks`, and to protect main there only against force pushes and deletion for now (#1038)

## [0.128.3] - 2026-11-11

### Fixed

- The gate's App check no longer reads the App's bot account anonymously on every tick, which spent the host's shared 60-an-hour limit: it keeps the bot's id in its state folder's `bot-ids.json`, by App id and slug, and reads GitHub only on a miss; a dry run, `shipmill status`, and `shipmill factory` read that file but never write it, and a malformed one exits 2 naming it (#1034)

## [0.128.2] - 2026-11-11

### Fixed

- `shipmill gate` no longer tells you to rerun `app-install` when GitHub rate-limits it: a 403 or 429 saying a rate limit was exceeded, to the App check, the token mint, or the repo read, is `GITHUB_AUTH` with `GitHub rate-limited the call (<method> <path> answered <status>)` and the fix to wait for the limit to reset, since the next tick tries again; the tick still exits 2, and a 403 without a rate limit reads as before. A merge's Co-authored-by now reads the App's bot account with the App's token, not anonymously under the host's shared per-IP limit (#1034)

## [0.128.1] - 2026-11-11

### Fixed

- `chains.py link --product` can make a listed repo's issue a sub-issue of a report in the product's home repo: the coordinator's product token now also covers the home repo when it has the listed repos' owner, with the same permissions (D-83), and such a link writes through `shipmill gh --product <the child's repo>`, so GitHub's `addSubIssue` sees both issues instead of failing with `Could not resolve to a node with the global id`; a product token cached without the home is minted again on its next use, and a home of another owner keeps today's token (#1032)

## [0.128.0] - 2026-11-10

### Changed

- github-issue-triage links a check issue's parts as its sub-issues, so it reads VERIFY_DUE once they close, and asks the maintainer when GitHub refuses the sub-issue instead of holding the check on a `Depends on` line, which reads UNBLOCKED as work to build (#1027)

## [0.127.2] - 2026-11-10

### Fixed

- A gate session no longer asks the maintainer to decide on a pull request while its CI is failing or still running: `pr_gate.py --wait` keeps polling while a NEEDS_DECISION pull request has a pending check on its head (its exit codes and verdict ranking unchanged), the needs-decision protocol asks only once the head's checks finished and handles a failed one as red CI first, and the question states the head's CI state (#1028)

## [0.127.1] - 2026-11-10

### Fixed

- D-82's stated known limit names `uv tool run`, the long form of `uvx`, which a headless gate session's delivery hook lets start any program, and a test keeps the gate's `SHIPMILL_GATE` name and the hook's the same, so a rename on one side can't silently turn the rule off (#1025)

## [0.127.0] - 2026-11-10

### Changed

- `pr_gate.py`'s verdict line prints the pull request's full 40-character head in `head=`, the head it judged, instead of its first seven characters, so the lander passes it to `shipmill gh pr merge --match-head-commit` as it is, which refuses a short SHA, instead of reading the head again or guessing the rest of it (#1017)

### Security

- A headless gate session's `uv run` starts only `python`, `pytest`, `ruff`, `mypy`, the checkout's `[project.scripts]`, a path to a `.py` file, or a program `[hooks] uv_run` adds: the delivery hook refuses `uv run env`, `uv run sh`, any other program, and a `NAME=value` word where the program goes, in a session whose `--settings` env sets `SHIPMILL_GATE=1`, which the gate now gives every headless session; a person's own session is unaffected, the skills and briefs now set a variable through `uv run --env-file tmp/<name>.env <command>`, and `uv run python -c` and `uvx` still start any program, a known limit (D-82) (#1018)

## [0.126.0] - 2026-11-10

### Added

- A busy self-hosted runner no longer reads as a stalled one: each RUNS_ACTIVE row of github-ship-watch's report ends with what the run's jobs do (`running: <job> since HH:MM UTC`, `no job started`, `no job running`, or `jobs unreadable` when GitHub refuses the read), and each `pending:` line of github-pr-triage's gate says `(queued)`, `(running since HH:MM UTC)`, or `(pending)` (#1014)
- An agent's pull request plan may name the quality-bar ids it serves: `pr_gate.py` accepts `Serves: Q-6` and `Serves: quality bar (Q-4, Q-6)` when docs/product.md's Quality bar lists them, refuses an unlisted one like an unlisted goal id, and the weekly retro counts such a pull request under the quality bar (#1016)

### Fixed

- The session's gh helper runs gh at the path PATH names, such as `/opt/homebrew/bin/gh`, not its symlink's versioned target, so a `brew upgrade` during a session no longer breaks every gh call with exit 126 (#1015)

## [0.125.0] - 2026-11-10

### Added

- `specs.py same-approval SPEC ANSWERED_HEAD HEAD [--base REF]` compares a spec pull request's own change to its spec at the head a trusted answer was given at and at its head now, leaving out only format (rewrapped text and whitespace, the `status:` line, an empty or placeholder section, the same `D-n` ids in another shape, a claimed `D-n` renumbered): it exits 0 when the answer still covers the spec and 1 listing each other difference by section, so a format-only fix no longer asks the maintainer again, and github-pr-triage quotes that output when it does (#1007)

## [0.124.1] - 2026-11-09

### Fixed

- A hold sentence in an issue's own comment that names the issue itself ("#126 keeps waiting on #125" on #125), as `#N`, `owner/repo#N` or its URL in any case, no longer holds it: triage read such an issue BLOCKED on itself forever, and ship-watch held an agent's draft on its own number the same way (#1005)

## [0.124.0] - 2026-11-09

### Changed

- The reusable workflows pin uv to one exact version, 0.13.7, in every `astral-sh/setup-uv` step instead of installing the newest uv on each run, so a broken uv release no longer stops every connected repo's release at once; a test keeps every step on the same version, and `@v0` and the `tool` input keep floating on purpose (D-80) (#1001)

## [0.123.2] - 2026-11-09

### Fixed

- The weekly retro now learns whether a zoned question was answered with its recommended option when the question's zone line has no `answer=`: it reads the first answer after the question, a person's reply or the App's relay for the maintainer (pass `retro.py gather --decisions` the `--role` flags), and counts it only when it takes the recommended option as it stands, so the "ask to notify" proposal no longer starves (#997)

## [0.123.1] - 2026-11-09

### Fixed

- On a runner without GitHub's CLI, `plan`, `prepare`, `land`, `operate`, and every other command that reads GitHub exit 2 with `gh not found on PATH; install GitHub's CLI, https://cli.github.com` instead of a `FileNotFoundError` traceback, and the self-hosted runner docs list `gh` (#1000)

## [0.123.0] - 2026-11-09

### Changed

- shipmill's own config sets `[autonomy] upgrade = "act"`, so its config upgrades land on green CI without a needs-decision question (#995)

## [0.122.2] - 2026-11-08

### Fixed

- `pr_gate.py` reads a commit message's closing keyword followed by an issue's URL, `https://github.com/<owner>/<repo>/issues/N` of the pull request's own repo, as GitHub closes by it, so a commit naming a `Part of` issue or one whose `## Check` hasn't run by its URL is refused like one naming it by `#N`; a `/pull/N` URL and another repo's URL name nothing (#993)

## [0.122.1] - 2026-11-08

### Fixed

- `pr_gate.py` reads a commit message's closing keyword wherever GitHub closes by it, mid-line, in backticks, and in a fence too, with `#N` or the repo's own `owner/repo#N`, so a commit saying `... and fixes #N` no longer slips past the gate and closes a `Part of` issue or one whose `## Check` hasn't run; the title and the body keep their reading (#988)

## [0.122.0] - 2026-11-08

### Changed

- `pr_gate.py` reads the checks on the base branch's head commit and reads FAILED, with a `base: red:` line, while one failed there, save for the pull request whose body has a `Repairs: <URL>` line naming that run; a failure from outside the code clears by re-running it on the default branch (D-75) (#963)
- `pr_gate.py` refuses a pull request whose commit's closing keyword names an issue its body lists as `Part of #N`, or whose commit's or body's closing keyword names an open issue with a `## Check`; `triage_state.py` reads VERIFY_CLOSED for any issue with a `## Check` a pull request or a commit closed before its check ran, not only a parent (D-76) (#965)
- github-pr-triage: `changelog_guard.py check` refuses an entry marked Breaking (`**Breaking**`, `**Breaking:**`, or `Breaking:` at its start) under a `###` heading that `[bump] major` doesn't list, in a fragment or under Unreleased, naming the heading to move it to, so a breaking change no longer releases as a minor (D-78) (#971)

### Added

- The gate's App asks for Deployments: read as an optional permission, so the report reads the environments' deployments; a new App asks for it at creation, and an existing installation accepts it once on the App's installation page (after it is added to the App's permissions). Until then sessions still start, the token never asks for it, and `shipmill doctor` and the gate's GitHub preflight warn naming what to accept (D-77) (#968)

### Fixed

- CI lints the workflows with the official actionlint release, pinned and checked by sha256 and cached, instead of an unpinned actionlint-py whose sdist build downloaded the binary from GitHub releases and failed release runs when that answered 504 (#977)
- `shipmill gate` no longer tells you to rerun `app-install` during a GitHub outage: a 5xx answer to the App check, the token mint, or the repo read is `GITHUB_AUTH` with `GitHub is unavailable (<method> <path> answered <status>)` and the fix to wait for GitHub (https://www.githubstatus.com), since the next tick tries again; the tick still exits 2 (#981)
- `pr_gate.py` reads the pull request's title for closing keywords too: under a squash merge it is the landed commit's subject, so a title naming an issue the body lists as `Part of #N`, or an open issue with a `## Check`, is refused as a commit's keyword is (#987)

## [0.121.0] - 2026-11-08

### Fixed

- `shipmill gh pr merge` written as a person passes no `--author-email`, which GitHub refuses with a user access token; the token's user is the merge's author (#870)
- The merge gate counts each check once, by its newest run: a pull request closed and reopened lists two runs of a check on one head, and an older failure no longer fails it after a newer pass, while a newer run still in flight keeps it pending; the `checks=`, `green=`, `pending=` and `failed=` counts now count the deduplicated checks (#962)
- The watch no longer ends on a repo with `[environments]` when the gate's GitHub App has no `deployments: read`: GitHub's `Resource not accessible by integration (HTTP 403)` on a deployments or deployment-statuses read is one `DEPLOYMENTS_FORBIDDEN` notice row naming the environments not read and the permission to accept, and the rest of the report (issues, pull requests, every other section) stands; any other failure of those reads still exits 2 (#973)

### Changed

- The evals of the agents' instructions stopped (D-74, superseding D-72): `evals.yml` stays `workflow_dispatch` only, no pull request needs an `evals` check, D-37's gate is retired with no baseline that brings it back, and github-pr-triage and spec 025 say so; every skill's "Improve the skill" section and the postmortem template now put a rule that must hold into code instead of asking for a case under `evals/`; the suite and `shipmill evals` stay in the tree (#972)

## [0.120.0] - 2026-11-08

### Changed

- `shipmill gh pr merge` and the merge API `PUT` now refuse, as the App, a pull request still labelled `needs-decision`, and in every mode a `--match-head-commit` or `sha` field that isn't the full 40-character SHA, naming `gh pr view <n> --json headRefOid -q .headRefOid` (#960)

## [0.119.2] - 2026-11-08

### Fixed

- The gate no longer exits 2 on every tick when an untracked file in its checkout sits where origin's new head adds a file: in its own linked worktree it moves the file aside, keeping its path, under the worktree's git dir (`shipmill-displaced/<UTC stamp>/`) and says so in one line; in a person's main working tree it moves nothing and names the files and the fix instead of git's raw message (#956)

## [0.119.1] - 2026-11-07

### Fixed

- Evals: a dispatched run keeps its session traces and each case's `.eval/gh.jsonl` (the eval run's `TMPDIR` is under the job's temp, which the breakdown step reads), `shipmill evals explain` reads a session that stopped within a quarter of its case's `max_turns` with no gh write as **harness**, `the session stopped early after N turns`, reading each failed case's limits from the suite at `--repo`, and the run's budget is 25 USD instead of 15, so a full run of the suite fits (#954)

## [0.119.0] - 2026-11-07

### Added

- The evals suite holds its first 25 cases from shipmill's own history, adding 11: six triage verdicts (implement twice, a maintainer's feature as a proposal, an agent's opportunity, a postpone, and a question before a contract change), four post-merge reviews that must raise the bug a later issue named, and a fix that opens its pull request as the App with its plan; with them `shipmill evals check --gate` passes, so the `evals` check now gates pull requests that change the agents' instructions (#449)

### Changed

- Evals: `evals.yml` runs only by hand (no weekly schedule) until the baseline passes 60%, and every run's summary explains each case that did not pass with `shipmill evals explain` (error, failed graders, turns, cost, last message, and a harness or agent verdict), its artifact holding the session traces and each case's `.eval/gh.jsonl` (#950)

## [0.118.0] - 2026-11-07

### Changed

- The agents' evals no longer run on a pull request: `evals.yml` runs weekly and when the maintainer dispatches it, until the default branch's baseline passes 60% of its runs (D-71), and github-pr-triage waits on no `evals` check meanwhile unless one was dispatched for the head (#947)

## [0.117.5] - 2026-11-07

### Fixed

- github-pr-triage merges an accepted upgrade pull request when the maintainer answered in a session: the App's relayed `Decision by` answer naming a maintainer now counts as the upgrade's acceptance, as github-ship-watch already read it to open the pull request (D-70, S-014-16) (#932)
- Evals: the gh stub reaches the case's session. The session's sandbox can't read the checkout, and the `env.PATH` in the workspace's `.claude/settings.local.json` isn't applied to its shell, so the real `gh` still answered; the workflow now puts the workspace's copy of the stub first on `PATH` as the relative entries `.eval/bin:../.eval/bin:../../.eval/bin`. `shipmill evals check` refuses a case whose prompt opens with a slash command and that grades a `Skill` call, which can't happen there (#933)

## [0.117.4] - 2026-11-07

### Fixed

- Evals: every case records `shipmill autonomy --json` in `fixture/autonomy.json`, so an offline run answers the levels from the recording instead of reaching PyPI and reading the App as missing (#938)
- Evals: the eval shim answers `shipmill product show` from the case's `fixture/product-show/` recordings, and `product-intake/no-goal-not-proposed` records the forms intake runs, so an offline run reads the direction's goals instead of failing to reach PyPI (#941)

## [0.117.3] - 2026-11-07

### Fixed

- Evals: the 12 cases whose prompt opens with a `/shipmill:<skill>` slash command no longer fail every run on a `skill-loaded` grader, since the slash command puts the skill's text in the prompt and the session never calls the Skill tool; the grader stays in the cases that reach their skill by its description (#933)
- Evals: a case's session runs the offline `gh` stub and its `shipmill` and `uvx` shims, not the real ones, and its git works: the sandbox hid the checkout holding `evals/bin` and the shared clone's objects, so `.eval/gh.jsonl` stayed empty. `evals/scaffold.sh` now copies every object into the workspace, copies `evals/bin/` to `.eval/bin/`, and writes the workspace's `.claude/settings.local.json`, excluded from git, putting `.eval/bin` first on the session's `PATH` and its uv cache at `.eval/uv-cache` (#936)

## [0.117.2] - 2026-11-07

### Fixed

- Evals: every case runs its own `scaffold.sh`, which calls the shared `evals/scaffold.sh`, since `claude plugin eval` now refuses a `scaffold_script` outside the case's directory and ran no case; `shipmill evals check` refuses such a path, and a default-branch run where no case ran is never kept as the baseline, nor compared against when one was (#929)
- Evals: the workflow keeps the project's virtualenv under `$RUNNER_TEMP`, out of the checkout `claude plugin eval` scans as the plugin, which refused every case for the hard links uv made into `.venv` (#929)
- Evals: the workflow installs `bubblewrap` and `socat`, so Claude Code can confine a case's shell tool instead of refusing every case before a turn, and lifts Ubuntu's AppArmor limit on user namespaces only when `bwrap` can't create one (#929)

## [0.117.1] - 2026-11-06

### Fixed

- Gate: a handed item a full walk no longer finds loses its hand, so a pull request whose needs-decision question was answered goes to a session on the next tick instead of waiting out `retry_hours` (#926)

## [0.117.0] - 2026-11-06

### Changed

- Evals: `evals.yml` authenticates through Anthropic's Workload Identity Federation, trading the job's GitHub OIDC token for a short-lived Anthropic one, and reads no `ANTHROPIC_API_KEY` secret (#442)

## [0.116.0] - 2026-11-04

### Deprecated

- `[notices]` in `.github/shipmill.toml`: a config that sets it still loads, nothing reads it, and `shipmill doctor` warns naming D-69 and spec 021 until it is deleted (#921)

### Removed

- shipmill posts no notice on a fixed issue (D-69): `shipped.py` drops `--post`, `--install`, and the deployment notice, and reports which closed issues a release or a deployment fixed, with `--json` printing one object per issue (`number`, `tag`, `stage`, `source`); the watch reports no UNANNOUNCED or REQUESTER_CONFIRMED, the gate walks seven tiers without the notices tier, a stable promotion's plan reason counts no confirmed requesters, and metrics' issue to release runs from the issue to the stable release that shipped the pull request closing it; comments already posted stay (#921)

## [0.115.0] - 2026-11-03

### Changed

- product-intake's `intake_state.py --plans` reads a comment by the `--bot-login` whose first line is the needs-decision relay (``Decision by `@<login>`, relayed by Claude Code``) as the maintainer's answer to a goal plan when the login is a maintainer given with the new `--role` flags, newer than the plan's newest revision, its accept, decline, or edit read from the next line; `watch_state.py` passes its `--role` flags through, and the skill relays an answer given in the session (D-68) (#917)

## [0.114.0] - 2026-11-03

### Changed

- An agent never parks a pull request as a draft, and a draft the App opened no longer stalls once its session ends (D-67): `watch_state.py` reports it as AGENT_DRAFT, a session's item in the gate's pull-request tier, once its needs-decision question is answered and no hold comment on it names an open item (AGENT_DRAFT_HELD until then), `triage_state.py` reads its issue as AGENT_DRAFT or AGENT_DRAFT_HELD instead of IN_PROGRESS, `pr_gate.py`'s `draft:` line tells the App's own draft from a person's (still exit 8), and a quiet gate tick lists open drafts instead of reading "no open pull request" (#914)

## [0.113.0] - 2026-11-03

### Added

- Two config upgrades retire deprecated keys (spec 047): `drop-agents-prs` deletes `[agents] prs`, which the gate ignores, and adds nothing; `drop-roadmap` deletes the `[roadmap]` table and, when `[agents]` exists and sets no `wip`, moves `[roadmap]`'s `wip` there, which turns that limit on. Each keeps every other line of `.github/shipmill.toml`, is the migrating upgrade of its entry in `shipmill deprecations`, and so is proposed by the gate's sweep in every repo that relies on the key. `shipmill upgrade --apply`, `--json`, and the upgrade's issue show the lines an edit takes out (`removed_lines`, with `dropped` and `into` in `--apply --json`, and `drops` and `into` in `upgrade --json`) (#911)

## [0.112.0] - 2026-11-02

### Added

- `shipmill deprecations [<id>]` lists, for each deprecated config key or reading, the connected repos whose config on the default branch still relies on it, each with its migrating upgrade's state (`issue #N open`, `asked, waiting`, `not now`, `declined`, `pull request #N open`, or `not proposed`), or `none of N repos`; it reads the repos of this host's gate jobs, or `--repo owner/name` and `--fleet <file>`, with `--host` adding the gate jobs' back, and `--json` prints one object. It exits 1 when a repo relies on one and 2 when a repo can't be read, and `docs/release-lanes.md` gives the steps to retire a key on its output (spec 047, D-63) (#906)

## [0.111.0] - 2026-11-02

### Added

- `shipmill gate`'s sweep proposes config upgrades as the App (spec 047), every `[agents] sweep_hours`, before its own read, so a repo that releases rarely still hears of one: it runs `shipmill upgrade --propose` in-process for the config at the default branch's head and its `[autonomy] upgrade` level, writing the same one issue per upgrade the release workflow's `upgrade` job does. Without `[agents] app_id` it writes nothing, and `shipmill status` lists the pending upgrades with their `--apply` command. The swept tick's decision line names the outcome (`upgrades: 1 opened`), `sweep.json` keeps it under `upgrades`, and a failed proposal fails no tick: `shipmill factory`'s `gate` line reports it with its fix, the App's `issues: write`. `--dry-run` says what it would propose and writes nothing (#904)

## [0.110.0] - 2026-11-02

### Changed

- `shipmill upgrade --propose` never moves an upgrade issue backwards when two shipmill releases propose on one repo (spec 047): it leaves the title, body, and labels of an issue whose marker records a version newer than its own catalogue's version of that upgrade, compared in version order (0.9.0 before 0.10.0), and reports it `unchanged`; an open issue whose marker names an id it neither offers nor has withdrawn stays open and unchanged and is not listed. A marker whose version shipmill can't read counts as not newer, and the run rewrites it as before (#903)
- Deprecated config keys and readings are catalogued in `src/shipmill/deprecations.py`: `[agents] prs`, the `[agents] prompt` reading of `land`, `[roadmap]`, and `[agents] credit`, each with the release that deprecated it, its replacement, its migrating upgrade (`agent-autonomy` for spec 040's two), and a check over the parsed config; `shipmill doctor`'s deprecation warnings come from it, with the same text, row, and WARN as before (spec 047) (#905)

## [0.109.0] - 2026-11-02

### Added

- The ship watch reports an approved spec nobody split (spec 053): an ISSUES row `SPEC_UNSPLIT S-NNN <title> (docs/specs/NNN-<slug>.md): approved, no build issues, no open issue follows it`, with `/shipmill:github-issue-triage <owner/repo>` as its fix, for a spec on the default branch that is `approved`, lists no build issue, and that no open issue follows (none links its file in its body, none reads BLOCKED or UNBLOCKED on the pull request that added it); `shipmill gate` takes it up in tier 6, `shipmill status` lists it as `to split`, `triage_state.py --json` prints the spec files an open issue's body links as `specs`, and the spec gate opens a spec pull request with `shipmill spec open` and says how triage finds or files the feature issue and splits such a spec (#897)

## [0.108.0] - 2026-11-02

### Added

- `shipmill spec open docs/specs/NNN-<slug>.md --issue N [--with PATH]... [--body-file FILE]` opens a spec's pull request that the spec gate can follow (spec 053): it checks first, and on any failure exits 2 and writes nothing. The checks: the path's shape, `specs.py check`, status `approved`, `--issue` an open issue of the repo and not a pull request, no `spec/NNN-<slug>` on origin, and the App available as `shipmill gh` reads it. It then pushes `spec/NNN-<slug>` from origin's default branch with one commit of the spec and each `--with` path, without touching the working tree. It opens the pull request `Spec NNN: <title>`, whose body starts with `Spec for #N`, and comments the feature verdict on #N with the hold line `On hold: the build waits on <owner/repo>#<PR>, the spec PR.`. Every GitHub call goes through `shipmill gh`. Without `--issue` it exits 2 asking for the feature issue, which it never files itself (#895)
- A spec pull request names its feature issue (spec 053): `pr_gate.py` reads a ready pull request that adds `docs/specs/NNN-<slug>.md` as REFUSED, exit 6, with a `spec: names no feature issue` line, when no line of its body starts `Spec for #N` naming an open issue of the repo, whoever opened it and even with `--maintainer-accepted`; a pull request that only edits, renames, or copies a spec isn't checked (#896)

## [0.107.1] - 2026-11-02

### Security

- The config's `branch` must be a name git's branch-name rules accept (no leading `-`, `..`, spaces, control characters, `~ ^ : ? * [ \`, `@{`, and so on): one they refuse stops the config from loading, naming `branch`, and the gate's refresh passes the branch to git only inside a `refs/heads/` refspec, so a branch such as `--upload-pack=...` is never read as a git option (#889)
- The ship watch's state script passes the landing branch to `git fetch` only inside a `refs/heads/` refspec, and refuses a config `branch` that git's branch-name rules refuse, so a `branch` such as `--upload-pack=...` is no longer read as a git option (#892)

## [0.107.0] - 2026-11-02

### Added

- Each `shipmill gate` tick catches the local default branch up to `origin/<default>` by fast-forward only, so the maintainer's checkout no longer stays behind until someone pulls (D-66): `git fetch origin <default>:<default>` when no worktree has it checked out, and `git pull --ff-only` in the main checkout when it has it checked out, its tree is clean, and the branch is only behind. A dirty tree, a branch checked out in another worktree, or one ahead or diverged changes nothing and stays in `shipmill status`. The tick prints `catch-up: main 3 commits → origin/main` (a dry run: `would catch up: ...`), `--json` adds `"catch_up"`, a failure prints `catch-up failed: <first line>` and never fails the tick, and `[agents] catch_up = false` turns it off (#886)

## [0.106.0] - 2026-11-02

### Changed

- The shipmill-setup skill, `docs/flow.md`, and the README describe the three authoring modes (autonomous, assisted, operator), `[agents] author`, and `shipmill app-login`, each person's own opt-in, and who the decider is; the setup skill reads `[agents] credit` as deprecated in favour of `author = "app"`, and spec 051 is built (#869)

## [0.105.0] - 2026-11-02

### Added

- With `[agents] author = "decider"`, an issue or pull request `shipmill gh` writes as the decider keeps the agent marker `<!-- shipmill:agent -->` as its last line and ends its text with ``Opened by an agent through shipmill, on `@<login>`'s decision.``, from `--body` or `--body-file` alike and never twice; a merge written as the decider passes `--author-email <id>+<login>@users.noreply.github.com`, the id from the GET /user that already checks their token, and ends its body with spec 049's trailers for every other decider and then one `Co-authored-by` for the App's bot. A write that goes as the App gets neither, and `triage_state.py`, `watch_state.py`, and the credit read such a record as an agent's, never as that person's decision, filing, or answer (#868)

### Fixed

- With `author = "decider"`, two `shipmill gh` runs that refresh the same expired token at once no longer log the person out: GitHub refuses the second refresh because refresh tokens are single-use, so that run re-reads the stored file and writes with the token the first run saved, deleting the file only when it still holds the refused refresh token; a file deleted meanwhile (by `app-logout`, or the other run) writes as the App instead of crashing on the missing file (#882)

## [0.104.0] - 2026-11-02

### Added

- With `[agents] author = "decider"`, `shipmill gh issue create`, `pr create`, and `pr merge` run with the decider's user access token stored by `shipmill app-login`, refreshed first when it has expired, and as the App after one stderr line saying why when there is no decider, no stored token, or a token GitHub refuses; a refused refresh deletes the stored file, and every other command stays the App's. The refresh sends the App's client secret from `~/.config/shipmill/app-<app_id>-client-secret`, which you put beside the App's key with mode `0600`; without that file it refreshes without the secret, and a file wider than `0600` or empty makes the write go as the App, keeping the stored token. `shipmill doctor`'s `author` row says in assisted mode whether that file is there and its mode, a WARN when it is missing, too open, or empty, never reading it. `shipmill gh issue create --decided-in <n>` names the issue or pull request that decided it, and the flag never reaches gh (#866)

## [0.103.0] - 2026-11-01

### Changed

- Docs: spec 052 (a refused config key stops only its feature) is built, each criterion verified on the default branch (#575)
- Gate: a tick that reads a config whose `[agents]` sets a refused key runs as it would without it; its decision line ends with `; refused: <key> (spec NNN)` for each, `tick.json` and `shipmill gate --json` list them under `"refused"`, and the tick is never an ERROR tick (spec 052) (#861)
- Docs: `docs/release-lanes.md` says how shipmill retires a config key: a refused key turns off only its feature, refusing one is the maintainer's decision under D-63 no sooner than 14 days after its deprecating release (D-64), and a refusal is an entry in `src/shipmill/refused.py`; the `min_soak_days` and `plugin_update` paragraphs no longer describe an exit 2 (spec 052) (#862)

### Added

- A refused config key now shows where you look: `shipmill doctor` prints a FAIL row named `refused` with its message, beside a PASS `policy` row, and runs every other check; `shipmill status` prints a FAIL row with the key's fix; and every `--json` that prints an object (`decide levels`, `decide classify`, `autonomy`, `roles`, `milestones`, `factory`, `gate`, `app-install`, `upgrade --apply`) carries a `"refused"` list of `{"key", "spec", "off", "fix"}`, empty without one (spec 052) (#860)
- `shipmill doctor` prints an `author` row naming the mode of `[agents] author` (spec 051): `app`, `decider` with the logins that stored a token through `shipmill app-login` on this host, or `unset` with the deprecated `credit` reading (#867)

## [0.102.0] - 2026-11-01

### Changed

- A refused config key stops only the feature it configures (spec 052, D-64): a config that sets `[lanes.stable] min_soak_days` or `[agents] plugin_update`, whatever its value, now loads with the key dropped instead of exiting 2, and every command that loads the config prints `shipmill: refused: <message>` once on stderr, its stdout and exit code otherwise unchanged. While `min_soak_days` is set the stable lane is off: `shipmill plan` says `stable: off: <message>` and plans no stable release, and `shipmill plan --lane stable` exits 2 with the message; the dev and rc lanes plan as before. `plugin_update` turns nothing off. A key shipmill never knew still exits 2 (#859)
- `AGENT_AS_PERSON` in `shipmill doctor` and `shipmill status` skips an agent-marked record a person authored through the repo's App, whose `performed_via_github_app` id is `[agents] app_id` (spec 051's assisted mode), and still flags one a person's own token or another App made; GraphQL doesn't expose the field, so each record the search would flag is read once more with `gh api`, and one that can't be read that way stays flagged (#865)

### Added

- `[agents] author` in `.github/shipmill.toml` takes `"app"` or `"decider"` and needs `[agents] app_id`; with it set, `shipmill gh pr merge` names who decided the pull request in `Co-authored-by` whatever `[agents] credit` says, and `shipmill doctor` warns that `author` replaces `credit`. `credit` alone keeps its reading with a deprecation warning naming `author = "app"`, and a config with neither merges as before. Both values write as the App for now (spec 051) (#863)
- `shipmill app-login` lets the repo's App write as you (spec 051): it runs GitHub's device flow for the App in `[agents] app_id`, prints the verification URL and the one-time code you enter on github.com, and stores your user access token and refresh token in `~/.config/shipmill/user-<app_id>-<login>.json` with mode `0600`, printing the login it stored; an App with device flow off exits 2 naming its "Enable Device Flow" setting. `shipmill app-logout <login>` deletes that file and revokes the token when `SHIPMILL_APP_CLIENT_SECRET` is set, and otherwise, or when GitHub refuses, says to revoke the App under your GitHub settings (Applications, Authorized GitHub Apps). Nothing writes with the stored token yet (#864)

## [0.101.0] - 2026-10-31

### Changed

- With `mode = "off"`, `.github/shipmill.toml` may leave out `[changelog]`, `[bump]`, `version_files`, and `[lanes]`, so a repo that uses only the agent side loads in `shipmill doctor` and the gate; a table that is there is checked as before, a command that releases exits 2 naming the table it needs, and doctor notes each one left out, such as `releases off (mode = "off"): no [changelog]`; under `mode = "release"` or `"dry-run"` they stay required with the same messages (#856)

## [0.100.2] - 2026-10-31

### Fixed

- Gate: an answer relayed from a session (`Decision by @<login>, relayed by ...`, the label removed) reads as answered, so the gate takes it up rather than asking again, on an upgrade issue, a direction issue, and any other issue (#849)
- A repo that uses only the agent side (`mode = "off"` and no release workflow) runs a gate: the ship watch reads it as having no release bot (`BOT_NONE`, `releases off`) instead of stopping with `neither release.yml nor release-bot.yml calls a bot`, and `shipmill doctor`'s `workflow` check passes with a note that no release workflow is needed; a missing release workflow under `mode = "release"` or `"dry-run"` still stops the watch and fails doctor (#852)
- A pull request that is a person's item (labelled `role:<name>` or `human`, with an assignee), such as one the maintainer holds for their own merge, now waits on that person: `watch_state.py` lists it as `WITH_PERSON #N (@login)` in a new PRS_PARKED row instead of PRS_OPEN, so the gate's tier 3 starts no session for it every `retry_hours`; the gate's in-flight line says `1 waits on @login (#N)` instead of `waits to land`, and `shipmill status` lists it on the parked line. Taking up a "hold: I merge it by hand" answer on a pull request labels it `role:maintainer` and assigns the maintainer. `watch_state.py`'s error line for a failed command names the whole command, its endpoint included, with gh field and header values left out (#853)

## [0.100.1] - 2026-10-31

### Fixed

- The gate's launchd job gives uv 8 HTTP retries (`UV_HTTP_RETRIES`, about a minute), so the first tick after a FileVault login still reaches PyPI, and a run whose uvx found no network (uv's `Failed to fetch` on a DNS or connect error) reads `offline at last tick, next in N min` with `launchctl kickstart` as its fix instead of STUCK `failed: exit 2`; run `shipmill launchd <repo>` again to give an existing job the retries (#848)

## [0.100.0] - 2026-10-30

### Changed

- `github-issue-resolve` and `github-pr-triage`'s reviewers prove a fix with the cheapest check that fails on the old code, by a new test gate (`references/test-gate.md`): an existing test that fails on the revert, the repo's type checker, or a strict model at the boundary, and a new regression test only when none of them catches the bug; the PR's Test plan names the proof and shows it failing (#838)
- A headless gate session's rule of one allowlisted command per Bash call names the form that passes: set a variable with `uv run env VAR=value <command>`, never a `VAR=value uv run` or `env VAR=value` prefix, and import the package through `uv run pytest`, not `PYTHONPATH=.`; the implementer and reviewer briefs, `github-issue-resolve`, and the needs-decision reference carry it (#842)
- `watch_state.py`'s full report makes fewer `gh` calls: the comments of the pull requests labelled needs-decision or decided, open and closed, are one GraphQL query per 50 items instead of one REST read each, and the postmortems folder and its files' texts are one query instead of a listing and a read per file; on shipmill's own repo a run went from 45 calls in 54 s to 37 in 46 s, with the same rows (#842)

## [0.99.0] - 2026-10-30

### Fixed

- The `shipmill status` tests run git without the host's config, so S-008-3's origin check passes under the gate, whose agents rewrite SSH remotes to https (#833)

### Changed

- Tests: the schedule check's reading of a workflow's crons is pinned at its boundaries (minute 60, hour 24, weekday 7 as Sunday), `needed` at the 366 days after the given date, and a policy window at `24:00` or `07:60` at its `is not a time of day` error (#835)

## [0.98.1] - 2026-10-30

### Fixed

- `shipmill gate` no longer reads a headless session as dead from an authentication failure when only a tool's result or an assistant message in its stream-json log quotes one, such as a session that read `src/shipmill/gate.py`: the check reads only the log's lines that aren't events and its `result` events' text; a text log written before spec 048 is read as before (#822)

## [0.98.0] - 2026-10-29

### Changed

- `shipmill factory`'s gate line reads the gate's `tick.json`: a failing tick shows `failing since <since> (<count> ticks): <action>: <reason>` with the gate's own fix in place of `failed: exit 2` and `tail -n 50 <log>`, a STALLED tick is a problem with its fix, and a RUNNING tick names its session's item, how long it ran, and when its log last grew; `shipmill status`'s factory line shows the cause first, waiting on you for CLAUDE_AUTH, GITHUB_AUTH, and HOOKS_FAILED and STUCK for an error or STALLED. A `tick.json` the log's last line isn't from is ignored, and one that can't be read is the gate check's error (#817)

### Added

- `shipmill gate`'s QUIET line ends with what is in flight: the open pull requests waiting on CI, waiting to land, and failing CI, the last landed pull request, and the last session that ended with a result (`last-result.json`), all from the change check's one query, which now also reads the default branch's last 10 commits' merged pull requests; `--json` and `tick.json` carry it as `in_flight` (#818)
- `shipmill factory`'s gate line reads `quiet: <the in-flight summary>` from a current QUIET `tick.json`: the open pull requests waiting on CI, waiting to land, and failing CI, the last landed pull request, and the last session that ended with a result, aged to now, with no problem (#828)

## [0.97.0] - 2026-10-29

### Added

- `shipmill gate` says why a tick failed where status can read it: every real tick writes `tick.json` beside `gate.json` with its decision, or `ERROR` and a shipmill error's first line, its fix, and since when and how many ticks in a row failed; a failing tick (`CLAUDE_AUTH`, now the login's too, `GITHUB_AUTH`, `HOOKS_FAILED`, or a shipmill error) exits 2, every other tick 0 (#816)

## [0.96.0] - 2026-10-29

### Added

- `shipmill gate` checks the GitHub identity a session writes as before it starts one: on a LAUNCH, after the Claude Code preflight, it mints the App's installation token and reads the repo with it (never cached), or reads `gh api repos/<repo>` as the host's login without an App. A failure, or a failing App check before the state read, is the new `GITHUB_AUTH` decision with the reason and fix spec 048 gives, starts and stops no session, and exits 2 as the bare App check error did (#813)
- `shipmill gate` stops a hung headless session: one whose log hasn't grown for the new `[agents] stall_minutes` (30 by default, 0..1440, 0 never) reads `STALLED`, gets SIGTERM to its process group while its start time still matches `gate.json`, starts nothing, and its item is retried after `retry_hours`; `shipmill gate --json` adds `running` (session, item, minutes, `log_grew`) on RUNNING and STALLED (#815)

### Changed

- A RUNNING tick names the session's item, how long it has run, and, for a headless session, how many minutes ago its log last grew; `gate.json` records the launch's item, and one written before reads `item not recorded`. Headless sessions start with `--output-format stream-json --verbose`, so their log grows while they work, and a session ended with a result only when its log's `result` event has `is_error` false; a log written before is read as before (S-048-14, S-048-15, S-048-17) (#814)

## [0.95.0] - 2026-10-29

### Changed

- Config deprecations no longer end on a release count (D-63): `[agents] prs` and `[roadmap]` keep loading with a `doctor` warning, and a config that sets none of `triage`, `fix`, and `land` keeps reading `land` from `[agents] prompt` ("merge when green" or "land"), so a connected repo that never took the `agent-autonomy` upgrade keeps landing. The warnings name the replacement instead of a release that refuses (#735)
- The relayed answer's first line, ``Decision by `@<login>`, relayed by <agent>``, and the direction pull request's ``Direction from `@<login>` in #<issue>`` line name the login in a code span, so they no longer email the person (D-61); spec 012's S-012-6 and spec 034's S-034-9 say so, and a `Decision by` line with the login bare still reads as the answer (#771)

## [0.94.0] - 2026-10-29

### Changed

- `shipmill gh` ends every body it creates with the agent marker `<!-- shipmill:agent -->`, after a blank line, as the App and as the host's login: `issue create`, `issue comment`, `pr create`, `pr comment`, `pr review` (an `--approve` alone gets the marker as its body), `issue|pr close|reopen --comment`, and `gh api` creates of issues, pull requests, comments, review comments, replies, and reviews (their `body` field, or one holding the marker alone); a body that carries the marker already gets no second one. Those creates with no `--body` or `--body-file`, with `--web`, `--editor`, or `--edit-last`, a `gh api` create with `--input`, a `gh api graphql` mutation that writes a body (a create or an edit, such as `updateIssue`, naming the REST form), and a marked body over 65,536 characters exit 2 before gh runs; the release and operate workflows' issues and comments end with the marker too, a cut body included (spec 050) (#797)
- The github-issue-triage skill's `chains.py link` appends its `Depends on` line through REST, `gh api -X PATCH repos/<owner>/<repo>/issues/<n> -F body=@<file>`, instead of GraphQL's `updateIssue`, which `shipmill gh` now refuses; the body stays byte for byte, and `--no-text` and the `text only:` fallback are unchanged (spec 050) (#797)
- `shipmill gh` keeps the origin of every body it edits: `issue edit` and `pr edit` with `--body` or `--body-file`, and `gh api -X PATCH` on an issue, pull request, comment, review comment, or review with a `body` field, first read the record's current body with the same identity (the App's token, the host's login, or the `--product` token), then hand gh the new body ending with the agent marker when the current one carries it and with any marker removed when it doesn't, so an edit never marks a person's record nor unmarks an agent's. An edit whose current body can't be read, one that names no single issue or pull request by number or URL, and a `gh api -X PATCH` edit with `--input` exit 2 and the edit doesn't run; an edit without a body flag reaches gh as given, with no read (spec 050) (#798)
- The skills' scripts (`chains.py link`, `shipped.py --post`, `setup_state.py --fix`) write through `shipmill gh` in every repo whose `.github/shipmill.toml` has an `[agents]` section, with or without `app_id`, so a write without an App goes out as the host's login with the agent marker under `identity = "host"` and exits 2 otherwise; plain `gh` is left for a repo with no config or no `[agents]` (#799)
- `triage_state.py` and `watch_state.py` no longer read a comment carrying the agent marker `<!-- shipmill:agent -->` on any line, or a deleted account's comment, as a reply to a needs-decision question or as a veto, so without the App an agent's comment after the question no longer reads as the maintainer's decision (spec 050) (#800)
- Credit: with `credit = "decider"`, an issue, reply, or approving review whose body carries the agent marker `<!-- shipmill:agent -->`, or isn't a string, names no decider, while the App's `Decision by @<login>` relay still names `<login>`, as spec 050 has it (#801)
- `shipmill doctor` and `shipmill status` flag, under AGENT_AS_PERSON, a person's issue, pull request, or comment whose body carries the agent marker `<!-- shipmill:agent -->` on any line, and the needs-decision protocol, the spec gate, the triage rubric, and `docs/flow.md` say a record carrying the marker is never a reply, a veto, or the maintainer's filing; a decision answered in the session is relayed with its `Decision by` line with or without the App (#802)

## [0.93.0] - 2026-10-29

### Added

- `[agents] credit = "decider"` also credits, after the approvers: the trusted answerer of a needs-decision question on the pull request, an issue it closes, or that issue's parent (a reply after the question's marker, or the login an App comment's `Decision by @<login>` line names), the trusted author of an issue it closes or of that issue's parent, and whoever with write, maintain, or admin permission added `planned` to an `opportunity` issue it closes or to that issue's parent; each person once, the first record naming them giving the stderr line's reason (spec 049) (#786)
- `shipmill doctor` prints a `credit` row for a repo with `[agents]`: `decider` when `[agents] credit = "decider"`, `off` otherwise; the shipmill-setup skill and the flow guide name the key, its `"off"` default, and that a `Co-authored-by` trailer it adds means the person decided the change, not that they wrote it (spec 049) (#787)

## [0.92.0] - 2026-10-29

### Added

- `[agents] credit = "decider"` (off by default): `shipmill gh pr merge` names each trusted person whose latest review approved the pull request in a `Co-authored-by: <name> <<id>+<login>@users.noreply.github.com>` trailer after the body the merge would have had (the given `--body` or `--body-file`, else GitHub's default for the repo's merge message setting), so the merge shows on their profile; bots, the App, and the pull request's author never get one, a stderr line names each decider in a code span, and `shipmill gh api -X PUT .../pulls/<n>/merge` exits 2 naming `shipmill gh pr merge <n> --squash` instead (spec 049) (#785)

## [0.91.0] - 2026-10-28

### Changed

- The skills' GitHub text mentions a login bare, which GitHub turns into an email, only in a needs-decision question, a person's hand-off, and a notify decision's decided comment (D-61); every other template names it in a code span (`` `@login` ``): the verified, close, and check-waiting lines, an upstream report's verdict without a coordinator, a login named inside a question, and an upgrade pull request's `Accepted by` line. Each skill that posts states the rule, and the readers (`Decision by`, `triage_state.py`'s check-waiting login) take both forms, so older comments read as before (#771)

### Fixed

- In a product, github-issue-triage's coordinator files a component's part of a home-repo feature only after the spec pull request merges and never holds a component issue on a home-repo item (D-60); a component's `triage_state.py --home <owner/home>` reads a hold on a home item it can't read (`:unknown`) as BLOCKED with the note `the coordinator's hold on the home <owner/home>: waits for the coordinator, ask nobody`, and the skill leaves such an item rather than asking the maintainer whether the home's spec merged (#773)

## [0.90.0] - 2026-10-28

### Changed

- shipmill-setup's `setup_state.py --fix` now removes a committed `shipmill@shipmill` from `.claude/settings.json` in a repo whose `[agents] plugin` is `"host"` (the default): it deletes the `enabledPlugins` entry and, when no other enabled `<name>@shipmill` uses it, the `shipmill` marketplace, keeps every other key and the file's indent, and deletes the file when nothing is left; set `plugin = "repo"` to keep it (D-59) (#778)

## [0.89.1] - 2026-10-28

### Fixed

- The test that doctor asks origin, not the clone's refs, no longer fails under git 2.56, whose push to origin's URL also pruned the stale `origin/shipmill` the test sets up (#770)
- The Feature verdict's hold line in github-issue-triage's comment templates is now a whole sentence that names the spec PR alone, and the templates and the spec gate say that context such as the issue the spec is for goes in a sentence of its own; an agent that finished the old line with the parent issue held a part on its own parent (#772)

## [0.89.0] - 2026-10-28

### Changed

- The gate's change check reads each watched workflow's own 10 newest runs (the release workflow and each `[operate]` workflow), concurrently when there are more than two, instead of the repo's 100 newest runs of every workflow: a quiet tick spends about 2 s less on it, and a release run that finished behind 100 newer CI runs is now seen as a change (#762)
- `shipmill gate --dry-run` follows the prune's schedule, every `prune_hours`: when a prune isn't due it judges no worktree and prints `prune due at <time>`, so a dry run no longer spends most of its time judging worktrees or lists removals a tick wouldn't make; when one is due it lists `would prune` as before, and `--json`'s `"prune"` adds `"due"` and `"at"` on a dry run (#763)
- Plugin: a repo's `PLUGIN_SHADOWING` row in `doctor`, `status`, the setup checklist, and the watch counts only the project- and local-scope installs keyed on the repo's checkout, its linked worktrees, or its gate checkouts; `shipmill factory` still counts every one on the host, so a stray install is reported once, there (#764)

## [0.88.0] - 2026-10-27

### Changed

- shipmill's own config turns on agent-autonomy: `[autonomy]` sets `triage`, `fix`, and `land` to `act`, the levels its gate runs at today, so they no longer come from `[agents] prompt` (#684)

## [0.87.1] - 2026-10-27

### Fixed

- A parent issue or `upstream` report whose `## Check` the maintainer chose to run by hand ("leave it open") no longer starts a gate session every tick: the session posts a `<!-- shipmill:check-waiting -->` comment naming who answered, and `triage_state.py` reads the parent as WITH_PERSON (`check waiting on @login`) and `upstream_state.py` the report as ASKED, neither an action, until a child closes or a check-failed or verified comment follows (#740)

## [0.87.0] - 2026-10-27

### Added

- github-ship-watch: `watch_state.py --tier N` prints one of the gate's eight work tiers and `--sweep` the timed sections, neither with a host or report-only row, and `--known FILE` takes what the gate's change check read already; github-issue-triage's `triage_state.py --label` reads only the open issues carrying a label (spec 046, #756)

### Changed

- Gate: a tick checks GitHub for a change first (one GraphQL query and one read of the newest runs, against the cursor in `cursor.json`) and reads nothing more when nothing changed; on a change it walks the eight work tiers in order and hands a session the first item no session was handed within `retry_hours` (`handed.json`), with its tier and fix line, so one stuck item never holds back the next. The timed sections come from a sweep every `[agents] sweep_hours` (default 6); `--json` adds `walk` and `item`, and `--walk` and `--sweep` force them (spec 046, #757)

## [0.86.0] - 2026-10-27

### Changed

- `shipped.py`, and with it `shipmill status` and the gate's watch tick: the commits' pull requests are read 50 commits per GraphQL query and the closed issues 50 per query, in place of one call each, about 30 s less on a range of 30 commits; the plan, the notices posted, and the note for a number with no issue or pull request are unchanged (#754)

## [0.85.1] - 2026-10-27

### Fixed

- Tests: shipmill's own config can take a config upgrade, `[autonomy]` keys or a raised `requires`, without failing CI (#684)
- Product intake: `plans.py check` reads a direction whose goals carry a `measure:` line (spec 027) instead of refusing every plan body before reading it (#749)

## [0.85.0] - 2026-10-27

### Changed

- Spec 040, the agent stages in `[autonomy]`, is built: its Verification section says how each criterion was checked (#655)

### Fixed

- `shipmill status` no longer exits 2 with no report when one of the host's own reads fails (`claude agents --json`, `claude plugin list`, or the marketplace's latest release): it reads the sessions and shipmill sections on their own, as `shipmill factory` does, so the failure is that check's error on the `factory` line, the verdict reads STUCK, and every other line still prints; `watch_state.py --no-host` leaves those rows out of the full run (#745)

## [0.84.0] - 2026-10-27

### Added

- The skills follow the agent stages' `[autonomy]` levels (spec 040): github-issue-triage, github-issue-resolve, and github-pr-triage read their stage's effective level with `shipmill autonomy --json` before their first write, so under `propose` a verdict is posted as a `Proposed verdict`, a plan as a `Proposed plan`, and a green pull request is labelled `shipmill-ready` for a person to merge, under `observe` they write nothing, and an open `shipmill-hold` issue lowers every `act` to `propose` however the session started; a prompt's "merge when green" never raises `land`. shipmill-setup's Scope step becomes an Autonomy step offering four profiles that write every stage key, and the eval suite gains a case for each, with `shipmill autonomy` answered from a case's fixture (#665)
- `chains.py show` marks each open issue on a dependency cycle `CYCLE (a -> b -> a)`, its shortest loop from the least reference (`"cycle"` in `--json`, null on every other row), ends a row whose issue has a malformed `Depends on` line with `MALFORMED_DEPENDS line <n>: <the line>` (`"malformed"` in `--json`), and exits 1 for either; `chains.py link` refuses, before any write, a link that would close a cycle, with `closes a cycle:` and the loop (spec 041) (#715)
- `triage_state.py` reads CYCLE, an action, for an open issue on a cycle of the repo's open issues whose holds it reads, its note `cycle <loop>`; the others on a loop wait as BLOCKED, `cycle <loop> waits on owner/repo#N`, while one of them reads MALFORMED_DEPENDS or is labelled `needs-decision`. github-ship-watch counts CYCLE and MALFORMED_DEPENDS as triage actions and reports CHAIN_CYCLE, a person's action, once per cycle through another repo's items; `shipmill status` and `fleet.py` count both (spec 041) (#716)
- The coordinator's `upstream_state.py` reads an `upstream` report with a `## Check` whose children all landed as VERIFY_DUE in place of CLOSE_DUE `completed`, and as CHECK_FAILED after a trusted `<!-- shipmill:check-failed -->` comment newer than its newest child close; both exit 1, and the watch's UPSTREAM_DUE row names them, so the report closes when its fix is seen in production (spec 042) (#718)
- github-issue-triage describes a parent's `## Check`: it closes the parent only once the check holds in production, with the verified comment; on a failure it posts the check-failed comment and files the fix as a new child; a check it can't run goes to the maintainer; a check never writes to production. The spec gate asks for a check on a feature issue whose build deploys and then leaves `Fixes #<feature>` out of the last build pull request, and an `upstream` report may carry a check for its coordinator (#719)
- shipmill-setup's `setup_state.py` reads a Product row: with `[agents] app_id` and no `[product]`, it lists the owner's repos whose `.github/shipmill.toml` sets the same `app_id` as `PRODUCT_SIBLINGS`, or `PRODUCT_LISTED` with the `home` line to write when one of them lists this repo in `[product] repos`; `PRODUCT_OK` otherwise, and `--fix` leaves the row (#721)
- shipmill-setup has a Product step under The gate: it asks whether the repo is one of several making up a product, writes this repo's half (`[product] repos` in the home, `[product] home` in a component, `[product] standalone = true` when it stands alone, or the `home` a `PRODUCT_LISTED` row names, with no question), prints the line each other repo needs to run `/shipmill:shipmill-setup <repo>` in its checkout, and relays doctor's product lines with their fixes; its description names connecting several repos as one product, and an eval case covers it (#722)
- `shipmill factory` reports this host's machinery for the repo, one line per check (the gate's launchd job and log, its sessions, the GitHub App, the shipmill installs, the checkout, and the worktrees, with a line and its fix per kept shipmill worktree over 7 days old), each check run on its own, so one that fails prints `ERROR: <its first line>` and the rest still run; exit 1 on a problem, `--json` for one object. `shipmill status` keeps to the pipeline: one `factory` line replaces its gate, github app, and shipmill lines, a factory check that fails makes the verdict STUCK without stopping the report, and github-ship-watch no longer runs `shipmill worktrees` or prints `WORKTREE_STALE` (spec 044, #731)

### Changed

- `shipmill gh` in a repo without `[agents] app_id` now refuses a write with exit 2, naming the repo and the two ways to allow it, and still runs a read as your `gh` login; set `[agents] identity = "host"` to let the repo's writes go as your login, or pass `shipmill gh --as-host` for one call a person approved (spec 037) (#700)
- Specs 002 and 011 say spec 044 moved the kept worktrees' report, `WORKTREE_STALE`, to `shipmill factory` (#731)
- `shipmill gate` prunes landed worktrees after the tick's decision and any launch, only every `[agents] prune_hours` (default 6, 0 for every tick, recorded in the state directory's `prune.json`), and a prune that fails prints `prune failed: <first line>` and leaves the decision, the launch, and the exit code as they are, so one failing `gh` query no longer stops every tick; `--json` gains `"prune": {"ran", "error"}`, `shipmill factory` gains a `prune` line, and a failing prune counts on `shipmill status`'s `factory` line without changing the verdict (spec 045, #741)

## [0.83.0] - 2026-10-27

### Changed

- Plugin: one install of `shipmill@shipmill` at user scope (spec 039). Every fix shipmill prints names `--scope user`, never a per-folder update or reinstall; `doctor`, `status`, the setup checklist, and the gate's tick report every project- and local-scope install on the host as one `PLUGIN_SHADOWING` row; and the new `shipmill plugin-clean` lists them, and with `--apply`, from a person's terminal only, removes them while restoring each folder's `.claude/settings.json` and `settings.local.json` byte for byte (#701)
- A `Depends on` line holds only on the references of its strict shape (`Depends on[:] #1, #2 and owner/repo#3`, issue or pull URLs, `#{B1}` placeholders), never on one in a note after ` (`, `;`, or ` — `, and never inside a code fence; a line that names a reference in any other shape still holds on all of them and reads the new triage state MALFORMED_DEPENDS, an action, until a session rewrites it, and `chains.py link` appends a strict line when the only mention is in a note (spec 041) (#714)

### Fixed

- `suite_lock.py` holds a slot until the suite itself exits, so killing the wrapper no longer lets a second suite start beside one still running, and on Windows every process locks the same byte of a slot's file (#713)

### Added

- A parent issue with a `## Check` section reads VERIFY_DUE, not UNBLOCKED, once its sub-issues close, CHECK_FAILED after a trusted `<!-- shipmill:check-failed -->` comment newer than its last hold's close, and, closed by a pull request, a commit, or the session's bot without a trusted `<!-- shipmill:verified -->` comment, VERIFY_CLOSED instead of SUSPECT_CLOSE, so it closes when its result is seen in production, not when its last child merges (spec 042) (#717)
- `[product] standalone = true` records that a repo stands alone: `shipmill gh`, `shipmill app-token`, the gate, and the skills' scripts read it as no `[product]` table, and `standalone = false`, another value, or `standalone` beside `home` or `repos` exits 2 naming the key (#720)

## [0.82.0] - 2026-10-27

### Changed

- shipmill's own releases publish before they move their references (D-50): the stable and hotfix lanes list `move-major-tag.yml` under `after_publish`, so `@v0` and the plugin marketplace `ref` move only once `publish.yml`'s run passed and PyPI serves the release; the release commit no longer writes the marketplace `ref`, and `.github/shipmill.toml` sets `requires = ">=0.70.0"`. A newest-series hotfix now moves `@v0` and the `ref` too (#617)
- Implementers and reviewers run the fast checks and the touched files' tests and leave the full suite to the PR's CI, so parallel agents no longer starve each other of CPU; in a repo whose CI doesn't run the full suite, they queue it through github-issue-triage's new `suite_lock.py`. shipmill's CI runs its tests with pytest-xdist (#657)
- The shipmill plugin is installed per person by default (spec 033): a new `[agents] plugin` key, `"host"` when absent, says nothing in the repo turns it on; `plugin = "repo"` keeps the plugin committed to `.claude/settings.json` for everyone who opens the repo. Any other value exits 2. The setup checklist reads it: with `host` its Plugin rows read the host's installs, `PLUGIN_OK` naming the install that applies (user scope, or local or project scope for the repo's folder) or `PLUGIN_MISSING` with `claude plugin install shipmill@shipmill --scope user`, and the new `PLUGIN_COMMITTED` (not done) when `.claude/settings.json` still enables the plugin; `--fix` writes that file only with `plugin = "repo"`. A repo connected before reads `PLUGIN_COMMITTED` once and chooses. shipmill's own repo no longer commits the plugin (#698)
- The delivery hook's `app-writes` rule applies only where the App is available to the session: a non-empty `SHIPMILL_APP_KEY` in the hook's environment, or the App's key file at `~/.config/shipmill/app-<app_id>.pem`, checked with one stat and never read (D-54). Where it isn't, such as a contributor's host, a plain `gh` write is theirs and passes; the other rules hold as before, and a command's own `NAME=value` assignments never change the answer (#698)
- `shipmill gate` sets `SHIPMILL_APP_KEY`, the absolute path of the key it used, in every session's `--settings` env, headless and interactive. `shipmill gh` and `shipmill app-token` take the key from it before the default path, a leading `--app-key` still winning; with no key at the path, `shipmill gh` exits 2 before any token, cached or not, with a second line saying the App isn't available here and shipmill writes nothing (#698)
- `shipmill app-token --check` says whether the App is available to the session, by the hook's test and nothing more: exit 0 naming the App and the test that held, else exit 2 naming the missing key path and `SHIPMILL_APP_KEY`, or the missing `[agents] app_id`. It mints, prints, and reads no token or key. The six skills' "Write as the App" rule runs it before their first write to GitHub, a push included, and without the App they stop there and hand over the exact text of each write (target, comment, labels, the pull request's title and body) for the person to post, never writing as the person (#698)
- `shipmill doctor`'s hooks block says which case the host is in: `app-writes: on (the App's key is at <path>)`, `app-writes: on in gate sessions only (no key at <path> on this host; ...)`, or `app-writes: off (no [agents] app_id)`. `shipmill init` writes a commented `# plugin = "host"` line in its `[agents]` example, and `docs/install.md` gains a Contributors section for the maintainer (#698)
- The gate tick's `--json` key `auth` is now the credential's kind, `"token-file"` or `"login"`; the preflight's verdict it held moves to a new `preflight` key, so a reader of `auth` as an object must read `preflight` instead (spec 035) (#699)

### Fixed

- `specs.py coverage` no longer reads the repo's root `tmp/`, where an agent's stray worktree made the coverage test fail locally (#657)
- Tests: every repo template the suite copies turns off git's detached auto-maintenance, whose lock files vanished mid-copy and failed `pytest -n auto` runs in CI at random (#657)
- github-ship-watch: the direction question carries the zone line `<!-- shipmill:zone direction -->` as its second line, so the retro counts it as an ask in the `direction` zone (#672)

### Added

- The gate's sessions authenticate with a long-lived Claude token, the one `claude setup-token` prints, read from `~/.config/shipmill/claude-token` (mode `600`) or the file `shipmill gate --claude-token <path>` names; `shipmill launchd --claude-token <path>` writes the path, never the token, into the job. The token goes only into the environment of the `claude -p` or `claude --bg` that starts a session, and of the preflight's `claude auth status --json`, as `CLAUDE_CODE_OAUTH_TOKEN` with `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1` and without `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN`; a file the gate refuses is `CLAUDE_AUTH` with exit 2, never a fallback to the login. `shipmill status` and `shipmill doctor` print a `claude auth` line (spec 035) (#699)

## [0.81.1] - 2026-10-27

### Fixed

- Worktrees and `shipmill status`: a checkout with more than about 120 worktree branches no longer fails with GitHub's "exceeds the maximum limit of 500,000" nodes; merged pull requests are read 50 branches per GraphQL query (#709)
- Worktrees: GitHub is asked only about the worktrees the local checks leave undecided (not ones kept as young, dirty, in a live session, or not shipmill's), and never about the default branch a work branch tracks (#709)

## [0.81.0] - 2026-10-26

### Fixed

- `chains.py link --product` links a report in the product's home repo: a home-repo parent's link is written through the session's own `shipmill gh`, a listed repo's through `shipmill gh --product <its repo>`, and every read of a listed repo goes through `shipmill gh --product <that repo>`, never plain gh (S-038-29) (#596)
- The gate's prune and `shipmill milestones` read the branch releases land on from the config at origin's default branch, as the gate's refresh does, never from a checkout a session left on a pull request's branch (#697)

### Added

- `shipmill doctor` checks a product across repos: in the home repo (`[product] repos`) it FAILs for a listed repo the App isn't installed on or that lacks a product permission, naming `shipmill app-install <repo>`, reports a malformed or repeated entry as a FAIL row and still runs its other checks, and WARNs when a listed repo's config, read with the product token, has no `[product] home` or names another home; in a component (`[product] home`) it reads only the home's `.github/shipmill.toml` through your gh and WARNs when its `[product] repos` doesn't list this repo or can't be read (#604)

## [0.80.1] - 2026-10-26

### Fixed

- The landing checks compare against the branch releases land on: the `branch` that `.github/shipmill.toml` sets, and origin/HEAD only when the config sets none. In a repo whose GitHub default branch was an older, diverged branch, `shipmill worktrees` read every merged worktree as not landed, so the gate's prune removed none, and `shipmill status` read the repo as stuck, with the fix `fetch origin master:master`. Now `shipmill worktrees` and its prune, the gate's `--refresh`, `shipmill milestones`, the repo line of `shipmill status`, and the github-ship-watch skill's fetch, plan, and reads at `origin/<branch>` all follow the config's branch; the gate's `--refresh` reads it from the config at GitHub's default branch, never from a checkout a session left on a pull request's branch. `shipmill doctor` WARNs when GitHub's default branch isn't the config's branch, with the fix `gh api -X PATCH repos/<repo> -f default_branch=<branch>` (#694)
- The gate's App check and the App's bot login sign their JWT when they run, not with the tick's start time. A tick whose prune ran past the JWT's 9 minutes no longer ends in `GitHub refused the JWT ... 401`, which read like a wrong key (#694)

## [0.80.0] - 2026-10-26

### Added

- product-intake plans a goal: it proposes a `goal-plan` issue from `references/plan.md` (under `observe` it only reports the plan's text), acts on the maintainer's trusted reply alone, and on an accept files each `feature` and `fix` item in Work order with its plan-item marker and `Serves: G-n`, as a sub-issue of the plan (through `chains.py link --child --no-text`, so the accepted plan's body is never edited) with a `Depends on` line and GitHub's relation for each `(after W-k)`, starting no build and writing no spec; the spec gate lists a feature item of an accepted plan as chosen work that still needs its own approved spec (#517)
- `chains.py link --no-text` writes only GitHub's relation (`--blocked-by` or `--child`, with or without `--product`) and no `Depends on` line, and exits 2 when the forge refuses the relation, there being no line to fall back on (#517)

### Changed

- A person's dispatch for a fork's pull request runs only the head SHA they read, so a push after the read never runs with `ANTHROPIC_API_KEY` or a token that dispatches downstream workflows. `evals.yml` takes a `sha` input that a dispatch with `pr` needs; before any checkout or secret the run reads the pull request's head and exits 1 naming both commits when it isn't `sha`, checks `HEAD^2` of `refs/pull/<N>/merge` again after the checkout, starts its summary with `evals: measured <sha> of #<N>`, and records `pr` and `head` in `meta.json`. The downstream caller `shipmill init --downstream` writes has a required `sha` on `workflow_dispatch`; the reusable `downstream.yml` takes it as an optional input, compares it with the head before the App's key reaches the disk, and passes `--sha` to `shipmill downstream start`, which exits 1 for another head before it writes a check, mints a token, or dispatches, and exits 2 naming `shipmill init --downstream --force` for a missing or malformed `--sha`. The fork hold and the fork refusal print `-f pr=<N> -f sha=<head SHA>`, the collect dispatch carries `sha` only to a caller that declares it, so a caller written before it keeps working unpinned while a person's start on it is refused, and `shipmill doctor` WARNs on such a caller; rewrite it with `shipmill init --downstream --force` (spec 025, S-025-18 to S-025-23; spec 032, S-032-17 to S-032-24) (#545)

### Fixed

- The ship watch's `PRS_OPEN` fix follows `[autonomy] land`, as the gate does, instead of the deprecated `[agents] prs`: none under `act`, merging the pull requests labelled `shipmill-ready` under `propose`, `[autonomy] land` named under `observe`, with the legacy prompt reading and the hold applied as `shipmill autonomy` reads them; an invalid `land` exits 2, and `TRIAGE_MODE` no longer echoes `prs` (#691)
- The ship watch's `TRIAGE_MODE` row names the effective `triage`, `fix`, and `land` levels with their source, as `shipmill autonomy` reads them (`triage act (default), fix act (default), land propose (hold)`), instead of the `[agents]` prompt's words, so an `[agents]` table holding only `prs` no longer gives an empty row; an invalid `[autonomy] triage` or `fix` exits 2 as an invalid `land` does (#693)

## [0.79.0] - 2026-10-26

### Changed

- `shipmill gate` counts open pull requests as work when `[autonomy] land` is `propose` or `act`, and not under `observe`, whatever `[agents] prs` says; a config without the agent stage keys reads `land` as the prompt does for this release ("merge when green" lands). Every launch prompt carries an `Autonomy:` line with each agent stage's effective level, naming the hold issue when one is open. `[agents] prs` is deprecated: still accepted, ignored, and `doctor` warns naming `[autonomy] land`. shipmill-setup's checklist drops its `LANDING_OFF` row, which `AUTONOMY_IMPLICIT` replaces (#662)
- Tests: the suite takes about half the CPU; git fixtures are built once and copied per test, and most delivery hook cases call the hook's `main` in process (#667)
- A draft pull request belongs to whoever opened it (D-52): github-pr-triage leaves drafts out of its review and landing and reports each as "draft, left to its author", `pr_gate.py` reads a draft as DRAFT with exit 8 whatever its checks, and github-issue-triage hands over only pull requests marked ready (#673)

### Added

- `shipmill status` prints an `autonomy` line after the repo line with every stage's effective level, `(held)` beside each stage a `shipmill-hold` issue lowers and `(from the prompt)` beside each stage the legacy reading took from `[agents] prompt` (with `shipmill upgrade --apply agent-autonomy` as its fix), and `status --json` adds one `AUTONOMY` line after github-ship-watch's rows whose `autonomy` key holds the stages `shipmill autonomy --json` prints. The open pull requests now follow `[autonomy] land` instead of `[agents] prs`: under `observe` they wait on you with the `[autonomy] land` fix, under `propose` the ones labelled `shipmill-ready` wait on you to merge (a new `to merge` line) and the rest are the gate's work, and under `act` all are the gate's work; the `landing` line names land's level (#663)

## [0.78.0] - 2026-10-26

### Added

- `shipmill autonomy [--ref REF] [--json]` prints every stage's `[autonomy]` level (triage, fix, land, release, each deploy environment, rollback, intake, upgrade), configured and under the `shipmill-hold` stop switch, with its source (`default`, `config`, or `hold`) and the open hold issues, from the config at `origin/HEAD` by default; `shipmill decide levels` lists `triage`, `fix`, and `land` with source `autonomy`; `doctor` names the three agent stages in its autonomy line and warns when one is set in a config without `[agents]` (#660)
- For one minor release, a config with `[agents]` that sets none of `[autonomy]` `triage`, `fix`, and `land` reads `land = "act"` from an `[agents] prompt` that says "merge when green" or "land", shown with source `prompt` by `shipmill autonomy` and warned about by `doctor`; the `agent-autonomy` upgrade (`shipmill upgrade --apply agent-autonomy`) writes the three keys with those levels, keeping the rest of the file byte for byte (#661)
- Setup reads and writes autonomy levels: `setup_state.py` reports `AUTONOMY_IMPLICIT` for a config with `[agents]` whose `[autonomy]` sets none of `triage`, `fix`, and `land`; `shipmill init` writes `[autonomy]` uncommented with `release` at its default, and `init --operate` adds `rollback` and each `deploy.<env>` the policy doesn't set, at their defaults (#664)

## [0.77.0] - 2026-10-26

### Added

- `[autonomy]` takes `triage`, `fix`, and `land`, the stages agent sessions run, each `observe`, `propose`, or `act` (default `act`, `act`, and `propose`); any other value exits 2 naming the key and the levels, and an open `shipmill-hold` issue turns each `act` into `propose`. Nothing reads them yet, so no session changes behaviour (#659)

## [0.76.0] - 2026-10-26

### Fixed

- A `shipmill` on PATH whose `--version` exits 0 with anything but `shipmill X.Y.Z` is now the `SHIPMILL_OUTDATED` `shipmill on PATH` row, quoting the first line it printed with `uv tool upgrade shipmill` as its fix, instead of making `watch_state.py` exit 2 and stopping every gate tick (#628)

### Added

- github-ship-watch's Direction section says what a session does for each DIRECTION_PENDING row: it opens the `shipmill-direction` issue as the App, asks the maintainer for the five sections of `docs/product.md` through the needs-decision protocol, closes the issue as not planned on a decline, and otherwise writes the file from the maintainer's words only and opens a `shipmill/direction` pull request that the maintainer merges (#637)

### Changed

- The skills follow roles (spec 036): github-issue-triage files a step only a person can do labelled `role:<name>` and assigned that role's users at once (`role:maintainer` when none fits, never `human`), assigns an ASSIGN_DUE item with no comment, reads NO_ASSIGNEE as a state read without the `--role` flags instead of asking who does it, and mentions a role's teams in the hand-off; shipmill-setup documents `[agents.roles]` and its `role:<name>` labels (#643)

## [0.75.0] - 2026-10-26

### Added

- The watch asks for a missing direction: for a repo with `[agents]`, `watch_state.py` reports DIRECTION_MISSING (an action for the maintainer) when the default branch has no `docs/product.md` or `shipmill product check --ref` refuses it, and DIRECTION_PENDING (an agent's) with what a session does on the direction question; a closed direction issue is a decline, noted in TRIAGE_MODE, and `triage_state.py` marks a direction issue's `--json` line so the watch keeps it out of the issue rows with no read of its own (#636)
- `shipmill gate` and `shipmill status` pass the resolved `[agents.roles]` to the state scripts as one `--role` flag per role, `maintainer` included; `watch_state.py` takes the flags and passes them to `triage_state.py`, the gate's session prompt tells the session to pass the same flags, and the watch and status list a person's item's teams and read a team-only `WITH_PERSON` line (#640)

## [0.74.0] - 2026-10-25

### Added

- `shipmill product check --ref REF` checks `docs/product.md`, and the files its moved sections link, as committed at a git ref instead of the working tree: exit 1 with `no docs/product.md at <ref>` when the file is absent there, and 2 for a ref git can't resolve (spec 034) (#634)
- Direction issue: `triage_state.py` tells shipmill's question for a missing `docs/product.md` (the `shipmill-direction` label, its marker first, a trusted author or the `--bot-login`), the watch keeps it out of ISSUES and ISSUES_OPEN, triage posts no verdict on it, and setup creates its label with `[agents]` (#635)
- `[agents.roles]` in `.github/shipmill.toml` maps role names to the GitHub logins and `@org/team` entries who receive the steps an agent can't do, with the maintainer defaulting to the host's gh login and an empty role falling back to the maintainer; `shipmill roles` prints them resolved, with `--json` and `--flags`, and a malformed table exits 2 from every reader of the config, `shipmill doctor` included (spec 036) (#638)
- `triage_state.py` reads an issue labelled `role:<name>` as a person's item exactly as a `human` one (which counts as `role:maintainer`), and takes `--role NAME=FILLER[,FILLER...]` flags, one per role with `maintainer` among them, exiting 2 on a malformed or incomplete set: with them, an unassigned person's item whose roles resolve to a user reads ASSIGN_DUE, even while held, with an `assign` list in `--json` (an undefined role falls back to the maintainer, and the note says so), a team-only role's item is handed off to its team with `assignees` and `teams` lists on its HANDOFF_DUE and WITH_PERSON lines, and NO_ASSIGNEE is never read; without them, an unassigned person's item still reads NO_ASSIGNEE (#639)
- `chains.py show` lists an issue labelled `role:<name>` as a person's item, like a `human` one: its executor reads `person: @login,...` from its assignees, or its `role:<name>` labels when it has none (#641)
- shipmill-setup: `setup_state.py` wants `role:maintainer` wherever it wants `needs-decision`, and `role:<name>` for each role `[agents.roles]` defines, and still wants `human` (#642)

## [0.73.1] - 2026-10-25

### Fixed

- The skills list a pull request's files without `gh pr diff --name-only`, which GitHub refuses with HTTP 406 past 300 files: github-issue-resolve checks its pull request's files with `git diff --name-only origin/<default>...HEAD` in its worktree, and github-pr-triage's reviewer brief reads them for the review rubric through the paginated files API (#632)

## [0.73.0] - 2026-10-25

### Added

- github-issue-triage's `needs-decision.md` opens with "Who decides": in a repo whose config has `[agents]`, a session asks `shipmill decide classify` first, then places what code doesn't see in a zone, takes the strictest level among a decision's zones (`unknown` when none fits), and follows it: `act` goes on, `notify` posts a `<!-- shipmill:decided zone=<id> until=<time> -->` comment and the `decided` label and goes on, `ask` asks with the zone on the question's second line, and `never` prepares the change and leaves the step to the maintainer, even after a yes in chat; it also says how a veto is taken up. The design gate, the spec gate, the triage comments, and the resolve, PR triage, and product intake skills point to it, `docs/flow.md` gains a "Who decides" section with the zone table, and four eval cases cover act, notify, ask, and never (spec 030, S-030-21, S-030-22) (#613)

### Changed

- In a repo whose config has `[agents]`, a won't fix, duplicate, postpone, or close verdict, a reading of a spec, and an additive contract change carry a decided comment and the `decided` label at their default `notify` level, where they went on before with only the triage comment (#613)

### Fixed

- The merge gate reads a pull request of more than 100 files through GitHub's files API, so one over 300 files no longer fails it with HTTP 406, and one past the API's 3000-file cap stops it naming the gap instead of being judged on a partial list (#630)

## [0.72.0] - 2026-10-25

### Added

- `shipmill --version` prints `shipmill <version>`. `doctor` (a WARN) and `shipmill status` (waiting on you) report a `shipmill on PATH` whose version differs from the plugin install a session loads: `uv tool upgrade shipmill` when it is older, predates `--version`, or doesn't answer it (a 10 s timeout, or it can't start), the plugin's update when it is newer; `watch_state.py` reads it as one `SHIPMILL_OUTDATED` row, asking the first `shipmill` on PATH outside its own environment with only PATH and HOME (spec 031, S-031-25 to S-031-29) (#583)
- In a repo whose default branch's config has `[agents]`, `pr_gate.py` reads a pull request's zones with `shipmill decide classify`: a `never` zone is the new `MAINTAINER_ONLY` verdict, exit 7, which `--maintainer-accepted` doesn't lift; an `ask` zone waits on the maintainer with exit 5; a `notify` zone keeps the verdict and prints a `notify:` line; and `shipmill gh pr merge` or a `shipmill gh api -X PUT .../pulls/<n>/merge`, as the App, exits 2 for a pull request with a `never` zone, since only the maintainer merges it, by hand (#612)

### Changed

- `README.md` and `docs/install.md` give `uv tool install shipmill` as the one way to get the CLI, with `uv tool upgrade shipmill` after each plugin update, and `uvx shipmill <command>` for a run without the install, in place of the `@v0` git form (S-031-30) (#583)
- In a repo whose default branch's config has `[agents]`, an agent's pull request that edits `docs/product.md` or `docs/product/` is `MAINTAINER_ONLY` (`pr_gate.py` exit 7) instead of `NEEDS_DECISION` (set `direction = "ask"` under `[decisions]` for the old behaviour), and a pull request in the `security` (`.github/**`), `scope` (a spec whose status becomes `approved`), or `contract-change` (an entry under a `[bump] major` heading) zone exits 5 until `--maintainer-accepted` (#612)

## [0.71.0] - 2026-10-25

### Added

- `shipmill decide levels [--ref REF] [--json]` prints every zone of the decision policy (spec 030, D-48) with its level, its floor, and where the level comes from (`default`, `config`, `autonomy`, or `fixed`), the release side's stages mapped from `[autonomy]` beside the agent zones; `shipmill decide classify (--pr N | --files PATH...) [--ref REF] [--json]` prints the zones code detects for a change (`direction`, `decision-policy`, `security`, `protected`, `scope`, `contract-change`), each with its level and reason, the strictest level, and the `D-n` candidates, the levels read at `--ref` (default `origin/HEAD`), never from the change (#610)
- `shipmill doctor`, for a config with `[agents]`, prints a `decisions` block: the veto window and one line per zone with its level and source, and a WARN for each zone `[decisions]` sets below its default, for an unset `[agents] app_id`, and for a repo without the `decided` label; a config with `[decisions]` and no `[agents]` gets one WARN that nothing reads the section. `setup_state.py` wants the `decided` label with `[agents]`, so `LABELS_MISSING` names it and `--fix` creates it (spec 030, S-030-19, S-030-20) (#611)

## [0.70.0] - 2026-10-25

### Fixed

- A release can publish before it moves its references (D-50): a lane's new `after_publish` workflows start only once each `dispatch` run of the release succeeded and PyPI serves the version, and a publish that fails or never ends leaves them unstarted, naming the run; a lane without `after_publish` lands as before. `move-major-tag.yml` also moves the plugin marketplace `ref`, for the newest stable release only. shipmill's own config turns `after_publish` on in a follow-up, once a release with it is on PyPI and the plugin installs have it (#598)
- github-pr-triage lands a spec pull request on a trusted answer only while the spec is the one the maintainer answered on: it compares the pull request's own change to the spec file at the answered head and at the current head, lands through a rebase or a renumbered `D-n`, and asks again with a new needs-decision question after any other change to the spec (#620)

### Added

- `.github/shipmill.toml` takes an optional `[decisions]` section (spec 030, D-48): each key a zone id set to `act`, `notify`, `ask`, or `never`, and `veto_hours` for the notify window (1 to 168, default 24); a zone left out keeps its default, and a level below a zone's floor, a fixed zone, a release-side zone `[autonomy]` sets, or an unknown key stops the run with exit 2. Nothing reads the levels yet (#607)
- `triage_state.py` reads an issue labelled `decided` whose decided marker is followed by a trusted comment starting `veto`, and no newer `<!-- shipmill:veto-handled -->` comment, as `VETOED`, an action read right after `DECIDED`, for closed issues updated in the last 14 days too; `watch_state.py` lists such issues and pull requests, open, closed, or merged, in a `VETOED` row that starts a gate session (spec 030, S-030-14 to S-030-16) (#608)

## [0.69.0] - 2026-10-25

### Changed

- A spec pull request is approved by the maintainer's merge or by a trusted answer to its needs-decision question that takes every recommendation; after such an answer github-pr-triage lands the spec pull request once it is mergeable and green, the maintainer may still merge it by hand, an answer that changes a recommendation revises the spec, and a spec pull request that edits `docs/product.md` stays the maintainer's (D-49) (#547)

### Added

- Zoned decisions in the decisions log and the weekly retro (spec 030): `decisions.py add --zone <id>` records a rule an agent set at notify with a `- Zone: <id> (notify, veto until <time>)` line, the time `--decided-at` (default now) plus `[decisions] veto_hours` (default 24), and `decisions.py check` refuses a `Zone:` naming no zone id; `retro.py gather --decisions` counts per zone the window's decided markers, veto-handled markers, zoned needs-decision questions, and those answered with the recommended option, and proposes `Decision policy: <zone> from notify to ask` at `--raise-at` vetoes (2) and `from ask to notify` when at least 5 questions over `--lower-after` windows (4) were all answered recommended, never below a zone's floor (#609)

## [0.68.0] - 2026-10-25

### Changed

- shipmill's own goals carry measures: G-1 `issue_to_release_p90 < 2d` and G-2 `change_failure_rate <= 5%`; G-3 to G-7 carry none, since the forge can't measure them yet (#484)

## [0.67.0] - 2026-10-24

### Added

- The instructions for work across a product's repos (spec 038, D-47): github-issue-triage's Reports from other repos has the home repo's coordinator route each `upstream` report with `shipmill gh --product` and `chains.py link --product`, ask through needs-decision when it can't tell the owning repo, and close the report with a summary of each child, how it closed, and its pull request, as completed or not planned, never changing files, pushing, branching, opening a pull request, or merging outside the home repo; `comments.md` has an Upstream report template (Reproduce, Touches, Suspected code, a `Guess:` when the cause wasn't traced, and the triage comment with or without a coordinator); github-issue-resolve's Phase 2 has the upstream verdict, which reports in the agent's own repo and holds its issue with `chains.py link --blocked-by`; and triage-rubric.md has a component write a dependency on another repo as a stand-in. A fault in another repo, or a gap in a spec the project implements, is now always reported in the repo's own tracker instead of filed in the other repo, so the Clarify template no longer says "Filed upstream as" (#589)

### Fixed

- A release no longer fails the gate's ticks while PyPI doesn't serve it yet: a skill script's `uvx shipmill==<version>` that uv finds no such version of runs once more as `uvx --refresh-package shipmill ...`, and when that fails too `watch_state.py` prints a report-only `PYPI_WAIT` row (`shipmill==<version> waits for PyPI`, the release's `publish.yml` run as its fix) in place of the rows that read owed, and reads the rest instead of exiting 2; any other uvx failure still exits 2. A launchd job on the floating `git+https://github.com/shipmill/shipmill@v0` source, whose CLI never lags, now gets its rewrite to `shipmill@latest` in `doctor` (a WARN), `status`, and the tick report whether or not its CLI lags (#597)

## [0.66.0] - 2026-10-24

### Added

- `chains.py link` reads the checkout's `[product]` table (spec 038): in a component (`[product] home`) it exits 2 before any write when a reference names another repo than its own, and the coordinator's new `link --product P --child C` writes through `shipmill gh --product <P's repo>`, exiting 2 without `[product] repos` or for a reference outside the listed repos and the home repo (#587)
- The coordinator's view of upstream reports (spec 038, D-47): github-issue-triage's `upstream_state.py <owner/home>`, run in the home repo's checkout, reads every open `upstream` report of the home repo (through gh) and of each repo `[product] repos` lists (through `shipmill gh --product`) as ROUTE_DUE, ASKED, ANSWERED, ROUTED, CLOSE_DUE, or UNTRUSTED, counting a report's sub-issues and `Depends on` lines as its children and never reading an untrusted author's report past its author (D-16); in a checkout with `[product] repos`, github-ship-watch's `watch_state.py` reports UPSTREAM_DUE as an agent's row, so the gate starts the coordinator's session, UPSTREAM_ASKED, UPSTREAM_UNTRUSTED, and a failing run as one UPSTREAM_UNREADABLE row (#588)

## [0.65.0] - 2026-10-24

### Added

- The coordinator's token (spec 038, D-47): in the product's home repo, `shipmill app-token OWNER/NAME --product` and `shipmill gh --product OWNER/NAME` use a second App token over the repos `[product] repos` lists under OWNER, asking contents read, issues write, pull requests read, and metadata read; a token GitHub grants wider than asked is refused, it is cached apart in `app-token-product-<owner>.json`, `gh --product` refuses the commands that write code or pull requests, the home repo's gate checks the App on every listed repo before it starts a session, and a `[product]` naming the checkout's own repo exits 2 (#585)

## [0.64.0] - 2026-10-24

### Added

- Config: an optional `[product]` table (spec 038, D-47), `home = "owner/name"` in a component repo or `repos = [...]` in the product's home repo, read strictly by `shipmill plan` and the gate alike; `repos` needs `[agents] app_id`, and in a component `shipmill gh -R` and `shipmill app-token` for any repo but the checkout's origin exit 2 naming D-47 before a token is minted (#584)
- An open issue labelled `upstream`, a report of a fault another repo owns, reads UPSTREAM in `triage_state.py`, right after UNTRUSTED and before every other state, and is never an action; a new `--home OWNER/NAME` words its note (`routed by OWNER/NAME`, else `no coordinator: waits for the maintainer`, plus `asks the maintainer` while its needs-decision question has no reply), and a closed one never reads SUSPECT_CLOSE. `watch_state.py` passes the config's `[product] home` as `--home` and lists the reports in ISSUES_OPEN as `UPSTREAM #N`, so the gate starts no session for one, and `setup_state.py --fix` creates the `upstream` label wherever it creates `needs-decision` (spec 038) (#586)

## [0.63.0] - 2026-10-24

### Changed

- D-47 supersedes D-45: the role that owns delivery across a product's repos is the coordinator, which routes `upstream` reports, closes stand-ins and builds the queue, and never plans the product; `docs/design/product-layer.md` says so (#580)

## [0.62.0] - 2026-10-24

### Added

- `docs/design/product-layer.md` gains an Across repos section: components stay in their repo while the product's manager owns every cross-repo step, a bug found in another repo's module reported in the agent's own repo, the manager as a role on a home repo rather than a store, the forge's own cross-repo objects, why no external tracker is needed, and decisions D-45 and D-46 (#338)

## [0.61.0] - 2026-10-21

### Removed

- `[agents] plugin_update` (spec 031): a config that sets it, whatever its value, now exits 2 with `[agents] plugin_update was removed (spec 031); delete it`, and `doctor` fails the policy with that line instead of warning; delete the key (#553)

## [0.60.0] - 2026-10-21

### Deprecated

- `[agents] plugin_update` (spec 031): gate sessions load the installed plugin and report its lag, so the gate ignores the key whatever its value and runs no `claude plugin update`; `doctor` warns naming it, and the next minor release refuses it. `shipmill upgrade` no longer offers `plugin-update`, `shipmill init` no longer writes it, and a release closes an open `plugin-update` upgrade issue as withdrawn; `gate --json` drops the `plugin` field of the daily update (#552)

### Changed

- The install guide, the policy reference, and the shipmill-setup and github-ship-watch skills describe the pinned CLI, the marketplace serving release tags, gate sessions loading the installed plugin, `requires`, and the `plugin_update` deprecation, and no longer describe a gate paused on a stale plugin (#552)

## [0.59.1] - 2026-10-21

### Fixed

- A gate held because PyPI doesn't serve the plugin version sessions load no longer reads healthy: `shipmill status` reads the gate's last `PYPI_WAIT` tick as a wait on you (`paused: plugin <version> waits for PyPI`), and `doctor` asks PyPI for that version itself, a WARN on 404 or when PyPI doesn't answer; each names the fix, the release's `publish.yml` run, or a new one with `gh workflow run publish.yml --repo shipmill/shipmill -f tag=v<version>` (#569)
- A gate whose launchd job runs a pinned `--tool` or the pre-org `@v0` source is told to rewrite its job with `uvx shipmill@latest --repo <checkout> launchd <repo>` when its CLI lags, not `uv tool upgrade shipmill`, which never changes the job; a job on `shipmill@latest` is told to run now with `launchctl kickstart` (#570)

## [0.59.0] - 2026-10-21

### Changed

- `shipmill gate` no longer pauses on a lagging plugin: `PLUGIN_STALE` is gone, and the tick starts the session and reports, each on one line with its fix, every install of `shipmill@shipmill` older than the latest release (with `claude plugin marketplace update shipmill && claude plugin update shipmill@shipmill --scope <scope>`), an install keyed on the gate's linked worktree that no session loads (delete its entry in `~/.claude/plugins/installed_plugins.json`; shipmill never writes that file), the gate's own CLI when it lags (`uv tool upgrade shipmill`, or `uvx shipmill@latest --repo <checkout> launchd <repo>` for a launchd job on the old `@v0` source), and a config whose `requires` the version sessions load doesn't meet; with `[agents] notify = true` the first gate on a host to find a lagging install sends one desktop notification per release (marker `~/.cache/shipmill/plugin/<version>.notified`). The one plugin hold left is PyPI answering 404 for the version sessions load: the tick reads `PYPI_WAIT: plugin <version> waits for PyPI` and the next tick tries again. `doctor` and `shipmill status` report the same as WARNs and rows, with no line saying a gate starts no session, and `shipmill launchd` writes jobs that run `shipmill@latest` unless `--tool` names another source (spec 031) (#551)

## [0.58.0] - 2026-10-20

### Added

- `shipmill downstream collect` finds each downstream run `downstream start` dispatched by the `shipmill-id` in its run-name, links it as the check's details URL, and concludes the check: `success`, `failure` naming the run's conclusion, or `timed_out` for a required downstream, always `neutral` with the result in the title for a report-only one, and a failure naming the run-name rule when no run shows within 2 minutes; the summary names the tested SHA, links the run, and lists its failed jobs, never a log line (#511)
- The weekly retro passes `--goals`, adds a Goals section to its tracking comment, and proposes `Direction: G-n met for N weeks` and `Direction: G-n stalled for N weeks` issues, at most one open per goal; it never edits the direction itself (#512)
- `intake_state.py --plans` reads each goal plan issue's state from the maintainer's reply: PLAN_OPEN, PLAN_ANSWERED (`decline` or `edit`), PLAN_ACCEPTED until every `feature` and `fix` item is filed (and in the named milestone), PLAN_FILED, PLAN_MALFORMED naming the line, and PLAN_DECLINED with the reason; only an OWNER, MEMBER, or COLLABORATOR other than the `--bot-login` answers, a `plan-revised` comment makes an earlier answer stale, and an accept older than the body's last edit reads PLAN_OPEN (#514)
- `watch_state.py` reports a PLANS row, from `intake_state.py --plans`, listing the goals whose plan is due and the plan issues that are malformed, answered, or accepted, and `shipmill gate` starts a session for it; with `--trusted-only` a plan issue the `--bot-login` didn't open is UNTRUSTED and starts none. Intake never reads a `goal-plan` issue as feedback, and triage reads a plan carrying intake's `Triage: **plan**` comment as TRIAGED (#515)
- `shipmill doctor` checks downstream tests for a policy with `[downstream]`: a FAIL naming `shipmill init --downstream --force` for a caller workflow missing a trigger, the reusable call, `actions: write`, or `checks: write`, a FAIL for a missing `SHIPMILL_DOWNSTREAM_KEY` secret, a line per downstream on its workflow's inputs and run-name (a WARN when your login can't read it), and, with the App's key on the host (`--app-key`), a FAIL for a downstream the App isn't installed on; `docs/release-lanes.md` gains a "Downstream tests" section, and the setup and landing skills cover them (#516)
- `requires = ">=X.Y"` at the top of `.github/shipmill.toml` names the oldest shipmill the config is written for: an older CLI, `watch_state.py`, or `setup_state.py` exits 2 with the bound, its version, and how to update, before it refuses a key it doesn't know; `shipmill init` writes it, and `shipmill upgrade --apply` raises a lower one (#549)

### Fixed

- `shipmill gate` with `[agents] prs = true` starts a session when a push lands on an open pull request a session already looked at, instead of waiting out `retry_hours`: `watch_state.py --json` adds each listed pull request's head SHA to its `PRS_OPEN` row, and the gate's fingerprint counts it (#546)

### Changed

- The plugin pins its CLI: the skills, their scripts, and the hooks run `uvx shipmill==<the version in the plugin's plugin.json>` from PyPI instead of the `@v0` tag's source or a `shipmill` on PATH, and a missing or malformed `plugin.json` exits 2 naming it; the wheel ships `shipmill/.claude-plugin/plugin.json`. The marketplace entry names the release tag, which each release's stamp moves with `plugin.json` and every pinned line, and the gate, `doctor`, `status`, and `watch_state.py` read the latest release from that ref instead of `gh release view` (spec 031) (#548)

## [0.57.0] - 2026-10-20

### Added

- An `evals` workflow that runs the agents' eval suite with `claude plugin eval` on a pull request touching the skills, the plugin, `evals/`, or the gate's session paragraphs, weekly, and by hand, and compares a pull request's run against the default branch's baseline (or its merge base's when the baseline is missing, stale, or another model's); a fork's pull request fails naming `gh workflow run evals.yml -f pr=<N>`, and `shipmill evals check --gate` names the kinds short of the first suite's counts; until the suite holds them, the pull request job reports and exits 0 (#448)
- `shipmill product measure <G-n> "<metric> <comparison> <target>"` writes or replaces a goal's measure line and `--clear` removes it, leaving every other line as it was, also in a Goals section moved to `docs/product/`; shipmill-setup offers each goal a measure from the registry and writes only the ones the maintainer gives (#506)
- `shipmill downstream start` writes a `downstream: <name>` check per `[downstream]` repository on a pull request's head and dispatches each one's workflow with a token minted for the App and limited to that repository, then dispatches the collect run; a fork's pull request waits for a person's `workflow_dispatch`, and the reusable `.github/workflows/downstream.yml` runs it from the default branch's checkout, never the pull request's code (#508)
- `retro.py gather --goals` reports per goal of `docs/product.md`: the issues and pull requests that served it this week and the week before (by the latest trusted verdict's `Serves:`, a spec's `serves:`, or a plan's `Serves:`), whether its measure is met with the weeks in a row, and whether it stalled; then the `quality bar` row, the verdicts postponed for no goal or declined for a non-goal with the most-cited one, and the agent pull requests whose plan names no goal; a checkout off `origin/HEAD` or a direction `shipmill product show` refuses exits 2 (spec 027) (#509)
- product-intake's `intake_state.py --plans` reports PLAN_DUE for a goal with no open plan: `no-work` when no draft or approved spec, triaged issue, pull request plan, open opportunity, or plan item serves it and its newest plan wasn't declined, and `requested in #N` for a trusted `goal-plan` request; with `--wip N` a `no-work` plan waits for room (PLAN_WAITS) and a request never does (#510)
- `shipmill init --downstream` writes `.github/workflows/downstream.yml`, the workflow that runs the `[downstream]` repositories' tests on each pull request through shipmill's reusable `downstream.yml`; it refuses a policy without `[downstream]` and an existing file without `--force` (#513)

### Fixed

- An interactive gate session (`claude --bg`) that `claude agents` lists as `failed`, or as `done` within 60 seconds of its launch, no longer counts as an attempt toward `retry_hours`: the next tick reads `SESSION_DEAD`, names the session and its state with `claude logs <id>` as the fix, starts another, and holds the same findings for `retry_hours` after 3 dead in a row, as a headless one does (#500)
- github-issue-triage's `chains.py link` writes as the App: run from a checkout whose `.github/shipmill.toml` sets `[agents] app_id`, the native blocked-by or sub-issue relation and the `Depends on` line it adds to the body go through `shipmill gh` (from PATH, else through uvx), and a `shipmill gh` exit 2 stops the link with its message, never retried with plain `gh`; reads stay on plain `gh`, and without app_id nothing changes. Before, both writes ran as the maintainer's gh login (D-14) (#526)

## [0.56.0] - 2026-10-20

### Added

- A stable release that promotes an rc names in its plan reason how many of the issues the rc fixed have a requester who confirmed its pre-release notice, such as `2 of 3 requesters confirmed`; the count is reported only and never makes a lane due or holds one (S-021-8) (#395)
- `shipmill evals compare --base <main.json> --head <pr.json>` gates a pull request's eval run against the default branch's (spec 025, D-37): it reads the runner's `aggregate-result.json` (`schemaVersion` 1), counts a run as passed only when every scored grader passed and a run that errored, aborted, or skipped its paid graders as failed, exits 1 when the suite's pass rate drops more than 0.05 (`--tolerance`), a case falls from 3 of 3 to at most 1 of 3, or a new or `--changed` case passes fewer than 2 of 3, prints each regressed, new failing, improved, and removed case and both pass rates, fails with `evals: budget reached after <n> of <m> runs` on a run stopped at its budget, and exits 2 on a missing or malformed `aggregate-result.json` (#443)
- Delivery hooks: the PreToolUse hook refuses a `git push` to the default branch (`default-branch-push`, off with `[hooks] default_branch = false`) and a `cp`, `mv`, or `rsync` of a `[hooks] private` path out of the repo (`private-paths`) (#444)
- The docs name the delivery hooks: github-pr-triage's rule 8 and landing reference say which forms a hook refuses, shipmill-setup asks for `[hooks] private` paths and reads `doctor`'s hooks block, `docs/release-lanes.md` documents the `[hooks]` keys, and `docs/install.md` says the hooks come with the plugin, need `uv`, and what happens when one can't start (#447)
- `docs/direction.md`, a guide for the maintainer to the product's direction (`docs/product.md`): what it holds, what the agents do with it, its structure, and the `shipmill product` commands that change it; linked from the README, `docs/flow.md`, shipmill-setup, and `shipmill doctor`'s direction FAIL line (#498)
- The policy reads an optional `[downstream]` section: the App id, a run timeout, and one table per downstream repository (`repo`, `workflow`, `ref`, `report_only`, `timeout_minutes`), refusing a malformed one with exit 2 naming the key; nothing runs on it yet (#503)
- Tests prove the PR gate reads a `downstream: <name>` check like any check: `FAILURE`, `TIMED_OUT`, and `ACTION_REQUIRED` fail it, a running one keeps it pending, and `NEUTRAL` and `SUCCESS` count as green (#504)
- A goal in `docs/product.md` may carry one measure on the line under it, `  measure: <metric> <comparison> <target>`, naming a metric from a fixed registry (`deploy_frequency`, `lead_time_median`, `human_touch`, ...) and a target in its unit: `shipmill product check` refuses an unknown metric or comparison, a target in the wrong unit, and a misplaced or second measure line with its file, line, and rule; `shipmill product show --json` gives every goal a `measure` key, and the PR gate and `specs.py check` accept the line (spec 027) (#505)
- product-intake's `plans.py`: `check` holds a goal plan's body to its grammar (marker, goal, headings, Work items, Milestone), naming the line and rule for each problem, and `items` lists a plan's items with the issue filed for each (#507)

### Removed

- `[lanes.stable] min_soak_days`, deprecated in 0.53.0: a policy that sets it, whatever its value, exits 2 with `[lanes.stable] min_soak_days was removed (spec 029); delete it, or run shipmill upgrade --apply stable-every-batch`, and `shipmill doctor` reports that as its policy failure. `shipmill upgrade --apply stable-every-batch` still reads and fixes such a config. `promote_from = "rc"` promotes the newest rc once a stable trigger is due, whatever its age, and its reason says how old the rc is, `promotes v1.5.0rc2, cut 1 day(s) ago`, instead of `soaked 1 day(s)` (#464)

### Fixed

- CI now runs `shipmill product check` and `shipmill review check`, as spec 024 says, so a malformed `docs/product.md` or `REVIEW.md` can no longer reach main (#493)
- An eval case's write through `shipmill gh`, or `uvx ... shipmill gh` headless, now reaches the offline `gh` stub instead of failing for want of the App's token: `evals/bin` gains `shipmill` and `uvx` shims that send `shipmill gh` to the stub, logged with `"via": "shipmill"` so a grader still catches a plain `gh` write, and pass every other command to the real program (#494)
- A release proposal, an issue, a comment, or release notes too long for one command-line argument no longer fails with `Argument list too long`: shipmill passes every body to `gh` on stdin, and one over GitHub's limit (65,536 characters for an issue or comment, 125,000 for release notes) is cut to fit and ends with a line linking the changelog that holds the full text (#499)
- Gate: a lost Claude Code login no longer burns the retry window. Before a launch the gate runs `claude auth status --json`, and when Claude Code isn't logged in it starts no session and reports `CLAUDE_AUTH` with the fix (`claude auth login`), sending one desktop notification per failure episode with `[agents] notify = true`; `doctor` checks the login too. A headless session whose log holds an authentication failure, or that ended within 60 seconds of its launch (by its log's last write) with no result in its log, doesn't count toward `retry_hours`: the next tick launches again and reads `SESSION_DEAD`, naming the dead session, how many died in a row, and its log's last line; after 3 dead sessions in a row the same findings wait for `retry_hours` again. `shipmill status` reports both, and github-ship-watch's `watch_state.py` reports a gate whose sessions end dead as `GATE_SESSIONS_DEAD` (#500)

### Changed

- shipmill-setup no longer edits a repo's CLAUDE.md, AGENTS.md, or CONTRIBUTING.md when it turns changelog fragments on: `setup_state.py`'s new `CHANGELOG_RULES` warning names each line there that mentions Unreleased as file and line, and leaves the change to the maintainer (D-42) (#496)

## [0.55.0] - 2026-10-19

### Added

- A deployment tells its fixed issues: after a tag's first successful deployment to an environment of `[environments]`, read from GitHub deployments, the watch reports UNANNOUNCED for each closed issue whose fix the tag holds and the environment didn't run before, and `shipped.py --environment <name> --post` comments `Deployed to <environment> in <tag>.` under a `<!-- shipmill:available: <environment> <tag> -->` marker, once per issue and environment (spec 021) (#393)
- The watch reads the requester's answer to a pre-release notice: REQUESTER_CONFIRMED when the issue's author reacted 👍 to it, and REQUESTER_REPORT when they commented after it or reacted 👎, for a session to hand to triage as a possible regression; anyone else's reaction gives no row, an issue a bot opened has no requester, and neither row is an action or labels, holds, or reopens anything (spec 021) (#394)
- `shipmill milestones` (`--json` for one object) prints spec 022's MILESTONE_WAITING and MILESTONE_OVERTAKEN rows, the overtaken one with its number, the version to rename it to, and the rename through `shipmill gh api`; github-ship-watch's `watch_state.py` runs it when a lane sets `milestone = true`, so `shipmill status --rows` and `--json` show both rows, MILESTONE_OVERTAKEN is an action (exit 1), and under "watch" a pass renames an overtaken milestone (#475)

### Changed

- Product intake reads the direction's Goals and Non-goals: each opportunity issue says `Serves: G-n` or `Serves no goal`, the accept question to the maintainer says the same, and an opportunity serving no goal is never proposed for acceptance on demand alone (#488)

## [0.54.0] - 2026-10-19

### Changed

- Docs: no stable release is described as a soaked rc. `docs/release-lanes.md` shows a stable lane that releases main's head after every green batch, the fix-forward, revert, hotfix, and rollback order for a bad batch, and a "Stable releases" section on the breaking hold, `promote_from = "rc"` with no age, and `min_soak_days`, deprecated in 0.53.0 and refused from the next minor, with `shipmill upgrade --apply stable-every-batch` as the migration; `README.md`, the site, shipmill-setup's lane table, and the triage rubric's "a breaking release waiting for the maintainer" row follow (#463)

### Fixed

- Plugin: the fix printed for a stale shipmill@shipmill install (the gate's `PLUGIN_STALE` tick, `doctor`, `status`, the setup checklist, and github-ship-watch's `SHIPMILL_OUTDATED`) runs `claude plugin marketplace update shipmill` before the update or reinstall, and the gate's daily update with `plugin_update = true` refreshes the marketplace once before updating its checkout's installs, reporting a failed refresh and still trying the update; `claude plugin update` alone left an install behind when Claude Code's copy of the marketplace predated the release (#477)

## [0.53.0] - 2026-10-18

### Added

- `shipmill status` reports MILESTONE_WAITING, with its reasons, while a lane with `milestone = true` has a milestone with no open issues whose specs aren't built or shipped, and MILESTONE_OVERTAKEN, with the rename to the version the lane cuts next, when a stable tag of an open milestone's version exists while the milestone has open issues; both are read with the release's own planner, which no milestone changes the bump of (spec 022) (#398)
- Skills: the agents work toward `docs/product.md` (spec 024, D-34). github-issue-triage's verdict on new behaviour names the goal it serves (`Serves: G-n`), gives won't fix for a non-goal and postpone for a feature serving no goal, still hands a user's request serving none to product intake, and leaves bug fixes alone; github-issue-resolve writes the pull request's `## Plan` (Serves, Files, Order, Proof) before the code and updates it before a push that departs from it; the reviewer brief carries the `REVIEW.md` rubric, the direction's Goals, Non-goals, and Quality bar, and the plan, with nits capped; github-pr-triage never merges an edit to the direction on its own judgment; shipmill-setup asks the maintainer for the direction when it connects `[agents]`, never inventing a goal. A repo without `docs/product.md` triages, plans, and reviews as before (#408)
- Delivery hooks: after an edit of `docs/product.md`, a file under `docs/product/`, or a `REVIEW.md`, the PostToolUse hook runs `shipmill product check` or `shipmill review check` and shows a failed check's output to the model (#445)
- Hooks: `shipmill doctor`, for a repo with `[agents]`, prints a line per delivery-hook rule, on or off and why, and self-tests the hook of the plugin install a session would load on a refused `gh pr merge 1 --rebase`, failing with the fix when it doesn't refuse, the install has no `hooks/hooks.json`, `uv` isn't on PATH, or a settings file sets `disableAllHooks`; it warns when it can't read what a session loads (the plugin listing, a settings file) and when `origin/HEAD` is unset. A headless gate runs the same self-test before a launch and, when it fails, starts no session and reads `HOOKS_FAILED`; an interactive gate reports it and starts the session (#446)
- A breaking stable candidate gets its `Ready to release` issue, with the breaking entries listed first, even in a run that releases rc or dev, and only a person's hand start releases it: `shipmill plan --actor` (from `$GITHUB_TRIGGERING_ACTOR`) skips stable for a `[bot]` login or a run naming no actor, and land closes the issue once the release is tagged (#462)

### Fixed

- Hooks: when uv is missing, can't find or install a Python 3.11 or newer, or `hooks/delivery.py` is missing, the hook prints one line naming `shipmill doctor` and exits 1, so the command runs unchecked instead of every shell command being refused (#458)

### Changed

- A trigger never releases a breaking change on stable: when quiet time, a window, or a milestone makes the stable lane due and its pending entries (at the rc's base, for a promotion) sit under a `major` heading, `shipmill plan` proposes it with the cause "a breaking change waits for the maintainer's decision" under `act` too; starting the stable lane by hand still releases it (#459)
- `shipmill init` writes a stable lane that releases after every batch of merges (`quiet_minutes = 30`), with no `promote_from`, `min_soak_days`, `schedule`, or `milestone`, and the rc lane only as comments, so the `release.yml` it derives has no schedule; `shipmill upgrade --apply stable-every-batch` takes `min_soak_days` out of `[lanes.stable]`, keeps `promote_from`, and adds `quiet_minutes = 30` only to a table with no trigger, every other byte left as it was (#461)

### Deprecated

- `[lanes.stable] min_soak_days`: still honoured for this minor release, with a `shipmill doctor` WARN naming spec 029 and `shipmill upgrade --apply stable-every-batch`; the next minor release refuses it. `shipmill doctor` also warns about a prepare or land job lacking `issues: write` for a config whose stable lane can hold a breaking change (`[bump] major`), in the one warning per job it already gives (#460)

## [0.52.0] - 2026-10-18

### Added

- Evals: `shipmill evals check [--repo DIR]` validates the agents' eval suite, `evals/`, without a model, exiting 1 with one line per case naming the rule it breaks (an unlisted case or a listed one with no directory, a skill not under `skills/`, tags not naming it, a malformed source, an unknown kind, a commit that does not resolve, no deterministic grader outside a finding case, `max_turns` above 40 or `timeout_seconds` above 900); a repository with no case under `evals/` passes, and CI runs it on every pull request (#437)
- Evals: eval cases run offline with no token: `evals/bin/gh` answers reads from a case's recorded fixture, logs every read, write, and miss to `.eval/gh.jsonl` without contacting GitHub, and records reads with `EVAL_GH_RECORD=1`; `evals/scaffold.sh` sets a case's workspace at its commit with its fixture at `.eval/`, and the shared `no-miss` grader fails a run that read anything unrecorded (#438)
- The policy reads an optional `[hooks]` section in `.github/shipmill.toml`: `default_branch` (true or false, default true) and `private` (a list of globs, default none), refusing any other key or a wrong type with exit 2 naming the key (#440)
- Plugin hooks: in a repo whose `.github/shipmill.toml` has `[agents]`, a PreToolUse hook refuses a plain `gh` write while `app_id` is set, a rebase merge, and a force push without a lease pinned to a commit, each with the command to run instead (#441)

### Changed

- Every skill's "Improve the skill" section says a lesson comes with a case under `evals/` that fails without it, in the same pull request; the postmortem template gains an `## Eval case` section; and github-pr-triage never counts a red `evals` check as unrelated: it blocks the merge unless the maintainer accepts that run (#439)

## [0.51.0] - 2026-10-18

### Added

- The notices on fixed issues name their stage: a dev or rc tag posts `Released in <tag> (pre-release).` with the pin command and that a plain install gets it with the next stable release, a stable promotion of an rc tells every issue the rc fixed, and each notice starts with a `<!-- shipmill:available: <stage> <tag> -->` marker so a rerun posts nothing; a new optional `[notices]` section in `.github/shipmill.toml` sets the `pin` and `install` commands, with `{version}`, `{tag}`, and `{name}` (spec 021) (#392)
- `specs.py split NNN --milestone <title>` puts every proposed build issue in the feature issue's milestone, as a `milestone:` line and a `milestone` key in `--json`, and the spec gate files each with `gh issue create --milestone` (#399)
- `triage_state.py` reports OFF_MILESTONE, an action, for an open build issue whose feature issue (its sub-issue parent in the repo) is in a milestone the build issue isn't in, so a goal's milestone holds every build issue the release lane reads (spec 022) (#400)
- `shipmill product add|edit|retire` and `shipmill review add-rule|protect|set-cap|retire`
  (`--dir DIR` for a subdirectory's `REVIEW.md`) edit one structured line of
  `docs/product.md` or a `REVIEW.md` and print it: an added id is one above any the file's
  git history held, a missing section is written in its fixed place, a moved section's file
  is edited, every other line stays byte for byte, and a file its check refuses exits 2
  without a write (#404)
- `shipmill doctor` fails a repo whose config has `[agents]` and no `docs/product.md`, or one
  `shipmill product check` refuses, naming the fix; a repo without `[agents]` gets no direction
  line (#405)
- `specs.py check` refuses a spec that isn't built without a `serves:` line naming the goals of `docs/product.md` it serves (or `quality bar`), or naming a goal the direction doesn't list, sections moved to `docs/product/` included; a repo without a direction is checked as before (#406)
- PR triage: `pr_gate.py` reads the direction and `REVIEW.md` from the default branch (spec 024). It refuses an agent's pull request (authored by `--bot-login`, or any named with `--agent`) whose body has no `## Plan` with `Serves:`, `Files:`, `Order:`, and `Proof:`, or whose `Serves:` names a goal `docs/product.md` doesn't list (exit 6, REFUSED); a repo without `docs/product.md` and a person's pull request skip the check. A pull request whose files match a `REVIEW.md` Protected areas glob, or that edits `docs/product.md` or `docs/product/`, waits on the maintainer (exit 5, NEEDS_DECISION) until `--maintainer-accepted`. It reads them at the checkout's `origin/HEAD`, or at `origin/<base branch>` when that isn't set; outside a checkout, or when the default branch holds neither file, it gates exactly as before (#407)

### Changed

- `milestone = true` makes a lane due only once the milestone's goal is built: every spec whose Issues section names one of its issues, or whose file one of its issues links, says `status: built` at main's head, and each of their build issues closed by a merged pull request in the candidate's base (the rc's base, for a promotion), closed as not planned, or confirmed by a trusted close-confirmed comment; the plan names what holds it, and a milestone no spec belongs to is due as before (spec 022) (#397)
- `shipmill gate` starts no session while the `shipmill@shipmill` install a session in its
  checkout would load is older than the latest release (D-35, superseding D-23's "the
  session still starts"). It reads that install at any scope, user scope included, as
  Claude Code picks it (the most specific scope installed for the checkout's project: local,
  project, user, then managed; a linked worktree's project is its main checkout), after the
  daily `plugin_update` when that is on. The tick reads `PLUGIN_STALE: ...` with the
  install's version and scope, the latest release, and the command that updates it, stops
  and starts no session, and the next tick with a current install launches; a failed read
  is printed and the session starts. `gate --json` adds `loaded`. `shipmill status` shows a
  paused gate as waiting on you with that command, and github-ship-watch's
  `SHIPMILL_VERSION` (so `status`, `doctor`, and the setup checklist) names the install a
  session loads, warning when it is behind (#417)

### Fixed

- `triage_state.py` links a PR to an issue by a closing keyword only in the PR's title outside backticks or at the start of a body line outside a code fence, the rule `shipped.py` reads, so a PR that quotes "Closes #N" mid-line no longer reads as the issue's fix or makes DONE_NOT_CLOSED close it (#416)

## [0.50.0] - 2026-10-18

### Fixed

- Shipped notices: a PR's closing keyword counts only at the start of a body line, in its title, or as GitHub's closing link, never quoted mid-line or in backticks, and a number with no issue behind it is skipped with a note instead of stopping the watch and the gate with exit 2 (#368)
- github-issue-triage: post the close-confirmed comment once the issue is closed, never with `gh issue close --comment`, which posts it before the close so it never counts (D-29); specs 005 and 014 note D-30's trusted upgrade issues (#369)

### Deprecated

- Config: `[roadmap]` is deprecated (D-32). A config with it still loads and the policy validates it, but nothing reads it, and `doctor` warns that the work-in-progress limit is now `[agents] wip`; the next minor release refuses `[roadmap]` (#377)

### Added

- Config: `[agents] wip = N` (1..100) is the work-in-progress limit github-issue-triage reads (`triage_state.py --wip N`): at most N issues in progress at once; without it there is no limit (D-32) (#377)
- `shipmill product check|show|ids` reads the product's direction, `docs/product.md` (spec 024): check exits 1 naming the file, line, and rule each broken heading, item, id, or moved section breaks; show prints it, or only `--section` sections, as Markdown or `--json`; ids lists every id with its text, moved sections in `docs/product/` resolved (#402)
- `shipmill review check` exits 1 naming the file, line, and rule when a `REVIEW.md`'s Important, Nits, or Protected areas section breaks its format, at the root or in a subdirectory, and passes free sections and a repo without one; `shipmill review show [--path FILE ...] [--json]` prints the rubric for the changed files, the root's and their directories' merged, each item with its file and the smallest cap (#403)

### Removed

- Product intake: the roadmap plan is gone (D-32). The skill no longer proposes, ranks, or creates milestones; `roadmap_state.py` and the milestone-proposal template are removed, and a milestone is the maintainer's own list of what a version must hold. Grouping requests into opportunities stays (#377)

## [0.49.0] - 2026-10-17

### Changed

- github-pr-triage lands a pull request with a squash merge, and the base of a stack with a merge commit, instead of matching the repo's history; it never rebase-merges (D-33) (#378)

## [0.48.0] - 2026-10-10

### Changed

- A headless gate now asks the config-upgrade question: with `--trusted-only`, `triage_state.py` trusts an issue the release workflow opened as the Bot `github-actions[bot]` when it carries both the `shipmill-upgrade` label and the `<!-- shipmill-upgrade: <id> <version> -->` marker as its first line, so `watch_state.py` reports it as UPGRADE_PENDING instead of UNTRUSTED; any other `github-actions[bot]` issue stays UNTRUSTED (D-30) (#314)
- shipmill.dev: the tab icon is the gear mark from the page and its preview image, and the preview's source, `site/og.html`, sits next to `og.png` to redraw it (#361)

### Added

- Triage: a right close can end SUSPECT_CLOSE. `triage_state.py` reads each recently closed issue's last 5 comments (paging back to the close only when all 5 came after it) and drops the SUSPECT_CLOSE row when a comment after the last close has `<!-- shipmill:close-confirmed -->` as its first line and comes from an OWNER, MEMBER, or COLLABORATOR or the `--bot-login` App; an outsider's marker never counts, and a reopen and a new close re-arm it. The skill's step 7 and `references/comments.md` give the comment (#332)

### Fixed

- Triage: `triage_state.py` no longer reads SUSPECT_CLOSE for an issue closed by a commit that names it only mid-line when a same-repo merged pull request closes it, by GitHub's link or a closing keyword in its title or body; a commit with no such pull request, or one that only mentions the issue or never merged, still reads SUSPECT_CLOSE (#363)

## [0.47.0] - 2026-10-10

### Added

- Triage: an issue labelled `human` is a person's item, triaged from the start and never dispatched; with every hold closed it reads HANDOFF_DUE until a trusted `<!-- shipmill:handoff -->` comment, WITH_PERSON until an assignee or trusted author replies `done`, then VERIFY_DUE, and NO_ASSIGNEE with no assignee; one closed as completed by a person with a `## Check` section reads VERIFY_CLOSED (never SUSPECT_CLOSE) until a trusted `<!-- shipmill:verified -->` comment, and `--wip` never counts a person's item (#342)
- Triage: `chains.py show <owner/repo#N>` prints the chain an issue belongs to, every issue it waits on and every issue that waits on it (natively or as its parent), recursively and each once across repos, with its executor (`agent`, or `person: @login` for a `human` item) and its state (CLOSED, BLOCKED with the open holds, READY); a READY item in a repo whose `.github/shipmill.toml` has no `[agents]` table reads NO_GATE and the command exits 1. With `--trusted-only` it never reads or follows an untrusted author's issue, and on a forge without issue relations it walks the `Depends on` lines alone. github-ship-watch reports each such item in a chain of the repo's open issues as a `CHAIN_NO_GATE` row, and a walk that fails as one `CHAIN_UNREADABLE` row, both actions for a person (#343)
- Watch and setup: github-ship-watch lists a person's item waiting on its assignees in ISSUES_OPEN as `WITH_PERSON #N (@login ...)` (triage_state.py's `--json` line for WITH_PERSON now carries an `assignees` list), and shipmill-setup's `setup_state.py` wants the `human` label wherever it wants `needs-decision` and `--fix` creates both (#344)
- Triage: the skill documents chains of work, in a Chains section and its references: the two link forms (`Depends on` lines and GitHub's blocked-by and sub-issue relations) and `chains.py link`, a person's item (the `human` label, each of its states, and what a session does for it, from the hand-off comment to checking the done report against its `## Check`, with the needs-decision question when the check can't run), a parent's close, and `chains.py show`; the spec gate links build issues with `chains.py link`, and `docs/flow.md` walks a chain across three repos with a person's step in it (#345)
- shipmill.dev: a link preview image (`og.png`, 1200×630) with `og:image` and `twitter:card`, so a shared link shows the page's headline and conveyor instead of text only (#351)

### Fixed

- `chains.py show --trusted-only`, the watch's chain walk, judges an issue's author by the repo the walk started from (D-16), not by the issue's own repo, where an outsider owns their own: an issue in another repo is followed only when its author is the starting repo's owner or collaborator (one `gh api repos/<repo>/collaborators/<login>` per login, cached) or the `--bot-login`, so an outsider's issue linked to a public one no longer makes every watch tick report CHAIN_UNREADABLE (#355)
- `shipmill status` knows spec 017's person's-item states: HANDOFF_DUE, VERIFY_DUE, and NO_ASSIGNEE are listed to triage, WITH_PERSON is parked with the logins it waits on (`(@login ...)`), and VERIFY_CLOSED is a closed item to check on its own `verify close` line, no longer counted among the open issues; CHAIN_NO_GATE and CHAIN_UNREADABLE wait on you on a `chain` line with their fix instead of under "other" (#358)

## [0.46.0] - 2026-10-10

### Added

- `docs/design/product-layer.md` maps the product layer (feedback, opportunities, specs, build items, decisions, milestones, releases), who moves each object, and the gaps ranked, starting with #334, #336, #337 and #338
- Triage: a GitHub issue dependency (blocked by) or a sub-issue holds a triaged issue as a "Depends on" line does, in any repo, listed once with its text holds and marked `(native)` or `(child)`; a parent's note starts with `children K/N closed`, and a forge that can't read the relations falls back to the text holds with one note (#340)
- Triage: `chains.py link <owner/repo#N> --blocked-by <owner/repo#M>` and `--child <owner/repo#C>` write a dependency both as GitHub's native relation (blocked by, or sub-issue) and as a `Depends on` line in the issue's body, adding only the half that is missing; when the forge refuses the relation it writes the line alone and says `text only:` (#341)

### Changed

- shipmill.dev: a new landing page with the run of #312 to 0.41.2 as its proof, the seven stages, per-stage control, release lanes, and a contact address, `hello@shipmill.dev` (#346)

## [0.45.0] - 2026-10-09

### Changed

- `shipmill init` derives `release.yml`'s schedule from the policy (spec 015): the hourly tick
  only when a lane sets `milestone` or the stable lane promotes with `quiet_minutes`, one cron
  per UTC window time when the lanes are schedule-only, and no `schedule:` at all when every
  run starts from a push or by hand, so a private repo stops paying for idle hourly runs. The
  starting policy still gets the hourly tick. `shipmill init --caller` rewrites only
  `release.yml` from the existing policy (with `--ci` and `--runs-on`), and `shipmill doctor`
  warns on a `schedule` check naming each cron the policy needs that `release.yml` lacks (#324)

### Added

- Self-hosted runner docs: `docs/release-lanes.md` gains "Self-hosted runners" (the `runs-on` input, `init --runs-on`, what the runner needs, and the settle wait holding it) and "The schedule in `release.yml`"; shipmill-setup asks for the runner on a private repo, warns when a self-hosted runner also runs deploys, and rewrites `release.yml` with `init --caller --force` after editing the policy; `setup_state.py` warns with `RUNNER_SHARED` when a deploy or dispatch workflow runs on shipmill's runner labels while a lane sets `quiet_minutes` (#325)

### Fixed

- With `[agents] app_id` set, a gate session's prompt names the App's `<slug>[bot]` login and
  tells the session to pass `--bot-login '<slug>[bot]'` to `triage_state.py` and
  `watch_state.py`, and github-issue-triage's steps 1 and 7 say so too, so a session's own
  reads no longer show an App question the maintainer answered as NEEDS_DECISION, or, with
  `--trusted-only`, an issue the App opened as UNTRUSTED; a repo without an App gets the same
  prompt as before (#329)

## [0.44.0] - 2026-10-09

### Fixed

- A stable promotion skips when `.github/workflows/` changed since the rc it would promote, since the release's CI runs main's workflows on the rc's code, and the same run cuts the next rc instead, which carries the new CI and soaks before it is promoted (#317)

### Added

- The reusable `prepare.yml` and `land.yml` take a `runs-on` input, a runner label or a JSON
  list of labels, that every one of their jobs runs on; it defaults to `ubuntu-latest`, so a
  caller that passes nothing runs as before. `shipmill init --runs-on <runner>` writes it
  into `release.yml`'s `prepare` and `land` jobs, a label bare and a list as compact JSON in
  single quotes, and exits 2 naming the value for one that isn't a runner label or a
  non-empty JSON list of labels, writing no file; without the flag `release.yml` is the one
  `init` wrote before (spec 015) (#323)

## [0.43.0] - 2026-10-09

### Fixed

- `shipmill status --rows` and `--json`, and the summary after a failed App check, read with the App's `--bot-login` when the config sets `[agents] app_id` and its key is on this host, so an App question the maintainer answered no longer reads NEEDS_DECISION (#311)
- `shipmill settle-minutes` prints 0 when the policy's mode is `off`, so the settle job no longer sleeps billed runner minutes after every push for a run that then skips; the release lanes reference adds the cost on private repositories, and shipmill-setup reads the repo's visibility and, on a private repo, offers the cheaper setups with rough monthly figures before choosing lanes (#318)

### Changed

- shipmill's site is at `https://shipmill.dev/`, and its health URL is
  `https://shipmill.dev/health.json`; the old `shipmill.github.io/shipmill` addresses
  redirect there. The package homepage and the plugin's homepage point at it (#315)

## [0.42.0] - 2026-10-09

### Added

- Config upgrades are asked about and carried out: `watch_state.py` reports an open `shipmill-upgrade` issue as `UPGRADE_PENDING` (or in NEEDS_DECISION while its question waits), github-ship-watch asks the maintainer through the needs-decision protocol under `[autonomy] upgrade = "propose"` and opens the upgrade pull request as the App on `shipmill/upgrade-<id>`, github-pr-triage merges it only on an accepting answer from an owner, member, or collaborator or under `act`, and `shipmill upgrade --propose` takes the `shipmill-upgrade-later` ("not now") label off only once a newer shipmill release changes the upgrade (#281)

### Fixed

- An answered needs-decision issue reads DECIDED in `triage_state.py`, an action the gate starts a session for on the next tick instead of after its retry window, and a hold word in one sentence of a comment line no longer holds the issue on a link another sentence names (#309)

## [0.41.2] - 2026-10-09

### Fixed

- A headless gate session no longer stops on a chained Bash call whose commands are all on
  the allowlist (`cd <dir> && git push`): the skills and the implementer and reviewer briefs
  run one allowlisted command per Bash call (`git -C <dir>`, no `;` or `&&` chains or pipes
  into unlisted tools) and rerun a denied chain as separate calls; a command that isn't on
  the list is still a needs-decision (#312)

## [0.41.1] - 2026-10-08

### Fixed

- github-pr-triage no longer tells a reviewer to reword an Unreleased entry after a rebase in
  a repo with changelog fragments, which `changelog_guard.py check` fails: stale wording is
  fixed in the fragment that holds the entry, and an entry still under Unreleased stays or
  moves into a fragment in the same PR (#304)
- `shipmill upgrade --apply changelog-fragments` writes `changelog.d/README.md` with an
  example in the config's `[changelog] style`, as `shipmill init` does, instead of always
  the keep-a-changelog one; it refuses a style it doesn't know, and still leaves an existing
  `README.md` alone (#305)

## [0.41.0] - 2026-10-08

### Changed

- `shipmill gate --json`'s `plugin` changes shape: it was `installed`, `latest`, `updated`,
  and `error`, and is now `latest`, `installs` (each `scope`, `installed`, `updated`), and
  `error`, one entry per install keyed on the gate's checkout (#240)

### Fixed

- The package metadata names its author as Roman Medvedev instead of the handle Romamo
- The LICENSE names the copyright holder as Roman Medvedev instead of the handle Romamo
- With `[agents] plugin_update = true`, the gate now updates every shipmill plugin install
  keyed on its checkout, at local scope as well as project scope, so a gate whose checkout
  has a local install (shipmill's own) no longer stays on an old release (D-23). After the
  update it reads the installs again and reports a failure, not an update, when an install
  stayed behind or an install in another folder changed; the session still starts (#240)

### Added

- `shipmill upgrade --propose` opens one issue labelled `shipmill-upgrade` per pending
  config upgrade, with `<!-- shipmill-upgrade: <id> <version> -->` on its first line, and
  updates it in place on later runs; under `[autonomy] upgrade = "observe"` it opens none.
  An upgrade whose issue was closed while the config lacks its key is declined: never
  proposed again, and no longer listed by `shipmill upgrade`, which now reads the
  `shipmill-upgrade` issues when one is pending. A config that sets the key closes its open
  issue as completed. The reusable `land.yml` runs it in its own `upgrade` job after a
  release lands, with the `issues: write` the caller's land job already grants, so no
  caller workflow changes, and a failure there names the upgrade and fails that job only,
  never the release; a dry run proposes nothing. `shipmill doctor` lists each pending
  upgrade with its fix, never failing on one, and warns about a land job without `issues:
  write` only when `upgrade` is propose or act and an upgrade is pending (D-9); `shipmill
  status` lists each pending upgrade with its
  issue's link or the `--apply` command as its fix (spec 014) (#280)
- Changelog fragments are on by default: `shipmill init` sets `[changelog] fragments =
  "changelog.d"` and writes `changelog.d/README.md`, and `shipmill init --no-fragments`
  writes neither; in a repo with fragments, `changelog_guard.py check` fails a pull request
  that adds a line under Unreleased, naming the fragment to write, or a fragment that
  doesn't read; the skills add a fragment instead of editing `CHANGELOG.md`, and shipmill's
  own pull requests do too (spec 013) (#274)

## [0.40.0] - 2026-10-08

### Changed

- Decision D-27: with `[changelog] fragments` set, a revision whose tree has no fragments
  folder and whose own config doesn't set the key has no fragments; spec 013 gets
  S-013-17 for it (#291)

### Fixed

- A repo that turns on `[changelog] fragments` mid-cycle can plan and release the stable
  promotion of an rc cut before the folder existed, and run `shipmill notes` and proposals
  against an older tag or base: a revision whose tree has no fragments folder, and whose
  own `.github/shipmill.toml` doesn't set the key, reads as no fragments, and the stable
  stamp applies that to the base it releases; HEAD when planning, and a revision whose
  config sets the key, still exit 2 naming the folder. Only `[changelog] fragments` is
  read from that revision's config, so an older config's retired keys don't block it;
  malformed TOML or a `fragments` that isn't a string fails (D-27) (#291)

## [0.39.0] - 2026-10-08

### Changed

- Decision D-26: when a stable release folds its rc sections, prose before an rc
  section's first `### ` heading is dropped, and any other text outside an entry still
  fails the fold (#283)

### Fixed

- A stable promotion folds rc sections that open with prose, such as "The 34th 1.0 release
  candidate: 2 breaking changes, ...": the prose before an rc section's first `### `
  heading is dropped, in both styles, so `shipmill plan` and `prepare` no longer fail with
  `text outside a '- ' entry` (D-26); any other text outside an entry, or a list item
  before the first heading, still fails the fold (#283)
- `shipmill plan` no longer stops at a stable lane that can't work out its candidate,
  such as an rc section it can't fold: it goes on to rc and dev, names the stable lane's
  error in the reason when one of them releases or proposes, and exits 2 with that error
  only when none does; `--lane stable` fails as before. An rc, dev, or hotfix `prepare`
  never reads the fold (#296)

## [0.38.0] - 2026-10-08

### Added

- Changelog fragments on the hotfix lane (spec 013): a hotfix's section holds the
  Unreleased entries and the fragment entries its merges added (each merge's added or
  modified fragments against those it deleted or modified, by `git diff` with its first
  parent, so a renamed fragment adds nothing), and the merges' fragment files stay off
  the release branch, as `CHANGELOG.md` does; a merge that adds neither still fails. `shipmill sync`,
  after a hotfix or a stable release cut off a moved main, deletes on main each fragment
  whose every entry the section holds, and exits 2 naming the entry when the section
  holds one that is in neither Unreleased nor a fragment on main. Without `[changelog]
  fragments` nothing changes (#273)

### Changed

- Spec 011, a fix on every non-OK status row, is built: each of its 20 criteria is checked
  against main under its Verification section (#242)

### Fixed

- `shipped.py --post` (its "Released in" notices) and `setup_state.py --fix` (its labels)
  write as the App through `uvx --from git+https://github.com/shipmill/shipmill@v0
  shipmill gh` when the checkout's `.github/shipmill.toml` sets `[agents] app_id`, as spec
  012 asks of every write, instead of as the person running them; without `app_id` they
  use plain `gh` as before. A `shipmill gh` exit 2 stops the script with nothing retried,
  and a config that can't be read, or an `app_id` outside a readable `[agents]` table,
  exits 2 before anything is written. The config is the checkout's, so a run from a
  subfolder still writes as the App. Reads stay on plain `gh` (#290)

## [0.37.0] - 2026-10-08

### Changed

- `shipmill gate`'s QUIET line names the pull requests it leaves for a person: with no
  work and pull requests in `PRS_OPEN` while `[agents] prs` isn't true, it reads `QUIET:
  nothing needs an agent; N pull request(s) wait to land, landing off ([agents] prs =
  false)`; with none waiting it reads as before. A row's `fix` from `watch_state.py --json`
  enters neither the gate's fingerprint nor its session prompt, so a new fix starts no
  session (#260)
- The six skills that write to GitHub run every `gh` call that writes as `shipmill gh`
  when the repo's config sets `[agents] app_id`, in every session, gated or started by
  hand, and stop on its exit 2 instead of retrying with plain `gh`; a decision a person
  gives in the session is posted with the first line `Decision by @<login>, relayed by
  <agent>`; `docs/install.md` and shipmill-setup document `shipmill gh`, the no-checkout
  token cache, and that the App's identity covers the sessions a person starts. Spec 012
  is built (#263)

### Added

- Changelog fragments, the core of spec 013: `[changelog] fragments = "<folder>"` in
  `.github/shipmill.toml` makes each `<folder>/<name>.md` pending alongside Unreleased.
  `shipmill plan` reads them at the planned revision through git and bumps by their
  headings; `propose`, `notes`, and a pre-release's GitHub release list them; a stable
  `prepare` writes Unreleased, then the fragments in file-name order, then the version's rc
  sections into one section and deletes the released fragments in the release commit,
  keeping `README.md`; dev and rc releases leave the folder alone. A missing folder or a
  malformed fragment exits 2 naming it, and `shipmill doctor` counts fragments and names
  one a released section already holds, with the `git rm` that removes it. Without the
  key nothing changes (#272)
- Spec 011: github-ship-watch's `watch_state.py` and `shipmill status` run a `gh` read that
  fails on an `HTTP 5xx`, a timeout, or a reset or refused connection once more after 5
  seconds; when it fails again, the error line ends `transient GitHub API error: rerun`. An
  auth, not-found, or any other failure still fails at once, and no write is ever rerun
  (#261)
- `shipmill upgrade` lists the config upgrades a repo hasn't decided (`--json` for
  scripts): `changelog-fragments` until `[changelog] fragments` is set to any value, and
  `plugin-update` for a config with an `[agents]` section and no `plugin_update` key.
  `shipmill upgrade --apply <id>` adds the upgrade's line at the end of its table, keeping
  every other byte of `.github/shipmill.toml`, creates the files it owns
  (`changelog.d/README.md`), and commits nothing; an unknown id, one that doesn't apply, or
  one already decided exits 2 naming it. `[autonomy] upgrade` takes observe, propose (the
  default), or act, and an open hold reads act as propose; doctor's autonomy row names it
  (spec 014) (#279)

### Fixed

- A failing `shipmill plan` no longer stops github-ship-watch's `watch_state.py`, so the
  gate reads a repo's issues and pull requests again: the failure is a new `BOT_PLAN_FAILED`
  row on the release workflow, with the planner's error line and the plan to run to see it, an
  action for a person (exit 1, not an agent's), read as no release due; `shipmill status`
  reads it as STUCK (#276)

## [0.36.0] - 2026-10-08

### Added

- Spec 014: config upgrades. shipmill proposes a feature that needs an opt-in in a repo's
  config (changelog fragments, `plugin_update`) as an issue, asks the maintainer through
  the needs-decision protocol, and opens the pull request once they accept;
  `[autonomy] upgrade` picks observe, propose, or act, and a declined upgrade is never
  proposed again (#277)
- Spec 013: changelog fragments. With `[changelog] fragments = "changelog.d"`, each pull
  request adds its entry as its own file instead of editing `CHANGELOG.md`, so PRs stop
  conflicting on it; a stable release writes the fragments into its section and deletes
  them, and `shipmill init` turns them on by default (#256)
- github-ship-watch's `watch_state.py` gives each row that needs a person or an agent a
  fix, the one line that clears it: `gh run rerun <id> --failed -R <repo>` for a failed
  bot, operate, or publish run, the lane to start for a stalled bot, the `git -C` commands
  for a stale worktree, the close command for a hold, the skill to run for issues,
  incidents, and untrusted items, and for open pull requests no gate lands, the
  `[agents] prs` setting. `--json` adds it as `fix` (a string or null) beside the
  unchanged keys, and the table prints it on an indented `fix:` line; a fix names its repo
  and checkout and never quotes an issue's or a pull request's title. `fleet.py` reads
  the new key (#258)
- `shipmill gh <args>` runs the `gh` on `PATH` with exactly those arguments, as the repo's
  App when `[agents] app_id` is set (a token limited to gh's `-R`/`--repo`, else origin's
  repo; any failure to get it exits 2 and never runs `gh`), else as the host's login with
  no empty `GH_TOKEN`; and `shipmill app-token` works outside a checkout, caching under
  `$XDG_CACHE_HOME/shipmill/<owner>/<repo>/` with mode 0600 (spec 012) (#262)
- `AGENT_AS_PERSON`: with `[agents] app_id` set, `shipmill status` prints a WARN row and
  `shipmill doctor` a WARN check when an issue, pull request, or issue comment of the last
  7 days carries an agent's marker but a person's login wrote it, naming the count, up to
  three URLs, and the fix (`shipmill gh`); one GraphQL search, and no request without an
  `app_id` (#264)

### Changed

- `shipmill status` shows the fix for every reason it is STUCK or WAITS ON YOU, on an
  indented `fix:` line after the line it clears: the gate's launchd job, the App, the CLI
  update for the form installed, and landing pull requests when no gate does. Its item lines
  say what acting on them needs: a pull request behind or in conflict with its base, the
  pull requests covering an issue in progress, what a parked issue waits on, how to ready a
  draft, and the `git -C <checkout> pull --ff-only` for a branch behind (`fetch origin
  <branch>:<branch>` when another branch is checked out) (#259)

## [0.35.0] - 2026-10-08

### Added

- Spec 011: every row and summary line of `shipmill status` that waits on you or is stuck
  ends with its fix, an exact command scoped to where it runs or the decision to make;
  `--json` carries it as a `fix` field, and a test fails on a row without one (#242)
- Spec 012: every agent session writes to GitHub as the repo's App, not only gated ones:
  `shipmill gh` runs `gh` with the App's token and never falls back to a person's login,
  `shipmill app-token` works with no checkout, and `status` and `doctor` flag agent text
  posted under a person's name (#250)

## [0.34.0] - 2026-10-08

### Changed

- Decision D-23, superseding D-22: with `[agents] plugin_update = true` the gate updates
  every install of the plugin keyed on its checkout, local scope as well as project
  (#240)
- Decision D-24, superseding D-12: a worktree whose tip is, or was before a force-push,
  the head of a merged pull request on its branch counts as landed, so the gate's prune
  removes it (#244)
- Decision D-25: a stable promotion folds its version's rc sections in the CHANGELOG into
  the stable section, and never skips as nothing pending while they hold entries (#243)

### Fixed

- A repo that moved to shipmill with `[X.Y.ZrcN]` sections in its CHANGELOG, written by
  an earlier release bot, could never promote X.Y.Z: the stable lane skipped with "nothing
  pending under Unreleased". A stable release now counts the rc sections of its version
  (newer than the last stable section) as pending together with Unreleased, writes the
  X.Y.Z section with all their entries merged under their headings (Unreleased first, then
  the rc sections newest first, each entry once), and removes the rc sections and their
  compare links; the GitHub release notes and a release proposal list the same entries.
  When a promotion still skips, the reason names the rc sections it found or says there
  were none. An rc section holding text that is not an entry (prose, a `####` heading, a
  numbered list) stops the release with an error naming it rather than lose that text. A
  CHANGELOG without rc sections releases as before (#243)
- `shipmill worktrees` and the gate's prune no longer keep a worktree forever as
  `<N> commit(s) not landed` when review force-pushed its pull request before a squash
  merge: a branch also landed when its tip is, or was before a force-push, the head of a
  pull request merged into the default branch from that branch or its upstream, matched by
  commit SHA; commits made
  after that head still keep it, counted alone. The merged pull requests come from one
  `gh api graphql` read per run, and a failed read exits 2 and removes nothing (#244)

## [0.33.2] - 2026-10-07

### Fixed

- A headless gate session no longer loses its background subagents 10 minutes after its
  last turn: the gate starts `claude -p` with `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` in
  its environment unless the gate's own environment sets the variable, and
  github-issue-triage and github-pr-triage run their agents in the foreground when
  headless (#246)
- The factory stalled when a gate session left the gate's own checkout
  (`tmp/shipmill-gate`) on a branch: every tick refused it and told you to create a
  worktree that already existed. A `--refresh` tick now detaches a clean linked worktree
  on a branch to the default branch's head, keeping the branch and its commits, and
  prints `detached <path> from <branch>` (`detached` in `gate --json`); a dry run moves
  nothing. `launchd` and a tick in the main working tree still refuse a checkout on a
  branch, now with `git -C <path> switch --detach origin/<default>` as the fix, and a
  checkout with tracked changes is refused with the files named. github-issue-resolve and
  github-pr-triage now tell a gate session to work in a new worktree and never switch
  branches or commit in the checkout it started in (#247)

## [0.33.1] - 2026-10-07

### Fixed

- Gate sessions could run a working copy of a skill instead of the released plugin: every
  prompt shipmill writes or recommends (its own `[agents] prompt`, shipmill-setup's, and
  the docs' prompts and `/loop` commands) named the skills without the plugin's prefix, so
  a link or copy in `~/.claude/skills` or `~/.agents/skills` answered them. They now call
  `/shipmill:<skill>`. github-ship-watch (and so `shipmill status`) and the setup checklist
  report each such link or copy of a shipmill skill as `SKILL_SHADOWED`, with its fix
  (remove it, or call the skill with the prefix); a link into the plugin's cache isn't
  one. It is an action for a person, never an agent's. The checklist also reads an
  `[agents] prompt` that calls a shipmill skill without the prefix as `AGENTS_UNPREFIXED`,
  and a home folder with neither as `SKILLS_OK` (#236)

## [0.33.0] - 2026-10-07

### Added

- `[agents] plugin_update` (default `false`: the gate changes no install). With `true`, a
  gate tick about to start a session checks at most once per 24 hours whether its
  checkout's own project install of `shipmill@shipmill` is behind the latest release and,
  when it is, runs `claude plugin update` in the checkout first; a failed update is printed
  on the tick (and in `gate --json`'s `plugin`) and the session starts anyway (D-22).
  shipmill's own gate sets it, and `shipmill init`'s template shows it with its default
  (#233)

### Changed

- Decision D-22: the gate updates its checkout's plugin at most once a day, and only when
  `[agents] plugin_update = true`; otherwise status, doctor, and setup report the behind
  install with a fix that works in its folder (#233)
- The docs and skills recommend installing the CLI from PyPI with `uv tool install
  shipmill` (upgraded with `uv tool upgrade shipmill`) and running a plain `shipmill
  <command>`, keeping `uvx --from git+https://github.com/shipmill/shipmill@v0 shipmill` for
  when it isn't installed and for headless gate sessions; each uvx call resolves git again,
  which took minutes and filled uv's cache. The hints the CLI prints name a plain `shipmill`
  when the `shipmill` on PATH is the running install, and the uvx form otherwise.
  `docs/install.md` gains a "Clean up old builds" section on `uv cache prune` and the plugin's
  old versions under `~/.claude/plugins/cache` (#236)

### Fixed

- `shipmill status` (github-ship-watch's `SHIPMILL_OUTDATED`) reports a stale plugin
  install in the gate's checkout (`tmp/shipmill-gate`) as its own row, and for the repo's
  own install prints a fix that works: an uninstall and install at that scope, since
  `claude plugin update` in the repo picks the nested gate install (a Claude Code bug).
  shipmill-setup's checklist reads the installs too and reports `PLUGIN_OUTDATED` (not
  done) for each one behind the release, instead of `PLUGIN_OK`, and `shipmill doctor`
  reports them with the same rows and fix text: a `plugin` WARN for each install behind
  the release, a PASS when none is, and a WARN, never a crash, when they can't be read (#233)

## [0.32.2] - 2026-10-07

### Fixed

- shipmill-setup no longer calls a stalled factory healthy: `setup_state.py` adds a
  landing row, `LANDING_OFF` (exit 1) when `[agents]` has `prs = false` (or no `prs` key)
  and open non-draft pull requests wait, listing them; setup then asks whether the gate
  should land them, and checks `shipmill status`, calling the setup healthy only when the
  verdict is IDLE or WORKING (#234)

## [0.32.1] - 2026-10-07

### Fixed

- `shipmill status` shows the open pull requests waiting to land: a `to land` line lists
  each with its link, a `landing` line says whether the gate lands them (`[agents] prs`),
  and when no gate does (`prs = false`, or no `[agents]`), the verdict is WAITS ON YOU,
  naming the pull requests and the fix, instead of IDLE while the gate logs QUIET (#231)

## [0.32.0] - 2026-10-07

### Changed

- The README now says what shipmill is, why to use it, and how to start, with a
  quickstart and links that work on PyPI; the release reference (lanes, policy,
  environments, operate, autonomy, versions, CLI, limits) moved to
  `docs/release-lanes.md`. The PyPI metadata gains keywords, classifiers, and homepage,
  documentation, and issue links, and the GitHub Pages site becomes a landing page

## [0.31.1] - 2026-10-07

### Fixed

- github-ship-watch no longer reads a version tag cut before the package's first PyPI upload
  as NOT_PUBLISHED, which started a gate session with nothing to repair: such a tag reads
  PREDATES_PUBLISH, a report-only row, while a later missing release stays NOT_PUBLISHED
  (#228)

## [0.31.0] - 2026-10-07

### Added

- `.github/workflows/publish.yml` builds the release tag it is given, checks that the tag is
  `vX.Y.Z` and matches `pyproject.toml`, runs `shipmill --help` from the wheel in a fresh
  environment and checks the wheel holds the skills' state scripts, then uploads with `uv
  publish` through trusted publishing in the `pypi` environment. The stable and hotfix lanes
  dispatch it, and `docs/install.md` says shipmill is on PyPI and needs Python 3.14 (#224)

### Changed

- shipmill's own gate runs headless: `[agents] mode = "headless"`, so each gated session
  is a detached `claude -p` that asks on GitHub and ends

### Fixed

- The CLI's own hints name the full `uvx --from git+https://github.com/shipmill/shipmill@v0
  shipmill` form instead of a bare `shipmill <command>`: the `next:` line after `init`,
  doctor's workflow and operate details, the launchd error off macOS, the status picture's
  launchd reason, `app-create`'s closing line, and the operate note in the config `init`
  writes. A test fails on a bare command in any string the package prints, raises, or
  writes (#223)

## [0.30.0] - 2026-10-07

### Added

- Spec 010: each stable and hotfix release publishes shipmill to PyPI through a new
  `publish.yml`, with trusted publishing and a smoke test of the built wheel (#216)

### Fixed

- The README, `docs/install.md`, and the github-ship-watch and github-pr-triage skills no
  longer tell you to run a bare `shipmill <command>`, which nothing puts on `PATH`: they
  use `$CR` or the full `uvx --from git+https://github.com/shipmill/shipmill@v0 shipmill`
  form. `docs/install.md` shows an alias for the short name that keeps tracking `@v0`,
  and says why `uv tool install` drifts; the github-ship-watch description, always in an
  agent's context, says how to run the CLI. A test fails on a bare command in the README,
  the top-level docs, or a skill (#215)

## [0.29.0] - 2026-10-07

### Changed

- Decision D-21: every gate session, interactive or headless, asks its questions through
  the needs-decision protocol, so a question nobody answers waits on GitHub instead of
  holding the gate (#206)
- Every `shipmill gate` session asks through the needs-decision protocol, interactive
  too: the interactive prompt ends with a `Gate session:` paragraph naming your `gh`
  login, so the session posts its question as a marked comment with the `needs-decision`
  label before it asks in the session, and an unattended question waits on GitHub instead
  of reading as work. An answer given in the session is posted on the item and the label
  comes off. An interactive launch now reads your login with `gh api user` and starts
  nothing when that fails. With `app_id` set, an interactive gate checks the App before it
  reads the state, as headless does, and reads it with `--bot-login <slug>[bot]`, so a
  reply on GitHub to the bot's question wakes the item. `setup_state.py` wants the
  `needs-decision` label whenever the config has an `[agents]` section (D-21) (#206)
- `shipmill status` prints a short linked summary instead of blocks: a heading with the
  repo, its link, and the verdict, with no list of reasons, since each reason is a line of
  its own; then the repo (in sync, at which version, release ok or the problem), every
  issue and pull request waiting on a decision or listed by state with its own link
  instead of a label search, the open issues and pull requests counted with the list's
  link, the gate as `OK, launchd every N min` or its problem, the mode, the GitHub App
  (`active`, `not active`, or the problem), and shipmill's version (`up to date` or the
  update commands); empty lines are dropped, and `--rows`, `--json`, and the exit code
  are unchanged (spec 009, #212)

### Fixed

- `specs.py` honours a dropped criterion, one whose text starts `dropped in #N`:
  `coverage` prints it as dropped instead of demanding a test, `split` leaves it out of
  new build issues, and `check` needs no Issues line for it, so a built spec that drops
  criteria can pass (#219)

## [0.28.0] - 2026-10-07

### Added

- `shipmill status` says whether the factory works or is stuck: a verdict (STUCK, WAITS ON
  YOU, WORKING, IDLE) with its reasons, then the local `main` against GitHub's and the
  version each is at, the open issues and pull requests (waiting on you with a GitHub link,
  to triage, to build), the gate's job, last run, last decision, mode and App, and one
  shipmill line with the CLI and plugin versions; `--rows` prints the old table (spec 009)

## [0.27.0] - 2026-10-07

### Changed

- A gate without a GitHub App is unfinished setup (D-19): shipmill-setup makes the App step
  required before it schedules the gate, `setup_state.py` reads `AGENTS_NO_APP` for any
  `[agents]` prompt without `app_id`, in either mode, and exits 1 on it (it was headless
  only and counted as done), and github-ship-watch's `watch_state.py`, and so `shipmill
  status`, reports a new `GATE_NO_APP` row, an action for a person that never starts a
  gate session. The gate and `launchd` still run without one (#204)
- shipmill-setup asks for the gate's `[agents] mode` every time, with the App question, and
  writes `mode = "interactive"` or `mode = "headless"` (D-20); `setup_state.py` reads a new
  `AGENTS_NO_MODE` row, exit 1, for a prompt with `app_id` and no `mode` key (after
  `AGENTS_NO_APP`, one row for the section). The config's default stays interactive, and
  shipmill's own config now says `mode = "interactive"` (#205)
- Decisions D-19 and D-20: a gate set up without an App, or without an explicit
  `[agents] mode`, is unfinished setup and reads as an action, never as done (#204, #205)

## [0.26.0] - 2026-10-06

### Added

- `shipmill status` prints github-ship-watch's report for the checkout's repo, as a table or
  with `--json` its JSON lines, and exits 1 when a row needs action, so a person without an
  agent or a CI job can ask "is anything stuck?" (spec 008)

### Changed

- `shipmill gate` reads a crashed `watch_state.py` (exit 1, no rows) as a failure with the end
  of its stderr, where it read it as QUIET
- Spec 008 after a second review: status needs a checkout even with a named repo, shows the
  script's whole stderr and passes it through on success, and the gate shares the guard
  that reads a crashed `watch_state.py` as a failure, not as QUIET
- Spec 008 settled after review: `status` exits 2, not 1, when `watch_state.py` crashes
  without printing a row; `watch_command` gains a `json` parameter for the table; the
  origin and the repo check reuse `_origin_repo` and `check_checkout`

## [0.25.0] - 2026-10-06

### Added

- Spec 008 for `shipmill status`, which prints github-ship-watch's report for the checkout's
  repo and exits 1 when something needs action
- github-ship-watch compares the host's `shipmill@shipmill` plugin (`claude plugin list`)
  with the latest shipmill release: SHIPMILL_VERSION lists the installs that apply to the repo (user scope, the
  checkout, and the gate's working directory) and a marketplace on an old repo name, and
  SHIPMILL_OUTDATED names an install behind the release with the command that updates it.
  The gate's checkout was found pinned at 0.14.0 while 0.24.0 was out (#196)
- github-ship-watch reports BRANCH_DELETE_OFF when the repo's `delete_branch_on_merge` is
  off, with the command that turns it on: merged branches piled up unnoticed after a repo
  move, since only setup checked it. An action for a person, never an agent's (#194)

### Fixed

- github-ship-watch's SHIPMILL_OUTDATED no longer reports a plugin install keyed on a linked
  git worktree, such as the gate's checkout: Claude Code loads the main checkout's install
  there, so the leftover entry was never used and its update command couldn't clear it (#198)

## [0.24.0] - 2026-10-06

### Added

- `[agents] mode = "headless"` for `shipmill gate` (D-17): a launch runs `claude -p` with
  `--permission-prompts none`, the `HEADLESS_TOOLS` allowlist, `--disallowedTools
  AskUserQuestion`, and a new `--session-id`, and its prompt ends with a paragraph that sends
  a decision for your `gh` login to the needs-decision protocol. The session runs detached,
  its output in `sessions/<uuid>.log` under the state directory, and the gate tracks it in
  `gate.json` by pid and process start time: RUNNING while it runs, never WAITING. The state
  read passes `--trusted-only` (D-16), and with `app_id` set `--bot-login <slug>[bot]`; a
  headless gate refuses `--claude-arg` flags that would bring prompts back or break the
  tracking. `mode` defaults to `"interactive"`, which launches exactly as before, and
  `shipmill launchd` now writes `AbandonProcessGroup` (run it once more for an installed
  job) (S-005-1, S-005-2, S-005-3, S-005-5, S-005-6, S-005-11, S-005-19, S-005-20, S-005-21)
  (#162)
- A headless `shipmill gate` without `app_id` notifies you of each item that waits on your
  needs-decision reply, since GitHub doesn't notify you of a comment under your own login:
  on a tick that reads the state, at once and then every `remind_hours`, recorded in
  `needs-decision.json` beside `waiting.json` and under its rules. With `app_id` the bot's
  mention notifies on GitHub and the gate sends nothing; a headless launch without it says
  so. `--json` gains `mode` and a `decisions` list (S-005-12, S-005-13, S-005-14,
  S-005-15) (#163)
- shipmill-setup's checklist knows headless mode: with `[agents] mode = "headless"` it wants
  the `needs-decision` label (`--fix` creates it, color `d876e3`), and without `app_id` the
  agents row reads `AGENTS_NO_APP`, counted as done, saying GitHub won't notify you of a
  question posted as your own login. Interactive and no-`[agents]` setups see no new row,
  and an `[agents]` `mode` no longer reads as the release mode. agent-modes.md, the
  shipmill-setup skill, and install.md document headless mode: `HEADLESS_TOOLS` and how to
  widen it (`--claude-arg=--allowedTools --claude-arg "Bash(npm *)"`), the trust filter, the
  label, and notifications with and without an App (S-005-16, S-005-18) (#164)

### Changed

- Spec 005's S-005-8 counts a `needs-decision` question only from a trusted author: an
  owner, member, or collaborator, or with `--bot-login` the bot's own marker comment. An
  outsider's marker comment can no longer re-park an answered item, and a maintainer's
  question after a bot's triage comment no longer reads as its reply. The code follows in
  #184

### Fixed

- `shipmill launchd` writes each `--claude-arg` into the job as `--claude-arg=<flag>`. It
  wrote `--claude-arg` and the flag as two arguments, which the job's gate refused ("expected
  one argument") on every tick, since a separate value that starts with a dash reads as an
  option. Run `shipmill launchd` once more for a job installed with `--claude-arg` (#192)
- A `needs-decision` question now counts only from a trusted author, in `triage_state.py`
  and the pull requests `watch_state.py` reads: a comment whose first line is the marker,
  by an owner, member, or collaborator, or with `--bot-login` by the bot. An outsider's
  marker comment no longer re-parks an answered item, a bot comment without the marker is
  no question, and with `--bot-login` a maintainer's marker question newer than the bot's
  leaves the item labelled with no question, so it waits instead of reading as answered
  (S-005-8) (#184)
- github-ship-watch no longer reports `WORK_BRANCH_STALE` for a work branch whose run is
  still alive behind ten or more newer runs: with a work branch on origin, it asks GitHub
  for the release workflow's unfinished runs by status (queued, in progress, waiting,
  pending, requested), as `prepare` does, instead of reading the newest ten, and a failed
  query stops the watch (exit 2) rather than reading as no owner. The row's re-check before
  deleting the branch asks by status the same way. A pass with no work branch makes no
  extra calls (#185)

## [0.23.0] - 2026-10-06

### Added

- The needs-decision protocol for headless sessions: a question for the user becomes a
  comment whose first line is `<!-- shipmill:needs-decision -->` and a `needs-decision`
  label, and the item waits on GitHub (`references/needs-decision.md`, linked from a headless
  rule in github-issue-triage, github-issue-resolve, and github-pr-triage).
  `triage_state.py` reads such an issue as NEEDS_DECISION, no action, until an OWNER,
  MEMBER, or COLLABORATOR replies, and gains `--bot-login` and `--trusted-only` (an outside
  author's issue reads UNTRUSTED). `watch_state.py` passes both through, leaves waiting
  issues and pull requests out of ISSUES and PRS_OPEN, and lists them in a NEEDS_DECISION
  row (an action, `agent: false`) and, with `--trusted-only`, outsiders' issues and fork pull
  requests in an UNTRUSTED row, so `shipmill gate` reads a repo whose only work waits as
  QUIET (S-005-7, S-005-8, S-005-9, S-005-10, S-005-17) (#161)
- D-18: a Release run that finds a work branch no active run owns deletes it and pushes its
  own, given `actions: read`; without it, the stop stays but is reported (#175)
- github-ship-watch reports what else is going on in the repo, and every status report lists
  it: the open issues triage owes nothing on yet, by state (ISSUES_OPEN); each queued or
  running workflow run (RUNS_ACTIVE); the gate's triage mode from `[agents]` (TRIAGE_MODE);
  the Claude Code sessions on the host working the repo (AGENT_SESSION); and the gate's
  launchd loop with its last decision (LOOP). All are report-only, so the exit code and the
  gate's fingerprint are unchanged (#182)

### Fixed

- A work branch left on origin by a Release run cancelled before its cleanup job got a
  runner no longer stalls the lane: the next run's `prepare` deletes it and pushes its own
  when no other queued or in-progress run of the Release workflow could own it (D-18). This
  takes `actions: read` on the caller's prepare job, which `shipmill init` now writes; the
  reusable prepare job takes the caller's grant instead of setting its own, so a caller
  without it still runs. Every stop at a held work branch is now visible: a warning
  annotation and a run-summary line naming the branch and its commit, saying to grant
  `actions: read` when that is the cause; the run stays green. github-ship-watch reports
  `WORK_BRANCH_STALE` for a `shipmill/v*` branch no active run owns, and deletes it and
  starts the lane (#175)

## [0.22.0] - 2026-10-06

### Changed

- `docs/design/agent-modes.md` records the #160 probe of a headless `claude -p` session on
  Claude Code 2.1.291: it outlives the launchd job that started it, a call outside the
  allowlist is denied with no prompt, AskUserQuestion is absent, and it exits on its own
  even when its last reply asks a question (S-005-4)

## [0.21.0] - 2026-10-06

### Changed

- github-issue-triage asks a design question on the issue too, as a **Decision needed**
  block at the top of its verdict comment: the question in one plain sentence, the options
  numbered with the recommended one first and what each means for users, and how to answer
  (reply with a number). A reply on the issue counts as the answer, so the maintainer
  doesn't have to attach to the gate session; a held PR's decisions are asked the same way
- Spec 005 now runs headless gate sessions as `claude -p` instead of `claude --bg`, after
  the #160 probe found a `--bg` session reads `blocked` whenever its last reply asks for
  something: the gate starts the session detached, logs its output under the state
  directory, tracks it by pid, and never reads it as waiting; `shipmill launchd` sets
  `AbandonProcessGroup` so a session outlives its tick (D-17)

## [0.20.0] - 2026-10-06

### Added

- `shipmill app-install [owner/name ...]` guides installing the gate's App on more repos:
  for each repo the App doesn't cover it opens the App's Install App page and says per
  account whether to click Install or Configure and which repos to pick, then waits until
  each is covered; it never installs or adds anything itself. `shipmill app-create`'s
  install step uses the same guide (#172)
- Spec 007 for `shipmill app-install`, which guides installing the gate's App on more repos
  and accounts, and checks that it took

### Changed

- shipmill's own gated sessions write as the `shipmill-romamo` GitHub App (`[agents] app_id`)
- `shipmill app-create` makes the App yours by default (your personal account), private
  unless a gated repo is in an org, then public so it installs there; an interactive run
  asks who should own it, your account first, and `--owner` picks an org you administer
  (#167)
- `shipmill app-create` names the App `shipmill-<owner>` by default (`shipmill-agent` under
  the `shipmill` account), falling back to `shipmill-<login>`, so each account's bot is told
  apart on its pull requests; when both are taken it exits 2 naming free alternatives

### Fixed

- `shipmill app-create` sets the App's homepage to `https://github.com/shipmill/shipmill`,
  not the first gated repo's URL

## [0.19.0] - 2026-10-06

### Added

- Spec 006 for `shipmill app-create`, which makes the gate's GitHub App in one click and
  picks its owner and visibility from where the gated repos are
- `shipmill app-create` makes the gate's GitHub App in one click: it finds the accounts your
  `gh` login administers and the repos in them holding `.github/shipmill.toml`, plans a
  private App when they are all in one account and a public one when they span several
  (`--owner`, `--public`, `--private`, `--name`, `--repos` change it; `--dry-run` prints the
  plan), opens GitHub's create page with the permissions filled in, saves the key to
  `~/.config/shipmill/app-<app_id>.pem` with mode `0600`, waits for the installations, and
  prints the `app_id` line to commit; exit 1 names a repo still missing the App. The setup
  skill and `docs/install.md` use it first, the manual steps as the fallback (#155)
- Spec 005 for headless gate sessions: `[agents] mode = "headless"` starts sessions that
  can't prompt, a decision for the user becomes a `needs-decision` comment and label the
  gate waits on, and headless work is limited to trusted authors' items, with D-16 (#134)
- Spec 005's build issues: #160 to #164 (#134)

### Fixed

- D-15's `Decided` line names the issue it was decided in (#147), so `specs.py check`
  accepts a spec that cites it
- `shipmill app-create` prints each line as it happens, so a piped or backgrounded run shows
  the plan and the URL at once; its local page no longer posts to GitHub by itself, which
  lost the manifest when GitHub asked to sign in first (*We didn't find an App Manifest*),
  but shows the plan and each permission with its use and a **Create on GitHub** button to
  click again after signing in; and a taken default name moves to a free variant, while a
  taken `--name` exits 2 naming the free ones (#157)

## [0.18.0] - 2026-10-06

### Added

- `shipmill gate` prunes on each tick as `shipmill worktrees --prune` does, held or not:
  after the waiting step and before the hold check, it removes each worktree that provably
  landed with the local branch it held, prints `pruned <path> (<branch>)` for each, and
  lists their paths under a new `pruned` key in `--json`. `--dry-run` removes nothing,
  prints `would prune <path> (<branch>)`, and lists them under `pruned`. A prune error
  (`claude agents --json` or `gh pr list` failing, or git refusing a removal) exits 2 and
  starts no session; the gate's own checkout is never a candidate (#124)
- Spec 004's build issues: #141 to #144 (#136)
- `[agents] app_id` names the GitHub App gated sessions write as, and `shipmill gate
  --app-key <path>` its private key (default `~/.config/shipmill/app-<app_id>.pem`). On a
  launch with `app_id` set, the gate checks the key's mode, signs the App's JWT with
  `openssl`, and checks the App is installed on the repo with every permission spec 004
  lists, exiting 2 naming what failed (D-14) (#141)
- github-ship-watch's `watch_state.py` reports a `WORKTREE_STALE` row, report-only
  (`agent: false`, never an action), for each worktree under `.claude/worktrees/` or
  `tmp/wt-*` that `shipmill worktrees` keeps and that is over 7 days old, naming its path
  and why it is kept. It runs `shipmill --repo <repo-dir> worktrees --json` for a shipmill
  bot, so the watch needs `claude` on `PATH` there, and a failing command exits 2 as a
  failing plan does. shipmill-setup's gate section documents the prune and `shipmill
  worktrees`, and github-issue-resolve, github-pr-triage, and github-issue-triage say that
  the worktrees a session leaves behind once it exits are the gate's prune's to remove.
  Spec 002 is built (#125)
- `shipmill app-token <owner/repo> --app-id <id> [--app-key <path>]` prints a GitHub App
  installation token limited to that one repository and spec 004's permissions. It caches
  the token in `$(git rev-parse --git-common-dir)/shipmill/app-token.json` (mode `0600`,
  replaced atomically), reuses it while it has at least 10 minutes left, and exits 2 on a
  malformed cache, naming it. `--git-credential get` answers git's credential protocol for
  `https://github.com` with `username=x-access-token`; another host gets no answer, and
  `store`, `erase`, and other operations print nothing. `python -m shipmill` now runs the
  CLI, and the session's `gh` and `git-credential-shipmill` helpers, which hold no token,
  can be written for the gate's launch (#142)
- With `[agents] app_id` set, `shipmill gate` starts its session as the App's bot. After
  the App's checks it reads the bot account's id, writes the `gh` and git credential
  helpers to `$(git rev-parse --git-common-dir)/shipmill/bin/`, and launches `claude --bg`
  with `--settings` env that puts that folder first on `PATH`, makes `<slug>[bot]` and
  `<id>+<slug>[bot]@users.noreply.github.com` the git author and committer, and, through
  `GIT_CONFIG_*`, replaces the host's github.com credential helpers with the App's and
  sends `git@github.com:` and `ssh://git@github.com/` remotes over https. The env holds no
  token, and the gate's own reads keep the host's `gh` login. Any failure exits 2 before a
  session is stopped or started. The decision line ends ` as <slug>[bot]`, `--json` gains
  `identity` (`null` without an App), and `--dry-run` runs the checks, writes nothing, and
  prints `would launch as <slug>[bot]`. With `app_id` unset the launch is unchanged.
  `shipmill launchd --app-key <path>` passes the key, made absolute, to the job's gate,
  and refuses it when `app_id` is unset or the key is missing or readable by others (#143)
- shipmill-setup's gate section and `docs/install.md` give the GitHub App's setup: creating
  it with no webhook and spec 004's permission table, installing it only on the repos the
  gate works on, the private key at `~/.config/shipmill/app-<app_id>.pem` with `chmod 600`
  (or `--app-key` on `gate` and `launchd`), `app_id` in `[agents]`, the token cache and
  helpers, the dry run that proves it, and that without `app_id` sessions launch as before.
  `docs/design/agent-modes.md` describes the session's identity, `--settings` env, and the
  `app-token.json` and `bin/` state, and github-ship-watch says the App's `<slug>[bot]`
  counts as a bot in the metrics. Spec 004 is built (#144)

### Changed

- `[agents] max_wait_hours` is now `max_wait_minutes` (0..10080) and defaults to 15, so
  `shipmill gate` stops a session that has waited on you for 15 minutes unless the config
  says otherwise (D-15, superseding D-13); 0 still never stops one. A config that still
  sets `max_wait_hours` is refused naming the key. Waits read in minutes under an hour
  (`stopped <id> after 15m waiting`), and `--json` reports `waited_minutes` in place of
  `waited_hours` (#147)

## [0.17.0] - 2026-10-06

### Added

- Spec 003 for notifying when a gated session waits on you, and stopping it after an
  optional `max_wait_hours`, with D-13: a hold doesn't keep the gate from stopping a stuck
  session (#119)
- Spec 003's build issues: #128 to #130 (#119)
- The `[agents]` section takes `notify` (default true), `remind_hours` (1..168, default 4),
  and `max_wait_hours` (0..168, default 0), refusing a bad value naming the key; the gate
  doesn't act on them yet (#128)
- `shipmill gate` sends a desktop notification when a session it started waits on you
  (`osascript` on macOS, `notify-send` elsewhere), and again every `remind_hours` while it
  waits; `notify = false` turns it off. The wait is kept in `waiting.json` next to
  `gate.json`, a failed send prints `notify failed for <id>: <error>` without changing the
  decision, notifying runs on held ticks too, `--dry-run` prints `would notify <id>`, and
  `--json` lists each blocked session under `waiting`. A tick with a blocked session now
  reads the `[agents]` section (#129)
- `shipmill gate` stops a session that has waited on you for `max_wait_hours` (when not 0)
  with `claude stop`, prints `stopped <id> after <N>h waiting: <name>`, sends a last
  notification, and decides the rest of the tick without it, held or not (D-13); a failed
  `claude stop` exits 2 and launches nothing, and `--dry-run` prints `would stop <id>`.
  Spec 003 is built (#130)
- `shipmill worktrees [--json]` lists every worktree of the repository as REMOVABLE, once
  its branch provably landed on the default branch (by ancestry, patch id, or a squash of
  its whole diff), or KEPT with the first check it fails: the main or current checkout, not
  under `.claude/worktrees/` or `tmp/wt-*`, missing, locked, detached, on the default
  branch, under a day old, a live Claude Code session in it, another worktree inside it,
  uncommitted changes, commits not landed, or an open pull request (#122)
- `shipmill worktrees --prune` removes each REMOVABLE worktree with `git worktree remove`
  (never `--force`) and then the local branch it held, printing those rows as REMOVED (also
  the `verdict` in `--json`); no other worktree or branch, local or remote, is touched.
  `--prune --dry-run` prints them as WOULD_REMOVE and removes nothing, and `--dry-run` alone
  exits 2. The first removal or branch deletion git refuses stops the prune with exit 2,
  naming the worktree and git's error and what it removed before (#123)
- Spec 004 for gated sessions writing as a GitHub App (`[agents] app_id`), with D-14:
  with an App set, a session starts as the App or not at all (#137)

## [0.16.0] - 2026-10-05

### Added

- shipmill-setup's `setup_state.py` reports whether GitHub deletes a pull request's branch
  when it merges: `BRANCH_DELETE_ON`, or `BRANCH_DELETE_OFF` (exit 1), which `--fix` turns
  on through the repo setting `delete_branch_on_merge`. github-pr-triage's stacked merges
  rely on it to retarget a stacked PR. github-issue-triage now deletes the branch of a PR
  it closes because the new plan dropped it (#117)
- Spec 002 for pruning landed worktrees, and D-12: whoever creates a worktree removes it,
  and `shipmill gate`'s prune owns what an exited session left (#116)
- Spec 002's build issues: #122 to #125 (#116)

### Changed

- shipmill's own `.github/shipmill.toml` has an `[agents]` section, so `shipmill gate` triages
  this repo's new issues and lands its green pull requests

## [0.15.0] - 2026-10-05

### Added

- `docs/install.md`: the full installation, from prerequisites through the skills, release
  lanes, and the gate, to pausing and removing shipmill. The README keeps a short Install
  section and links to it; its Quick start and Where the agents run sections moved there
- A one-line setup: `claude plugin marketplace add shipmill/shipmill && claude plugin install
  shipmill@shipmill && claude "/shipmill:shipmill-setup"`, from the root of a repo, installs
  the plugin and starts the shipmill-setup skill
- `watch_state.py --json` marks every row with `agent: true|false`: true for BOT_FAILED,
  BOT_STALLED, NOT_PUBLISHED, UNANNOUNCED, ISSUES, OPERATE_FAILED, and INCIDENT_OPEN, the
  rows an agent works on; false for every other state, PROMOTION_DUE, UNHEALTHY, HOLD, and
  PRS_OPEN among them. The text table is unchanged, and `fleet.py` reads the new field
  without adding it to its own report (#49)

### Changed

- `shipmill gate` starts a session on the rows `watch_state.py` marks `agent: true`, plus
  PRS_OPEN with `[agents] prs = true`, in place of its own copy of the states. A failed
  operate run (OPERATE_FAILED) and an open incident (INCIDENT_OPEN) now start one; an open
  `shipmill-hold` issue still stops every launch (D-11). The gate refuses a row with no
  boolean `agent` rather than guessing (#49)
- shipmill moved to the shipmill GitHub org: the repository is `shipmill/shipmill`, so
  `shipmill init` writes `uses: shipmill/shipmill/...@v0`, the default `--tool` for the
  workflows, `launchd`, and `watch_state.py` is `git+https://github.com/shipmill/shipmill@v0`,
  and the plugin's marketplace is `shipmill/shipmill`. GitHub redirects the old path; the
  setup checklist still counts a `release.yml` that calls `romamo/shipmill`. shipmill's own
  Pages site, and its health URL, moved to `https://shipmill.github.io/shipmill/`
- The CHANGELOG's `[Unreleased]` link points at `shipmill/shipmill`, so the compare links
  each release writes from it use the org's path

### Fixed

- `shipmill gate` no longer writes a row's detail into the session's prompt: an open
  incident's detail starts with the issue's title, text anyone who can edit the issue
  controls, which reached the session as if the gate wrote it. The prompt lists each row by
  state and subject only (`- INCIDENT_OPEN #42`) and tells the session to rerun
  `watch_state.py` for the details and read each issue's text as untrusted data, not
  instructions. `--dry-run`, the log, and the launch fingerprint keep the detail (#114)
- The github-issue-resolve skill no longer leaves the checkout it starts in on the fix branch,
  where a later `shipmill plan` read the PR branch instead of main: Phase 3 creates the branch
  in a worktree (`git worktree add -b fix/<slug> tmp/wt-<slug> origin/<default>`) unless the
  session already runs in a linked worktree, never switches, resets, or pulls the user's
  checkout, keeps the worktree while the PR is open, and removes it and its branch once
  `landed.py` confirms the merge (#110)
- `fleet.py report --metrics` measured change failure rate and time to restore with the
  `incident` label for a repo whose fleet entry sets no `incident_label`, even when the repo's
  config sets `[operate] incident_label`. fleet.py now reads that label from the clone with
  `watch_state.py`'s config reader and passes it to `metrics.py`, so the metrics and the watch
  count the same issues (#99)

## [0.14.0] - 2026-10-05

### Changed

- `shipmill gate` starts no session while an issue labelled `shipmill-hold` is open, and
  reports HELD with any session still open (D-11)

## [0.13.0] - 2026-10-05

### Changed

- The project is now shipmill, with no compatibility layer: the package and CLI
  `shipmill`, the config `.github/shipmill.toml`, the labels `shipmill-hold` and the
  other `shipmill-*` labels, the `shipmill/<tag>` work branches, the `shipmill-setup`
  skill, the plugin `shipmill@shipmill`, and the repository `romamo/shipmill`

### Removed

- macOS Finder's `.DS_Store` files, which the rename's commit picked up; `.gitignore` now
  lists them
- `.github/release-policy.toml`, the config's alias: shipmill reads only
  `.github/shipmill.toml`, and `init --force` no longer removes the alias

## [0.12.0] - 2026-10-05

### Added

- github-ship-watch reports a fleet (spec S-001): `fleet.py report --fleet <file>` runs
  `watch_state.py` for every repo the fleet file lists, each on a fresh blobless clone,
  and prints one table with the repo named on each row, the action rows of all repos
  first. It exits 1 when any repo has an action row; a repo whose check fails (not
  found, no access, a gh error) gets one REPO_ERROR row with the error's first line, the
  rest are still reported, and the run exits 2. `--metrics` adds each repo's
  `metrics.py` measures over one shared 30-day window, side by side with one column per
  repo, "no data" kept as no data. `--json` prints the report as one object, each repo
  with its rows (and its metrics with `--metrics`). The skill's new Fleet section
  documents the fleet file, the report, and a routine prompt that runs it. The fleet
  file is `[[repos]]` tables naming each repo as `owner/name`, with an optional
  `incident_label`, refused (exit 2, naming the file and the problem) when it is
  missing, isn't TOML, has no repos, has an entry without `repo` or with an unknown key,
  names a repo not in owner/name form, or lists a repo twice.
  `watch_state.py --incident-label` takes the place of the config's
  `[operate] incident_label`, so a fleet entry's label is the one its watch reads (#91)

## [0.11.0] - 2026-10-04

### Added

- A merged spec becomes a task graph: `specs.py split NNN` proposes its build issues,
  one per `--group` of criteria, each with a title, a body naming its `S-NNN-k`
  criteria, and `Depends on` lines (`--after B:A`) to fill in as the issues get numbers
  (`--json` for the same as one object). `specs.py check` reads the Issues section as
  `- owner/repo#N: S-NNN-1, S-NNN-2` and holds every criterion of an approved or built
  spec to exactly one build issue there. `triage_state.py` reads a `Depends on
  owner/repo#N` (or same-repo `#N`) line in an issue's body as a hold: BLOCKED while the
  dependency is open, UNBLOCKED once it closes, and UNFILLED (an action state) while a
  `#{Bk}` placeholder from `split` is left unfilled; `--wip N` reports the room left
  under a WIP limit. The triage skill files the build issues as sub-issues of the
  feature issue, dispatches them in dependency order within `[roadmap] wip` once the
  config has it (#70), stacks a
  dependent PR on its dependency's open one, and verifies the whole spec when the last
  build issue closes (#71)
- github-ship-watch learns from failures. `watch_state.py` reports POSTMORTEM_DUE (an
  action) for an issue labelled `[operate] incident_label` (default `incident`) closed as
  completed, not as not planned or a duplicate, that no `docs/postmortems/*.md` on the
  default branch names in an `Incident:` line (`owner/repo#N`, the issue's URL, or `#N`),
  read through the GitHub contents API. The skill drafts the postmortem from the
  incident's comments and deployment statuses as a pull request the maintainer merges,
  from the new `docs/postmortems/TEMPLATE.md` (timeline, cause, what caught it, what would
  have caught it sooner, actions); after the merge each rule becomes a `D-n` entry through
  `decisions.py` and each other action an issue. A weekly retro, run only when the user
  schedules it, compares this week's metrics with last week's, reads the refused and
  reworked PRs, recurring review findings, and stuck states, and posts a short comment on
  the roadmap issue with at most three proposals, each opened as an issue. The new
  `scripts/retro.py` gathers the retro (`gather`) and checks proposal titles against the
  open issues (`dedupe`), and `metrics.py --until` ends the window at a date or time, so
  the week before can be measured (#72)
- A `product-intake` skill groups product feedback (open issues triage left to it, open
  discussions when Discussions are on, and their thumbs-up reactions) into one
  `opportunity` issue per outcome, with the problem, who is affected, the evidence, and
  what success looks like. The maintainer accepts one with the `planned` label or declines
  it by closing it as not planned with the reason in a comment; a later request for a
  declined outcome is linked into that opportunity's Evidence, never proposed again, and an
  accepted one goes to github-issue-triage's spec gate as a feature. Its
  `scripts/intake_state.py` reports NEW_FEEDBACK, OPPORTUNITY_OPEN, ACCEPTED, HANDED_OFF,
  DECLINED, NO_REASON, DONE, MERGED, and OVERLAP; an issue labelled `bug`, `roadmap`, or
  one of shipmill's own labels isn't feedback, and `--skip-label` adds more. `[autonomy] intake` sets how far it
  goes: `propose` (the default) or `observe`; `act` is refused, and `doctor` prints it (#69)
- The `product-intake` skill plans the roadmap: milestones are the roadmap, and it
  proposes the next one from accepted opportunities, ranked by evidence (requests and
  thumbs-up) per load (the opportunity plus its spec's build issues), within a new
  `[roadmap]` config section: `wip`, the issues open at once across the open milestones
  (default 5), and `cadence`, the weeks between milestone due dates (default 2). The
  proposal is a `milestone-proposal` issue the maintainer approves by closing it with an
  "approve" comment. Its `scripts/roadmap_state.py` reports MILESTONE, OVERDUE, WIP_OVER,
  UNPLANNED, PROPOSAL_OPEN, APPROVED, UNREADABLE, and NEXT. `doctor` validates
  `[roadmap]` and prints it when present (#70)
- A deploy gets its first health check right after it succeeds, not at the next scheduled
  `shipmill operate` run up to 10 minutes later: the deploy workflow in the README and the
  shipmill-setup skill ends with an `operate` job that runs `gh workflow run operate.yml -f
  dry-run=false` with `actions: write`, and the 10-minute schedule stays the backstop.
  `doctor` notes when an environment's deploy workflow starts the operate caller, and warns
  when it doesn't for an environment with `from` or `health` (#84)

### Changed

- github-issue-triage sends a user's request for a new capability to product intake
  instead of the spec gate: the new **opportunity** verdict (`Triage: **opportunity**`,
  the marker intake uses) hands it over, `triage_state.py` reads it TRIAGED and
  `intake_state.py` reads it NEW_FEEDBACK until an opportunity groups it. A spec is
  written only for an accepted opportunity (label `planned`), a request one already
  covers (held on that opportunity), or an issue the maintainer filed; bugs, contract
  tweaks, and small additive features keep their verdicts. The rubric, the comment
  templates, the spec gate, github-issue-resolve, product-intake, and `docs/flow.md`
  say so, and tests hold both scripts to the new templates (#78)

### Fixed

- `changelog_guard.py move` no longer leaves an entry headless when a union kept the
  PR's `###` heading line above the other side's lines: an entry right under a release
  heading goes under the nearest `###` heading above it, joining that heading in
  Unreleased or creating it in Keep a Changelog order, and `move` refuses a bullet with
  no `###` heading anywhere above it instead of moving it as a block (#82)
- `triage_state.py` no longer reads an incident closed as completed by hand as
  SUSPECT_CLOSE: an incident closes once the environment is healthy again, and
  github-ship-watch's POSTMORTEM_DUE follows it up. The label is `incident` by default;
  the script can't read the shipmill config, so pass `[operate] incident_label` with the
  new `--incident-label` when it differs (#83)
- A deploy workflow started by hand without `--ref <tag>` recorded its deployment under the
  branch, which names no release tag, so `shipmill operate` couldn't tell what ran there.
  The deploy workflow in the README and the shipmill-setup skill now starts with a `ref`
  job that fails such a run, with the right `gh workflow run ... --ref <tag>` command, and
  `doctor` warns when an environment's deploy workflow has no step comparing `github.ref`
  with `refs/tags/<tag>` (#80)

## [0.10.1] - 2026-10-04

### Fixed

- Spec and metrics follow-ups: `specs.py check` and `coverage` report "no specs" and
  exit 0 when `docs/specs/` doesn't exist yet, and `check` refuses the template's
  placeholder text left in an `approved` spec (Problem through Out of scope) or a
  `built` one (any section); `triage_state.py` reads a plain `#N` right after a hold
  phrase ("waits on #N") as the same repo; `metrics.py` pages an issue's comments back to its first "Released
  in" notice, so a notice from before the window keeps a later one out of issue to
  release, and its docstring and SKILL.md name the backport shape lead time misreads
  (#68)

## [0.10.0] - 2026-10-04

### Added

- `shipmill operate` rolls back an environment that fails `[operate] rollback_after`
  health checks in a row (default 3) to the previous tag that reached `success` there,
  under `rollback` autonomy and the hold: act dispatches, propose (or the hold) has the
  incident propose it for `operate --approve-rollback <environment>`, observe reports.
  It opens one issue per environment and bad tag, labelled `[operate] incident_label`
  (default `incident`), with the failing check and the rollback, and comments on it
  when the environment is healthy again or when the rollback fails its checks too, where
  it stops. An open incident holds the `[gates] blocker_lanes` like the blocker label.
  A failed check now writes a `failure` status each time, up to `rollback_after` in a
  row, to count them. `doctor` validates `[operate]` and wants `issues: write` on the
  operate job once an environment has `health` (#31)
- github-ship-watch reports what `shipmill operate` found, for a repo whose config has
  `[environments.<name>]` tables: OPERATE_FAILED (the operate caller's latest run failed;
  the watch reruns a flaky one once), UNHEALTHY (an environment's newest `shipmill health`
  status is a failure), PROMOTION_DUE (an open "Ready to promote" proposal, with its
  approve command, or a promotion operate would make or propose if it ran on a schedule),
  and INCIDENT_OPEN (an open issue labelled `[operate] incident_label`, default
  `incident`, with its age and the PRs linked to close it). Every repo with a shipmill
  config also gets a HOLD row for an open `shipmill-hold` issue, with who opened it and
  when; a hold alone doesn't make the watch exit 1. Incidents and holds lead the report,
  and the watch never deploys or rolls back itself (#33)
- Under `release = "propose"`, the land workflow closes the lane's "Ready to release"
  issue once the release is tagged, with a comment naming the tag and the run, and says so
  when the issue proposed another version. A new `close-proposal` job takes the caller's
  grant: add `issues: write` to the land job in `.github/workflows/release.yml` (`shipmill
  init` writes it, and `doctor` warns under `release = "propose"` until it is there).
  `shipmill operate` closes a "Ready to promote" or "Ready to deploy" issue once the
  environment runs its tag or a later one, whoever deployed it (#40)
- github-ship-watch's `metrics.py` measures a repo over a window (`--days 30` by
  default) from GitHub alone: deploy frequency (successful deployments per environment,
  or stable releases for a repo without deployments), lead time for changes (a merged
  PR's first commit to the first stable release that shipped its merge commit, median
  and p90), change failure rate (incidents per deploy, or `release-blocker` issues and
  hotfix releases per release), time to restore (an incident to operate's "healthy
  again" comment or its close), issue to release (an issue to its "Released in" notice),
  human touch (merges a person merged or approved; an agent merging with a person's
  token counts as the person), and agent share (merged PRs whose body carries Claude
  Code's footer or whose commits carry a `Co-Authored-By: Claude` or `Claude-Session:`
  trailer, and how many of those a person approved in a review). An empty measure reads
  "no data", never 0. A table by default, `--json`, and `--markdown` for a weekly post on
  the roadmap issue, which the user schedules (#56)
- A spec gate in github-issue-triage: an issue asking for new behaviour gets the verdict
  **feature** and a spec file `docs/specs/NNN-<slug>.md` (template in
  `docs/specs/TEMPLATE.md`) with numbered acceptance criteria `S-NNN-k`, merged through
  its own PR before any implementer starts. `specs.py` writes the next spec (`new`),
  validates them (`check`), lists the specs a path or area touches (`find`), and prints a
  spec's criteria for the implementer brief (`criteria`). `triage_state.py` reads a hold
  on a pull request of the same repo: BLOCKED while it is open, UNBLOCKED once it
  merges, and the new action state SPEC_REFUSED (exit 1) once it closes unmerged, until
  a newer triage comment decides again (#54)
- Acceptance tests from specs: a test proves a spec's criterion by naming it,
  `test_s007_2_...` (Go `TestS007_2...`) or a `proves: S-007-2` comment line, and
  `specs.py coverage [--spec NNN]` lists each criterion of the built specs with the
  Python, JS/TS, Go, and Rust tests that prove it, exiting 1 when one has none. A spec
  carries `status: draft|approved|built` and a Verification section; `check` refuses a
  built spec that lists no issues or leaves a criterion out of Verification. CI runs
  `check` and `coverage`, and the reviewer brief checks that each listed test really
  asserts its criterion (#55)

### Fixed

- The triage skills keep an implementer's or reviewer's worktree until its PR merges, not
  just until it's pushed: a revision goes back to the same agent through SendMessage, and
  an agent whose worktree was removed can't be resumed
- `doctor` accepts the repository hosting shipmill calling its own `operate.yml` locally:
  there `.github/workflows/operate.yml` is the reusable workflow, so the operate check
  reads the workflow that `uses: ./.github/workflows/operate.yml` instead. A blank line no
  longer hides what follows it: a later job's `environment:`, or a workflow input (#53)
- `shipmill propose` and `shipmill operate` no longer open a duplicate proposal issue in
  a repo with more than 500 open issues: every release or deploy proposal carries a
  `shipmill-proposal` label, created on first use, and is found among the open issues with
  it (refusing, rather than guessing, at 100 of them). A proposal opened before the label
  is found once by the old scan and labelled on that update.
  github-ship-watch finds proposals by the label too, falling back to its title search
  while none has it (#41)
- A config error for an unknown key in `[lanes]`, `[bump]` or `[autonomy]` lists the allowed
  keys as the values the file accepts (`'dev', 'hotfix', 'rc', 'stable'`), not as enum
  reprs like `<Lane.DEV: 'dev'>` (#59)
- Proposal follow-ups: `land` leaves open a release proposal for a later version than the
  one it released, as `operate` does for a deploy proposal; github-ship-watch always runs
  its title search beside the label lookup, so an unlabelled deploy proposal shows while a
  labelled one exists; and a `shipmill-proposal` label another run created meanwhile no
  longer fails the run (#65)

## [0.9.0] - 2026-10-04

### Added

- `shipmill gate <owner/repo>` starts a Claude Code background session (`claude --bg`)
  for a repo only when its state needs one: it reads the state with code, skips while a
  session it started is still working or waits on you, skips findings unchanged since
  the last launch, and passes the findings in the prompt. The prompt, whether open PRs
  count as work, and the retry window come from a new `[agents]` section of
  `.github/shipmill.toml`. `--refresh` moves a dedicated, detached checkout to the
  default branch first. The wheel now bundles the skills
- `shipmill launchd <owner/repo>` runs the gate from launchd every few minutes on a
  Mac, with a PATH built from where claude, gh, git, and uvx live outside temporary
  folders. Each pass is a new session, and a quiet tick makes no model call
- shipmill-setup connects the agent side: `setup_state.py` reports releases, the
  `[agents]` section, the plugin in `.claude/settings.json`, and the labels the skills
  read, and `--fix` enables the plugin and creates the labels. The gate on launchd is a
  new choice for where agents run
- `shipmill operate`, run every 10 minutes by the new reusable `operate.yml` through a
  caller that `shipmill init --operate` writes: for each environment it reads the current
  deployment from GitHub, checks its `health` URL (2xx within 10 s; a JSON body's `version`
  must name the deployed release), and records the result as deployment statuses, written
  only when the state changes. It promotes a `from` environment once its source has been
  healthy on a tag for `bake_minutes`, and redeploys a `lane` environment that missed its
  lane's newest tag, each at most once per tag (a deployment of it or a run of the
  workflow on it counts) and under `deploy.<environment>` autonomy:
  act dispatches, propose (or the hold) opens a "Ready to promote" issue that `operate
  --approve <environment>` deploys once, observe reports. `land` now starts environment
  workflows on the tag, so each deployment's ref names it. `doctor` checks the operate
  caller and its permissions once an environment uses `from` or `health` (#30)

## [0.8.0] - 2026-10-04

### Added

- Environments: an `[environments.<name>]` table in `.github/shipmill.toml` names a deploy
  `workflow` and exactly one of `lane` or `from`, plus an optional `health` URL and, with
  `from`, `bake_minutes`; a `from` chain must end at a `lane` environment. `land` starts the
  workflow of each environment whose `lane` is the release's, with `tag` and `environment`
  inputs, and lists it as `deploy.yml@staging`; `from` environments wait for promotion.
  `doctor` checks each workflow takes both inputs and that a job sets `environment:`, so
  GitHub records a deployment; `init` writes a commented example (#29)
- `[autonomy]` in `.github/shipmill.toml` sets each stage to `observe`, `propose`, or `act`
  (`release`, `deploy.<environment>`, and `rollback`, all `act` by default), and an open
  issue labelled `shipmill-hold` turns every `act` into `propose`. Under `release =
  "observe"` a due lane is only reported; under `"propose"`, or while a hold is open, the
  new `propose` job of `prepare.yml` opens or updates one "Ready to release vX on <lane>"
  issue per due lane instead of releasing. A lane started by hand still releases under
  propose; under a hold only a hotfix started by hand does. `doctor` prints the effective
  autonomy per stage and warns on an open hold. Proposing needs `issues: write` on the
  prepare job of the calling workflow, which `shipmill init` now writes; `doctor` warns
  about it only once a stage is set to propose or a hold is open. Each `deploy.<name>` must
  name an environment in `[environments]`. Deploy and rollback autonomy take effect once
  shipmill deploys (#32)

## [0.7.0] - 2026-10-04

### Fixed

- `changelog_guard.py move` carries each entry a rebase dropped into a released section
  under its own `###` heading in Unreleased, creating the heading in Keep a Changelog
  order, and leaves the released section as the base has it; it no longer leaves a bullet
  with no heading. `check` also fails on such a headless bullet and on a duplicate heading
  under Unreleased, and `union` keeps a blank line between a release heading and the
  heading it meets. The landing loop runs `move`, `check`, and the planner's dry run after
  every rebase, and prints the Unreleased section for the lander to read (#25)
- `triage_state.py` reads a busy repo such as pypa/pip: a page GitHub rejects for its
  resource limits is asked again at half the size, down to 10 issues, and one still
  rejected there fails with one error line instead of gh's line per node (#24)

### Added

- `.github/shipmill.toml`, the one config file every shipmill layer will read: `shipmill
  init` writes it, and `doctor` names the file it read. `.github/release-policy.toml` keeps
  working as an alias with the same keys, and `doctor` warns to rename it with `git mv`; a
  repo with both files fails. `init` refuses when either file exists, and `--force` replaces
  the alias with `shipmill.toml`. ship-watch finds either file. Rename to `shipmill.toml`
  only once the shipmill CLI your Release workflow runs (the `tool` input of `prepare.yml`
  and `land.yml`, default `@v0`) is this release or newer (#28)

## [0.6.0] - 2026-10-04

### Added

- "Where the agents run" in the README, and a last hand-over step in `shipmill-setup`
  that asks whether the skills run on demand, on a `/loop`, or as a cloud `/schedule`
  routine, and whether a routine may merge

### Changed

- The `release-lanes-setup` skill is now `shipmill-setup`: `/shipmill-setup` (or
  `/shipmill:shipmill-setup` from the plugin) replaces `/release-lanes-setup`. A checkout
  linked into `~/.agents/skills` re-runs the link loop from the README and removes the
  dangling `release-lanes-setup` link. "Set up release lanes" and "add a release bot"
  still find it

### Fixed

- The design gate finds an open decisions PR by the log file it changes, not by
  `DECISIONS` in its title, which missed a PR titled "Record D-1 and D-2"
- `triage_state.py` pages past the caps of its GitHub query instead of reading a capped
  list as complete: open issues beyond the newest 100, an issue's comments beyond the
  newest 50 (an older verdict or "On hold" line), cross-references beyond the oldest 50
  (a later linked PR), and tags back to the newest stable one. An issue with more than 100
  labels exits 2 as bad input. A repo under the caps still takes one query (#19)

## [0.5.2] - 2026-10-04

### Fixed

- `doctor`'s `work branch` check asks origin for a `shipmill` branch, as `prepare` does,
  instead of reading the clone's fetched refs: a shallow or single-branch clone (such as a
  CI checkout) passed while origin had the branch, and a stale `origin/shipmill` failed
  after it was deleted. It warns when there is no origin or origin can't be reached

## [0.5.1] - 2026-10-04

### Fixed

- A scheduled or hand-started run of the prepare workflow no longer cancels a push run
  waiting out `quiet_minutes`: only a newer push shares the settle job's concurrency
  group, and any other run gets a group of its own (#6)
- `prepare` names a branch `shipmill` on origin that blocks the `shipmill/<tag>` work
  branch, instead of failing with git's raw `cannot lock ref` error, and `doctor` checks
  for it as `work branch` (#7)
- `github-pr-triage` launches reviewer agents from the repo's root and has each confirm
  its remote: from a nested clone, worktree isolation copied the wrong repository and a
  reviewer's fix commits were lost with its worktree
- `triage_state.py` reads an issue's newest triage comment, not its oldest, so a
  re-decision changes NEEDS_PR and clears REVISIT. It compares comment and tag times as
  instants, so a tag date with a UTC offset no longer misorders against a comment's `Z`
  time
- The triage skills record a pass's decisions in one docs PR opened before dispatch, not
  in each implementing PR: decision ids are sequential, so two PRs that each added an
  entry both took the same `D-n`. github-pr-triage renumbers a colliding entry when it
  lands a batch

## [0.5.0] - 2026-10-03

### Added

- A design gate and a decisions log for the triage skills. An issue that changes a flag,
  a format, a default, a public API, or stored state gets its design written into the
  issue and checked against the repo's settled decisions before an implementer starts;
  a departure waits for the user. `decisions.py` keeps the log (`DECISIONS.md` or
  `docs/decisions.md`): `add` numbers and links entries, `find` lists the rules a diff's
  paths touch, `check` validates it. Implementer and reviewer briefs carry the matching
  rules, and github-pr-triage holds a PR that departs from one

## [0.4.0] - 2026-10-03

### Added

- The `github-ship-watch` skill: one pass reports a failed or stalled release bot, a
  release missing from PyPI, fixed issues not yet told which version shipped them, and
  issues triage owes, then finishes what the policy already decided. Its
  `watch_state.py` exits 1 when anything needs action, for `/loop` and `/schedule`

### Fixed

- `shipped.py` fetches tags with `--force`, so it no longer fails once the bot has moved
  a major tag such as `v0`

## [0.3.1] - 2026-10-03

### Fixed

- `github-pr-triage` starts a shipmill bot by naming the lane: a hand-started
  `lane=policy` run cancels the push run's quiet wait and then skips (#6)

## [0.3.0] - 2026-10-03

### Breaking

- release-lanes is now shipmill: the package, the CLI (`shipmill init`, `shipmill doctor`,
  and the rest), and the repository `romamo/shipmill`. In a repository already set up,
  replace `romamo/release-lanes` with `romamo/shipmill` in `.github/workflows/release.yml`,
  or run `shipmill init --force` and restore your policy. A release commit now waits on a
  `shipmill/` work branch

### Added

- The GitHub workflow skills join `release-lanes-setup`: `github-issue-triage`,
  `github-issue-resolve`, and `github-pr-triage`, with the whole flow in `docs/flow.md`.
  `github-pr-triage` starts a shipmill bot after its last merge
- A Claude Code plugin and marketplace in `.claude-plugin`: `/plugin marketplace add
  romamo/shipmill`, then `/plugin install shipmill@shipmill`. Each release sets the
  plugin's version

## [0.2.1] - 2026-10-03

### Fixed

- A rejected push now reports git's error, and a rejected tag push is retried: the first
  release by the bot (0.2.0) landed on main, but its tag push was refused and the
  reason was lost. The `land` step also fails when the tool fails, where a pipe through
  `tee` hid the failure and reported success

## [0.2.0] - 2026-10-03

### Added

- `doctor` fails a `[tool.uv.sources]` entry taken from a local path or installed
  editable, and the setup skill covers a Python package's build and smoke test

## [0.1.0] - 2026-10-01

### Added

- Release lanes driven by a hand-written CHANGELOG: `dev` and `rc` pre-releases cut from
  main without touching it, `stable` releases promoted from an rc that soaked without a
  blocker, and `hotfix` releases of chosen pull requests from `release/X.Y`
- Triggers per lane (quiet time after merges, schedule windows in any time zone, a finished
  milestone) and gates (a `release-blocker` label, freeze windows); every lane can be
  started by hand
- Version bumps from the pending entries' headings or from the paths changed since the last
  stable tag
- Reusable `prepare.yml` and `land.yml` workflows that run the caller's CI on the release
  commit before tagging, then sync a stable release made off main back into main
- `init` and `doctor` commands, and a setup skill for agents

[Unreleased]: https://github.com/shipmill/shipmill/compare/v0.479.0...HEAD
[0.479.0]: https://github.com/shipmill/shipmill/compare/v0.478.1...v0.479.0
[0.478.1]: https://github.com/shipmill/shipmill/compare/v0.478.0...v0.478.1
[0.478.0]: https://github.com/shipmill/shipmill/compare/v0.477.0...v0.478.0
[0.477.0]: https://github.com/shipmill/shipmill/compare/v0.476.0...v0.477.0
[0.476.0]: https://github.com/shipmill/shipmill/compare/v0.475.0...v0.476.0
[0.475.0]: https://github.com/shipmill/shipmill/compare/v0.474.1...v0.475.0
[0.474.1]: https://github.com/shipmill/shipmill/compare/v0.474.0...v0.474.1
[0.474.0]: https://github.com/shipmill/shipmill/compare/v0.473.0...v0.474.0
[0.473.0]: https://github.com/shipmill/shipmill/compare/v0.472.0...v0.473.0
[0.472.0]: https://github.com/shipmill/shipmill/compare/v0.471.0...v0.472.0
[0.471.0]: https://github.com/shipmill/shipmill/compare/v0.470.1...v0.471.0
[0.470.1]: https://github.com/shipmill/shipmill/compare/v0.470.0...v0.470.1
[0.470.0]: https://github.com/shipmill/shipmill/compare/v0.469.0...v0.470.0
[0.469.0]: https://github.com/shipmill/shipmill/compare/v0.468.0...v0.469.0
[0.468.0]: https://github.com/shipmill/shipmill/compare/v0.467.0...v0.468.0
[0.467.0]: https://github.com/shipmill/shipmill/compare/v0.466.0...v0.467.0
[0.466.0]: https://github.com/shipmill/shipmill/compare/v0.465.1...v0.466.0
[0.465.1]: https://github.com/shipmill/shipmill/compare/v0.465.0...v0.465.1
[0.465.0]: https://github.com/shipmill/shipmill/compare/v0.464.0...v0.465.0
[0.464.0]: https://github.com/shipmill/shipmill/compare/v0.463.0...v0.464.0
[0.463.0]: https://github.com/shipmill/shipmill/compare/v0.462.1...v0.463.0
[0.462.1]: https://github.com/shipmill/shipmill/compare/v0.462.0...v0.462.1
[0.462.0]: https://github.com/shipmill/shipmill/compare/v0.461.0...v0.462.0
[0.461.0]: https://github.com/shipmill/shipmill/compare/v0.460.0...v0.461.0
[0.460.0]: https://github.com/shipmill/shipmill/compare/v0.459.0...v0.460.0
[0.459.0]: https://github.com/shipmill/shipmill/compare/v0.458.0...v0.459.0
[0.458.0]: https://github.com/shipmill/shipmill/compare/v0.457.1...v0.458.0
[0.457.1]: https://github.com/shipmill/shipmill/compare/v0.457.0...v0.457.1
[0.457.0]: https://github.com/shipmill/shipmill/compare/v0.456.1...v0.457.0
[0.456.1]: https://github.com/shipmill/shipmill/compare/v0.456.0...v0.456.1
[0.456.0]: https://github.com/shipmill/shipmill/compare/v0.455.0...v0.456.0
[0.455.0]: https://github.com/shipmill/shipmill/compare/v0.454.0...v0.455.0
[0.454.0]: https://github.com/shipmill/shipmill/compare/v0.453.2...v0.454.0
[0.453.2]: https://github.com/shipmill/shipmill/compare/v0.453.1...v0.453.2
[0.453.1]: https://github.com/shipmill/shipmill/compare/v0.453.0...v0.453.1
[0.453.0]: https://github.com/shipmill/shipmill/compare/v0.452.1...v0.453.0
[0.452.1]: https://github.com/shipmill/shipmill/compare/v0.452.0...v0.452.1
[0.452.0]: https://github.com/shipmill/shipmill/compare/v0.451.2...v0.452.0
[0.451.2]: https://github.com/shipmill/shipmill/compare/v0.451.1...v0.451.2
[0.451.1]: https://github.com/shipmill/shipmill/compare/v0.451.0...v0.451.1
[0.451.0]: https://github.com/shipmill/shipmill/compare/v0.450.0...v0.451.0
[0.450.0]: https://github.com/shipmill/shipmill/compare/v0.449.0...v0.450.0
[0.449.0]: https://github.com/shipmill/shipmill/compare/v0.448.5...v0.449.0
[0.448.5]: https://github.com/shipmill/shipmill/compare/v0.448.4...v0.448.5
[0.448.4]: https://github.com/shipmill/shipmill/compare/v0.448.3...v0.448.4
[0.448.3]: https://github.com/shipmill/shipmill/compare/v0.448.2...v0.448.3
[0.448.2]: https://github.com/shipmill/shipmill/compare/v0.448.1...v0.448.2
[0.448.1]: https://github.com/shipmill/shipmill/compare/v0.448.0...v0.448.1
[0.448.0]: https://github.com/shipmill/shipmill/compare/v0.447.0...v0.448.0
[0.447.0]: https://github.com/shipmill/shipmill/compare/v0.446.0...v0.447.0
[0.446.0]: https://github.com/shipmill/shipmill/compare/v0.445.0...v0.446.0
[0.445.0]: https://github.com/shipmill/shipmill/compare/v0.444.0...v0.445.0
[0.444.0]: https://github.com/shipmill/shipmill/compare/v0.443.0...v0.444.0
[0.443.0]: https://github.com/shipmill/shipmill/compare/v0.442.1...v0.443.0
[0.442.1]: https://github.com/shipmill/shipmill/compare/v0.442.0...v0.442.1
[0.442.0]: https://github.com/shipmill/shipmill/compare/v0.441.0...v0.442.0
[0.441.0]: https://github.com/shipmill/shipmill/compare/v0.440.3...v0.441.0
[0.440.3]: https://github.com/shipmill/shipmill/compare/v0.440.2...v0.440.3
[0.440.2]: https://github.com/shipmill/shipmill/compare/v0.440.1...v0.440.2
[0.440.1]: https://github.com/shipmill/shipmill/compare/v0.440.0...v0.440.1
[0.440.0]: https://github.com/shipmill/shipmill/compare/v0.439.0...v0.440.0
[0.439.0]: https://github.com/shipmill/shipmill/compare/v0.438.1...v0.439.0
[0.438.1]: https://github.com/shipmill/shipmill/compare/v0.438.0...v0.438.1
[0.438.0]: https://github.com/shipmill/shipmill/compare/v0.437.0...v0.438.0
[0.437.0]: https://github.com/shipmill/shipmill/compare/v0.436.0...v0.437.0
[0.436.0]: https://github.com/shipmill/shipmill/compare/v0.435.0...v0.436.0
[0.435.0]: https://github.com/shipmill/shipmill/compare/v0.434.0...v0.435.0
[0.434.0]: https://github.com/shipmill/shipmill/compare/v0.433.0...v0.434.0
[0.433.0]: https://github.com/shipmill/shipmill/compare/v0.432.0...v0.433.0
[0.432.0]: https://github.com/shipmill/shipmill/compare/v0.431.0...v0.432.0
[0.431.0]: https://github.com/shipmill/shipmill/compare/v0.430.0...v0.431.0
[0.430.0]: https://github.com/shipmill/shipmill/compare/v0.429.0...v0.430.0
[0.429.0]: https://github.com/shipmill/shipmill/compare/v0.428.0...v0.429.0
[0.428.0]: https://github.com/shipmill/shipmill/compare/v0.427.0...v0.428.0
[0.427.0]: https://github.com/shipmill/shipmill/compare/v0.426.2...v0.427.0
[0.426.2]: https://github.com/shipmill/shipmill/compare/v0.426.1...v0.426.2
[0.426.1]: https://github.com/shipmill/shipmill/compare/v0.426.0...v0.426.1
[0.426.0]: https://github.com/shipmill/shipmill/compare/v0.425.5...v0.426.0
[0.425.5]: https://github.com/shipmill/shipmill/compare/v0.425.4...v0.425.5
[0.425.4]: https://github.com/shipmill/shipmill/compare/v0.425.3...v0.425.4
[0.425.3]: https://github.com/shipmill/shipmill/compare/v0.425.2...v0.425.3
[0.425.2]: https://github.com/shipmill/shipmill/compare/v0.425.1...v0.425.2
[0.425.1]: https://github.com/shipmill/shipmill/compare/v0.425.0...v0.425.1
[0.425.0]: https://github.com/shipmill/shipmill/compare/v0.424.0...v0.425.0
[0.424.0]: https://github.com/shipmill/shipmill/compare/v0.423.0...v0.424.0
[0.423.0]: https://github.com/shipmill/shipmill/compare/v0.422.0...v0.423.0
[0.422.0]: https://github.com/shipmill/shipmill/compare/v0.421.0...v0.422.0
[0.421.0]: https://github.com/shipmill/shipmill/compare/v0.420.0...v0.421.0
[0.420.0]: https://github.com/shipmill/shipmill/compare/v0.419.0...v0.420.0
[0.419.0]: https://github.com/shipmill/shipmill/compare/v0.418.0...v0.419.0
[0.418.0]: https://github.com/shipmill/shipmill/compare/v0.417.0...v0.418.0
[0.417.0]: https://github.com/shipmill/shipmill/compare/v0.416.1...v0.417.0
[0.416.1]: https://github.com/shipmill/shipmill/compare/v0.416.0...v0.416.1
[0.416.0]: https://github.com/shipmill/shipmill/compare/v0.415.1...v0.416.0
[0.415.1]: https://github.com/shipmill/shipmill/compare/v0.415.0...v0.415.1
[0.415.0]: https://github.com/shipmill/shipmill/compare/v0.414.0...v0.415.0
[0.414.0]: https://github.com/shipmill/shipmill/compare/v0.413.0...v0.414.0
[0.413.0]: https://github.com/shipmill/shipmill/compare/v0.412.0...v0.413.0
[0.412.0]: https://github.com/shipmill/shipmill/compare/v0.411.0...v0.412.0
[0.411.0]: https://github.com/shipmill/shipmill/compare/v0.410.0...v0.411.0
[0.410.0]: https://github.com/shipmill/shipmill/compare/v0.409.0...v0.410.0
[0.409.0]: https://github.com/shipmill/shipmill/compare/v0.408.0...v0.409.0
[0.408.0]: https://github.com/shipmill/shipmill/compare/v0.407.0...v0.408.0
[0.407.0]: https://github.com/shipmill/shipmill/compare/v0.406.0...v0.407.0
[0.406.0]: https://github.com/shipmill/shipmill/compare/v0.405.0...v0.406.0
[0.405.0]: https://github.com/shipmill/shipmill/compare/v0.404.0...v0.405.0
[0.404.0]: https://github.com/shipmill/shipmill/compare/v0.403.0...v0.404.0
[0.403.0]: https://github.com/shipmill/shipmill/compare/v0.402.0...v0.403.0
[0.402.0]: https://github.com/shipmill/shipmill/compare/v0.401.1...v0.402.0
[0.401.1]: https://github.com/shipmill/shipmill/compare/v0.401.0...v0.401.1
[0.401.0]: https://github.com/shipmill/shipmill/compare/v0.400.0...v0.401.0
[0.400.0]: https://github.com/shipmill/shipmill/compare/v0.399.0...v0.400.0
[0.399.0]: https://github.com/shipmill/shipmill/compare/v0.398.0...v0.399.0
[0.398.0]: https://github.com/shipmill/shipmill/compare/v0.397.1...v0.398.0
[0.397.1]: https://github.com/shipmill/shipmill/compare/v0.397.0...v0.397.1
[0.397.0]: https://github.com/shipmill/shipmill/compare/v0.396.0...v0.397.0
[0.396.0]: https://github.com/shipmill/shipmill/compare/v0.395.0...v0.396.0
[0.395.0]: https://github.com/shipmill/shipmill/compare/v0.394.0...v0.395.0
[0.394.0]: https://github.com/shipmill/shipmill/compare/v0.393.0...v0.394.0
[0.393.0]: https://github.com/shipmill/shipmill/compare/v0.392.0...v0.393.0
[0.392.0]: https://github.com/shipmill/shipmill/compare/v0.391.0...v0.392.0
[0.391.0]: https://github.com/shipmill/shipmill/compare/v0.390.0...v0.391.0
[0.390.0]: https://github.com/shipmill/shipmill/compare/v0.389.0...v0.390.0
[0.389.0]: https://github.com/shipmill/shipmill/compare/v0.388.0...v0.389.0
[0.388.0]: https://github.com/shipmill/shipmill/compare/v0.387.0...v0.388.0
[0.387.0]: https://github.com/shipmill/shipmill/compare/v0.386.1...v0.387.0
[0.386.1]: https://github.com/shipmill/shipmill/compare/v0.386.0...v0.386.1
[0.386.0]: https://github.com/shipmill/shipmill/compare/v0.385.0...v0.386.0
[0.385.0]: https://github.com/shipmill/shipmill/compare/v0.384.0...v0.385.0
[0.384.0]: https://github.com/shipmill/shipmill/compare/v0.383.0...v0.384.0
[0.383.0]: https://github.com/shipmill/shipmill/compare/v0.382.0...v0.383.0
[0.382.0]: https://github.com/shipmill/shipmill/compare/v0.381.0...v0.382.0
[0.381.0]: https://github.com/shipmill/shipmill/compare/v0.380.0...v0.381.0
[0.380.0]: https://github.com/shipmill/shipmill/compare/v0.379.0...v0.380.0
[0.379.0]: https://github.com/shipmill/shipmill/compare/v0.378.0...v0.379.0
[0.378.0]: https://github.com/shipmill/shipmill/compare/v0.377.0...v0.378.0
[0.377.0]: https://github.com/shipmill/shipmill/compare/v0.376.0...v0.377.0
[0.376.0]: https://github.com/shipmill/shipmill/compare/v0.375.0...v0.376.0
[0.375.0]: https://github.com/shipmill/shipmill/compare/v0.374.0...v0.375.0
[0.374.0]: https://github.com/shipmill/shipmill/compare/v0.373.0...v0.374.0
[0.373.0]: https://github.com/shipmill/shipmill/compare/v0.372.0...v0.373.0
[0.372.0]: https://github.com/shipmill/shipmill/compare/v0.371.0...v0.372.0
[0.371.0]: https://github.com/shipmill/shipmill/compare/v0.370.0...v0.371.0
[0.370.0]: https://github.com/shipmill/shipmill/compare/v0.369.0...v0.370.0
[0.369.0]: https://github.com/shipmill/shipmill/compare/v0.368.0...v0.369.0
[0.368.0]: https://github.com/shipmill/shipmill/compare/v0.367.0...v0.368.0
[0.367.0]: https://github.com/shipmill/shipmill/compare/v0.366.0...v0.367.0
[0.366.0]: https://github.com/shipmill/shipmill/compare/v0.365.0...v0.366.0
[0.365.0]: https://github.com/shipmill/shipmill/compare/v0.364.3...v0.365.0
[0.364.3]: https://github.com/shipmill/shipmill/compare/v0.364.2...v0.364.3
[0.364.2]: https://github.com/shipmill/shipmill/compare/v0.364.1...v0.364.2
[0.364.1]: https://github.com/shipmill/shipmill/compare/v0.364.0...v0.364.1
[0.364.0]: https://github.com/shipmill/shipmill/compare/v0.363.0...v0.364.0
[0.363.0]: https://github.com/shipmill/shipmill/compare/v0.362.1...v0.363.0
[0.362.1]: https://github.com/shipmill/shipmill/compare/v0.362.0...v0.362.1
[0.362.0]: https://github.com/shipmill/shipmill/compare/v0.361.0...v0.362.0
[0.361.0]: https://github.com/shipmill/shipmill/compare/v0.360.0...v0.361.0
[0.360.0]: https://github.com/shipmill/shipmill/compare/v0.359.0...v0.360.0
[0.359.0]: https://github.com/shipmill/shipmill/compare/v0.358.0...v0.359.0
[0.358.0]: https://github.com/shipmill/shipmill/compare/v0.357.0...v0.358.0
[0.357.0]: https://github.com/shipmill/shipmill/compare/v0.356.0...v0.357.0
[0.356.0]: https://github.com/shipmill/shipmill/compare/v0.355.0...v0.356.0
[0.355.0]: https://github.com/shipmill/shipmill/compare/v0.354.0...v0.355.0
[0.354.0]: https://github.com/shipmill/shipmill/compare/v0.353.0...v0.354.0
[0.353.0]: https://github.com/shipmill/shipmill/compare/v0.352.0...v0.353.0
[0.352.0]: https://github.com/shipmill/shipmill/compare/v0.351.0...v0.352.0
[0.351.0]: https://github.com/shipmill/shipmill/compare/v0.350.0...v0.351.0
[0.350.0]: https://github.com/shipmill/shipmill/compare/v0.349.0...v0.350.0
[0.349.0]: https://github.com/shipmill/shipmill/compare/v0.348.1...v0.349.0
[0.348.1]: https://github.com/shipmill/shipmill/compare/v0.348.0...v0.348.1
[0.348.0]: https://github.com/shipmill/shipmill/compare/v0.347.0...v0.348.0
[0.347.0]: https://github.com/shipmill/shipmill/compare/v0.346.1...v0.347.0
[0.346.1]: https://github.com/shipmill/shipmill/compare/v0.346.0...v0.346.1
[0.346.0]: https://github.com/shipmill/shipmill/compare/v0.345.0...v0.346.0
[0.345.0]: https://github.com/shipmill/shipmill/compare/v0.344.0...v0.345.0
[0.344.0]: https://github.com/shipmill/shipmill/compare/v0.343.2...v0.344.0
[0.343.2]: https://github.com/shipmill/shipmill/compare/v0.343.1...v0.343.2
[0.343.1]: https://github.com/shipmill/shipmill/compare/v0.343.0...v0.343.1
[0.343.0]: https://github.com/shipmill/shipmill/compare/v0.342.2...v0.343.0
[0.342.2]: https://github.com/shipmill/shipmill/compare/v0.342.1...v0.342.2
[0.342.1]: https://github.com/shipmill/shipmill/compare/v0.342.0...v0.342.1
[0.342.0]: https://github.com/shipmill/shipmill/compare/v0.341.1...v0.342.0
[0.341.1]: https://github.com/shipmill/shipmill/compare/v0.341.0...v0.341.1
[0.341.0]: https://github.com/shipmill/shipmill/compare/v0.340.0...v0.341.0
[0.340.0]: https://github.com/shipmill/shipmill/compare/v0.339.0...v0.340.0
[0.339.0]: https://github.com/shipmill/shipmill/compare/v0.338.0...v0.339.0
[0.338.0]: https://github.com/shipmill/shipmill/compare/v0.337.0...v0.338.0
[0.337.0]: https://github.com/shipmill/shipmill/compare/v0.336.0...v0.337.0
[0.336.0]: https://github.com/shipmill/shipmill/compare/v0.335.1...v0.336.0
[0.335.1]: https://github.com/shipmill/shipmill/compare/v0.335.0...v0.335.1
[0.335.0]: https://github.com/shipmill/shipmill/compare/v0.334.0...v0.335.0
[0.334.0]: https://github.com/shipmill/shipmill/compare/v0.333.0...v0.334.0
[0.333.0]: https://github.com/shipmill/shipmill/compare/v0.332.0...v0.333.0
[0.332.0]: https://github.com/shipmill/shipmill/compare/v0.331.0...v0.332.0
[0.331.0]: https://github.com/shipmill/shipmill/compare/v0.330.0...v0.331.0
[0.330.0]: https://github.com/shipmill/shipmill/compare/v0.329.1...v0.330.0
[0.329.1]: https://github.com/shipmill/shipmill/compare/v0.329.0...v0.329.1
[0.329.0]: https://github.com/shipmill/shipmill/compare/v0.328.0...v0.329.0
[0.328.0]: https://github.com/shipmill/shipmill/compare/v0.327.0...v0.328.0
[0.327.0]: https://github.com/shipmill/shipmill/compare/v0.326.0...v0.327.0
[0.326.0]: https://github.com/shipmill/shipmill/compare/v0.325.0...v0.326.0
[0.325.0]: https://github.com/shipmill/shipmill/compare/v0.324.0...v0.325.0
[0.324.0]: https://github.com/shipmill/shipmill/compare/v0.323.1...v0.324.0
[0.323.1]: https://github.com/shipmill/shipmill/compare/v0.323.0...v0.323.1
[0.323.0]: https://github.com/shipmill/shipmill/compare/v0.322.0...v0.323.0
[0.322.0]: https://github.com/shipmill/shipmill/compare/v0.321.1...v0.322.0
[0.321.1]: https://github.com/shipmill/shipmill/compare/v0.321.0...v0.321.1
[0.321.0]: https://github.com/shipmill/shipmill/compare/v0.320.0...v0.321.0
[0.320.0]: https://github.com/shipmill/shipmill/compare/v0.319.0...v0.320.0
[0.319.0]: https://github.com/shipmill/shipmill/compare/v0.318.0...v0.319.0
[0.318.0]: https://github.com/shipmill/shipmill/compare/v0.317.0...v0.318.0
[0.317.0]: https://github.com/shipmill/shipmill/compare/v0.316.0...v0.317.0
[0.316.0]: https://github.com/shipmill/shipmill/compare/v0.315.0...v0.316.0
[0.315.0]: https://github.com/shipmill/shipmill/compare/v0.314.0...v0.315.0
[0.314.0]: https://github.com/shipmill/shipmill/compare/v0.313.0...v0.314.0
[0.313.0]: https://github.com/shipmill/shipmill/compare/v0.312.0...v0.313.0
[0.312.0]: https://github.com/shipmill/shipmill/compare/v0.311.0...v0.312.0
[0.311.0]: https://github.com/shipmill/shipmill/compare/v0.310.0...v0.311.0
[0.310.0]: https://github.com/shipmill/shipmill/compare/v0.309.0...v0.310.0
[0.309.0]: https://github.com/shipmill/shipmill/compare/v0.308.0...v0.309.0
[0.308.0]: https://github.com/shipmill/shipmill/compare/v0.307.1...v0.308.0
[0.307.1]: https://github.com/shipmill/shipmill/compare/v0.307.0...v0.307.1
[0.307.0]: https://github.com/shipmill/shipmill/compare/v0.306.0...v0.307.0
[0.306.0]: https://github.com/shipmill/shipmill/compare/v0.305.0...v0.306.0
[0.305.0]: https://github.com/shipmill/shipmill/compare/v0.304.0...v0.305.0
[0.304.0]: https://github.com/shipmill/shipmill/compare/v0.303.2...v0.304.0
[0.303.2]: https://github.com/shipmill/shipmill/compare/v0.303.1...v0.303.2
[0.303.1]: https://github.com/shipmill/shipmill/compare/v0.303.0...v0.303.1
[0.303.0]: https://github.com/shipmill/shipmill/compare/v0.302.0...v0.303.0
[0.302.0]: https://github.com/shipmill/shipmill/compare/v0.301.0...v0.302.0
[0.301.0]: https://github.com/shipmill/shipmill/compare/v0.300.0...v0.301.0
[0.300.0]: https://github.com/shipmill/shipmill/compare/v0.299.1...v0.300.0
[0.299.1]: https://github.com/shipmill/shipmill/compare/v0.299.0...v0.299.1
[0.299.0]: https://github.com/shipmill/shipmill/compare/v0.298.0...v0.299.0
[0.298.0]: https://github.com/shipmill/shipmill/compare/v0.297.0...v0.298.0
[0.297.0]: https://github.com/shipmill/shipmill/compare/v0.296.0...v0.297.0
[0.296.0]: https://github.com/shipmill/shipmill/compare/v0.295.0...v0.296.0
[0.295.0]: https://github.com/shipmill/shipmill/compare/v0.294.0...v0.295.0
[0.294.0]: https://github.com/shipmill/shipmill/compare/v0.293.1...v0.294.0
[0.293.1]: https://github.com/shipmill/shipmill/compare/v0.293.0...v0.293.1
[0.293.0]: https://github.com/shipmill/shipmill/compare/v0.292.1...v0.293.0
[0.292.1]: https://github.com/shipmill/shipmill/compare/v0.292.0...v0.292.1
[0.292.0]: https://github.com/shipmill/shipmill/compare/v0.291.0...v0.292.0
[0.291.0]: https://github.com/shipmill/shipmill/compare/v0.290.1...v0.291.0
[0.290.1]: https://github.com/shipmill/shipmill/compare/v0.290.0...v0.290.1
[0.290.0]: https://github.com/shipmill/shipmill/compare/v0.289.3...v0.290.0
[0.289.3]: https://github.com/shipmill/shipmill/compare/v0.289.2...v0.289.3
[0.289.2]: https://github.com/shipmill/shipmill/compare/v0.289.1...v0.289.2
[0.289.1]: https://github.com/shipmill/shipmill/compare/v0.289.0...v0.289.1
[0.289.0]: https://github.com/shipmill/shipmill/compare/v0.288.0...v0.289.0
[0.288.0]: https://github.com/shipmill/shipmill/compare/v0.287.0...v0.288.0
[0.287.0]: https://github.com/shipmill/shipmill/compare/v0.286.0...v0.287.0
[0.286.0]: https://github.com/shipmill/shipmill/compare/v0.285.0...v0.286.0
[0.285.0]: https://github.com/shipmill/shipmill/compare/v0.284.0...v0.285.0
[0.284.0]: https://github.com/shipmill/shipmill/compare/v0.283.0...v0.284.0
[0.283.0]: https://github.com/shipmill/shipmill/compare/v0.282.0...v0.283.0
[0.282.0]: https://github.com/shipmill/shipmill/compare/v0.281.1...v0.282.0
[0.281.1]: https://github.com/shipmill/shipmill/compare/v0.281.0...v0.281.1
[0.281.0]: https://github.com/shipmill/shipmill/compare/v0.280.0...v0.281.0
[0.280.0]: https://github.com/shipmill/shipmill/compare/v0.279.0...v0.280.0
[0.279.0]: https://github.com/shipmill/shipmill/compare/v0.278.1...v0.279.0
[0.278.1]: https://github.com/shipmill/shipmill/compare/v0.278.0...v0.278.1
[0.278.0]: https://github.com/shipmill/shipmill/compare/v0.277.0...v0.278.0
[0.277.0]: https://github.com/shipmill/shipmill/compare/v0.276.0...v0.277.0
[0.276.0]: https://github.com/shipmill/shipmill/compare/v0.275.1...v0.276.0
[0.275.1]: https://github.com/shipmill/shipmill/compare/v0.275.0...v0.275.1
[0.275.0]: https://github.com/shipmill/shipmill/compare/v0.274.1...v0.275.0
[0.274.1]: https://github.com/shipmill/shipmill/compare/v0.274.0...v0.274.1
[0.274.0]: https://github.com/shipmill/shipmill/compare/v0.273.0...v0.274.0
[0.273.0]: https://github.com/shipmill/shipmill/compare/v0.272.0...v0.273.0
[0.272.0]: https://github.com/shipmill/shipmill/compare/v0.271.1...v0.272.0
[0.271.1]: https://github.com/shipmill/shipmill/compare/v0.271.0...v0.271.1
[0.271.0]: https://github.com/shipmill/shipmill/compare/v0.270.0...v0.271.0
[0.270.0]: https://github.com/shipmill/shipmill/compare/v0.269.1...v0.270.0
[0.269.1]: https://github.com/shipmill/shipmill/compare/v0.269.0...v0.269.1
[0.269.0]: https://github.com/shipmill/shipmill/compare/v0.268.1...v0.269.0
[0.268.1]: https://github.com/shipmill/shipmill/compare/v0.268.0...v0.268.1
[0.268.0]: https://github.com/shipmill/shipmill/compare/v0.267.1...v0.268.0
[0.267.1]: https://github.com/shipmill/shipmill/compare/v0.267.0...v0.267.1
[0.267.0]: https://github.com/shipmill/shipmill/compare/v0.266.2...v0.267.0
[0.266.2]: https://github.com/shipmill/shipmill/compare/v0.266.1...v0.266.2
[0.266.1]: https://github.com/shipmill/shipmill/compare/v0.266.0...v0.266.1
[0.266.0]: https://github.com/shipmill/shipmill/compare/v0.265.0...v0.266.0
[0.265.0]: https://github.com/shipmill/shipmill/compare/v0.264.0...v0.265.0
[0.264.0]: https://github.com/shipmill/shipmill/compare/v0.263.1...v0.264.0
[0.263.1]: https://github.com/shipmill/shipmill/compare/v0.263.0...v0.263.1
[0.263.0]: https://github.com/shipmill/shipmill/compare/v0.262.0...v0.263.0
[0.262.0]: https://github.com/shipmill/shipmill/compare/v0.261.0...v0.262.0
[0.261.0]: https://github.com/shipmill/shipmill/compare/v0.260.0...v0.261.0
[0.260.0]: https://github.com/shipmill/shipmill/compare/v0.259.0...v0.260.0
[0.259.0]: https://github.com/shipmill/shipmill/compare/v0.258.0...v0.259.0
[0.258.0]: https://github.com/shipmill/shipmill/compare/v0.257.0...v0.258.0
[0.257.0]: https://github.com/shipmill/shipmill/compare/v0.256.1...v0.257.0
[0.256.1]: https://github.com/shipmill/shipmill/compare/v0.256.0...v0.256.1
[0.256.0]: https://github.com/shipmill/shipmill/compare/v0.255.0...v0.256.0
[0.255.0]: https://github.com/shipmill/shipmill/compare/v0.254.0...v0.255.0
[0.254.0]: https://github.com/shipmill/shipmill/compare/v0.253.0...v0.254.0
[0.253.0]: https://github.com/shipmill/shipmill/compare/v0.252.0...v0.253.0
[0.252.0]: https://github.com/shipmill/shipmill/compare/v0.251.0...v0.252.0
[0.251.0]: https://github.com/shipmill/shipmill/compare/v0.250.0...v0.251.0
[0.250.0]: https://github.com/shipmill/shipmill/compare/v0.249.0...v0.250.0
[0.249.0]: https://github.com/shipmill/shipmill/compare/v0.248.0...v0.249.0
[0.248.0]: https://github.com/shipmill/shipmill/compare/v0.247.0...v0.248.0
[0.247.0]: https://github.com/shipmill/shipmill/compare/v0.246.1...v0.247.0
[0.246.1]: https://github.com/shipmill/shipmill/compare/v0.246.0...v0.246.1
[0.246.0]: https://github.com/shipmill/shipmill/compare/v0.245.0...v0.246.0
[0.245.0]: https://github.com/shipmill/shipmill/compare/v0.244.0...v0.245.0
[0.244.0]: https://github.com/shipmill/shipmill/compare/v0.243.1...v0.244.0
[0.243.1]: https://github.com/shipmill/shipmill/compare/v0.243.0...v0.243.1
[0.243.0]: https://github.com/shipmill/shipmill/compare/v0.242.0...v0.243.0
[0.242.0]: https://github.com/shipmill/shipmill/compare/v0.241.0...v0.242.0
[0.241.0]: https://github.com/shipmill/shipmill/compare/v0.240.0...v0.241.0
[0.240.0]: https://github.com/shipmill/shipmill/compare/v0.239.0...v0.240.0
[0.239.0]: https://github.com/shipmill/shipmill/compare/v0.238.0...v0.239.0
[0.238.0]: https://github.com/shipmill/shipmill/compare/v0.237.0...v0.238.0
[0.237.0]: https://github.com/shipmill/shipmill/compare/v0.236.1...v0.237.0
[0.236.1]: https://github.com/shipmill/shipmill/compare/v0.236.0...v0.236.1
[0.236.0]: https://github.com/shipmill/shipmill/compare/v0.235.0...v0.236.0
[0.235.0]: https://github.com/shipmill/shipmill/compare/v0.234.0...v0.235.0
[0.234.0]: https://github.com/shipmill/shipmill/compare/v0.233.0...v0.234.0
[0.233.0]: https://github.com/shipmill/shipmill/compare/v0.232.0...v0.233.0
[0.232.0]: https://github.com/shipmill/shipmill/compare/v0.231.2...v0.232.0
[0.231.2]: https://github.com/shipmill/shipmill/compare/v0.231.1...v0.231.2
[0.231.1]: https://github.com/shipmill/shipmill/compare/v0.231.0...v0.231.1
[0.231.0]: https://github.com/shipmill/shipmill/compare/v0.230.0...v0.231.0
[0.230.0]: https://github.com/shipmill/shipmill/compare/v0.229.0...v0.230.0
[0.229.0]: https://github.com/shipmill/shipmill/compare/v0.228.0...v0.229.0
[0.228.0]: https://github.com/shipmill/shipmill/compare/v0.227.1...v0.228.0
[0.227.1]: https://github.com/shipmill/shipmill/compare/v0.227.0...v0.227.1
[0.227.0]: https://github.com/shipmill/shipmill/compare/v0.226.0...v0.227.0
[0.226.0]: https://github.com/shipmill/shipmill/compare/v0.225.0...v0.226.0
[0.225.0]: https://github.com/shipmill/shipmill/compare/v0.224.0...v0.225.0
[0.224.0]: https://github.com/shipmill/shipmill/compare/v0.223.2...v0.224.0
[0.223.2]: https://github.com/shipmill/shipmill/compare/v0.223.1...v0.223.2
[0.223.1]: https://github.com/shipmill/shipmill/compare/v0.223.0...v0.223.1
[0.223.0]: https://github.com/shipmill/shipmill/compare/v0.222.0...v0.223.0
[0.222.0]: https://github.com/shipmill/shipmill/compare/v0.221.0...v0.222.0
[0.221.0]: https://github.com/shipmill/shipmill/compare/v0.220.0...v0.221.0
[0.220.0]: https://github.com/shipmill/shipmill/compare/v0.219.4...v0.220.0
[0.219.4]: https://github.com/shipmill/shipmill/compare/v0.219.3...v0.219.4
[0.219.3]: https://github.com/shipmill/shipmill/compare/v0.219.2...v0.219.3
[0.219.2]: https://github.com/shipmill/shipmill/compare/v0.219.1...v0.219.2
[0.219.1]: https://github.com/shipmill/shipmill/compare/v0.219.0...v0.219.1
[0.219.0]: https://github.com/shipmill/shipmill/compare/v0.218.0...v0.219.0
[0.218.0]: https://github.com/shipmill/shipmill/compare/v0.217.0...v0.218.0
[0.217.0]: https://github.com/shipmill/shipmill/compare/v0.216.0...v0.217.0
[0.216.0]: https://github.com/shipmill/shipmill/compare/v0.215.0...v0.216.0
[0.215.0]: https://github.com/shipmill/shipmill/compare/v0.214.1...v0.215.0
[0.214.1]: https://github.com/shipmill/shipmill/compare/v0.214.0...v0.214.1
[0.214.0]: https://github.com/shipmill/shipmill/compare/v0.213.0...v0.214.0
[0.213.0]: https://github.com/shipmill/shipmill/compare/v0.212.0...v0.213.0
[0.212.0]: https://github.com/shipmill/shipmill/compare/v0.211.0...v0.212.0
[0.211.0]: https://github.com/shipmill/shipmill/compare/v0.210.1...v0.211.0
[0.210.1]: https://github.com/shipmill/shipmill/compare/v0.210.0...v0.210.1
[0.210.0]: https://github.com/shipmill/shipmill/compare/v0.209.0...v0.210.0
[0.209.0]: https://github.com/shipmill/shipmill/compare/v0.208.0...v0.209.0
[0.208.0]: https://github.com/shipmill/shipmill/compare/v0.207.0...v0.208.0
[0.207.0]: https://github.com/shipmill/shipmill/compare/v0.206.0...v0.207.0
[0.206.0]: https://github.com/shipmill/shipmill/compare/v0.205.2...v0.206.0
[0.205.2]: https://github.com/shipmill/shipmill/compare/v0.205.1...v0.205.2
[0.205.1]: https://github.com/shipmill/shipmill/compare/v0.205.0...v0.205.1
[0.205.0]: https://github.com/shipmill/shipmill/compare/v0.204.0...v0.205.0
[0.204.0]: https://github.com/shipmill/shipmill/compare/v0.203.0...v0.204.0
[0.203.0]: https://github.com/shipmill/shipmill/compare/v0.202.0...v0.203.0
[0.202.0]: https://github.com/shipmill/shipmill/compare/v0.201.0...v0.202.0
[0.201.0]: https://github.com/shipmill/shipmill/compare/v0.200.2...v0.201.0
[0.200.2]: https://github.com/shipmill/shipmill/compare/v0.200.1...v0.200.2
[0.200.1]: https://github.com/shipmill/shipmill/compare/v0.200.0...v0.200.1
[0.200.0]: https://github.com/shipmill/shipmill/compare/v0.199.0...v0.200.0
[0.199.0]: https://github.com/shipmill/shipmill/compare/v0.198.0...v0.199.0
[0.198.0]: https://github.com/shipmill/shipmill/compare/v0.197.0...v0.198.0
[0.197.0]: https://github.com/shipmill/shipmill/compare/v0.196.3...v0.197.0
[0.196.3]: https://github.com/shipmill/shipmill/compare/v0.196.2...v0.196.3
[0.196.2]: https://github.com/shipmill/shipmill/compare/v0.196.1...v0.196.2
[0.196.1]: https://github.com/shipmill/shipmill/compare/v0.196.0...v0.196.1
[0.196.0]: https://github.com/shipmill/shipmill/compare/v0.195.0...v0.196.0
[0.195.0]: https://github.com/shipmill/shipmill/compare/v0.194.1...v0.195.0
[0.194.1]: https://github.com/shipmill/shipmill/compare/v0.194.0...v0.194.1
[0.194.0]: https://github.com/shipmill/shipmill/compare/v0.193.6...v0.194.0
[0.193.6]: https://github.com/shipmill/shipmill/compare/v0.193.5...v0.193.6
[0.193.5]: https://github.com/shipmill/shipmill/compare/v0.193.4...v0.193.5
[0.193.4]: https://github.com/shipmill/shipmill/compare/v0.193.3...v0.193.4
[0.193.3]: https://github.com/shipmill/shipmill/compare/v0.193.2...v0.193.3
[0.193.2]: https://github.com/shipmill/shipmill/compare/v0.193.1...v0.193.2
[0.193.1]: https://github.com/shipmill/shipmill/compare/v0.193.0...v0.193.1
[0.193.0]: https://github.com/shipmill/shipmill/compare/v0.192.0...v0.193.0
[0.192.0]: https://github.com/shipmill/shipmill/compare/v0.191.0...v0.192.0
[0.191.0]: https://github.com/shipmill/shipmill/compare/v0.190.1...v0.191.0
[0.190.1]: https://github.com/shipmill/shipmill/compare/v0.190.0...v0.190.1
[0.190.0]: https://github.com/shipmill/shipmill/compare/v0.189.0...v0.190.0
[0.189.0]: https://github.com/shipmill/shipmill/compare/v0.188.0...v0.189.0
[0.188.0]: https://github.com/shipmill/shipmill/compare/v0.187.0...v0.188.0
[0.187.0]: https://github.com/shipmill/shipmill/compare/v0.186.0...v0.187.0
[0.186.0]: https://github.com/shipmill/shipmill/compare/v0.185.0...v0.186.0
[0.185.0]: https://github.com/shipmill/shipmill/compare/v0.184.0...v0.185.0
[0.184.0]: https://github.com/shipmill/shipmill/compare/v0.183.0...v0.184.0
[0.183.0]: https://github.com/shipmill/shipmill/compare/v0.182.0...v0.183.0
[0.182.0]: https://github.com/shipmill/shipmill/compare/v0.181.0...v0.182.0
[0.181.0]: https://github.com/shipmill/shipmill/compare/v0.180.0...v0.181.0
[0.180.0]: https://github.com/shipmill/shipmill/compare/v0.179.3...v0.180.0
[0.179.3]: https://github.com/shipmill/shipmill/compare/v0.179.2...v0.179.3
[0.179.2]: https://github.com/shipmill/shipmill/compare/v0.179.1...v0.179.2
[0.179.1]: https://github.com/shipmill/shipmill/compare/v0.179.0...v0.179.1
[0.179.0]: https://github.com/shipmill/shipmill/compare/v0.178.0...v0.179.0
[0.178.0]: https://github.com/shipmill/shipmill/compare/v0.177.0...v0.178.0
[0.177.0]: https://github.com/shipmill/shipmill/compare/v0.176.0...v0.177.0
[0.176.0]: https://github.com/shipmill/shipmill/compare/v0.175.0...v0.176.0
[0.175.0]: https://github.com/shipmill/shipmill/compare/v0.174.0...v0.175.0
[0.174.0]: https://github.com/shipmill/shipmill/compare/v0.173.1...v0.174.0
[0.173.1]: https://github.com/shipmill/shipmill/compare/v0.173.0...v0.173.1
[0.173.0]: https://github.com/shipmill/shipmill/compare/v0.172.0...v0.173.0
[0.172.0]: https://github.com/shipmill/shipmill/compare/v0.171.0...v0.172.0
[0.171.0]: https://github.com/shipmill/shipmill/compare/v0.170.0...v0.171.0
[0.170.0]: https://github.com/shipmill/shipmill/compare/v0.169.0...v0.170.0
[0.169.0]: https://github.com/shipmill/shipmill/compare/v0.168.0...v0.169.0
[0.168.0]: https://github.com/shipmill/shipmill/compare/v0.167.0...v0.168.0
[0.167.0]: https://github.com/shipmill/shipmill/compare/v0.166.0...v0.167.0
[0.166.0]: https://github.com/shipmill/shipmill/compare/v0.165.0...v0.166.0
[0.165.0]: https://github.com/shipmill/shipmill/compare/v0.164.1...v0.165.0
[0.164.1]: https://github.com/shipmill/shipmill/compare/v0.164.0...v0.164.1
[0.164.0]: https://github.com/shipmill/shipmill/compare/v0.163.2...v0.164.0
[0.163.2]: https://github.com/shipmill/shipmill/compare/v0.163.1...v0.163.2
[0.163.1]: https://github.com/shipmill/shipmill/compare/v0.163.0...v0.163.1
[0.163.0]: https://github.com/shipmill/shipmill/compare/v0.162.2...v0.163.0
[0.162.2]: https://github.com/shipmill/shipmill/compare/v0.162.1...v0.162.2
[0.162.1]: https://github.com/shipmill/shipmill/compare/v0.162.0...v0.162.1
[0.162.0]: https://github.com/shipmill/shipmill/compare/v0.161.2...v0.162.0
[0.161.2]: https://github.com/shipmill/shipmill/compare/v0.161.1...v0.161.2
[0.161.1]: https://github.com/shipmill/shipmill/compare/v0.161.0...v0.161.1
[0.161.0]: https://github.com/shipmill/shipmill/compare/v0.160.1...v0.161.0
[0.160.1]: https://github.com/shipmill/shipmill/compare/v0.160.0...v0.160.1
[0.160.0]: https://github.com/shipmill/shipmill/compare/v0.159.0...v0.160.0
[0.159.0]: https://github.com/shipmill/shipmill/compare/v0.158.1...v0.159.0
[0.158.1]: https://github.com/shipmill/shipmill/compare/v0.158.0...v0.158.1
[0.158.0]: https://github.com/shipmill/shipmill/compare/v0.157.1...v0.158.0
[0.157.1]: https://github.com/shipmill/shipmill/compare/v0.157.0...v0.157.1
[0.157.0]: https://github.com/shipmill/shipmill/compare/v0.156.0...v0.157.0
[0.156.0]: https://github.com/shipmill/shipmill/compare/v0.155.0...v0.156.0
[0.155.0]: https://github.com/shipmill/shipmill/compare/v0.154.1...v0.155.0
[0.154.1]: https://github.com/shipmill/shipmill/compare/v0.154.0...v0.154.1
[0.154.0]: https://github.com/shipmill/shipmill/compare/v0.153.0...v0.154.0
[0.153.0]: https://github.com/shipmill/shipmill/compare/v0.152.0...v0.153.0
[0.152.0]: https://github.com/shipmill/shipmill/compare/v0.151.0...v0.152.0
[0.151.0]: https://github.com/shipmill/shipmill/compare/v0.150.0...v0.151.0
[0.150.0]: https://github.com/shipmill/shipmill/compare/v0.149.2...v0.150.0
[0.149.2]: https://github.com/shipmill/shipmill/compare/v0.149.1...v0.149.2
[0.149.1]: https://github.com/shipmill/shipmill/compare/v0.149.0...v0.149.1
[0.149.0]: https://github.com/shipmill/shipmill/compare/v0.148.2...v0.149.0
[0.148.2]: https://github.com/shipmill/shipmill/compare/v0.148.1...v0.148.2
[0.148.1]: https://github.com/shipmill/shipmill/compare/v0.148.0...v0.148.1
[0.148.0]: https://github.com/shipmill/shipmill/compare/v0.147.2...v0.148.0
[0.147.2]: https://github.com/shipmill/shipmill/compare/v0.147.1...v0.147.2
[0.147.1]: https://github.com/shipmill/shipmill/compare/v0.147.0...v0.147.1
[0.147.0]: https://github.com/shipmill/shipmill/compare/v0.146.2...v0.147.0
[0.146.2]: https://github.com/shipmill/shipmill/compare/v0.146.1...v0.146.2
[0.146.1]: https://github.com/shipmill/shipmill/compare/v0.146.0...v0.146.1
[0.146.0]: https://github.com/shipmill/shipmill/compare/v0.145.0...v0.146.0
[0.145.0]: https://github.com/shipmill/shipmill/compare/v0.144.0...v0.145.0
[0.144.0]: https://github.com/shipmill/shipmill/compare/v0.143.0...v0.144.0
[0.143.0]: https://github.com/shipmill/shipmill/compare/v0.142.0...v0.143.0
[0.142.0]: https://github.com/shipmill/shipmill/compare/v0.141.0...v0.142.0
[0.141.0]: https://github.com/shipmill/shipmill/compare/v0.140.0...v0.141.0
[0.140.0]: https://github.com/shipmill/shipmill/compare/v0.139.0...v0.140.0
[0.139.0]: https://github.com/shipmill/shipmill/compare/v0.138.0...v0.139.0
[0.138.0]: https://github.com/shipmill/shipmill/compare/v0.137.0...v0.138.0
[0.137.0]: https://github.com/shipmill/shipmill/compare/v0.136.0...v0.137.0
[0.136.0]: https://github.com/shipmill/shipmill/compare/v0.135.0...v0.136.0
[0.135.0]: https://github.com/shipmill/shipmill/compare/v0.134.2...v0.135.0
[0.134.2]: https://github.com/shipmill/shipmill/compare/v0.134.1...v0.134.2
[0.134.1]: https://github.com/shipmill/shipmill/compare/v0.134.0...v0.134.1
[0.134.0]: https://github.com/shipmill/shipmill/compare/v0.133.0...v0.134.0
[0.133.0]: https://github.com/shipmill/shipmill/compare/v0.132.0...v0.133.0
[0.132.0]: https://github.com/shipmill/shipmill/compare/v0.131.0...v0.132.0
[0.131.0]: https://github.com/shipmill/shipmill/compare/v0.130.0...v0.131.0
[0.130.0]: https://github.com/shipmill/shipmill/compare/v0.129.0...v0.130.0
[0.129.0]: https://github.com/shipmill/shipmill/compare/v0.128.4...v0.129.0
[0.128.4]: https://github.com/shipmill/shipmill/compare/v0.128.3...v0.128.4
[0.128.3]: https://github.com/shipmill/shipmill/compare/v0.128.2...v0.128.3
[0.128.2]: https://github.com/shipmill/shipmill/compare/v0.128.1...v0.128.2
[0.128.1]: https://github.com/shipmill/shipmill/compare/v0.128.0...v0.128.1
[0.128.0]: https://github.com/shipmill/shipmill/compare/v0.127.2...v0.128.0
[0.127.2]: https://github.com/shipmill/shipmill/compare/v0.127.1...v0.127.2
[0.127.1]: https://github.com/shipmill/shipmill/compare/v0.127.0...v0.127.1
[0.127.0]: https://github.com/shipmill/shipmill/compare/v0.126.0...v0.127.0
[0.126.0]: https://github.com/shipmill/shipmill/compare/v0.125.0...v0.126.0
[0.125.0]: https://github.com/shipmill/shipmill/compare/v0.124.1...v0.125.0
[0.124.1]: https://github.com/shipmill/shipmill/compare/v0.124.0...v0.124.1
[0.124.0]: https://github.com/shipmill/shipmill/compare/v0.123.2...v0.124.0
[0.123.2]: https://github.com/shipmill/shipmill/compare/v0.123.1...v0.123.2
[0.123.1]: https://github.com/shipmill/shipmill/compare/v0.123.0...v0.123.1
[0.123.0]: https://github.com/shipmill/shipmill/compare/v0.122.2...v0.123.0
[0.122.2]: https://github.com/shipmill/shipmill/compare/v0.122.1...v0.122.2
[0.122.1]: https://github.com/shipmill/shipmill/compare/v0.122.0...v0.122.1
[0.122.0]: https://github.com/shipmill/shipmill/compare/v0.121.0...v0.122.0
[0.121.0]: https://github.com/shipmill/shipmill/compare/v0.120.0...v0.121.0
[0.120.0]: https://github.com/shipmill/shipmill/compare/v0.119.2...v0.120.0
[0.119.2]: https://github.com/shipmill/shipmill/compare/v0.119.1...v0.119.2
[0.119.1]: https://github.com/shipmill/shipmill/compare/v0.119.0...v0.119.1
[0.119.0]: https://github.com/shipmill/shipmill/compare/v0.118.0...v0.119.0
[0.118.0]: https://github.com/shipmill/shipmill/compare/v0.117.5...v0.118.0
[0.117.5]: https://github.com/shipmill/shipmill/compare/v0.117.4...v0.117.5
[0.117.4]: https://github.com/shipmill/shipmill/compare/v0.117.3...v0.117.4
[0.117.3]: https://github.com/shipmill/shipmill/compare/v0.117.2...v0.117.3
[0.117.2]: https://github.com/shipmill/shipmill/compare/v0.117.1...v0.117.2
[0.117.1]: https://github.com/shipmill/shipmill/compare/v0.117.0...v0.117.1
[0.117.0]: https://github.com/shipmill/shipmill/compare/v0.116.0...v0.117.0
[0.116.0]: https://github.com/shipmill/shipmill/compare/v0.115.0...v0.116.0
[0.115.0]: https://github.com/shipmill/shipmill/compare/v0.114.0...v0.115.0
[0.114.0]: https://github.com/shipmill/shipmill/compare/v0.113.0...v0.114.0
[0.113.0]: https://github.com/shipmill/shipmill/compare/v0.112.0...v0.113.0
[0.112.0]: https://github.com/shipmill/shipmill/compare/v0.111.0...v0.112.0
[0.111.0]: https://github.com/shipmill/shipmill/compare/v0.110.0...v0.111.0
[0.110.0]: https://github.com/shipmill/shipmill/compare/v0.109.0...v0.110.0
[0.109.0]: https://github.com/shipmill/shipmill/compare/v0.108.0...v0.109.0
[0.108.0]: https://github.com/shipmill/shipmill/compare/v0.107.1...v0.108.0
[0.107.1]: https://github.com/shipmill/shipmill/compare/v0.107.0...v0.107.1
[0.107.0]: https://github.com/shipmill/shipmill/compare/v0.106.0...v0.107.0
[0.106.0]: https://github.com/shipmill/shipmill/compare/v0.105.0...v0.106.0
[0.105.0]: https://github.com/shipmill/shipmill/compare/v0.104.0...v0.105.0
[0.104.0]: https://github.com/shipmill/shipmill/compare/v0.103.0...v0.104.0
[0.103.0]: https://github.com/shipmill/shipmill/compare/v0.102.0...v0.103.0
[0.102.0]: https://github.com/shipmill/shipmill/compare/v0.101.0...v0.102.0
[0.101.0]: https://github.com/shipmill/shipmill/compare/v0.100.2...v0.101.0
[0.100.2]: https://github.com/shipmill/shipmill/compare/v0.100.1...v0.100.2
[0.100.1]: https://github.com/shipmill/shipmill/compare/v0.100.0...v0.100.1
[0.100.0]: https://github.com/shipmill/shipmill/compare/v0.99.0...v0.100.0
[0.99.0]: https://github.com/shipmill/shipmill/compare/v0.98.1...v0.99.0
[0.98.1]: https://github.com/shipmill/shipmill/compare/v0.98.0...v0.98.1
[0.98.0]: https://github.com/shipmill/shipmill/compare/v0.97.0...v0.98.0
[0.97.0]: https://github.com/shipmill/shipmill/compare/v0.96.0...v0.97.0
[0.96.0]: https://github.com/shipmill/shipmill/compare/v0.95.0...v0.96.0
[0.95.0]: https://github.com/shipmill/shipmill/compare/v0.94.0...v0.95.0
[0.94.0]: https://github.com/shipmill/shipmill/compare/v0.93.0...v0.94.0
[0.93.0]: https://github.com/shipmill/shipmill/compare/v0.92.0...v0.93.0
[0.92.0]: https://github.com/shipmill/shipmill/compare/v0.91.0...v0.92.0
[0.91.0]: https://github.com/shipmill/shipmill/compare/v0.90.0...v0.91.0
[0.90.0]: https://github.com/shipmill/shipmill/compare/v0.89.1...v0.90.0
[0.89.1]: https://github.com/shipmill/shipmill/compare/v0.89.0...v0.89.1
[0.89.0]: https://github.com/shipmill/shipmill/compare/v0.88.0...v0.89.0
[0.88.0]: https://github.com/shipmill/shipmill/compare/v0.87.1...v0.88.0
[0.87.1]: https://github.com/shipmill/shipmill/compare/v0.87.0...v0.87.1
[0.87.0]: https://github.com/shipmill/shipmill/compare/v0.86.0...v0.87.0
[0.86.0]: https://github.com/shipmill/shipmill/compare/v0.85.1...v0.86.0
[0.85.1]: https://github.com/shipmill/shipmill/compare/v0.85.0...v0.85.1
[0.85.0]: https://github.com/shipmill/shipmill/compare/v0.84.0...v0.85.0
[0.84.0]: https://github.com/shipmill/shipmill/compare/v0.83.0...v0.84.0
[0.83.0]: https://github.com/shipmill/shipmill/compare/v0.82.0...v0.83.0
[0.82.0]: https://github.com/shipmill/shipmill/compare/v0.81.1...v0.82.0
[0.81.1]: https://github.com/shipmill/shipmill/compare/v0.81.0...v0.81.1
[0.81.0]: https://github.com/shipmill/shipmill/compare/v0.80.1...v0.81.0
[0.80.1]: https://github.com/shipmill/shipmill/compare/v0.80.0...v0.80.1
[0.80.0]: https://github.com/shipmill/shipmill/compare/v0.79.0...v0.80.0
[0.79.0]: https://github.com/shipmill/shipmill/compare/v0.78.0...v0.79.0
[0.78.0]: https://github.com/shipmill/shipmill/compare/v0.77.0...v0.78.0
[0.77.0]: https://github.com/shipmill/shipmill/compare/v0.76.0...v0.77.0
[0.76.0]: https://github.com/shipmill/shipmill/compare/v0.75.0...v0.76.0
[0.75.0]: https://github.com/shipmill/shipmill/compare/v0.74.0...v0.75.0
[0.74.0]: https://github.com/shipmill/shipmill/compare/v0.73.1...v0.74.0
[0.73.1]: https://github.com/shipmill/shipmill/compare/v0.73.0...v0.73.1
[0.73.0]: https://github.com/shipmill/shipmill/compare/v0.72.0...v0.73.0
[0.72.0]: https://github.com/shipmill/shipmill/compare/v0.71.0...v0.72.0
[0.71.0]: https://github.com/shipmill/shipmill/compare/v0.70.0...v0.71.0
[0.70.0]: https://github.com/shipmill/shipmill/compare/v0.69.0...v0.70.0
[0.69.0]: https://github.com/shipmill/shipmill/compare/v0.68.0...v0.69.0
[0.68.0]: https://github.com/shipmill/shipmill/compare/v0.67.0...v0.68.0
[0.67.0]: https://github.com/shipmill/shipmill/compare/v0.66.0...v0.67.0
[0.66.0]: https://github.com/shipmill/shipmill/compare/v0.65.0...v0.66.0
[0.65.0]: https://github.com/shipmill/shipmill/compare/v0.64.0...v0.65.0
[0.64.0]: https://github.com/shipmill/shipmill/compare/v0.63.0...v0.64.0
[0.63.0]: https://github.com/shipmill/shipmill/compare/v0.62.0...v0.63.0
[0.62.0]: https://github.com/shipmill/shipmill/compare/v0.61.0...v0.62.0
[0.61.0]: https://github.com/shipmill/shipmill/compare/v0.60.0...v0.61.0
[0.60.0]: https://github.com/shipmill/shipmill/compare/v0.59.1...v0.60.0
[0.59.1]: https://github.com/shipmill/shipmill/compare/v0.59.0...v0.59.1
[0.59.0]: https://github.com/shipmill/shipmill/compare/v0.58.0...v0.59.0
[0.58.0]: https://github.com/shipmill/shipmill/compare/v0.57.0...v0.58.0
[0.57.0]: https://github.com/shipmill/shipmill/compare/v0.56.0...v0.57.0
[0.56.0]: https://github.com/shipmill/shipmill/compare/v0.55.0...v0.56.0
[0.55.0]: https://github.com/shipmill/shipmill/compare/v0.54.0...v0.55.0
[0.54.0]: https://github.com/shipmill/shipmill/compare/v0.53.0...v0.54.0
[0.53.0]: https://github.com/shipmill/shipmill/compare/v0.52.0...v0.53.0
[0.52.0]: https://github.com/shipmill/shipmill/compare/v0.51.0...v0.52.0
[0.51.0]: https://github.com/shipmill/shipmill/compare/v0.50.0...v0.51.0
[0.50.0]: https://github.com/shipmill/shipmill/compare/v0.49.0...v0.50.0
[0.49.0]: https://github.com/shipmill/shipmill/compare/v0.48.0...v0.49.0
[0.48.0]: https://github.com/shipmill/shipmill/compare/v0.47.0...v0.48.0
[0.47.0]: https://github.com/shipmill/shipmill/compare/v0.46.0...v0.47.0
[0.46.0]: https://github.com/shipmill/shipmill/compare/v0.45.0...v0.46.0
[0.45.0]: https://github.com/shipmill/shipmill/compare/v0.44.0...v0.45.0
[0.44.0]: https://github.com/shipmill/shipmill/compare/v0.43.0...v0.44.0
[0.43.0]: https://github.com/shipmill/shipmill/compare/v0.42.0...v0.43.0
[0.42.0]: https://github.com/shipmill/shipmill/compare/v0.41.2...v0.42.0
[0.41.2]: https://github.com/shipmill/shipmill/compare/v0.41.1...v0.41.2
[0.41.1]: https://github.com/shipmill/shipmill/compare/v0.41.0...v0.41.1
[0.41.0]: https://github.com/shipmill/shipmill/compare/v0.40.0...v0.41.0
[0.40.0]: https://github.com/shipmill/shipmill/compare/v0.39.0...v0.40.0
[0.39.0]: https://github.com/shipmill/shipmill/compare/v0.38.0...v0.39.0
[0.38.0]: https://github.com/shipmill/shipmill/compare/v0.37.0...v0.38.0
[0.37.0]: https://github.com/shipmill/shipmill/compare/v0.36.0...v0.37.0
[0.36.0]: https://github.com/shipmill/shipmill/compare/v0.35.0...v0.36.0
[0.35.0]: https://github.com/shipmill/shipmill/compare/v0.34.0...v0.35.0
[0.34.0]: https://github.com/shipmill/shipmill/compare/v0.33.2...v0.34.0
[0.33.2]: https://github.com/shipmill/shipmill/compare/v0.33.1...v0.33.2
[0.33.1]: https://github.com/shipmill/shipmill/compare/v0.33.0...v0.33.1
[0.33.0]: https://github.com/shipmill/shipmill/compare/v0.32.2...v0.33.0
[0.32.2]: https://github.com/shipmill/shipmill/compare/v0.32.1...v0.32.2
[0.32.1]: https://github.com/shipmill/shipmill/compare/v0.32.0...v0.32.1
[0.32.0]: https://github.com/shipmill/shipmill/compare/v0.31.1...v0.32.0
[0.31.1]: https://github.com/shipmill/shipmill/compare/v0.31.0...v0.31.1
[0.31.0]: https://github.com/shipmill/shipmill/compare/v0.30.0...v0.31.0
[0.30.0]: https://github.com/shipmill/shipmill/compare/v0.29.0...v0.30.0
[0.29.0]: https://github.com/shipmill/shipmill/compare/v0.28.0...v0.29.0
[0.28.0]: https://github.com/shipmill/shipmill/compare/v0.27.0...v0.28.0
[0.27.0]: https://github.com/shipmill/shipmill/compare/v0.26.0...v0.27.0
[0.26.0]: https://github.com/shipmill/shipmill/compare/v0.25.0...v0.26.0
[0.25.0]: https://github.com/shipmill/shipmill/compare/v0.24.0...v0.25.0
[0.24.0]: https://github.com/shipmill/shipmill/compare/v0.23.0...v0.24.0
[0.23.0]: https://github.com/shipmill/shipmill/compare/v0.22.0...v0.23.0
[0.22.0]: https://github.com/shipmill/shipmill/compare/v0.21.0...v0.22.0
[0.21.0]: https://github.com/shipmill/shipmill/compare/v0.20.0...v0.21.0
[0.20.0]: https://github.com/shipmill/shipmill/compare/v0.19.0...v0.20.0
[0.19.0]: https://github.com/shipmill/shipmill/compare/v0.18.0...v0.19.0
[0.18.0]: https://github.com/shipmill/shipmill/compare/v0.17.0...v0.18.0
[0.17.0]: https://github.com/shipmill/shipmill/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/shipmill/shipmill/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/shipmill/shipmill/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/romamo/shipmill/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/romamo/shipmill/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/romamo/shipmill/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/romamo/shipmill/compare/v0.10.1...v0.11.0
[0.10.1]: https://github.com/romamo/shipmill/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/romamo/shipmill/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/romamo/shipmill/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/romamo/shipmill/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/romamo/shipmill/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/romamo/shipmill/compare/v0.5.2...v0.6.0
[0.5.2]: https://github.com/romamo/shipmill/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/romamo/shipmill/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/romamo/shipmill/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/romamo/shipmill/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/romamo/shipmill/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/romamo/shipmill/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/romamo/shipmill/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/romamo/shipmill/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/romamo/shipmill/releases/tag/v0.1.0
