# The needs-decision protocol

## Who decides

Every session in a repo whose `.github/shipmill.toml` has `[agents]`, a gate session or not, places each decision before it takes it (spec 030, D-48). A decision falls in one or more **zones**, and each zone has one **level**, set in the config's `[decisions]` section and read from the default branch, never from the change:

| Level | The session |
|---|---|
| `act` | decides and goes on; the commit, the pull request's plan, or the triage comment is the record |
| `notify` | decides, posts the [decided comment](#a-decided-comment) and the `decided` label, and goes on; the maintainer may veto |
| `ask` | asks with this protocol, the zone in the [needs-decision marker](#the-needs-decision-marker), and leaves the item until a trusted reply |
| `never` | may prepare the change (a pull request, an issue, a draft) but never takes the decision: never merges, accepts, closes, or answers it, even when the maintainer says yes in chat |

`shipmill zone levels` prints each zone's level, its floor, where the level comes from, and `veto_hours`. The zones:

| Zone | Covers |
|---|---|
| `direction` | an edit of `docs/product.md` or `docs/product/` (D-34) |
| `decision-policy` | the `[decisions]` section of `.github/shipmill.toml`, and a raise of an `[autonomy]` stage's level (observe < propose < act, D-99); always `never` |
| `scope` | accepting or declining an opportunity (D-10), approving a spec not in `accepted-spec`, accepting a goal plan, creating or editing a milestone |
| `accepted-spec` | approving a spec whose work is accepted: the issue its pull request's `item spec_for=` pair names is open and labelled `opportunity` and `planned`, or filed by an OWNER, MEMBER, or COLLABORATOR with no agent marker (spec 067); its floor is `notify` |
| `rule-departure` | a change that departs from an active `D-n` or an approved spec's `S-NNN-k` |
| `contract-change` | changing or removing a command, flag, argument, exit code, env var, output or file format, default, limit, public API, or stored state an upgrade reads |
| `contract-addition` | adding one of those while every existing use behaves as before; a new runtime dependency |
| `security` | `.github/**`, a secret or credential, a token's or a workflow's permissions, the delivery hooks' rules, the gate's tool allowlist |
| `deploy-step` | a change to a deploy workflow's job (one an `[environments]` table names, or with an `environment:` key) that no run named on the pull request's `Proof:` line ran at its content (spec 063) |
| `protected` | a file a `REVIEW.md` Protected areas glob covers |
| `area-record` | a change that touches a raised area: the parent directory of a path a release `shipmill operate` marked failed changed, until `[decisions] clean_releases` clean releases clear it (spec 083); its default is `act`, so nothing waits on it until `[decisions]` sets it higher |
| `interpretation` | choosing between readings of an approved spec, a `D-n`, or an issue, where each reading meets the criteria |
| `triage-verdict` | won't fix, duplicate, postpone, or close as done on an issue |
| `implementation` | work order, how a change splits into pull requests, internal design, refactors, tests, docs of existing behaviour |
| `unknown` | a decision no other zone covers |

The three zones code detects from a changed path, `direction`, `security`, and `protected`, may give part of their paths its own level: a glob under `[decisions.paths.<zone>]` with a level, above or below the zone's but never below its floor (spec 057). A part never adds a zone; it sets the level of a path the zone already covers, and the strictest level among a change's paths wins, which `shipmill zone classify` reports per path. `zone levels` lists each zone's parts under it.

A pull request may earn a lower level in `protected` and `security` (spec 083): `[decisions.earned]` gives each of the two zones a bound, never below its floor, and `max_lines` (default 200). `zone classify --pr <n>` lowers a path in either zone to its bound only when all four pieces of evidence hold, and prints them under its `landing` object: `checks` (the default branch requires a status check that proves), `size` (added plus deleted lines at most `max_lines`), `record` (no area the change touches is raised in the `area-record` zone), and `kind` (no path of a ceiling kind). The three ceiling kinds never earn: `controls` (shipmill's own config and instructions, `CODEOWNERS`, the decisions log, and every workflow and action), `infrastructure` (Terraform, Dockerfiles, compose files, migrations, `infra/`, `deploy/`, `k8s/`, `helm/`), and `dependencies` (manifests and lockfiles). The earned level is code's, as every level classify prints is: a session never claims it for a change classify didn't lower, and a pull request that adds `[decisions.earned]` is judged without it.

The release side's zones (`release`, `breaking-release`, `deploy`, `rollback`, `intake`, `upgrade`) and the agent stages (`triage`, `fix`, `land`, spec 040) take their levels from `[autonomy]` and D-39, and `zone levels` lists them too. Without `[agents]` there are no zones: the skills' own rules (the [design gate](design-gate.md)'s, the [spec gate](spec-gate.md)'s) say when to ask.

### Placing a decision

1. **Code first.** For a change on a branch or a pull request, ask `shipmill zone classify` through the CLI the skill pins, with `--pr <n> --json`, or `--files <path>...` for a change without a pull request (paths alone, so the changelog and spec-status rules don't apply). It reads the levels at `--ref`, `origin/HEAD` by default, so a change that edits `[decisions]` is judged by the levels it would replace. The zones it prints hold, whatever the session thinks of them. Its `candidates` are the `D-n` entries whose "Applies to" covers the change, never zones: read each, and call the change `rule-departure` when it departs from one or you can't tell
2. **Then the model.** For each decision code doesn't see (a verdict, a reading of a spec, a contract addition, a candidate `D-n`), pick its zone from the table. When two zones could fit, pick the one with the stricter level; when none fits, it is `unknown`. A question that names a departure from a spec, a criterion, or a `D-n` is `rule-departure`, whatever else it asks (a landing order too); `unknown` is only for a decision no row of the table fits, and the question then says why none does (#2388)
3. **The strictest level wins.** A decision in several zones takes the strictest of their levels, in the order `act`, `notify`, `ask`, `never`, and the session follows that level's path:
   - **`act`:** go on. No question, no decided comment
   - **`notify`:** write the [decided comment](#a-decided-comment) with `shipmill decision decide`, which adds the `decided` label, and go on
   - **`ask`:** ask the needs-decision question with `shipmill decision ask` ([Asking](#asking)), which writes its [needs-decision marker](#the-needs-decision-marker) with the zone and adds the label, and leave the item
   - **`never`:** prepare what helps (a pull request, an issue with the evidence), assign it to the maintainer, label it `role:maintainer` (a person's item, spec 036; the older `human` label reads the same but isn't written), say in one comment what the maintainer does by hand, and leave it. For a pull request they merge, the comment gives the whole command, in a code block: `gh pr merge <n> -R <owner/repo> --<method> --body '<origin lines>'`, `<method>` being the one `[agents] merge` names (`squash` without it) and `<origin lines>` two lines, `Shipmill-Session:` over `Shipmill-Origin:`. Copy them from the pull request's body only when both are well formed there, each given once: the session a lowercase UUID or `none`, the origin `gate`, `steered` or `hand`, never `steered` with `none` nor `hand` with a UUID. Otherwise copy nothing from the body and write `Shipmill-Session: none` with `Shipmill-Origin: hand` for a person's pull request, or with `Shipmill-Origin: unknown` for an agent's. A merge without them, or on GitHub's web page, counts as `unknown` (spec 119). A reply never moves it: no answer in the session or on GitHub lets the agent take the step. `pr_gate.py` reads such a pull request as MAINTAINER_ONLY (exit 7), which no answer lifts, and `shipmill gh pr merge` refuses it with exit 2

A session a person started by hand still asks in the session for `ask`, with AskUserQuestion as usual; `never` holds there too, even when the person says yes.

### The needs-decision marker

A needs-decision question opens with its needs-decision marker under the visible line that says the same in words (spec 160). The marker names the person asked, the zone, and on a pull request the head; the scripts tell a question by it, and the retro counts the asks per zone from its `zone`:

```markdown
Asks @<login> to decide in zone contract-change.
<!-- shipmill:needs-decision zone=contract-change to=<login> -->
@<login> Decision needed: <the question, one sentence>
```

`shipmill decision ask` writes the pair; never write or edit it by hand. A posted question's marker stays as it was written: the session that takes up the answer edits nothing on the question, since the relay (or the person's reply) already says which option was taken.

`shipmill decision ask` holds the rule (#1922, D-130, spec 150): in a repo whose config has `[agents]`, it refuses `UNKNOWN_ZONE` before any write when `--zone` is missing or names no known zone id, one of the table's or the release side's. `zone unknown` is a zone and passes. Without `[agents]` there are no zones and the marker names none. `--recheck <id>` adds the id the question rechecks to the same marker, `recheck=<id>` (spec 111).

### A decided comment

A `notify` decision is one comment on the item it belongs to and the `decided` label on the item. Write both with `shipmill decision decide <n> --to <login> --zone <id> --text "<the decision>" --why "<why>" --not-taken "<the other option>"` (spec 150), run through the pinned `uvx` as `shipmill gh` is: it reads the zone's level from the default branch and refuses `NOT_NOTIFY` for a zone not at `notify` and `ADVISORY` for an item naming a CVE or GHSA id (D-104, which asks instead), computes `until`, posts the comment below, and adds the label, creating it when missing. `shipmill gh` refuses a decided comment written by hand with `DECIDED_BY_OPERATION`. The comment it writes:

```markdown
Decided in zone interpretation, open to a veto until 2026-10-20 14:00.
<!-- shipmill:decided zone=interpretation until=2026-10-20T14:00:00Z -->
@<login> Decided without waiting: <the decision, one sentence>

Why: <one or two sentences, naming the D-n or S-NNN-k it rests on>
Not taken: <the other option, and what it would have meant for users>

Reply with a comment starting with `veto` before 2026-10-20 14:00 UTC to reverse it, adding what you want instead if you like. A later veto still counts and gets a follow-up.
```

The decided marker opens the comment under its visible line (spec 160). `zone` is the decision's zone id, and `until` the post time plus `veto_hours`, in UTC; the command fills both. `<login>` is the person the gate's prompt names, as for a question, so GitHub notifies them: it stays a bare mention because the veto window runs from this comment, and a person who never hears of the decision can't veto it in time (D-61).

**Mentions (D-61).** A bare `@login` is an email, so shipmill writes one only in a needs-decision question, the hand-off of a person's item, and a decided comment, each of which waits on that person. Every other comment, pull request body, or commit message names a login in a code span, `` `@login` ``: a verdict on an answer, a verified or check-waiting line, an accepted or direction line, a login named inside a question.

- **The work doesn't wait.** The session goes on at once, and a pull request carrying a `notify` decision merges when it is otherwise ready, inside the window too. A veto stops it: while the pull request, or an issue it closes, holds a veto no `veto-handled` comment answers, `pr_gate.py` reads it BLOCKED with a `decided: vetoed by @<login> at <time>, not handled` line (#1309). `pr_gate.py` prints a `notify: <zone>: <reason>` line for one: post the decided comment before the merge, unless one for that zone is already on the pull request. The release can wait instead: a lane in `[gates] veto_lanes` holds a release that would ship a `notify` decision until its window ends, or until a veto of it is handled; a person's hand start of the lane releases anyway (spec 059, `docs/release-lanes.md`)
- **A rule goes to the log.** When the decision sets something later work must respect (a format for a new output, a reading of a criterion the next pull request relies on), also record it with `decisions.py add --zone <id>`, which writes its `- Zone: <id> (notify, veto until <until>)` line; one decisions pull request per pass still holds ([design-gate.md](design-gate.md#recording-a-decision)). A decision that sets no rule is recorded by the comment alone
- **A spec pull request in `accepted-spec` names its head.** A session that opens or takes up a spec pull request `zone classify` places in `accepted-spec` at `notify`, and in no stricter zone, takes the recommended option of each item under the pull request's "Decisions for you" and writes this comment with `shipmill decision decide <PR> --zone accepted-spec ...`, which names the head it read, in full, in its decided marker's `head` key, as a question does: `Decided in zone accepted-spec at <sha>, open to a veto until <time>.` over `<!-- shipmill:decided zone=accepted-spec until=<time> head=<sha> -->`. An item of "Decisions for you" whose own zone is stricter makes the whole pull request ask instead. `pr_gate.py` lands the pull request only on the `--bot-login`'s newest decided comment naming that zone and the judged head, or a head whose spec change is format only (spec 067, [spec-gate.md](spec-gate.md#approved-at-notify)); its `notify: accepted-spec:` line comes with a `needs-decision: accepted-spec:` one until then
- **A check that didn't run is never decided.** A `## Check` the session can't run, a project's check whose only form is a write among them, is asked whatever the zone's level, never closed at a decided comment: only the maintainer's "close it unchecked" answer closes it ([triage-rubric.md](triage-rubric.md#a-parents-check), D-116)

### Taking up a veto

A veto is a comment newer than the decided marker, by an OWNER, MEMBER, or COLLABORATOR other than the App, whose first word is `veto` in any case; where the App is set, one that quotes the [agent marker](#the-agent-marker) counts too, and elsewhere a comment carrying it is an agent's and never counts (S-171-47). An outsider's comment, a deleted account's comment, or a `veto` in the middle of a comment, never counts (D-16). A veto the maintainer gives in a session counts once the session relays it (D-103): the App's relay after the decided marker, whose [relay marker](#the-relay-marker) names the maintainer in `by` with `own=yes veto=yes`, what they want instead in the prose under it. Record it with `shipmill decision veto <n> --by <login> [--text "<what they want instead>"]` (spec 143), a veto's only route (spec 150), which writes that relay, reads it back as the maintainer's veto first, and refuses an item with no decided marker or one whose veto isn't handled yet (`NO_DECIDED_COMMENT`). It reads as that maintainer's veto, so `pr_gate.py` holds the pull request on it too; a relay naming anyone else, out of the grammar, or answering an option is no veto. `triage_state.py` reads such an item as VETOED until a newer comment by the App opening with the `veto-handled` pair answers it (a hand-typed line counts for nothing, spec 160), closed issues of the last 14 days included, and `watch_state.py` lists it in its VETOED row, which starts a session. That session:

1. Reads the veto. When it says what to do instead, that is the maintainer's decision: do it. When it doesn't, the decision moves to `ask`: ask with `shipmill decision ask`, the vetoed option last
2. Undoes what it can. Not landed (a pull request or an issue still open): revise or close the pull request, restore the issue's labels. Landed: open a revert pull request for a merged change (`implementation`, its plan citing the veto) with `shipmill revert open`, reopen a closed issue. A published release is never unpublished: file a follow-up issue to fix forward. A spec approved at `notify` (zone `accepted-spec`, spec 067), whose build issues `triage_state.py` holds BLOCKED through its window and, while the veto is unanswered, after it: open a pull request with `shipmill pr open` that reverts the spec's `status:` line to `draft`, close each open build issue as not planned with a comment naming the veto, and ask the maintainer on the feature issue (the spec pull request's `Spec for #N` issue) with this protocol, its zone `scope`, whatever the veto says
3. Supersedes the `D-n` the decision recorded, if any, with `decisions.py add --supersedes`, the veto's comment as the source
4. Posts a comment opening with the pair `shipmill marker render veto-handled zone=<id>` prints, the zone of the vetoed decision, which the retro counts vetoes by, saying what it did, and removes the `decided` label. Without a veto the label stays, as the record the retro counts

## Gate sessions

A session the shipmill gate started can't count on an answer in the session: it runs in the background, and nobody may attach. So every question a gate session asks goes to GitHub first, interactive or headless (D-21), and the item waits there while the rest of the repo keeps moving (spec S-005, D-17).

A session is a **gate session** when its prompt carries one of the gate's paragraphs:

- **`Gate session:`** an interactive session (`claude --bg`). Post the question with this protocol, then ask the same question in the session with AskUserQuestion too
- **`Headless:`** a headless session (`claude -p`), or any session where AskUserQuestion is unavailable. Nobody answers AskUserQuestion or a permission prompt: post the question with this protocol and leave the item

A session the user started by hand, whose prompt carries neither paragraph, asks with AskUserQuestion as usual and posts no marker or label.

**A headless session's request is on GitHub before it ends (spec 062).** Its final message goes only to a log nobody reads, so it can't end with a request to the maintainer only there. The plugin's Stop hook refuses the first such stop: a final message that names `@<login>` or starts a line with `For you`, `Decision needed`, or another of its phrases, in a session that filed no issue and labelled nothing `needs-decision`. Post each request as a needs-decision question on its item, or file an issue for one with no item, before you end; when each is already on GitHub, end with a line naming it as `owner/repo#N`. The hook refuses a session once, so the next stop ends it.

Every place github-issue-triage, github-issue-resolve, and github-pr-triage would ask the user (triage's design-gate questions and a PR's "decisions for you", resolve's product decisions and spec departures, pr-triage's denied action and a departure from a `D-n`) follows this protocol in a gate session, before anything else.

**A subject handed after `idle_days` (spec 092, D-111).** A subject a session wrote nothing on, whose newest waits-on marker by the bot names no open item, is handed once more after `[agents] idle_days`: the prompt names it with `, idle <n> d` and a line `#<N> waited <n> d with nothing changed since a session wrote nothing on it`. That session writes on it, so it stops waiting unseen: act on it when it can; else, when it waits on another item, record the wait with `shipmill wait <N> --on <owner/repo#M> --why "<what it waits for>"`, which links it and posts the hold whose first line is the waits-on marker naming the open item (spec 147), so the gate hands it again once that item changes; else ask one needs-decision question with this protocol whose recommended option is the one step that clears it. Writing nothing leaves it idle, and the gate never hands it on time again until it changes.

**Who does a step is not a question.** A step only a person can do goes to a role ([triage-rubric.md](triage-rubric.md), A person's item): its issue is labelled `role:<name>` and assigned the role's users at once ([spec-gate.md](spec-gate.md), A step only a person can do). A role nobody fills, or one `[agents.roles]` doesn't define, falls back to the maintainer: the users `[agents.roles] maintainer` lists, or with none the host's `gh` login. An unassigned item reads ASSIGN_DUE, and with the `--role` flags never NO_ASSIGNEE, so no session asks who does it. A team is mentioned in the hand-off, never assigned. Only an assignment GitHub refuses comes here: a question naming the users it couldn't assign and GitHub's message, with assigning the maintainer recommended.

## Asking

**A question on a pull request waits for its CI (#1028).** Ask it only once every check on the pull request's head has finished: run `pr_gate.py --wait`, which polls while a NEEDS_DECISION pull request has a `pending:` line. `shipmill decision ask` refuses `CHECKS_PENDING` while a check runs, or while none has started within five minutes of the pull request's last change where CI runs on pull requests (#3693), and `CHECKS_FAILED` when one failed: the CI failure comes first (github-pr-triage's [ci-failures.md](../../github-pr-triage/references/ci-failures.md)), so fix it or hand it back, and ask once the head is green. On a pull request the command writes, right under `@<login> Decision needed: ...`, the head's CI state, such as `CI on <sha7>: 5 checks green, 1 skipped`, counting the newest run of each check, so the maintainer doesn't have to open the checks, and names the head's full 40-character SHA (the `headRefOid` it read) in the needs-decision marker's `head` key: that key binds the answer. `pr_gate.py` reads only it as the head answered, matched in full, never a commit's date, a push, or the 7-character prefix, which a commit can be made to share; a question on a pull request without it is asked again with it (spec 055, S-055-5). A question on an issue that a pull request closes counts for that pull request only when the App or an OWNER, MEMBER, or COLLABORATOR opened it (S-055-7). The whole reply is read: a reply that adds anything to the option it picks, such as a second line, answers in the person's own words (S-055-8). A relay is read by [its grammar](#the-relay-marker) instead (D-93). When several trusted replies follow the question, the newest one is read: a bare number after a reply with words takes the option, and a reply with words after a bare number holds the item again (S-055-5).

**Never ask again what is answered (D-182, #2737).** Before asking, read the item's thread: when a question on the same zone already has an answer that takes its recommended option, with no other question after it, and it names every ask yours would name on its `Asked for:` lines (or, yours naming none, it was asked at the same head), don't post a new one. On an issue a question naming no ask is always new. Run `pr_gate.py` again instead: it reads that answer for your repeat too, and on a pull request it lifts the asks while the answer covers the head (the same head, its same change, or main's change since, D-108, D-140). Ask only when the gate still names the question open after that, such as a head the answer doesn't cover; `shipmill decision ask` refuses a repeat with `ASKED_BEFORE`, naming the earlier question's URL. It refuses `OPEN_QUESTION` while the item's newest question still waits for a person, a push since included, since another one would email them again. Leave the item until the reply. When the question has to change, or the pull request's head moved and the answer must cover the new one, take the open question back, then ask again: the refusal names that question's id and URL, says whether the head moved, and prints the comment to post ([Taking a question back](#taking-a-question-back)). The same question given twice posts once and answers `already`. Name each ask the gate printed with `--asked-for "<the needs-decision line, without its leading spaces and label>"`, one per ask, which writes its `Asked for:` line, so a later reader can tell the same ask from another.

1. Ask on the issue or pull request the decision belongs to with `shipmill decision ask <n> --to <login> --question "<the question>" --option "<option>: <why>" --option "<option>: <what it costs>" --zone <id>` (spec 150), adding `--recommended <k>` when the recommendation isn't the first option, `--asked-for` per ask, and `--details-file <file>` for more text after the options. For a decision with no item, `--new "<title>"` (with `--label <label>` for each other label) files an issue whose body is the question. It refuses every rule it breaks in one call before any write, each with its stable `code` under `--json` (`UNKNOWN_ZONE`, `ASKED_BEFORE`, `OPEN_QUESTION`, `CHECKS_PENDING`, `CHECKS_FAILED`, `MENTION`, `RECORD_MARKER`, `TOO_LONG`, `LEAK`, `BAD_ARGUMENTS`); a label edit that fails after the question posted refuses `FAILED` with `written`, the question's URL in a list: run the same command again, which adds the label and posts nothing twice. The recommended option is listed first, so a text that names an option by its number (`option 2`) is refused when the order changes: name the option by its words, or give the recommended one first. `shipmill gh` refuses a question written by hand with `QUESTION_BY_OPERATION`. The comment it writes:

   ```markdown
   Asks @<login> to decide in zone <id> at <sha>.
   <!-- shipmill:needs-decision zone=<id> to=<login> head=<sha> -->
   @<login> Decision needed: <the question, one sentence>
   CI on <sha7>: <N checks green, N skipped>

   1. <option> (recommended): <why>
   2. <option>: <what it costs>

   Reply here with a number or your own answer; shipmill takes this up on the tick after your reply.
   ```

   The `CI on` line and the marker's `head` are a pull request's only; a question on an issue leaves both out. The options are numbered by the command, so a numbered line in `--details-file` or an `--asked-for` is refused. This mention stays bare: the question waits on that person, so GitHub's notification is how they hear of it. The needs-decision pair opens the comment, with or without an App, and `shipmill gh` ends it with the agent marker: they are how `triage_state.py` and `watch_state.py` tell the question from the reply when the session posts as the maintainer. `<login>` is the person the gate's prompt names (the host's `gh` login). Put the recommendation first, and say in each option what it means for users and what it costs, in words a user of the tool knows. Name `D-n` entries and `S-NNN-k` criteria when the question is a departure from one. With `[agents]` in the config, the marker names the question's zone ([The needs-decision marker](#the-needs-decision-marker)); without `[agents]` there are no zones, and it names none
2. `decision ask` adds the `needs-decision` label to the item after the comment. From now on the scripts read the item as waiting, not as work, so the gate doesn't start a session for it again
3. **Interactive (`Gate session:`) only:** ask the same question, with the same options in the same order, with AskUserQuestion. An answer in the session: follow [Answered in the session](#answered-in-the-session). No answer: the item already waits on GitHub, and the gate's `max_wait_minutes` stops the waiting session (D-15); whoever answers on GitHub later is read as below
4. **Headless:** Leave the item: don't build, push, merge, or comment on it further in this session. Go on with the other items, and report this one under the decisions you left

A triage verdict that waits on a decision says so in its first line ("Waits on your decision below", `triage verdict --waits`) and leaves the **Decision needed** block out: the block is this comment, asked right after the verdict, since a comment can't start with both `Triage:` and the marker.

## Answered in the session

An interactive gate session that gets the answer through AskUserQuestion puts the record on GitHub before it acts, so the item doesn't wait on a question already answered and the thread shows who decided. When the answer holds the item on other items (build them first, land them together), the link comes before the relay: run `shipmill link <owner/repo#item> --blocked-by <owner/repo#M>` for each, which on a pull request posts its `waits-on` comment through `shipmill wait` (S-160-23), and only then relay the answer, since `decision answer` takes the label off and the item would read `to land` in between (#2388):

1. Record the answer on the item with `uvx shipmill==0.456.0 decision answer <n> <option> --by <login>` (or `--own "<words>"`, with an optional `--basis item|round|standing` and `--note`), the release this plugin pins, which does this step and the next in one command (spec 107): it writes the relay below, refuses an option the question doesn't list, and removes the label. A session relays an answer only through a command, `shipmill decision answer`, `goal-plan answer`, `project` or `opportunity`, never by hand: `shipmill gh issue comment` and `shipmill gh pr comment` refuse a body that opens with a relay marker with `RELAY_BY_OPERATION`, naming the command, before they read anything (spec 143). Every relay command prints one JSON object, `decision answer` whenever its output isn't a terminal and the others (`decision note`, `decision veto`, `goal-plan answer`, `project`, `opportunity`) with `--json`: `ok` true with `comment`, `dry_run` and `label_removed` (`decision answer` has them in the object itself, with `already` true when the same answer was on the item before, the others in `result`), or `ok` false with `refusals`, each with its stable `code`, its `rule`, a `message`, the `fix` command, and `next` (`you`, `maintainer`, or `gate`), every rule that failed in one call, plus `written`, the relay's URL, when a step after the relay failed, so the relay isn't posted again (`decision answer` run again finishes the rest and posts no second one); branch on the `code`, not the prose. Posted as the App (`shipmill gh` with `[agents] app_id` set) or as the host's login (`shipmill gh` with `[agents] identity = "host"`), it opens with the relay marker under its visible line, which names who decided, so the thread tells a person's decision from agent text (spec 160 section 2). For `decision answer 7 1 --by amy --basis item` on a question whose comment id is 3141592653:

   ```markdown
   Decision by `@amy` on comment 3141592653: option 1, basis item.
   <!-- shipmill:relay by=amy question=3141592653 option=1 basis=item -->

   Relayed by Claude Code.
   Option 1. <the option's name as listed>
   ```

   The marker is the record, and the readers read it alone ([The relay marker](#the-relay-marker)); the lines under it are prose no reader reads. The login sits in a code span so the record doesn't email the person (D-61). `shipmill gh` ends the relay with the [agent marker](#the-agent-marker), so the relay is no reply: removing the label in the next step is what moves the item. With the label off, the scripts read a relay by the App after the question as the answer still to take up, until a newer triage comment or the item's next state shows it was: `watch_state.py`'s UPGRADE_PENDING and DIRECTION_PENDING say "answered; take up the answer", and `triage_state.py` reads any other issue as DECIDED, its note ending "relayed", where it would read NEW, NEEDS_PR, or TRIAGED
2. Remove the `needs-decision` label: `shipmill gh issue edit <n> --remove-label needs-decision` (or `shipmill gh pr edit`). With `[agents] app_id` set, `shipmill gh pr merge` refuses a pull request that still carries it with exit 2 (S-030-23)
   A move the maintainer makes in the chat that answers no question has its own command (spec 108), the same relay followed by its label or close: `shipmill project add|focus|unfocus|hold|resume <n> --by <login>`, `shipmill project check <head> --title "<what will be true>" --check-file <file>` (the session's own step, no relay), and `shipmill opportunity accept <n> G-<n>|new --by <login>` or `shipmill opportunity decline <n> --by <login> --reason "<why>"`; each prints the URL of what it wrote and no state after it (D-192): read `shipmill items show <n>` when the item's state is needed: the write updated the item cache (spec 158 section 11), so the default read shows the move.
   Any other choice the maintainer makes in the chat on an item with no question (a direction kept, work declined or deferred, a narrowing) is a decision note, never a relay and never a plain comment (spec 144, D-181): `shipmill decision note <n> --by <login> --text "<the choice, one line>" [--until "<when to look again>"]`, run through the pinned `uvx` as `shipmill gh` is. A session records a note only through this command. When the maintainer says in the chat that a self-found issue (one noted `self-found, held until the maintainer accepts it`) may be worked on, the note takes `--accept`, with `--text` only when they narrowed the work: it alone frees the issue, a later note without it holds the issue again, and it is never the session's own judgment (spec 165, D-262); a gate session is refused with `ACCEPT_IN_GATE`. It writes a comment that opens with the `decision-note` marker under its visible line, its `choice` and `until` the `--text` and `--until` as given, then ``Recorded by Claude Code.``, read back first by `triage_state.py`'s reader; for `--text "keep the CLI flags as they are" --until "the 1.0 release"`:

   ```markdown
   Decision note by `@amy`: keep the CLI flags as they are, until the 1.0 release.
   <!-- shipmill:decision-note by=amy choice=keep%20the%20CLI%20flags%20as%20they%20are until=the%201.0%20release -->

   Recorded by Claude Code.
   ```

   It refuses a `--by` that isn't the maintainer, and an item with an open question, which `decision answer` answers. `triage_state.py` and `intake_state.py` give the item's row `decided` (the newest note's `by`, `choice`, `until`, and `at`): before proposing work on or for that item, read it, and don't propose the work it declined or deferred again before its `Until:` condition holds, or, without one, until the maintainer says otherwise. Relay only what the maintainer said.
3. Record the answer with `decisions.py add` when it sets a rule, as the [design gate](design-gate.md) says, and go on

### The relay marker

A relay is its `relay` marker alone (spec 160 section 2, D-93), the same for `pr_gate.py`, the retro's count, triage and intake: the pair that opens the comment, which the command renders from its flags and checks against the question's options, or the plan's Work items, once, at write time. Its keys:

- `by=<login>`: the person who answered
- `question=<id>`: the question comment it answers, by the id at the end of its URL (`#issuecomment-<id>`), when `decision answer` read it. A relay that names another comment than the open question answers it not: `pr_gate.py` and the retro's count skip it, so an earlier answer to that question still counts (#2625). A plan's, project's or opportunity's answer names none
- `option=<k>`: the option taken; `shipmill decision ask` writes the recommended option first, so option 1 is the recommended one and any other is `other` (spec 160 section 4). `own=yes` is the person's own answer, a departure from or a narrowing of an option, which takes none; `own=yes veto=yes` is a veto of a decision taken at `notify`, written by `decision veto` ([Taking up a veto](#taking-up-a-veto), D-103)
- `basis=item|round|standing`: whether the user answered this item, a round of several, or by a standing approval. It is recorded and changes no zone's outcome; a `never` zone stays the maintainer's merge (S-055-11)
- `answer=` and the keys beside it, a plan's, project's or opportunity's answer as the command's verb and flags give it: `answer=accept` with `works=W-1,W-3` (`--only`) or `except=W-2` (`--except`), neither for the whole plan; `answer=decline reason=<r>`; `answer=hold` with one of `until=<date>`, `item=<ref>` or `release=yes`; `answer=edit reason=<r>` for a send-back; `answer=continue`, `answer=hold`, `answer=stop reason=<r>` for a project; `answer=accept goal=G-<n>` or `answer=accept new_goal=yes` for an opportunity. For `goal-plan answer 7 hold --until "#12" --by amy`:

  ```markdown
  Decision by `@amy`: hold until #12 closes.
  <!-- shipmill:relay by=amy answer=hold item=#12 -->

  Relayed by Claude Code.
  ```

- `refused=format|zone`: a relay not counted. No command writes it: it records what an older relay's grammar refused (spec 160 section 6)

A relay whose marker says `refused=<reason>` isn't counted: `pr_gate.py` reads `needs-decision: relay not counted: <reason>`, and `triage_state.py` reads the issue, its label off, RELAY_REFUSED with the note `relay not counted: <reason>`, not DECIDED: an action, so a session asks again (#1302). A relay that names another question, or in the name of someone who is no maintainer, is skipped by every reader and leaves an earlier answer standing; with no other answer, and the label off, the issue reads RELAY_REFUSED too, noted `it names another question` or `it names no maintainer` (S-171-46), and is asked again without `--relay-refused`. `watch_state.py`'s UPGRADE_PENDING and DIRECTION_PENDING say `relay not counted: <reason>; ask again` in place of "answered; take up the answer". A `Decision by` line with no relay marker under it, or a relay pair further down a comment, is prose no reader reads. A person's direct reply has no marker: any line past the option is still their own words (S-055-8).

**A relay not counted is asked again with its reason.** The session that takes it up (RELAY_REFUSED, or the watch's `ask again`) asks again with `shipmill decision ask ... --relay-refused format` (or `zone`), which puts right under the question's needs-decision pair the relay-refused pair naming the reason, and its `Relay not counted` line; once that question is posted the relay is older than it, and the item reads NEEDS_DECISION as any asked item does:

```markdown
Asks @<login> to decide in zone rule-departure.
<!-- shipmill:needs-decision zone=rule-departure to=<login> -->
Relay refused: format.
<!-- shipmill:relay-refused reason=format -->
Relay not counted: format
@<login> Decision needed: <the question, one sentence>
```

For a zone that needs the maintainer's own reply on GitHub, `--relay-refused zone` writes `Relay refused: zone.` over `<!-- shipmill:relay-refused reason=zone -->`, and `Relay not counted: zone <zone> needs your own reply`. Never put the `needs-decision` label back on an item a relay answered without that comment: the maintainer has to see why their answer didn't count.

## A denied tool call is a decision

A headless session runs with an allowlist of tools and can't prompt for more, so Claude Code denies a call outside it.

**One allowlisted command per Bash call.** Claude Code checks each part of a compound command on its own, and one part that isn't on the list denies the whole call, which reads like "Bash was denied". So a headless session runs one command per Bash call: `git -C <dir> ...`, not `cd <dir> && ...`; no variable assignments, no `;` or `&&` chains, and no pipes into tools that aren't on the list (use `gh --jq` and the Read and Grep tools instead). Set a variable by writing its `VAR=value` lines to a file under `tmp/` with the Write tool, then running `uv run --env-file tmp/<name>.env <command>`, whose command is still one the delivery hook allows (D-82); never a `VAR=value uv run` or `env VAR=value` prefix, nor `uv run env`, which the hook refuses, and import the package through the project's install (`uv run pytest`), not `PYTHONPATH=.`. When a denied call chained commands and every command the step needs is on the list, rerun them as separate calls: that isn't routing around the list, since each call passes it on its own.

**No line of a `git commit -m` message starts with `#`.** Claude Code denies a command whose quoted argument has a line starting with `#`, such as a wrapped message whose next line opens with `#651 fixes`, and the denial again reads only "Permission to use Bash has been denied". The delivery hook refuses such a commit first in a gate session (its `commit-message` rule), naming the line. It is not an allowlist gap and no question for the maintainer: rewrap the line so the `#` falls inside it, or write "issue 651" there, and rerun the commit.

A command that isn't on the list is different. Don't retry it in another form or route around it. The same holds for a command the delivery hook refuses or the shell can't find. Treat the failure as a decision for the user: post the comment above on the item you were working on, naming the tool and the command you tried, add the label, and leave the item. A command fails in one of four ways, and the question names which, since each has its own cause and fix (spec 064, spec 087):

- **Denied**: Claude Code refused the call before it ran, because no allow rule matches it (or a deny rule does). The options: widen the gate's allowlist with `--claude-arg=--allowedTools --claude-arg "<tool>"` on `shipmill gate` or `shipmill launchd`, or do that step by hand. The allowlist grows from these comments, in review, instead of from guesses
- **Refused by the hook**: the delivery hook exited 2, and its stderr starts `shipmill hook <rule>:` and ends with an `Instead:` line. The allowlist let the call through, so widening it changes nothing: the question names the rule, and its option is what the hook's Instead line says (for `uv-run`, adding the program to `[hooks] uv_run` in `.github/shipmill.toml` through a pull request), or doing the step by hand; never an allowlist change
- **Not found**: the command ran and exited 127, or the shell said `command not found`. The allowlist and the hook let it through; the program is not on the gate host's PATH. The question says so, names the program, and its option is installing that program into a folder of the PATH the gate runs with (the launchd job's PATH); it never proposes widening the allowlist, which would change nothing
- **Refused by the sandbox**: a sandboxed gate session's command ran, and the sandbox stopped what it reached. A refused host shows a `<sandbox_violations>` block with a `deny network-outbound <host>:<port>` line in the tool result (curl: `CONNECT tunnel failed, response 403`, or `Connection blocked by network allowlist`); a refused path shows only the program's own error, `Operation not permitted` on macOS, `No such file or directory` or `Read-only file system` on Linux, on a path outside the checkout or in the deny list (`~/.ssh`, `~/.aws` and the like). It is none of the three above: Claude Code allowed the call, the hook let it through, and the program was found. The question names the command and the path or host, and its option is an `[agents.sandbox]` entry (`domains`, `read` or `write`) in `.github/shipmill.toml`, in a pull request the maintainer approves; it never proposes `--claude-arg`, which can't widen the sandbox, and the session never retries the step through another program

## The agent marker

`shipmill gh` ends every body it writes with the line `<!-- shipmill:agent -->` under its visible line `Written by shipmill.` (spec 160), after a blank line, as the App and as the host's login alike (spec 050, D-62). A session never writes the marker itself and never removes it: it posts through `shipmill gh`, and an edit keeps the marker the record has. Where the App is set, a comment is an agent's when the App wrote it, so a person's veto that quotes the marker counts (S-160-6, S-171-47). Otherwise a comment carrying the marker is an agent's, whoever its author, so it is never a reply and never a veto. A comment whose author GitHub gives as null (a deleted account) is neither a reply nor a veto either, since its origin can't be read.

## While it waits

The scripts read a labelled item as waiting, not as work: `triage_state.py` reports it as NEEDS_DECISION (no action, so it doesn't make the script exit 1), and `watch_state.py` leaves it out of ISSUES and PRS_OPEN and lists it as `#N` in its NEEDS_DECISION row, which starts no session. It waits until a reply comes:

| | The question | A reply |
|---|---|---|
| With `--bot-login` (the gate's App, spec 004) | The newest comment by that login carrying the needs-decision marker | A newer comment by an OWNER, MEMBER, or COLLABORATOR other than that login, without the marker and without the [agent marker](#the-agent-marker) |
| Without it | The newest comment carrying the needs-decision marker and the agent marker, by an OWNER, MEMBER, or COLLABORATOR | A newer comment by an OWNER, MEMBER, or COLLABORATOR without the marker and without the [agent marker](#the-agent-marker) |

A marker comment from any other author never counts, so an outsider can't re-park an answered item, and with `--bot-login` the bot's comment without the marker (a triage comment) is no question. With `--bot-login`, when an OWNER, MEMBER, or COLLABORATOR posts a marker comment after the bot's, the person asked after the bot did, and the item reads as labelled with no question. A comment from any other author association never counts as a reply, so an outsider can't wake an item. A labelled item with no question waits until a person takes the label off: someone parked it on purpose.

## Taking up an answered item

Once a trusted person replies, `triage_state.py` reads an issue as DECIDED, an action read before any other state, so `watch_state.py` lists it in ISSUES and the gate starts a session on the next tick, whatever the reply links. A pull request reads as open work again (PRS_OPEN). Once the label is off, the item reads its usual state (NEW, NEEDS_PR, UNBLOCKED, and so on), save one answered by a relay (see [Answered in the session](#answered-in-the-session)), which reads DECIDED until a triage comment after the relay takes it up. The session that takes it up:

1. Reads the reply. A reply that answers none of the options, or asks something back, is a new question: ask again with this protocol
2. Removes the `needs-decision` label before it acts on the answer: `shipmill gh issue edit <n> --remove-label needs-decision` (or `shipmill gh pr edit`). An answer that holds the item on other items has step 4's link written first, so the item never reads `to land` between the two (#2388)
3. Records the answer with `decisions.py add` when it sets a rule, as the [design gate](design-gate.md) says, and goes on
4. When the reply says the item waits on an issue, links the two with `chains.py link <owner/repo#item> --blocked-by <owner/repo#M>` ([chains.md](chains.md)), or `shipmill link`, before it removes the label and before it posts the "On hold" line, so the relation (or, where the forge refuses it, shipmill's record of the wait, S-160-23) carries the hold and the line gives its reason to people, holding nothing itself ([comments.md](comments.md), Hold). On a pull request the link is its `waits-on` comment alone (S-160-23), and in a component a wait on an issue of another repo of the product goes through a local stand-in, since `chains.py link` refuses it (S-038-11), while one outside the product is linked as it is (D-241)
5. When the answer holds the item until the maintainer says so (a wait on a condition only they can judge, such as "until I say the week has passed"), takes it up by filing a `role:maintainer` step assigned to the maintainer's users (as `shipmill roles` resolves the maintainer role), whose steps and `## Check` state the condition (its body opening with the `item check=yes` pair, [read-once.md](read-once.md), The item pair), and holds the item on it with `shipmill link <owner/repo#item> --blocked-by <owner/repo#step>` before it posts the "On hold" line, so the item reads BLOCKED and the step's hand-off keeps it in front of the maintainer: never a build, and never a bare `postponed` label with nothing that wakes it (#2065). A "not now" or a "not yet" with no condition to wait for stays a postpone (below)

On a pull request, an answer that keeps the merge for the maintainer ("hold it: I merge it by hand") is taken up as `never` is: besides removing `needs-decision`, the session labels it `role:maintainer` and assigns the maintainer, so `watch_state.py` lists it in PRS_PARKED as `WITH_PERSON #N (@login)`, not in PRS_OPEN, and it starts no session.

On a spec PR, a trusted answer that takes every recommendation unchanged is the spec's approval: the session lands the spec PR through github-pr-triage once it is mergeable and green, rather than leaving the merge to the maintainer, who may still merge it by hand; an answer that changes a recommendation revises the spec and asks again, and a spec PR that edits `docs/product.md` stays the maintainer's to merge (D-49, D-34, [spec-gate.md](spec-gate.md#approved-by-an-answer)).

On an issue labelled `rule-proposal` (spec 077), the weekly retro's proposed rule, take the answer up as [rule-proposal.md](../../github-ship-watch/references/rule-proposal.md#taking-up-the-answer) says. An accept removes `needs-decision`, adds `role:maintainer`, and assigns the maintainer's users (as `shipmill roles` resolves the maintainer role), so the issue reads as a person's item, and posts no **implement** verdict: no implementer is dispatched, and shipmill writes none of the rule or its check. A decline comments the reason as given and closes the issue as not planned, with the `rule-proposal` label kept, so `script retro findings` lists it as `declined` and the rule is never proposed again.

## What `shipmill gh` refuses

With `[agents] app_id` set, `shipmill gh issue edit` and `shipmill gh pr edit` read the item's comments before the `needs-decision` label moves, by `triage_state.py`'s own question, reply and relay readers, and refuse with exit 2, gh never running, naming what is missing and the comment that would satisfy it (#1312). The flag counts alone or in a comma list (`--add-label bug,needs-decision`); every other edit reads nothing:

- **`--add-label needs-decision`** is refused while the item carries no question (a comment carrying the needs-decision marker that `shipmill decision ask` writes, by the App or an OWNER, MEMBER, or COLLABORATOR), and while anything answers or touches its newest question: a reply by an OWNER, MEMBER, or COLLABORATOR without the agent marker, a relay by the App, counted or not, or a withdrawn marker by the App or a trusted author (#1331). Post a new question first ([Asking](#asking)), then add the label; after a relay that isn't counted, that question is the re-ask carrying its `relay-refused` pair ([The relay marker](#the-relay-marker))
- **`--remove-label needs-decision`** is refused unless, after the newest question, there is a reply by an OWNER, MEMBER, or COLLABORATOR without the agent marker, a relay by the App that [the relay marker](#the-relay-marker) counts, or a comment by the App or a trusted author that opens with the withdrawn pair (Taking a question back, below). A relay its marker refuses is named with its reason (`relay not counted: format`). An item labelled with no question at all is one a person parked: only a person takes that label off, by hand

In every mode, App or host, a body written by hand with `shipmill gh issue comment`, `pr comment`, `issue|pr close --comment`, `issue create`, `pr review`, or `gh api` on an item's comments (and, for a relay, a wait, or a decided marker, an edit that writes one), is refused with exit 2 before any token or read, gh never running, when it is a record an operation writes (spec 143, spec 150); the refusal names the command:

- **A relay** (`RELAY_BY_OPERATION`): a body that opens with a relay marker, a veto relay too. A relay is written by its command, `shipmill decision answer`, `decision note`, `decision veto`, `goal-plan answer`, `project`, or `opportunity`
- **A question** (`QUESTION_BY_OPERATION`): a body carrying the needs-decision marker, a proposed plan's too. Ask with `shipmill decision ask`, or `shipmill triage verdict <n> plan` for a proposed plan. Any edit by hand of a comment that is a question is refused the same way, since an answer picks from the options as they were asked (#3310)
- **A decided comment** (`DECIDED_BY_OPERATION`): a body carrying a decided marker, or an edit that writes one. Write it with `shipmill decision decide`
- **An allowing verdict** (`VERDICT_BY_OPERATION`): an allowing line that starts `Triage: **implement**`. Write it with `shipmill triage verdict <n> implement` ([comments.md](comments.md#implement))

The records the commands compose go through their own route; a status comment and the other triage verdicts read nothing

### Taking a question back

When the question no longer needs an answer (the work it asked about was dropped, or another item decided it), or is asked anew after a push, post through `shipmill gh` a comment that opens with the withdrawn pair, the visible line and the marker, and whose next line says why. Then remove the label, or, asking anew, leave it on and run `shipmill decision ask` at once. No command writes the comment, so copy the pair as it stands:

```markdown
Question withdrawn.
<!-- shipmill:withdrawn -->
No longer needed: <why, naming the item or the decision that settled it>
```

A withdrawn question is gone for every reader (D-182): the merge gate, `items show`, and `shipmill decision answer` read the question before it as the open one, and the replies between the withdrawn question and its marker go with it.

**"Not now" is a postpone, not a label.** A maintainer who answers that the item should wait, with no date, no item it waits on, and no condition the maintainer calls (that one is a maintainer step, step 5 of [Taking up an answered item](#taking-up-an-answered-item)), decided a postpone: take the label off after the reply, label the issue `postponed`, and post a postponed verdict, its pair from `shipmill marker render verdict word=postponed` ([comments.md](comments.md), [triage-rubric.md](triage-rubric.md)). The gate never clears `postponed` by itself: the issue comes back only as REVISIT, after a stable release (spec 061), so there is no separate hold label to learn.
