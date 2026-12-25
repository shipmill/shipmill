# Opportunity issues and intake comments

Write each body to a file in the repo's `tmp/` and post it with `--body-file`: backticks inside a double-quoted zsh `--body` run as commands. Follow the user's writing rules: no trailing periods on list items, em dashes only rarely.

## The opportunity issue

Title: the outcome the users want, in their words, as a short phrase ("Open reports in a spreadsheet"), never a solution unless every request names the same one.

```markdown
{item pair: serves=G-n evidence=#n,#m}
Serves: {G-n}

## Problem

{What the users can't do today, quoting the requests: "{quote}" (#{n}).}

## Who is affected

{The kinds of users the requests come from, and how often they meet the problem, as far as the requests say.}

## Evidence

- #{n} {request title}, +1 {count}
- https://github.com/{owner}/{repo}/discussions/{n} {discussion title}, +1 {count}

{N} requests, +1 {total} as of {date}.

## Success

{What a user can do once this ships, checkable: "a report opens in a spreadsheet with one column per field".}

## Notes

{Solutions the requests propose, the D-n rules it runs into, related opportunities. Optional.}
```

The first line names the goal of the direction the outcome serves (SKILL.md, rule 8): `Serves: G-n`, several as `Serves: G-2, G-3`, or `Serves no goal`, followed by `; hits N-n: {the non-goal's words}` when it hits a non-goal. In a component (`[product] home`), a non-goal of the product, one `shipmill product show --text` prints under `## Product non-goals (<owner/home>)`, is named the same way with its home, `; hits <owner/home> N-n: {the non-goal's words}` (spec 071), and the opportunity is never proposed for acceptance on demand: the triage line below names it in place of `N-n` and recommends declining it, citing `<owner/home> N-n`. While `shipmill product show` exits 2 on the home's direction, open and update no opportunity (SKILL.md, step 1). A repo without `docs/product.md` leaves the line out.

The body opens with its `item` pair, which `uvx shipmill==<version> marker render item serves=G-n evidence=#n,#m` prints, shown above as `{item pair: <keys>}`: the readers read the goals and the members from the pair alone, and the `Serves:` line and the Evidence section under it are for people (spec 160). `serves` lists the goals the first line names, and none for `Serves no goal` or a repo without `docs/product.md`; `evidence` lists every request and discussion the Evidence section links, as `#n` (a discussion by its number too). Each time you edit the Evidence section for a grouped request, render the pair again with the new member and replace the old one, so the pair and the section list the same requests. Never spell the pair by hand: `shipmill gh` refuses one that doesn't parse or whose visible line differs (`MARKER_MALFORMED`).

```bash
uvx shipmill==<version> gh issue create -R {owner/repo} --title "{outcome}" --label opportunity --body-file tmp/opportunity-{slug}.md
```

## Intake's triage line on the opportunity

Every triage comment here opens with its pair, `shipmill marker render verdict word=opportunity [serves=G-n] [grouped=#N] [kept=<condition>]`, shown as `{pair: <keys>}`: the readers read the pair alone, the `Triage:` prose under it is for people (spec 160).

```markdown
{pair: word=opportunity[ serves=G-n]}
Triage: **opportunity**.{ Serves: G-n.} {N} requests ask for this outcome; it waits for the maintainer's call: accept it with `shipmill opportunity accept {n} G-n --by <login>`, or decline it with `shipmill opportunity decline {n} --by <login> --reason "<why>"`, or answer in a session, which runs the same command. For a class of service other than standard, accept it, then add `expedite`, or `fixed-date` with a due date on the milestone it is in. Once accepted, it goes through the spec gate as a feature.
```

`G-n` names only an open goal of kind goal, the one the accept would name: read the goals with `shipmill product show --json`, whose `kind` is `goal` and `state` null for one. A measure, a goal of no kind, or a met or dropped goal is never named here; with no such goal, use the template for an opportunity that serves no goal below. The maintainer's accept may still name a standing measure the direction lists, which `shipmill opportunity accept` takes as that measure's plan request (D-152), while a met, dropped, or unlisted goal or one of no kind exits 2. The accept adds `planned` and the decline closes it as not planned with the reason (spec 108); `<login>` is the maintainer's, who runs the command or answers in a session that relays it (D-115). Without `uv tool install shipmill`, each command here runs as `uvx shipmill==0.415.0 ...`, the release this plugin pins (spec 031).

The class of service is the maintainer's choice (spec 070): only a label a person adds counts, so never add `expedite` or `fixed-date` yourself, and never copy one onto a build issue.

For an opportunity that serves no goal, the accept question says so instead of `{ Serves: G-n.}`, and demand alone never makes it a candidate:

```markdown
{pair: word=opportunity}
Triage: **opportunity**. Serves no goal{; hits N-n: "{the non-goal's words}"}. {N} requests ask for this outcome, but demand alone doesn't make it a candidate: it serves no goal of the direction. It waits for the maintainer's call: accept it for a new goal, such as "{a goal in the direction's words}", with `shipmill opportunity accept {n} new --by <login>`, which has a goal proposed for the direction (then add `expedite` or `fixed-date` for a class other than standard), or decline it with `shipmill opportunity decline {n} --by <login> --reason "<why>"`{; one that hits N-n is recommended for decline}.
```

A repo without `docs/product.md` leaves `{ Serves: G-n.}` out and uses the first template only. `triage_state.py` reads the newest triage comment's verdict from its pair.

## Kept open on a condition

When the maintainer answers neither accept nor decline but "keep it open until {condition}", record the answer in a new triage comment on the opportunity, through `shipmill gh`, the condition in its pair's `kept` (#2266):

```markdown
{pair: word=opportunity[ serves=G-n] kept=<condition, in one line>}
Triage: **opportunity**.{ Serves: G-n.} The maintainer keeps it open, neither accepted nor declined, until {condition}{, on `@login`'s answer}. Product intake still groups requests into it; a request grouped in after this comment brings it back to the maintainer's accept or decline.

Kept open until: {condition, in one line}
```

`triage_state.py` reads `kept` only from the newest triage comment by an OWNER, MEMBER, or COLLABORATOR or the `--bot-login` (D-16), and only while the opportunity's body was not edited after that comment: `shipmill items show` and `shipmill gate --dry-run --walk` then read it as waiting until the condition, off the maintainer's lists. Editing its Evidence for a grouped request (any body edit) brings it back to the maintainer, and a later triage comment without `kept` ends the hold. Write it again in a new comment only on the maintainer's new answer.

## On each grouped request

```markdown
{pair: word=opportunity grouped=#{opportunity}}
Triage: **opportunity**: grouped into #{opportunity} with {N-1} other requests for the same outcome. Follow that issue for the maintainer's decision{; this one is a pure duplicate, so it carries the `duplicate` label}.
```

## On a request for a declined outcome

```markdown
{pair: word=opportunity}
Triage: **opportunity**: this asks for the same outcome as #{opportunity}, which was declined: "{the recorded reason}". It is linked there as further evidence; the maintainer reopens #{opportunity} if the decision changes.
```

A reason's words hold nothing (spec 160, S-160-23): only a relation or the `waits-on` pair holds an item, so a request that must wait on #40 is linked to it with `shipmill link`, whatever the reason says.

## On a request whose outcome shipped

```markdown
{pair: word=opportunity}
Triage: **opportunity**: this outcome shipped through #{opportunity}{, released in {version}}. If something is still missing, say what, and it will be grouped as a new request.
```

## On a request held at the limit

With `[agents] outcomes` and no room (SKILL.md, step 3, spec 101), a request that would start a new outcome gets this comment instead of an opportunity, posted through `shipmill gh`, which adds the agent marker `intake_state.py` reads it by. It opens with the `intake-held` pair `uvx shipmill==<version> marker render intake-held` prints, shown as `{intake-held pair}`:

```markdown
{intake-held pair}
This asks for a new outcome, and it waits for room: {K} of {N} outcomes are in flight under `[agents] outcomes`, the most this product carries at once. Once one of them closes, held requests are proposed in the order they were held, this one among them. The maintainer can have it proposed now by replying `propose`.
```

The pair opens the comment, and `intake_state.py` reads it alone (spec 160); a held comment whose first line is the old `<!-- shipmill:intake-held -->` counts for nothing. Never spell the pair by hand: `shipmill gh` refuses one that doesn't parse (`MARKER_MALFORMED`). It starts with no `Triage:` marker, so the request's triage verdict stays triage's hand-off, and it never holds the word "implement". Post it once per request: one that already reads HELD gets no second comment.

## The direction recheck

The direction no longer lists an id an opportunity was accepted or declined on (spec 111, SKILL.md's GOAL_GONE and DECLINE_RECHECK). Ask once, on the opportunity, through github-issue-triage's [needs-decision protocol](../../github-issue-triage/references/needs-decision.md) with the `needs-decision` label, its zone `scope` and the id it rechecks in its needs-decision marker (`zone=scope recheck=<id>`), asked with `shipmill decision ask <n> --to <login> --zone scope --recheck <id> --question ... --option ...` (spec 150), which writes the pair and adds the label; change nothing else on it, and never reopen a declined one (D-10). `{sha7}` is the commit on the default branch that removed or dropped the id (`git log -- docs/product.md docs/product/`). The marker's `recheck` key is how `intake_state.py` reads the question, from the `--bot-login` only, and on a declined opportunity only after its close. For a goal, on an ACCEPTED or ACCEPTED_INTO opportunity:

```markdown
Asks @{login} to decide in zone scope, rechecking {G-n}.
<!-- shipmill:needs-decision zone=scope to={login} recheck={G-n} -->
@{login} Decision needed: you accepted this opportunity for {G-n}, which the direction {no longer lists | records as dropped} since {sha7}; does it stay, under a goal the direction lists?

1. Keep it under {G-m}, "{the goal's words}" (recommended): {why the outcome reaches that goal}; reply `accept {G-m}` and shipmill rewrites its `Serves:` line to {G-m}
2. Decline it: close it yourself as not planned with the reason, and its requests are never proposed again

Reply here with a number or your own answer; shipmill takes this up on the tick after your reply.
```

When no listed goal fits, the option to decline it comes first with the `(recommended)` mark, and the other reads `Keep it under a goal you add to the direction`. For a non-goal, on a DECLINED opportunity:

```markdown
Asks @{login} to decide in zone scope, rechecking {N-n}.
<!-- shipmill:needs-decision zone=scope to={login} recheck={N-n} -->
@{login} Decision needed: this opportunity was declined on {N-n}, "{the non-goal's words}", which the direction no longer lists since {sha7}; should it be proposed again?

1. Reopen it (recommended): reopen this issue yourself, and it waits for your accept or decline with its {N} requests as evidence
2. Keep it declined: nothing changes, and its requests are never proposed again

Reply here with a number or your own answer; shipmill takes this up on the tick after your reply. Only you reopen it: shipmill never does (D-10).
```

Recommend keeping it declined first when the recorded reason gave more than the non-goal. Taking up `accept {G-m}`, rewrite the body's `Serves:` line to name {G-m}: `intake_state.py` reads an accept naming a goal only on an opportunity labelled accepted from 2026-11-27 on (spec 106), and the line is what it reads on every other one. The same question is in github-issue-triage's [comments.md](../../github-issue-triage/references/comments.md), The direction recheck, word for word.
