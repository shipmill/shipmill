# Issue comments

Write each body to a file and post it with `shipmill gh issue comment <n> --body-file <file>`. Keep the files in the repo's `tmp/` folder. Three records are written by their own commands, never by hand (spec 150): an implement verdict or a proposed plan with `shipmill triage verdict` ([Implement](#implement)), a needs-decision question with `shipmill decision ask`, and a decided comment with `shipmill decision decide` ([needs-decision.md](needs-decision.md)); `shipmill gh` refuses each written by hand, naming the command. Open every other verdict with the pair `shipmill marker render verdict word=<word> [serves=G-n,G-m] [hits=N-n] [grouped=#N] [revisit=<path>,<path>] [kept=<condition>]` prints, its visible line and its marker line, then the `Triage:` line and the prose for people (the word one of opportunity, feature, clarify, needs-decision, plan, postponed, wont-fix, duplicate, upstream). The readers read the pair alone (spec 160): a goal, path or condition left out of it counts for nothing, and `shipmill gh` refuses a pair written by hand that doesn't parse (`MARKER_MALFORMED`). Each template below shows it as `{pair: <keys>}`, the two lines to put there being what the command prints for those keys. Follow the user's writing rules: no trailing periods on list items, and em dashes only rarely.

**The goal, in the verdict.** When the repo has `docs/product.md`, a verdict on new behaviour names the goal it serves in its pair, `serves=G-n` (several as `serves=G-2,G-3`), and in its prose right after the bolded verdict, `Serves: G-n.`, from the direction's Goals; a non-goal it hits gets the Won't fix (non-goal) template, and a feature that serves no goal the Postpone (no goal) template; a user's request that serves no goal keeps the Opportunity template with `Serves no goal.` in its slot ([triage-rubric.md](triage-rubric.md), The direction). A bug fix or a contract tweak serves the quality bar and names no goal, and a repo without `docs/product.md` leaves the `{ Serves: G-n.}` slots out.

**Who decides a verdict.** In a repo whose config has `[agents]`, won't fix, duplicate, postpone, and close as done are the `triage-verdict` zone, and its level says whether the verdict also gets a decided comment and the `decided` label (`notify`, the default) or waits on a question (`ask`), as [Who decides](needs-decision.md#who-decides) says.

**A login in a code span** (D-61). A bare `@login` is an email to that person, so a template here leads with one only in a needs-decision question, a person's hand-off, and a decided comment. Every other comment names the login in a code span, `` `@{login}` ``, as the templates below do, and so does a verdict that names whose answer it follows (``Triage: implement, on `@{login}`'s answer``). An older comment with the bare form reads the same to every reader.

## Status comment

Once a question mentions the maintainer on an item, GitHub emails them every later comment there; an edit emails nobody (spec 090). So a session keeps one status comment per issue or pull request and writes its progress by editing it: `shipmill progress <n> --body-file <file>` (spec 147), on an issue and a pull request alike, run through `uvx` at the release the plugin pins, as the `wait` command under Hold shows. The first call creates it and every later one edits it; shipmill gh opens it with the `status` pair (`Status.` and `<!-- shipmill:status -->`, spec 160), `Updated <YYYY-MM-DD HH:MM> UTC` under it, then your text, which says where the item stands now (each write replaces the whole text; GitHub's edit history keeps the earlier ones). Write a login in it in a code span: `shipmill progress` refuses a bare `@login` with `MENTION`. No reader reads the status comment, so a line in it holds, answers, or decides nothing.

These stay new comments, since they reach someone or a reader dates them by their place in the thread:

- A `Triage:` verdict with its "On hold: ..." line, which gives a hold's reason to people (the relation or the `waits-on` pair holds), and a hold line on a pull request
- A needs-decision question, a decided comment, a relayed decision (its relay marker), and a veto's take-up
- A hand-off, a still-waits, check-waiting, check-failed, or verified comment, and a close-confirmed comment
- The final result: the item is done (a fix merged, a check holds, a parent or report closes as done), closed (as not planned, won't fix, duplicate, or stale), or a pull request is refused

Everything else is progress and goes in the status comment, never in a new comment: "The fix is in #{PR}" below, the Follow-ups' replaced pull request and plan changed after review, and a session's steps on a pull request it reviews or lands (rebased, fixes committed, CI pending). A person's draft gets no status comment, as it gets no review (D-67).

## Implement

```markdown
Triage: **implement**{, for the next release candidate | after rcN}.{ Serves: G-n.}{ Waits on your decision below.}

{Only while a design question is open (design-gate.md, step 3), and only in a session the user started by hand; the block goes first, before the plan. A gate session posts the block as its own needs-decision comment instead, right after this one:}
**Decision needed:** {the question in one sentence, in words a user of the tool knows}

1. {option} (recommended): {what it means for users}
2. {option}: {what it means for users, what it costs}

Reply here with a number or your own answer{, or in the gate session}; nothing is built until you do.

The plan:

- {change 1}
- {change 2}
- Files: `{path}`, `{glob}`, `{folder/}`

{Only for a contract change (design-gate.md):}
**Design.** {The contract change exactly: flag, field and type, default.} {Why this over the alternative.} {Compatibility: who breaks, and the migration.} {Relies on D-n.} {How it's tested.}

{What is deliberately left out, and where it went (a postponed issue, 1.1).} I'll link the PR here.
```

**Post it with `shipmill triage verdict`** (spec 150), never with `shipmill gh issue comment`, which refuses it with `VERDICT_BY_OPERATION`: write the plan, from `The plan:` through the design and what is left out, to a file in `tmp/` without its `Files:` line, and run `shipmill triage verdict <n> implement --plan-file <file> --files <path> <glob> <folder/>`, adding `--serves G-n` per goal, `--waits` for "Waits on your decision below", and `--when "for the next release candidate"` or `--when "after rcN"`. It writes the first line, the plan, and the `- Files:` line from `--files`, and refuses before any write a plan file holding a `Files:` line or a marker line (`RECORD_MARKER`), a path `pr_gate.py` can't read (`FILES_UNREADABLE`), and a `--serves` naming no goal of the direction. The decision block of a session the user started by hand goes in the plan file, before `The plan:`.

**The allowed files** (spec 085). The plan's `- Files:` line names every file the work may touch, each in backticks, relative to the repo's root: a path, a glob in spec 061's grammar (`**` any run of characters, `/` included; `*` any run without `/`; `?` one character other than `/`), or a folder ending in `/` for everything under it (without the slash it is one file's path and allows nothing in the folder). A spec's build issue lists its spec file, `docs/specs/NNN-<slug>.md`, since the build issue that ends the spec fills in its Issues and Verification; on its `Files:` line it also lists the paths the spec names, and the file that defines the command-line entry point a criterion runs through, such as `src/<package>/cli.py` (spec 122). The gate also allows a build the paths its approved spec names in code spans in Behaviour or Acceptance criteria, and a test file whose change adds a test named for one of its criteria, when the issue's body names the spec (D-139). The changelog fragment needn't be listed. `pr_gate.py` holds an agent's pull request that changes a file outside this line, NEEDS_DECISION, until the maintainer accepts the wider change; it reads only a verdict written before the pull request opened, so list what the work needs now rather than widening it later. `triage verdict` refuses, with exit 2 before any write, an empty, absolute, or `..` path (D-177) and a folder of the default branch named without its slash (S-171-14), and re-reads the composed verdict with `pr_gate.py`'s own reader. A verdict with no `Files:` line declares no allowance, and the gate checks none.

Write the decision block for the person who owes the answer, not for the implementer: no file, function, or permission names in the question or the options unless the answer turns on them, and then say what each one means. Name the effect instead ("repos without ship-watch stay stuck until someone notices"). Keep the options to the ones you'd accept, two or three, the recommended one first. The same block, under the same heading, asks a PR's "decisions for you" on the pull request (design-gate.md, step 3).

In a gate session (its prompt carries the gate's `Gate session:` or `Headless:` paragraph), the block never sits in the verdict: the verdict keeps "Waits on your decision below" and the question follows as its own comment, asked with `shipmill decision ask` as the [needs-decision protocol](needs-decision.md) says, which writes the marker as its first line and adds the `needs-decision` label to the issue (D-21). Without the marker and the label, the scripts read the issue as work and the gate keeps starting sessions for it.

An answer the user gives in the session (to this block, to a PR's "decisions for you", or to a needs-decision question) goes on the item before you act on it, recorded by its command, never posted by hand with `shipmill gh issue comment` or `shipmill gh pr comment`: `shipmill decision answer` for an open needs-decision question, `shipmill decision note` for a choice on an item with no question, and `shipmill decision veto` for a veto of a decision taken at `notify` (spec 143; [Answered in the session](needs-decision.md#answered-in-the-session)). `shipmill gh` refuses a relay posted by hand with `RELAY_BY_OPERATION`, naming the command (S-143-8). Posted as the App (`shipmill gh` with `[agents] app_id` set), it opens with its relay marker under its visible line, which names the person who answered, so the thread tells the person's decision from agent text (spec 160 section 2; [The relay marker](needs-decision.md#the-relay-marker)). The login sits in a code span so the record doesn't email the person (D-61). For `shipmill decision answer 7 2 --by amy` on a question whose comment id is 3141592653:

```markdown
Decision by `@amy` on comment 3141592653: option 2.
<!-- shipmill:relay by=amy question=3141592653 option=2 -->

Relayed by Claude Code.
Option 2. {the option's name as listed}
```

Once the PR is up, in the issue's [status comment](#status-comment), `shipmill progress <n> --body-file <file>`:

```markdown
The fix is in #{PR}: {what it does, in one or two sentences}. {Any trade-off or behaviour change, e.g. "a real permission error takes up to 2 s to surface on Windows".} {The answer to the issue's open question, if it had one.} This issue closes when #{PR} merges.
```

## Opportunity

A request for a new capability that no accepted opportunity covers goes to product intake (triage-rubric.md, A new capability). The verdict is the marker intake uses itself, so `triage_state.py` reads the issue TRIAGED and `intake_state.py` reads it NEW_FEEDBACK until an opportunity's Evidence section lists it. Don't use the word "implement" in this comment, and don't put an issue number right after a hold phrase ("waits on #40"): `triage_state.py` would read NEEDS_PR or BLOCKED. Its `Serves: G-n` names only an open goal of kind goal (`kind` `goal` and `state` null in `shipmill product show --json`), the one the opportunity's accept can name; with none, leave it out.

```markdown
{pair: word=opportunity[ serves=G-n]}
Triage: **opportunity**.{ Serves: G-n.} {What the request asks for, in one sentence}: a new capability, not a bug fix or a contract tweak. It goes to product intake, which groups it with the requests for the same outcome into one opportunity issue{, likely #{open opportunity}}; the maintainer accepts or declines that opportunity, and an accepted one gets a spec before anything is built. Follow this issue for the link to the opportunity.
```

### Kept open until

When the maintainer answers an opportunity issue (labelled `opportunity`) "keep it open until {condition}", neither accepting nor declining it, record the answer in a new triage comment on it, the condition in its pair's `kept` (#2266):

```markdown
{pair: word=opportunity[ serves=G-n] kept=<condition, in one line>}
Triage: **opportunity**.{ Serves: G-n.} The maintainer keeps it open, neither accepted nor declined, until {condition}{, on `@login`'s answer}. Product intake still groups requests into it; a request grouped in after this comment brings it back to the maintainer's accept or decline.

Kept open until: {condition, in one line}
```

`triage_state.py` notes the condition on its TRIAGED line (`kept open until: {condition}`) while this is the newest triage comment by a trusted author (D-16) and the opportunity's body was not edited after it; `shipmill items show` and `shipmill gate --dry-run --walk` then read it as waiting until the condition, off the maintainer's lists. Product intake's Evidence update for a grouped request (any body edit) brings it back to the maintainer, and a later triage comment without `kept` ends the hold. As in any opportunity verdict, put no hold phrase ("waits on", "blocked by", "on hold") and no issue reference in the comment, or `triage_state.py` would read BLOCKED.

### A grouped request's close

`triage_state.py` reads OPPORTUNITY_CLOSED once the opportunity a request was grouped into closed (#2054). Post the comment, then close the request: as completed for `closed planned` (`shipmill gh issue close <n> --reason completed`), as not planned for `closed declined` (`shipmill gh issue close <n> --reason "not planned"`). The maintainer decided the opportunity (D-10); this comment only tells the filer. Name the opportunity, and no hold phrase.

```markdown
Closing: this request was grouped into #{opportunity}, which the maintainer accepted, and it shipped in {the spec, `docs/specs/{NNN}-{slug}.md`, and the pull requests that built it, #{PR}}{, released in {version}}. {What the request asked for, in one sentence, and how the shipped work covers it.}
```

```markdown
Closing as not planned: this request was grouped into #{opportunity}, which the maintainer declined: "{the decline's reason, quoted from the opportunity}". {Anything the reason leaves open, such as what would bring it back.}
```

## Feature

A feature waits for its spec ([spec-gate.md](spec-gate.md)). Keep "On hold" and the spec PR's `owner/repo#N` in one sentence of one line, so `triage_state.py` reports BLOCKED until the spec merges and UNBLOCKED after. The script reads the verdict from its pair, `word=feature`.

```markdown
{pair: word=feature[ serves=G-n]}
Triage: **feature**.{ Serves: G-n.} {What the new behaviour is, in one or two sentences, and why it isn't a bug fix or a contract tweak.}

The spec is in #{spec PR} (`docs/specs/{NNN}-{slug}.md`), with its acceptance criteria. Merging it is the approval, as is an answer on it that takes every recommendation, after which shipmill merges it once it is green; the build starts once it merges.

On hold: the build waits on {owner/repo}#{spec PR}, the spec PR.
```

The "On hold" line is for people: `triage_state.py` reads no hold from its words (spec 160, S-160-23). This hold's source is the `item spec_for=#N` pair opening the spec pull request's body, which `shipmill spec open` writes: `triage_state.py` holds the triaged issue on that pull request with or without this sentence (GitHub has no blocked-by relation on a pull request), and reads SPEC_REFUSED once it closes unmerged until a triage comment posted after its close decides again. The sentence is for the reader (spec 126).

A request an accepted opportunity covers is built under that opportunity: its spec is the opportunity's, so the request holds on the opportunity issue, which closes when the build does. Add the request to the opportunity's Evidence section too.

```markdown
{pair: word=feature[ serves=G-n]}
Triage: **feature**.{ Serves: G-n.} This asks for the outcome of #{opportunity}, which the maintainer accepted; it's built under that issue{, whose spec is in #{spec PR}}, and this one closes with it.

On hold: built under {owner/repo}#{opportunity}, the accepted opportunity.
```

The "On hold" line is for people here too. Before posting it, hold the request on the opportunity with `chains.py link <owner/repo#request> --blocked-by <owner/repo#opportunity>` ([chains.md](chains.md)): it writes the blocked-by relation (or, where the forge refuses it, its own record of the wait, S-160-23), so GitHub's dependency view and tools outside the gate see the hold too, and the sentence stays as its reason.

In a gate session, the spec PR asks for its approval with `shipmill decision ask <PR> --zone <zone> ...` ([needs-decision protocol](needs-decision.md)), on the spec PR itself, with these options (D-49), the command writing the `CI on` line and the marker's `head` from the head it reads. Option 1 never asks the maintainer to merge by hand: a trusted answer taking it is the approval, and github-pr-triage lands the spec PR once it is green ([spec-gate.md](spec-gate.md), Approved by an answer). A spec PR that edits `docs/product.md` says instead that the maintainer merges it, since only they change the direction (D-34). The `CI on {sha7}` line shows the PR's head when asked, and the needs-decision marker's `head` key names that head's full SHA: the answer approves that exact head, and a question without it is asked again (S-055-5). The marker's `zone` names the zone `zone classify` places the spec PR in, `accepted-spec` or `scope`.

```markdown
Asks @{login} to decide in zone {zone} at {sha}.
<!-- shipmill:needs-decision zone={zone} to={login} head={sha} -->
@{login} Decision needed: does spec {NNN}, {what it specifies} (#{feature issue}), set the behaviour the way you want, with the choices under "Decisions for you" in this PR's body?
CI on {sha7}: {N checks green}

1. Take every recommendation (recommended): your answer is the approval; shipmill rebases this PR if it needs it and merges it once it is mergeable and green, then files its build issues under #{feature issue}. You may still merge it by hand
2. Change some of them: reply with the numbers and what you want instead; the spec is revised in this PR and you're asked again, and nothing merges until then

Reply here with a number or your own answer; shipmill takes this up on the tick after your reply.
```

A spec PR in `accepted-spec` at `notify`, in no stricter zone and with no item under "Decisions for you" in a stricter one, asks nothing: the session takes every recommendation and writes the [decided comment](needs-decision.md#a-decided-comment) on the spec PR instead with `shipmill decision decide <PR> --zone accepted-spec ...`, which adds the `decided` label and names the head it read in full in its decided marker's `head` key, above its first sentence, `@{login} Decided without waiting: spec {NNN}, {what it specifies}, is approved for #{feature issue}, which you accepted, taking every recommendation under "Decisions for you".` Its `Why:` names D-88, and its `Not taken:` says the build waits for the window (spec 067, [spec-gate.md](spec-gate.md#approved-at-notify)). github-pr-triage lands it on that comment once it is green; a change to the spec since that isn't format only needs a new one.

Once the spec merges, edit the issue body to link it and split the spec into build issues ([spec-gate.md](spec-gate.md), Split it into build issues). Comment the Implement template on each build issue, naming the spec and the criteria it delivers.

## Postpone

```markdown
{pair: word=postponed[ revisit={path},{path/**}]}
Triage: **postponed to {1.1 | after 1.0}**. {Why not now: the release phase, a new wire contract, or a shared design with #A and #B.}

The plan:

- {design point}
- {design point}

{Answers to the issue's open questions, "unless someone objects".}

Revisit on: `{path}`, `{path/**}`
```

Then add the label: `shipmill gh issue edit <n> --add-label postponed`.

The pair's `revisit` names the paths the decision depends on, separated by commas, relative to the repo's root, and the `Revisit on:` line repeats them for people: `**` matches any run of characters, `/` included, `*` any run without `/`, and `?` one character other than `/` (spec 061). `triage_state.py` then reads REVISIT only when a stable release changed a file one of them matches, and POSTPONED, `waits on <paths>`, otherwise; without `revisit`, REVISIT comes on every stable release. Leave both out when no path decides it. When the issue waits on another issue rather than on files, link the two instead with `chains.py link <owner/repo#held> --blocked-by <owner/repo#N>` ([chains.md](chains.md)), which writes the blocked-by relation (or, where the forge refuses it, its own record of the wait, S-160-23); when it waits on a pull request, which takes no blocked-by relation, record the wait with `shipmill wait <n> --on <owner/repo#N> --why "<what it waits for>"`, whose `waits-on` comment holds it (a `Depends on` line holds nothing). Either way it reads BLOCKED until that one closes and UNBLOCKED then, so the line adds nothing. Revisiting a postponed issue whose verdict has no `revisit`, give it one when you postpone it again.

### Postpone (no goal)

A feature, new behaviour the maintainer already wants, that serves no goal of `docs/product.md`; a user's request that serves none goes to product intake instead (Opportunity). Add the `postponed` label as above. Don't use the word "implement" in this comment, and name no issue right after a hold phrase: `triage_state.py` would read NEEDS_PR or BLOCKED.

```markdown
{pair: word=postponed revisit=docs/product.md,docs/product/**}
Triage: **postponed**: it serves no goal of the direction. {What it asks for, in one sentence}: new behaviour, and none of the goals in `docs/product.md` ({G-n: its words, for the nearest one}) covers it.

It would need a goal such as "{the outcome it would serve}". The maintainer adds that goal to the direction, and this is decided again, or lets it wait.

Revisit on: `docs/product.md`, `docs/product/**`
```

A goal added to the direction is what it waits on, so `revisit` names the direction's files: it reads REVISIT once a stable release changed one of them.

## Won't fix (non-goal)

New behaviour that hits a non-goal of `docs/product.md`. Close the issue as not planned (`shipmill gh issue close <n> --reason "not planned"`) after posting.

```markdown
{pair: word=wont-fix hits={N-n}}
Triage: **won't fix**: it hits {N-n}, "{the non-goal's words}". {Why the request falls under it, in one or two sentences.}

The direction is the maintainer's to change; if it changes, this can be reopened.
```

In a component (`[product] home`), a request that hits a non-goal of the product, one `shipmill product show --text` prints under `## Product non-goals (<owner/home>)`, is **won't fix** too, citing it as `<owner/home> N-n` (spec 071): `Triage: **won't fix**: it hits <owner/home> N-n, "{the non-goal's words}".` Its pair leaves `hits` out, which names the repo's own non-goals alone. The direction it names is the home's, the maintainer's to change. While `shipmill product show` exits 2 on the home's direction, post no verdict on new behaviour (triage-rubric.md, The direction).

## The direction recheck

An id the direction no longer lists (spec 111). On an issue, triage decides again with no question: REVISIT with a direction note gets a new verdict comment, and DECLINE_RECHECK is reopened and triaged again (SKILL.md, step 7). On an opportunity the call is the maintainer's (D-10), so product intake asks this question once, with `shipmill decision ask <n> --zone scope --recheck <id> ...` ([needs-decision protocol](needs-decision.md)), which adds the `needs-decision` label and writes the zone and the id it rechecks in the needs-decision marker: on an accepted opportunity that reads GOAL_GONE, and on a declined one that reads DECLINE_RECHECK. `{sha7}` is the commit on the default branch that removed or dropped the id (`git log -- docs/product.md docs/product/`). The marker's `recheck` key is how `intake_state.py` reads the question, from the `--bot-login` only, and reads the opportunity's own state again once it is posted. For a goal:

```markdown
Asks @{login} to decide in zone scope, rechecking {G-n}.
<!-- shipmill:needs-decision zone=scope to={login} recheck={G-n} -->
@{login} Decision needed: you accepted this opportunity for {G-n}, which the direction {no longer lists | records as dropped} since {sha7}; does it stay, under a goal the direction lists?

1. Keep it under {G-m}, "{the goal's words}" (recommended): {why the outcome reaches that goal}; reply `accept {G-m}` and shipmill rewrites its `Serves:` line to {G-m}
2. Decline it: close it yourself as not planned with the reason, and its requests are never proposed again

Reply here with a number or your own answer; shipmill takes this up on the tick after your reply.
```

When no listed goal fits, the option to decline it comes first with the `(recommended)` mark, and the other reads `Keep it under a goal you add to the direction`. For a non-goal:

```markdown
Asks @{login} to decide in zone scope, rechecking {N-n}.
<!-- shipmill:needs-decision zone=scope to={login} recheck={N-n} -->
@{login} Decision needed: this opportunity was declined on {N-n}, "{the non-goal's words}", which the direction no longer lists since {sha7}; should it be proposed again?

1. Reopen it (recommended): reopen this issue yourself, and it waits for your accept or decline with its {N} requests as evidence
2. Keep it declined: nothing changes, and its requests are never proposed again

Reply here with a number or your own answer; shipmill takes this up on the tick after your reply. Only you reopen it: shipmill never does (D-10).
```

Recommend keeping it declined first when the recorded reason gave more than the non-goal. Taking up `accept {G-m}`, rewrite the body's `Serves:` line to name {G-m}: `intake_state.py` reads an accept naming a goal only on an opportunity labelled accepted from 2026-11-27 on (spec 106), and the line is what it reads on every other one. Product intake's copy of both is in its [opportunity.md](../../product-intake/references/opportunity.md), The direction recheck, word for word.

## Clarify

```markdown
{pair: word=needs-decision}
Triage: **needs a decision**. {What conflicts, with exact values and the requirement or doc IDs.}

Options:

1. {option}: {consequence}
2. {option}: {consequence}

I'd go with {n} because {reason}.{ The other repo's part is reported in #{R}, an upstream report in this repo.}
```

What only another repo can settle (a spec the project implements, a module another repo owns) goes in an upstream report in this repo, below, never in an issue filed in the other repo.

## Upstream report

A fault traced to a module another repo owns is reported in this repo, never in the other one (spec 038, D-47): an issue labelled `upstream`, filed with `issue create --label upstream --body-file <file>` through `shipmill gh` (as the App with `[agents] app_id` set). Its body:

```markdown
{What fails, in one sentence}. It holds #{N}.

## Reproduce

{How to reproduce it: the steps or the command, and what came back}

## Touches

{The object it touches: an endpoint, a table, an index, a package and its version}

## Suspected code

{The place in the module's source, as owner/repo path:line, when you traced the cause there; a guess you couldn't trace starts with `Guess:`, such as "Guess: the index the nightly job rebuilds"}

## Check

{Optional, for a fault that shows in production: a command or a URL, and what it must return once the fix is in, such as the Reproduce above no longer reproducing in production}
```

The `## Check` section is optional: add it when the fault shows in production, and leave it out otherwise (spec 042). With it, the body opens with the `item check=yes` pair `shipmill marker render item check=yes` prints, above its first line ([read-once.md](read-once.md), The item pair). With it, the coordinator closes the report only once the check holds there ([upstream.md](upstream.md)); a check only reads, never writes to production. A check that runs `triage_state.py`, `intake_state.py`, `watch_state.py` or `upstream_state.py` writes `--bot-login '<slug>[bot]'` in its command when the repo sets `[agents] app_id`, the login the session's prompt names or `shipmill gate --dry-run` prints (`would launch as <slug>[bot]`), quoted since zsh globs the brackets.

A stand-in for a dependency on another repo's work has the same label: an issue in the waiting repo saying what work it needs, with a `Stands in for owner/repo#N` line when the other repo's issue already exists ([triage-rubric.md](triage-rubric.md), Links between issues).

Hold the waiting issue on it with `shipmill link <owner/repo#N> --blocked-by <owner/repo#R>` (the script's `chains.py link` is the same operation), both in this repo: the relation is the hold. A line on the waiting issue saying why is for the reader:

```markdown
{owner/repo}#{R} is the upstream report of {what fails}.
```

Then the report's triage comment, the first variant when the config sets `[product] home`, the second without:

```markdown
{pair: word=upstream}
Triage: **upstream**. Routed by {owner/home}, the product's coordinator: it files the work in the repos that own it and closes this with what changed.
```

```markdown
{pair: word=upstream}
Triage: **upstream**. No coordinator routes it: it waits for `@{maintainer}`, who reports it to the owning repo and closes this with what changed.
```

When the fault's issue is in a repo outside the product (the maintainer's answer names it, or it is public and says the same), the report waits on it: `shipmill wait <R> --on <owner/repo#N> --why "<the fix>"`, run by the report's own session or, with `-R <the report's repo>`, by the coordinator (D-241). It links the two and posts the hold, whose pair `upstream_state.py` counts as the report's child, so the report reads ROUTED until that issue closes. A question that asks the maintainer for that issue offers it as the first option: "reply with its link; the report's own session or the coordinator then records the wait".

The coordinator's close, once every child closed ([upstream.md](upstream.md)), written with the product token; then it closes the report as completed, or as not planned when a child closed as not planned:

```markdown
Every issue this was routed to is closed:

- {owner/repo#C}: {completed | not planned}, {by owner/repo#PR | with no pull request}
- {owner/repo#D}: {completed | not planned}, {by owner/repo#PR | with no pull request}

{What changed, in one or two sentences, for the agent that waits on this.}{ Closing as not planned: {owner/repo#D} won't be done, so the issue waiting on this is decided again.}
{For a report with a ## Check:} Checked: `{the check}` returned {what came back}, as the ## Check asks.
```

A report with a `## Check` reads VERIFY_DUE in place of CLOSE_DUE `completed`: the summary above carries its last line, and the close as completed comes once the check holds. When it fails, the coordinator posts the check-failed comment on the report ([A parent's check](#a-parents-check), the same marker and body) and files the fix in the owning repo as the report's child; when the change hasn't reached production yet, nothing; when it can't run the check, the needs-decision question below on the report.

## Hold (blocked on something outside the repo)

An item is held only by a relation (`shipmill link`, [chains.md](chains.md)) or by the `waits-on` pair `shipmill wait` posts (spec 160, S-160-23), never by prose: `triage_state.py` reads no hold sentence, yours or a person's, so "On hold: waits on #12" in a comment holds nothing. A person's hold sentence holds once its reading says so (`read holds=`, [read-once.md](read-once.md)). Words around a hold are for the reader:

```markdown
{why, e.g. #PR goes below the spec's default of 5 rotated files}, decided in {owner/repo#N}. {What stays ready meanwhile, e.g. "#59 stays open, rebased onto main".}
```

Put the same line on the held PR.

**Name the item it waits on for the gate** (specs 089, 147). When a session leaves an issue or a pull request it was handed unchanged because it waits on another item (an answer on another issue, a pull request to land, an upstream report), it records the wait with `shipmill wait`, one call that links the two and posts the hold:

```bash
uvx shipmill==0.479.0 wait <N> --on <owner/repo#M> --why "<what it waits for there>"
```

It writes this comment, opening with the `waits-on item=<owner/repo#M>` pair (`#M` for an item of the same repo), the reason under it, through `shipmill gh` as the App, since the gate reads only its `--bot-login`'s pair. With `--turn` the pair carries `turn=yes`, its visible line "Waits its turn on #M.", and holds nothing (D9):

```markdown
Waits on {#M | owner/repo#M}.
<!-- shipmill:waits-on item={#M | owner/repo#M} -->
Waits for: {what it waits for there}.
```

Never post the pair by hand in a text of your own: `shipmill gh` refuses any text holding a waits-on line, opening it or further down, with `WAIT_BY_OPERATION`, naming `shipmill wait` (S-147-10), and `shipmill marker render` refuses the kind. The gate otherwise marks a subject nobody wrote on idle and leaves it until the subject itself changes; with the marker, it hands the subject again once the named item is updated. A later wait on the same subject posts a new marker: the newest one counts.

Before the hold, `shipmill wait` links the two as `shipmill link` does ([chains.md](chains.md)): an issue on an issue gets the blocked-by relation (`text only` where the forge refuses it, the hold comment then its record, S-160-23), so the hold shows in GitHub's dependency view and to tools outside the gate. A pull request gets no link: GitHub's relation holds issues alone, and the comment's waits-on pair is its dependency (S-160-23). An issue on a pull request gets no link (S-017-9): the comment alone holds it. Every rule is checked before any write, each refusal with its code (`--json` prints one object): `CYCLE` when the issue would wait on itself, as a part held on its own parent does (#772): nothing is posted, and name that issue as context in a sentence with no hold phrase; `CROSS_REPO` in a component, for an item of another repo of the product, or when the home's list can't be read (S-038-11): wait on a local stand-in instead ([Upstream report](#upstream-report)); an issue outside the product is taken (D-241), and `UNREAD_BLOCKER` says the App can't read it; and `WAITS_ON_ITSELF`, `WAITED_CLOSED`, `ITEM_CLOSED`, `MENTION`, `BAD_ARGUMENTS`. A hold between issues with no marker comment, such as an Upstream report's, still runs `shipmill link` alone.

## A cycle

An issue that reads CYCLE is on a loop of open issues each holding the next, so none can start (spec 041). Ask on the loop's first item, the one its `cycle <loop>` note starts with, through the [needs-decision protocol](needs-decision.md) (D-21), with its marker and the `needs-decision` label: which link is wrong, one option per link of the loop, each naming its form (a `Depends on` line, a native blocked-by relation, or a sub-issue), your recommendation first with the `(recommended)` mark and why. A link that is both a line and a relation is one option. The other items on the loop read BLOCKED, waiting on this question, so ask once:

```markdown
Asks @{maintainer} to decide in zone implementation.
<!-- shipmill:needs-decision zone=implementation to={maintainer} -->
@{maintainer} Decision needed: these issues wait on each other, so none can start: {owner/repo#A} -> {owner/repo#B} -> {owner/repo#A}. Which link is wrong?

1. {owner/repo#A} waits on {owner/repo#B} ({a reading's depends= | a blocked-by relation | a sub-issue}) (recommended): {why this link is the wrong one, such as "#B only names #A for the decision recorded there"}
2. {owner/repo#B} waits on {owner/repo#A} ({its form})

Reply here with a number or your own answer; shipmill takes this up on the tick after your reply. I remove the link you pick, the relation and its record.
```

## A person's item

An issue labelled `role:<name>` (or `human`, which counts as `role:maintainer`) gets no triage verdict: its assignees do it ([triage-rubric.md](triage-rubric.md), A person's item). Each comment below that has a marker opens with its pair, which `shipmill marker render <kind> key=value...` prints, shown as `{<kind> pair: <keys>}`: `triage_state.py` reads the pair alone, at the top of a comment carrying the agent marker (`shipmill gh` adds it) from the `--bot-login` or a trusted author (spec 160). A person's hand-typed line counts for nothing, and `shipmill gh` refuses a pair written by hand that doesn't parse (`MARKER_MALFORMED`); a comment in the old `<!-- shipmill:handoff -->` form is not read.

**ASSIGN_DUE** gets no comment: assigning the users its note names is the whole step, and GitHub's assignment is the notification. The hand-off comes once the item's holds close.

Only holds gate the hand-off: `triage_state.py` reads a blocked-by relation, a sub-issue, the `waits-on` pair and a reading's `depends=` or `holds=`, never a precondition the body or a comment states in prose (spec 160). So each precondition of the step is linked as a hold, `chains.py link <item> --blocked-by <precondition>`; one with no issue of its own gets one filed first, as the App. Never leave a precondition as prose alone, in the item or a comment on it: the item reads HANDOFF_DUE as soon as its holds close, whatever the prose says (#1487).

**HANDOFF_DUE**, the hand-off: a mention of every assignee and of every team its roles resolve to (the note's `for @a @example-org/legal`, or the `assignees` and `teams` lists of its `--json` line), which holds closed, the issue's steps quoted (never rewritten), its `## Check` when it has one, and how to report. A team can't be assigned, so the mention is how its members hear of the step; a team-only role's item mentions the team alone. Post it once per unblock; nothing mentions the person or the team again while the item reads WITH_PERSON. A done report counts from an assignee or a trusted author (D-16): a team member who is a member of the repo's organization counts, an outside one doesn't.

A `role:maintainer` item (or a `human` one) is never handed to a headless session to work it, which is why an item that needs full access (spec 087: ssh with a key, Docker, the host's keys) carries the label: a person runs it, approving each command. So its hand-off also names the command that opens an interactive session on it in the repo's checkout, `claude "/shipmill:github-issue-resolve <owner>/<repo>#<n>"`, with the item's own repo and number. Another role's hand-off doesn't name it.

The pair names the step it hands over in one line, `step="{the step}"`, which `shipmill items show N` shows as its `detail.step`; `waits=` the items the step needs done first, if any, which `items show N` shows as the `src` of a blocking edge into the root (a `waits_on` edge whose `dst` is N) when one of them waits on this item; and `check=yes` when the issue has a `## Check`:

```markdown
{handoff pair: step="{the step, one line}"[ waits=#{M},{owner/repo#K}][ check=yes]}
@{assignee} @{assignee} @{org/team}, it's your turn: {owner/repo#N} closed{, and owner/repo#M}.

What to do, from this issue:

> {the issue's steps, quoted line by line}

{When the issue has one:} When it's done, this must hold:

> {its ## Check, quoted}

{When it is labelled role:maintainer or human:} To work it in an interactive session, run this in the repo's checkout:

`claude "/shipmill:github-issue-resolve {owner/repo}#{N}"`

Reply `done` here when it's finished, or close the issue.
```

**VERIFY_DUE**, the check holds: say what was checked and what came back, then close the issue as completed (`shipmill gh issue close <n> --reason completed`), which unblocks whatever it held. With no `## Check`, say "Closed on `@{login}`'s report: this issue has no ## Check" instead.

```markdown
Checked: `{the check}` returned {what came back}, as the ## Check asks. Closing as done.
```

**VERIFY_DUE**, the check fails: a new hand-off, so the item reads WITH_PERSON again.

```markdown
{handoff pair: step="Fix it so {the check} holds"}
@{assignee}, the check didn't pass yet: `{the check}` returned {what came back}, and it must return {what the ## Check asks}.

Reply `done` here when it's fixed, or close the issue.
```

**VERIFY_CLOSED**, the check holds: the verified comment, which ends the state.

```markdown
{verified pair}
Checked after `@{login}` closed this: `{the check}` returned {what came back}.
```

**VERIFY_CLOSED**, the check fails: reopen it (`shipmill gh issue reopen <n>`), then post a hand-off through `--body-file`; the open issue holds everything it blocks again.

```markdown
{handoff pair: step="Fix it so {the check} holds"}
@{assignee}, I reopened this: `{the check}` returned {what came back}, and it must return {what the ## Check asks}. What waits on this issue waits again.

Reply `done` here when it's fixed, or close the issue.
```

**STALE_HANDOFF**, the parent closed and the step is done or no longer needed: close the item (`shipmill gh issue close <n> --reason completed`, or `--reason "not planned"` for a step that went away) with a comment saying why, the parent named and the login in a code span (D-61):

```markdown
Closing: its parent {owner/repo#N} closed, and {the step was done in ... / the step is no longer needed because ...}.
```

**STALE_HANDOFF**, the step still waits on its person: the still-waits comment, which ends the state until the parent reopens and closes again. It opens with the pair `shipmill marker render still-waits` prints and counts only through `shipmill gh`, from the `--bot-login` or an OWNER, MEMBER, or COLLABORATOR; a person's hand-typed line counts for nothing (D18). Post it once, never as a reminder, and mention nobody:

```markdown
{still-waits pair}
Its parent {owner/repo#N} closed, and this step still waits on `@{assignee}`: {why it is still needed}.
```

**STALE_HANDOFF**, its note `#M merged after the hand-off` (#1871), and those pull requests did every step the hand-off names: the done report, relayed by `shipmill item done` with the App's own login as `--by` (the `--bot-login`), so the item reads VERIFY_DUE and its `## Check` runs next. Its note names each pull request and mentions nobody (D-61). A comment opening with `Done` posted through `shipmill gh` counts for nothing, and `shipmill gh` refuses it on a person's item (#3876):

```bash
uvx shipmill==<version> item done {N} --by {the App's login} --note "the steps of the hand-off are on main: {step} in #{M}, {step} in #{K}; its ## Check runs next"
```

**A person's done report said in a session** (they tell the session in chat that their step is finished): relay it with `shipmill item done {N} --by {their login}`, their words on one line in `--note`, never as a comment of the session's own. `--by` names an assignee of the item or the maintainer; the item then reads VERIFY_DUE. A person's own `done` typed on the item stays read through its reading (spec 160).

**STALE_HANDOFF**, its note `#M merged after the hand-off`, and steps remain: the still-waits comment naming them, which ends the state until a newer pull request linking the item merges. Post it once, and mention nobody:

```markdown
{still-waits pair}
#{M} merged after the hand-off and did {the steps it did}; these steps still wait on `@{assignee}`: {the steps left}.
```

**NO_ASSIGNEE** gets no comment and no question: it means the state was read without the `--role` flags, so read it again with them ([triage-rubric.md](triage-rubric.md), A person's item). The roles say who does a step, so a session never asks. Only an ASSIGN_DUE assignment GitHub refuses goes to the maintainer, through the [needs-decision protocol](needs-decision.md): name the users it couldn't assign and GitHub's message, and recommend assigning the maintainer.

A check the session can't run: a question through the [needs-decision protocol](needs-decision.md), in its format, with its marker and the `needs-decision` label. Say what the report claims and why the check can't run here, and give two options, the recommended one first, as the protocol asks: close it on the report when other evidence backs the report (a log line, a page that changed), it isn't done when nothing but the report does (then it comes first, with the `(recommended)` mark and why):

```markdown
Asks @{maintainer} to decide in zone triage-verdict.
<!-- shipmill:needs-decision zone=triage-verdict to={maintainer} -->
@{maintainer} Decision needed: `@{login}` reported this done, and I can't run its check here (`{the check}`: {why, such as "the host isn't reachable from this machine"}).

1. Close it on the report (recommended): {the evidence beyond the report}; what waits on it starts now, unchecked
2. It isn't done: I hand it back to `@{assignee}`, and what waits on it keeps waiting

Reply here with a number or your own answer; shipmill takes this up on the tick after your reply.
```

## A parent's close

A parent held only by its children reads UNBLOCKED once the last closes. Close it with:

```markdown
Every sub-issue is closed:

- {owner/repo#N}: {completed | not planned}
- {owner/repo#M}: {completed | not planned}

Closing this as done.
```

A child closed as not planned doesn't stop the close; say so in its line. A feature issue first gets its spec verified ([spec-gate.md](spec-gate.md), Verify the whole spec). A parent with a `## Check` never takes this comment: it closes on its check, below.

A goal plan (labelled `goal-plan`, its newest trusted triage comment product intake's plan verdict, `word=plan`) whose work has closed reads TRIAGED, `work closed; product intake reports the outcome`, never UNBLOCKED (spec 097): it is product intake's to close with its outcome, and triage never closes it with the parent's close comment. Leave it open: product intake closes it and posts whether the goal moved.

## A parent's check

A parent with a `## Check` section reads VERIFY_DUE once its holds all close (an issue with one and no sub-issue, once its own pull request merged, #1671), CHECK_FAILED after a check-failed comment, and VERIFY_CLOSED when it closed before its check ran ([triage-rubric.md](triage-rubric.md), A parent's check). Each comment below opens with its pair, `shipmill marker render verified` or `shipmill marker render check state=<failed|waiting|after> ...`, shown as `{<kind> pair: <keys>}`, posted through `--body-file`, since `triage_state.py` reads the pair only there and only from the `--bot-login` or a trusted author, carrying the agent marker (spec 160; an old `<!-- shipmill:check-... -->` line is not read). A check only reads: it runs a command or opens a URL and compares what comes back, and never writes to production. A check that runs `triage_state.py`, `intake_state.py`, `watch_state.py` or `upstream_state.py` writes `--bot-login '<slug>[bot]'` in its command when the repo sets `[agents] app_id`, the login the session's prompt names or `shipmill gate --dry-run` prints (`would launch as <slug>[bot]`), quoted since zsh globs the brackets.

**VERIFY_DUE**, the check holds: close the parent as completed (`gh issue close <n> --reason completed`), then post the verified comment, after the close so `triage_state.py` dates it there. Never post it with `gh issue close --comment`, which posts the comment before the close. On VERIFY_CLOSED the parent is closed already: the comment alone.

```markdown
{verified pair}
Checked: `{the check}` returned {what came back}, as the ## Check asks. Closed as done.

- {owner/repo#N}: {completed | not planned}
- {owner/repo#M}: {completed | not planned}
```

**VERIFY_DUE**, the check fails: the check-failed comment, so the parent reads CHECK_FAILED. On VERIFY_CLOSED, reopen it first (`shipmill gh issue reopen <n>`).

```markdown
{check pair: state=failed}
The check didn't pass: `{the check}` returned {what came back}, and it must return {what the ## Check asks}. The fix is filed as a child of this issue; this closes once it lands and the check holds.
```

**CHECK_FAILED**, the fix: a new issue in the parent's repo, through `--body-file`, triaged **implement**, then made a child with `chains.py link <owner/repo#parent> --child <owner/repo#fix>`, so the parent reads BLOCKED on it and VERIFY_DUE again once it closes. The children that closed stay closed:

```markdown
The ## Check of #{parent} fails in production: `{the check}` returned {what came back}, and it must return {what the ## Check asks}.

{What the fix is, as far as the session could tell, with the place in the code}
```

**The change hasn't reached production yet** (the deploy run for the merge is still going, or the version served predates the merge): no comment and no close. The parent reads the same on the next read. To say why the check waits, edit the parent's status comment as [A check run that waits](#a-parents-check) below says; it posts nothing new and changes no state.

A check the session can't run (a production log, a dashboard, a host it can't reach, a command outside a headless session's allowlist, or one that would write to production): a question through the [needs-decision protocol](needs-decision.md), in its format, with its marker, naming its zone when the config has `[agents]` (`triage-verdict`, the zone of closing an issue as done), and the `needs-decision` label. Say what the check is and why it can't run here, and give the two options, the recommended one first: leave it open when nothing else shows the result, close it unchecked when other evidence does (then it comes first, with the `(recommended)` mark and why):

```markdown
Asks @{maintainer} to decide in zone triage-verdict.
<!-- shipmill:needs-decision zone=triage-verdict to={maintainer} -->
@{maintainer} Decision needed: every child of this issue closed, and I can't run its check here (`{the check}`: {why, such as "it reads a production log this session can't reach"}).

1. Leave it open: I check it and close it by hand (recommended): nothing else shows the result in production; it stays open until you close it
2. Close it unchecked: {the evidence beyond the merged children, or "nothing beyond the merged children"}; it closes now and nobody saw the result in production

Reply here with a number or your own answer; shipmill takes this up on the tick after your reply.
```

On "close it unchecked", close the parent as completed, then post the verified comment with `` Closed unchecked on `@{login}`'s answer: no check ran. `` in place of its `Checked:` line. On a report, the coordinator posts the summary comment ([Upstream report](#upstream-report)) with that line in place of its `Checked:` line, then closes the report as completed, since the waiting agent reads the summary.

On "leave it open", post the check-waiting comment, through `--body-file`, on the parent or the report, its pair naming who answered, `who={login}` (its visible line shows the login in a code span), and the prose naming them in a code span, `` `@{login}` ``; `triage_state.py` reads the parent as WITH_PERSON on it, and `upstream_state.py` the report as ASKED, so no session starts for it again. A child that closes after it, or a check-failed or verified comment after it, ends the wait:

```markdown
{check pair: state=waiting who={login}}
`@{login}` answered "leave it open": they run the ## Check (`{the check}`) and close this by hand.
```

**The check can't run before a time it names** (spec 133), such as a release's age or a window of days after a merge: post the check-after comment, and nothing else. It is a marker comment, so a new comment, not the status comment: `shipmill gh issue comment <n> --body-file <file>`. Post it only for a time the check names and the session worked out from what it read (a tag's date, a merge's), never a guess; a check whose time can't be worked out yet (the release that carries the work isn't tagged) gets none, and reads as a change that hasn't reached production yet. It opens with the pair `shipmill marker render check state=after after=<YYYY-MM-DDTHH:MM:SSZ>` prints, one UTC time with seconds (no offset), then one sentence saying what in the check names that time; `marker render` refuses a `state=after` with no time or one that doesn't parse (D7). `triage_state.py` reads the parent BLOCKED `check waits until <time>` until then, and VERIFY_DUE after, with no write to wake it (D-111); a child that closes after it, or a check-failed, verified, or check-waiting comment after it, ends it, and a newer check-after comment replaces it:

```markdown
{check pair: state=after after={YYYY-MM-DDTHH:MM:SSZ}}
The ## Check can't run before then: {what in it names the time, such as "it needs v0.280.0, tagged 2026-12-07T06:16:00Z, out for 14 days"}.
```

**A check run that waits** (#2474): a run on VERIFY_DUE that neither passes nor fails, such as one whose change hasn't reached production yet, writes no new comment. When it says why the check waits, it edits the parent's [status comment](#status-comment), `shipmill progress <n> --body-file <file> --holds`; shipmill gh writes the status marker, which no reader reads, so the parent's state stays what it was. `--holds` reads the holds live at the write and appends what still holds the parent (spec 161 section 10, D-217): the `dst` of each blocking edge out of the root and each direct member over `part_of`, open or unread, with that node's `state`, `holder` and what its `conditions` say is missing, and nothing when none is open. The body says why the check waits and names no hold's state in its own words: never from the issue's prose, its `## Check` text, an earlier comment or an `items show` read, which go stale as holds close:

```markdown
The ## Check waits: `{the check}` returned {what came back}, and it must return {what the ## Check asks}. {Why it waits, such as "the deploy run for #{PR} is still going"}.
```

`--holds` appends the rest itself, from its own live read, only when a hold is still open or unread:

```markdown
Still open, as shipmill read them when it wrote this comment:

- {each open or unread node, with its `state`, its `holder` in a code span and what it needs}
```

## Follow-ups

- A PR was replaced, in the issue's status comment (`shipmill progress <n> --body-file <file>`): "Update: #{old} was replaced by #{new}, {rebased with review fixes}. This issue closes when #{new} merges."
- The plan changed after review, e.g. main already had part of the fix, in the issue's status comment (`shipmill progress <n> --body-file <file>`): "Update after rebasing: {what main already does}; #{PR} now only {what remains}." Also update the PR's title and body.
- A wrong auto-close: `shipmill gh issue reopen <n> --comment "Reopening: commit {sha} closed this because its message quotes {text}. The fix is in #{PR}, which hasn't merged yet."`
- A right close that reads SUSPECT_CLOSE: post the close-confirmed comment through `--body-file`, with `issue comment` once the issue is closed. It opens with the pair `shipmill marker render close-confirmed` prints, and only one carrying the agent marker, by an OWNER, MEMBER, or COLLABORATOR or the App, posted after the last close, counts (D-29, narrowed to agent-marked text by spec 160; a hand-typed line counts for nothing). `gh issue close --comment` posts its comment before the close, so a marker posted that way never counts; after a reopen and a new close, post it again:

  ```markdown
  {close-confirmed pair}
  The close is right: {why, such as "done by hand: the drill ran on 2026-10-08, see the run log" or "the fix is on main in {sha}"}.
  ```
- A manual close after a merge: `shipmill gh issue close <n> --comment "Fixed by #{PR}{, merged with every CI job green}. {What's still unconfirmed, and how to reopen with evidence.}"`
