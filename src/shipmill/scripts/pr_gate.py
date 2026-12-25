"""Merge gate: is each PR open, mergeable, and green on every CI check that has finished?
And does it keep to the repo's direction (spec 024)?

- An agent's PR (authored by --bot-login, every PR named with --agent, or one whose body
  carries the agent marker `<!-- shipmill:agent -->` on a line of its own, whoever its author:
  spec 055, D-62) carries a `## Plan` section with `Serves:`, `Files:`, `Order:`, and `Proof:` lines, and its
  `Serves:` names goal ids docs/product.md lists, `quality bar`, or quality-bar ids it
  lists, alone (`Q-6`) or as `quality bar (Q-4, Q-6)`; without a
  docs/product.md the plan isn't checked. A person's PR is never refused for its plan
- An agent's open PR whose plan has one `Serves:` line names a goal of each issue it closes or
  builds part of whose triage verdict names goals (#1767): the issue's newest comment a
  verdict pair opens (spec 160), by the --bot-login or an OWNER, MEMBER, or COLLABORATOR,
  created before the PR (the allowance's newest-wins rule below, spec 085), its marker's
  `serves=G-n` or `serves=G-2,G-3`; read
  from the issue threads the veto reads (no new read). A plan naming none of them, `quality bar`
  included, is REFUSED, `  refused: `Serves:` names <the plan's>, but the triage verdict on #N
  serves <its goals>: name one of its goals`. A verdict naming no goal (a bug fix, `Serves no
  goal`), or no verdict, leaves the plan as above; a goal the direction no longer lists counts
  for nothing, since the plan can't name it
- A PR whose files match a REVIEW.md Protected areas glob, or that edits docs/product.md
  or docs/product/, waits on the maintainer (needs-decision) until their answer on GitHub
  accepts it (below)

The maintainer's answer (spec 055), read only for a PR that would read NEEDS_DECISION: the
newest needs-decision question (a comment carrying the agent marker and its
`<!-- shipmill:needs-decision to=<login> ... -->` marker under its visible line, spec 160, by an
OWNER, MEMBER, or COLLABORATOR or the --bot-login) on the PR, or, when the PR has none and the
--bot-login or an OWNER, MEMBER, or COLLABORATOR opened it, on an issue its title or body closes
or builds part of; its newest answer as retro.py reads one (D-89; a trusted person's reply
without the agent marker, or the --bot-login's relay, a comment that opens with a relay marker
whose by= names the maintainer: a user `[agents.roles] maintainer` lists on that branch, or, when it lists
none, a login whose permission on the repo is admin, one read of
`repos/<o>/<r>/collaborators/<login>/permission` made only for a relay; one that can't be read is
no maintainer); a person's whole reply (every non-blank line) being one line that takes the
option marked (recommended) as it stands, or a relay's option=1, the recommended option, as
`shipmill decision ask` writes it first (spec 160 section 4, S-160-24): own=yes, the person's own
answer, takes none, and basis= is recorded, deciding nothing. A relay with refused=<reason> is
not counted, `  needs-decision: relay not counted: <reason>`. A relay whose question= names
another comment than the question answers it not and replaces no earlier answer (#2625); one
without it reads as above. It lifts the
asks, and CI decides, when it covers the judged head: one given on an issue
before the PR opened covers every head; any other covers the head its question names in full
in its needs-decision marker's `head` key, as `shipmill decision ask` writes it, that exact
commit, and every head whose own change, `git diff $(git merge-base origin/<base> <head>)
<head>`, is the same as that commit's, or, for a PR adding a spec, whose spec files `specs.py
same-approval` reads the same (exit 0) and whose other files' patch is the same. The patch is the
same byte for byte, or, when main changed one of the PR's files since, the head is what git itself
makes of the answered commit on its new base: `git merge-tree --write-tree` merges that commit into
the head's merge-base without a conflict, and every file comes out as the head has it. So a rebase
or a merge of the base that git did on its own keeps the answer, and a conflict someone resolved,
or a line of the PR's own moved or changed, doesn't (#2074). It also covers a
head the PR was rebased to when every approved or built spec it edits passes `specs.py
same-approval` between the two heads and the change between them is exactly main's change between
their merge-bases, file by file on the lines git diff removes and adds; then `  accepted: answer
carried over from <sha7>: only main's changes since` (S-055-20, D-136). It covers it too when
that change is main's change plus pin pairs, a removed and an added line at one offset of a change
block that differ only by a pinned `uvx shipmill` version moved to the version .claude-plugin/plugin.json
names at the judged head's merge-base: `  accepted: answer carried over from <sha7>: only main's
changes and pins moved to <version> since` (S-122-1, D-136); either lifts every ask, security and
protected included. At a head the answer doesn't cover, a scope or accepted-spec ask for a spec
that becomes approved, and a `<spec> changes approved Behaviour` ask, lift when that spec passes
`specs.py same-approval` between the two heads, and with nothing left the head reads `  accepted:
answer carried over from <sha7>: the asked files' own change is the same` (S-122-10, D-140).
After an answer to a question in the zone scope, a files: line of spec 085 lifts too for a file the
answered head's own change touched, once the bot's merge record that passes D-132's check covers the
judged head; with nothing left: `  accepted: answer carried over from <sha7>: no file beyond the
answered ones, and the review of <sha7> passed` (S-167-1, D-221). Before that review, when those
lines are all that is left and no refusing record covers the judged head, they lift too and it
reads UNREVIEWED with its `unreviewed:` line, so no question is asked before the review (S-167-4).
Otherwise the asks stay, with `  needs-decision: answered at <sha7>, and the change differs since`,
`  needs-decision: the answer doesn't take the recommended option`, or `  needs-decision: the
question names no head: ask again with `shipmill decision ask`, which names it in the
needs-decision marker's head key`. It reads the PR's
opener, newest 100 comments, and force-pushes, and the issues' threads, from the one GraphQL read
the veto below makes for every open PR; a never zone stays MAINTAINER_ONLY whatever the answer. The answer
is the only acceptance: --maintainer-accepted, which once said the maintainer accepted, exits 2
before any read.

REVIEW.md and docs/product.md are read from the default branch of the checkout
(--checkout, default the current directory, at origin/HEAD, or at origin/<the PR's base
branch> when origin/HEAD isn't set), never from the PR. Outside a git checkout, or when
that branch holds neither file, the gate judges CI alone, as it did before spec 024. A
glob matches as decisions.py's scopes do: fnmatch, where `*` also matches `/`, or the path
sits under it (`skills/**`, `docs/product`), relative to the repo's root, and for a
subdirectory's REVIEW.md relative to its folder too.

A downstream check (spec 032), `downstream: <name>`, is a CheckRun in the rollup read like any
check, with no logic of its own: FAILURE, TIMED_OUT, or ACTION_REQUIRED fails, IN_PROGRESS is
pending, and a report-only one's NEUTRAL counts green.

The decision policy (spec 030): when that branch's .github/shipmill.toml has an [agents]
table, the zones come from `shipmill --repo <checkout> decide classify --pr N --ref <the
branch> --json`, run as `uvx shipmill==<the version in the plugin's plugin.json>` (or `uvx
--from <tool> shipmill` with --tool), in place of the direction and Protected areas checks
above; the plan check stays. Each zone by its level, read from that branch, never the PR:

- never: MAINTAINER_ONLY, `  maintainer-only: <zone>: <reason>`; no answer lifts it, since
  only the maintainer merges it, by hand (D-48)
- ask: NEEDS_DECISION, `  needs-decision: <zone>: <reason>`, until the maintainer's answer
  accepts it
- notify: the verdict stays, with `  notify: <zone>: <reason>`; the skill posts the decided
  comment before it merges
- act: nothing

--park (#2341): a PR the run reads MAINTAINER_ONLY is parked for the maintainer's hand merge, the
`never` step of needs-decision.md in code: one `gh pr view N --json labels,assignees` read, then,
for what it lacks, `shipmill --repo <checkout> gh pr edit N --add-label role:maintainer
--add-assignee <login>...`, run as `decide classify` is, the logins the maintainer role's users
`shipmill roles --json` resolves (read once a run, only for such a PR). A PR labelled role:maintainer
(or human) with one of those users assigned is left as it is. Its `  parked: ...` line says which;
watch_state.py then lists it in PRS_PARKED as WITH_PERSON (#853), not PRS_OPEN, so the gate hands it
to no session. A role naming no user, a read or a write that fails, exits 2. Without --park nothing
is written.

--park also parks, the same way, a PR held only because its repository runs no pull-request CI
(#2712, D-178): it reads PENDING with no checks on its head (the `no checks:` line), mergeable and
with no base check rerunning; no workflow under .github/workflows/ at the base ref the gate reads
runs on pull_request, pull_request_target, or merge_group (doctor's ci row, its trigger reading
re-implemented here); and its review is recorded, a review record or a trusted approval covering
its head that the gate counts (spec 055, spec 118). Its `  parked: ...` line names the missing
pull-request CI. The verdict and the exit code stay PENDING, since zero checks never count as
green (#1776), and a --wait still polls it until its timeout; the park is the final render's, as
for MAINTAINER_ONLY. An unreviewed PR, one with a check pending or failed, and one in a repository
with pull-request CI are left as they are.

The spec of accepted work (spec 067): classify's `accepted-spec` zone at notify, a level read from
that branch, never the PR, lifts no ask on its own. The --bot-login's newest decided comment on the
PR (its decided marker `<!-- shipmill:decided zone=<id> until=<time> head=<sha> -->`, which
`shipmill decision decide` writes, read from the PR's thread as the answer is) must name the zone
accepted-spec and, in its `head` key, the judged head, or a head whose own change is the judged
head's as the answer's is (the spec files by `specs.py same-approval`, the decisions log by entry,
every other file byte for byte or by git's own merge, as above; a D-n the PR claims renumbered by
a rebase, and the lines citing it, read the same, #1265). Otherwise the PR reads NEEDS_DECISION,
`  needs-decision: accepted-spec: <why>`, which a new decided comment or the maintainer's answer
lifts; a decided comment by anyone else, the maintainer too, never counts.

Without [agents] on that branch the gate judges as it did before spec 030.

A veto (D-48, #1309): an open PR is BLOCKED, `  decided: vetoed by @<login> at <time>, not handled`
(the time in UTC), while it or an issue it closes (GitHub's closing references, or its title's keyword)
holds a veto triage_state.py would read as VETOED (its unhandled_veto): after the first comment
carrying the decided marker `<!-- shipmill:decided ... -->` by the --bot-login or an OWNER, MEMBER, or
COLLABORATOR, a comment by an OWNER, MEMBER, or COLLABORATOR other than the --bot-login, without the
agent marker, whose reading records `veto=yes` (spec 160 section 3), or the --bot-login's relay of the
maintainer's veto
(D-103, #1482: a comment that opens with a relay marker whose by= names the maintainer as the
answer's relay does, with veto=yes and no refused=; the line names that login; without an
[agents.roles] maintainer user, a read of that login's permission that fails, a 404 aside, stops
the gate with exit 2, #1569), with no newer
comment opening with the `veto-handled` pair by such an author, carrying the agent marker. It reads
the newest 100 comments of each, in one GraphQL read of the PR's thread and those of the issues it
closes or builds part of, which the answer above reads too. A thread with older comments
unread fails closed (#1330): when those 100 hold no veto it reads as VETOED but do hold such a
veto with no newer veto-handled marker after it, its decided marker may be older than them, and
the PR is BLOCKED, `  decided: the thread of #N is cut off at 100 comments: a veto in it can't be
ruled out handled or not, so a person looks`. A vetoed PR reads BLOCKED whatever else holds it, a
draft or a closed one aside.

A text owed a reading (spec 160, S-160-13): an open PR is BLOCKED, `  unread: #N: unread: @<login>'s
comment <id> of <date>` (or `#N: marker malformed: ...` for a marker line of shipmill's own that
breaks the grammar), while it or an issue it closes or builds part of holds a trusted person's
text, its body or a comment (by an OWNER, MEMBER, or COLLABORATOR, or the --bot-login without the
agent marker where it names no App), with no reading bound to it in the item's readings comment
(model.prose_rule, read through readings.node_texts with D-62's App check). Where the App is set a
person who pastes the agent line is a person. It reads the threads the veto reads, a comment read
without its databaseId binding nothing; github-pr-triage and github-issue-triage read the text once
and record it with `shipmill readings record`.

A spec pull request (spec 053), one that adds a file docs/specs/NNN-<slug>.md (the files API's
`status: added`; an edit, a rename, or a copy is not checked), names its feature issue (spec 160):
the `item spec_for=` pair that opens shipmill's body (`shipmill spec open` writes it, and
`shipmill spec adopt` into a body from before the pair, #3441), or the
`read spec_for=` of the reading bound to a person's body, from its thread's read; `owner/repo#N`
of the same repo reads the same, and N is an open issue of the repo, not a pull request. A `Spec
for #N` line counts for nothing. Without one it is REFUSED, `  spec: names no feature issue: ...`,
whoever opened it, and the maintainer's answer doesn't lift it. The check reads the files API,
and GitHub's GraphQL once for the issue named; a PR that gh pr view lists whole, with no spec
path, reads neither.

An approved spec changed (D-81, #1311): in a checkout, for every spec file a PR modifies (the files
API's `status: modified`, from the read above) whose text on origin/<base> says `status: approved`
or `status: built`, the gate runs `specs.py same-approval --base origin/<base> <spec> <merge-base>
<head>`, the PR's own change to the spec against none. Format only, the `status:` line, or a change
to Issues or Verification alone (what the split's docs PR and a build PR fill in) keeps the
verdict; any other change reads NEEDS_DECISION, `  spec: <file> changes approved Behaviour`,
whoever opened the PR, a spec PR too, until the maintainer's answer accepts it; so does an approved
or built spec the PR renames, named by its old path. Outside a checkout it isn't read.

The files its issues allow (spec 085): an agent's open PR, not a draft, is checked against the
allowed files of each issue it closes or builds part of, read from the issue threads the veto
reads (no new read), and of the issue its head branch names, `<prefix>/<N>-<slug>` (D-91's shape,
such as `fix/1943-y`; the headRefName the PR's thread read asks), whatever its body links, so a body
edited to drop its link drops no hold (#1943): when the body doesn't name that issue, one GraphQL
read of its thread; a branch of another shape, or a number that is no issue, names none, and a
branch and a body naming different issues are checked against both, as several named issues are.
An issue's allowance is its newest comment whose first line, past its leading
`<!-- shipmill:... -->` marker lines, starts `Triage: **implement**` or `Proposed plan:`, by the
--bot-login or an OWNER, MEMBER, or COLLABORATOR, created before the PR: the backticked paths of
each of its `Files:` lines outside a fence (after an optional list bullet) add up; without such a
comment, or with one that has no `Files:` line, the issue declares none. When an issue declares one,
the files API is read: each changed path, and a renamed file's old path, is covered when it equals
an allowed path, sits under one ending in `/`, or matches
one by spec 061's grammar (metrics.py's covered), or sits directly inside the default branch config's
`[changelog] fragments` folder. A path none covers reads NEEDS_DECISION, exit 5, `  files: <path> is outside
what #A allows` (`#A, #B allow` naming every issue declaring one), 20 such lines and then `  files: and
<k> more outside the allowed files`. It fails closed, NEEDS_DECISION, with `  files: #N's allowed files
can't be read: <why>` for a counting `Files:` line naming no backticked path or an empty, absolute, or
`..` one, and `  files: the thread of #N is cut off at 100 comments: its allowed files can't be read,
so a person looks` when #N's newest 100 comments hold no counting one and older ones went unread. A
counting comment edited after the PR opened (its lastEditedAt) holds it, NEEDS_DECISION, with `  files:
the allowance on #N changed after this pull request opened` (S-085-13, D-106). The maintainer's
answer above lifts the `files:` lines with the other asks, for the heads it covers; at any other
head, an answer to a question naming a head lifts each `files:` line whose file's own change (the
lines `git diff` adds and removes from each head's merge-base, as D-108 compares them) is the same
at both heads, keeps a file new or changed since with `, and changed since the answer at <sha7>`
after its line, and adds no `answered at <sha7>, and the change differs since` line when nothing is
left to ask (S-085-14, D-131); an answer on an issue given before the PR opened, or carried over a
rebase (S-055-20), lifts a `files:` line only so, and one to a question naming no head none; a
verdict written after the PR opened widens nothing.  An
issue whose body names an approved or built spec also allows the paths that spec's Behaviour or
Acceptance criteria write in code spans on the base, and a test file whose own change adds a test
named for one of its criteria (S-122-7, S-122-8, D-139). A
person's PR, and an agent's whose issues declare none or that names no issue, is judged as before.

An issue's open question (#1942): an open PR, whoever opened it, reads NEEDS_DECISION,
`  needs-decision: #N waits on its question`, while an issue it closes or builds part of
carries the `needs-decision` label and its newest needs-decision question (by the --bot-login or an
OWNER, MEMBER, or COLLABORATOR, as the answer below reads one) has no answer after it (a trusted
person's reply or the --bot-login's relay naming the maintainer, retro.py's answers_at), so a PR
can't settle in code the question put to the maintainer. The label and the thread come from the
issue threads the veto reads (no new read); an issue's thread cut off at 100 comments with no such
question among them holds it too. Only that answer, or the label coming off, lifts it: an answer
on the PR doesn't, nor does an outsider's comment on the issue, which neither asks nor answers.

A draft PR is read as DRAFT, whatever its checks, plan, or zones, and the gate reads neither its
files nor its zones (D-67). A person's draft belongs to them: it enters triage once marked ready.
A draft the --bot-login authored has no owner once its session ended (#914): its line says so, and
a gate session marks it ready once nothing it waits on is open, then runs the gate again.

The base branch (D-75): the gate reads the checks on its head commit, one read of the commit's
statuses (which names the commit) and one of its check runs, every attempt, once per base branch
and pass, and keeps the newest run per check as it does the PR's own (#962). A completed check
there that failed (not one queued or running, nor a cancelled, skipped, neutral, or stale one)
makes the verdict FAILED, `  base: red: <check> failed on <base>@<sha>`, save for the PR that
repairs it (spec 160): the `item repairs=<URL>` pair that opens shipmill's body, or the `read
repairs=<URL>` of the reading bound to a person's, never a `Repairs:` line; a workflow run's URL
names its every job, a job's or a check run's URL that one, a commit status's exact target URL
that status. A named failure prints `  base: repairs: ...` for the reviewer to check the claim. A
failure outside the code clears by re-running the failed run on the default
branch, and landing resumes once that run is green (#1310): a check run queued or running whose
previous attempt on the head (its check suite and name) failed reads `  base: pending: <check>
rerunning on <base>@<sha7>`, and a verdict that would otherwise read READY (or a later verdict
READY gives way to: UNREVIEWED, QUEUED) reads PENDING; a first attempt still running keeps the
verdict, as before, and a green rerun keeps it too.

A head behind its base (#1944): a PR that would otherwise read READY, past its review record, reads
BLOCKED, `  behind: the head lacks origin/<base> at <sha7>`, while its head lacks the base branch's
current head, the commit whose checks the gate read above: the base the PR targets, so a stacked
PR's is its dependency's branch. One read a PR and pass, `repos/<o>/<r>/compare/<tip>...<head>`
(`--jq .behind_by`), the tip's commits the head lacks; an answer that isn't a count stops the gate,
exit 2, so no head reads READY on it. Two PRs green on bases that lack each other turned main red
together (#1596, #1593): a PR merely behind is rebased, its CI runs on the result, and it lands on
the gate's next read. A head behind only by documentation is not held (D-151, #2342): when the
count isn't 0, one more read, `repos/<o>/<r>/compare/<head>...<tip>`, lists the files the base
changed since their merge-base, and when each of them, and a renamed file's old path, is
documentation as the review check below reads a path, no `behind:` line is written and no rebase
or new CI run is asked. A list of 300 files (GitHub's cap, so it may be cut), an empty one, or one
the gate can't read keeps the line, as one code path does.

A fork's approved pull request lands first (D-218, #3166): updating a fork's branch makes GitHub
hold its workflow run for a maintainer's approval, so a fork brought current falls behind again
whenever another PR lands before its approved run does. Before the behind check, a PR that would
otherwise read READY reads the open PRs into its base once a pass (`gh pr list --state open --base
<base> --json number,isCrossRepository,isDraft`) and, for each fork's PR not a draft, the gate's
read of it with its labels and closing issues (`gh pr view N`), once a pass. A fork's PR holds the
base while it is open, not a draft, not conflicting, waits on no person (a needs-decision,
role:maintainer or human label on it, or needs-decision on an issue it closes, `gh issue view
<url>`), its head has checks and none failed, its head's pull_request workflow runs
(`repos/<o>/<r>/actions/runs?head_sha=<head>&event=pull_request`, every page) are at least one
and none waits on approval (action_required: green checks another app writes prove no approval),
and its own judgment, this gate's on that read without this step, once a pass, reads READY or
PENDING only on checks still running, the READY-only steps (its review, the behind check, a
revert, an incident) run on it then too: a fork refused, blocked, asked about, never, or
unreviewed can't land itself, so it holds nothing (D-219, #3258). Neither does one that waits on an
item still open, by its waits-on record or its body's reading (S-160-23, #3385), whose states are
one more read: the watch parks it, so nobody lands it until then. The lowest-numbered such fork lands
first: every other PR into that base that would otherwise read READY reads QUEUED, `  queued:
fork #<n> lands first: its approved run at <sha7> holds every other landing and branch update
(D-218)`, code FORK_FIRST, with no `behind:` line, so no session lands it or updates its branch,
and `shipmill gh pr merge` refuses it without the land window's label (D-219); the fork itself reads on
as before. A list of 1000 open PRs (it may be cut) stops the gate. With a fork's PR open
there, the open PRs are an input no key names (spec 159); with none, the list changes no verdict.

A revert (spec 079): a PR the --bot-login authored whose body has a `Reverts #N` line (retro.py's
REVERTS), outside a fence, and the `item repairs=` pair, and that would otherwise read READY, reads
BLOCKED, `  revert: [autonomy] revert is <level>; a person merges it`, unless the default
branch's `[autonomy] revert` (read from its .github/shipmill.toml as REVIEW.md is; no config, or
no checkout, reads observe) is act. At act one read of the open shipmill-hold issues (`gh issue
list --label shipmill-hold`) is made for it, and an open hold reads act as propose, `  revert:
[autonomy] revert is act, propose under shipmill-hold #N; a person merges it`. Otherwise it is
judged as any PR: its review record, its plan, and its zones still apply, so it reads UNREVIEWED
or NEEDS_DECISION first when one of them holds it.

An open incident (#1481): when the default branch's .github/shipmill.toml (read as REVIEW.md is)
has [environments], a PR that would otherwise read READY reads BLOCKED, `  incident: #N is open on
<environment>'s latest deploy, <tag>: only a revert or a hotfix lands`, while an open issue labelled
its [operate] incident_label (`incident` by default) is open on an environment's latest deploy: it
was opened after that deploy started, or names its tag or commit as a whole word (an incident
operate opens names the bad tag and the rollback's on its hidden line). An incident from an earlier
deploy holds nothing. A revert lands through it (the App's, as above, or a PR titled `Revert "`), and
so does a hotfix (its base a hotfix/* branch, or release/X.Y when the config has [lanes.hotfix]).
Each environment's newest deployment (`repos/<o>/<r>/deployments?environment=<name>&per_page=1`) and
the open incidents (`gh issue list --label <label>`) are read once a pass, and only for a PR it would
hold; a repo without [environments], or no checkout, reads neither.

Closing keywords (D-76, D-79): a merge never closes an issue its PR is only part of, or one whose
check has not run. A commit's (gh pr view's) closing keyword counts as GitHub closes by it (#988):
any of close, closes, closed, fix, fixes, fixed, resolve, resolves, resolved as a whole word, in any
case, an optional colon, whitespace, then #N, or owner/repo#N or an issue's URL
https://github.com/owner/repo/issues/N naming the PR's own repo (#993; a /pull/N URL names
nothing), anywhere in its message, mid-line, in backticks, and in a fence too. The title is read by
triage_state.py's title_closes, the rule shipped.py reads too: a keyword anywhere outside a code
span, one naming owner/repo#N naming nothing, since the title is the squash commit's subject (D-96)
and reads as a commit (#987). The body closes by GitHub's closing references alone (its thread's
closingIssuesReferences, spec 160 E5), never a keyword's text, and the issue the PR builds part of
is the `item part_of=` pair opening shipmill's own body (`shipmill pr open --part-of`) or the `read
part_of=` reading of a person's, never a `Part of #N` line (E1). Whoever opened it, it is REFUSED,
`  refused: <the title or commit <sha7>> closes #N, which the pull request builds part of`, when
the title's or a commit's keyword names that issue, and `  refused: <the title, commit <sha7>, or
the body> closes #N, an open issue with a ## Check: link it with --part-of N instead` when one, or
a closing reference, names an open issue of the repo with a check, and `  refused: <where> closes
#N, an open pull request` when one names an open pull request of the repo other than
this one (#1321). The issues and pull requests are read in one GraphQL query, only when a keyword
names one, or a commit names owner/repo#N or a URL. Read from the text alone, a title or a commit
message that writes a Dependabot alert as #N (`Dependabot #N`, `Dependabot alert #N`, `Dependabot
alerts #N and #M`, in any case), which GitHub reads as the repo's issue or pull request #N, is
REFUSED, `  refused: <the title or commit <sha7>> writes Dependabot alert #N: write alert N or its
URL`, one line for each number.

A review of the merging head (spec 055): an agent's PR that changes code and would otherwise read
READY reads UNREVIEWED, `  unreviewed: no review of <sha7> on record; review it, then record it with
shipmill review record`, until a review record covers the judged head. A PR changes code unless
every file it touches is documentation: a path under docs/, or a name ending .md, .mdx, or .rst
with no folder named tests, test, fixtures, or fixture on its path (#2406), and none of them the
agents' instructions (under skills/, .claude/, or .claude-plugin/, or named CLAUDE.md, AGENTS.md,
or REVIEW.md), a renamed file's old path among them, read from the files API once every listed
path is documentation, and no spec's patch from that read adds a `status: built` line (#1486: that
line claims a feature finished; a spec whose patch GitHub omits reads as one); a person's PR needs
no record either. The records are read from `repos/<o>/<r>/pulls/<n>/reviews`, one paginated
read, only for such a PR: the --bot-login's review whose body's first line is `<!-- shipmill:review merge -->` or `<!--
shipmill:review refuse -->`, and an APPROVED review by an OWNER, MEMBER, or COLLABORATOR, not a
bot, whose body carries no agent marker. One covers the judged head when its commit_id is that
head or a head whose own change is the same, as for the maintainer's answer above. The
--bot-login's newest record that covers it counts: a refuse keeps the PR UNREVIEWED, `
unreviewed: the newest review of <sha7> on record refuses it on N confirmed finding(s); ...` when
the line right after its marker is exactly `<!-- shipmill:findings confirmed=N rejected=N minor=N
-->` (spec 075), else `  unreviewed: the newest review of <sha7> on record refuses it on findings
no second reviewer checked; ...`; a merge, with or without that line, or a person's approval, lets
it read READY. A merge record counts only when another session than any the commits name wrote it
(spec 118), checked in this order, the first that fails giving the line: its body names a writer,
`<!-- shipmill:writer <id> -->` before its first blank line, else `  unreviewed: the review of
<sha7> on record names no writer; ...`; the commits, read once a head from `repos/<o>/<r>/pulls/<n>/
commits` (only for such a record), number fewer than 250, else `  unreviewed: #<n> has 250
commits or more, ...`; no commit's message has the line `Shipmill-Session: <writer>` (in any
case), else `  unreviewed: the review of <sha7> on record is by session <writer>, which pushed
commit <c7> to it; ...`; and each commit of fewer than two parents names a session, else `
unreviewed: commit <c7> names no session, ...`. A record that fails reads as none: a person's
approval covering the head still lets it read READY.

The land window (spec 056): when the base's .github/shipmill.toml has [land.window], the gate
reads it with `shipmill --repo <checkout> window --json --ref <the base>`, run as `decide
classify` is, once per base branch and pass for every open PR there, and the labels of a PR
that would read READY with one `gh pr view N --json labels`; a PR into another branch than
the one the config was read from is not held (one window per repo, for PRs into the default
branch). A PR carrying one of its `labels` and none
of its `bypass_labels` that would otherwise read READY reads QUEUED: while the window is closed,
`  queued: held by the land window (<its held labels>); opens <YYYY-MM-DD HH:MM> <timezone>`,
and while it is open and `next_merge` is later than now, `  queued: spacing: the next held merge
after <HH:MM> <timezone>`. A red, pending, conflicting, refused, unreviewed, or
held-for-a-decision PR keeps that verdict: QUEUED only takes READY's place.

Exit codes: 0 every PR is ready; 1 a check failed, on the PR's head or the base's (D-75),
or gh failed; 3 a check is still pending, on the PR's head or a base check rerunning a failure
(#1310) (or --wait timed out); 4 a PR is not open, conflicts, or holds an unhandled veto
(#1309) or one a thread cut off at 100 comments can't place (#1330), or is the App's revert
below [autonomy] revert = "act" (spec 079), or an open incident on the latest deploy holds it
(#1481), or its head lacks its base's current head (#1944); 5 a PR needs the
maintainer's decision; 6 an agent's PR is refused for its plan, a spec PR names no open feature
issue, or a PR's closing keyword names the issue it builds part of, an open one with a ## Check (D-76), or an
open pull request, or its title or a commit writes a Dependabot alert as #N (#1321); 7 a PR only
the maintainer merges, by hand (a `never` zone); 8 a draft PR (D-67); 9 an agent's code PR no review record
covers (spec 055); 10 a held PR waits for the land window or its spacing (spec 056), or for a fork's
approved PR to land first (D-218); 2 bad
arguments, a base branch the checkout lacks, a git failure, a REVIEW.md, docs/product.md, or
config the gate can't read, a compare of the base's head with the PR's that isn't a count
(#1944), or a `shipmill decide classify` or `shipmill window` that fails or prints what the gate
can't read. With several PRs the exit code is
the worst verdict's, ranked 0, 1, 3, 10, 9, 4, 8, 5, 7, 6.

--wait polls while the worst verdict is PENDING, or is NEEDS_DECISION and a NEEDS_DECISION PR has
a check still pending on its own head (#1028): the question waits until its CI finished, and the
exit code and its ranking stay as above. A base check is pending only while it reruns a failure
(#1310), a PR with no checks has none pending, and every other verdict, UNREVIEWED and QUEUED
too, stops the wait. A PR whose head ran no checks at all reads PENDING with a `no checks: none
ran on <sha7>` line (#1776): a repository that runs no CI on pull requests stays PENDING, so
--wait polls it until its timeout. Between its judgments it polls cheaply (#2790): a conditional
read (If-None-Match) of each PR, its head's check runs and commit statuses, and each base branch
head's, which GitHub answers 304 Not Modified while nothing changed, spending no rate limit. The
next judgment, every read above, runs only once one of them moved, or at the timeout, so the
verdict it prints is always a full judgment's.

--json (spec 154) prints, after the last pass, one object in place of the lines: `ok`, `operation`
pr-gate, `exit`, and `prs`, each PR's `number`, `verdict`, `exit`, `state`, `mergeable`, `base`,
`head`, `lines` (the lines above, byte for byte), and `refusals`, each condition that keeps it from
READY with its `code`, `rule`, `message`, `fix`, and `next` (you, maintainer, or gate: whose step
it is): first those its verdict line names (state=, then mergeable=), then one for each line that
refuses something, in the order they print. Nothing goes to stderr, and the exit code is the same;
a state it can't judge, or a gh failure, prints `prs` empty and one FAILED refusal.

Spec 159: once its last pass is done and before it prints, a run keeps each pull request's verdict
in the checkout's item cache (its `verdicts` table, --no-cache or not) under a key of every input
its judgment read: the pull request, its head and the head's check rollup, its updatedAt, the
updatedAt of each issue whose thread or state it read, its base branch's head and rollup, the
policy commit, shipmill's version with `decide classify`'s command, and --bot-login, --agent and
--tool. The verdict is the one reached before the land window's step, with the held labels and the
window's last held merge, so a reader applies the window at its own clock (`model.queued`, the one
window rule). A judgment that read an input no key names (a deployment, a collaborator's
permission, the open shipmill-hold issues, an open fork's PR (D-218), a thread cut off at 100
comments, a compare of 300 files, a read without its updatedAt, a draft or closed pull request)
keeps nothing, nor does a run with --park, a run from a source checkout, or one whose cache can't
be opened for writing. It never reads a kept verdict, and keeping one changes no line, no --json
and no exit code.
"""

# Moved here from skills/github-pr-triage/scripts/pr_gate.py as it was (spec 148, S-148-9); that file
# keeps the guard and the shim, so a reader that loads it by its path gets this module's names

import argparse
import contextvars
import fnmatch
import functools
import importlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
from collections import Counter
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timezone
from pathlib import Path, PurePosixPath
from types import ModuleType
from typing import Any, NoReturn, Self, TextIO

import shipmill
from shipmill import (
    agent_marker,
    item_marks,
    item_rules,
    land_window,
    marker_text,
    model,
    question_family,
    readings,
    review_marks,
    thread_marks,
    verdicts,
)
from shipmill.domain import author as author_rules
from shipmill.domain.grammar import BACKTICKED, FILES_LINE
from shipmill.domain.measures.weekly import covered
from shipmill.errors import ReleaseError
from shipmill.forge import permission
from shipmill.operations import Code, Next, Refusal
from shipmill.ops.spec_approval import becomes_approved
from shipmill.question_family import is_question
from shipmill.script_commands import SCRIPT, child
from shipmill.scripts import gh_call as gh_call  # base_red.py runs gh through it too

GREEN = {"SUCCESS", "NEUTRAL", "SKIPPED"}
READY, FAILED, PENDING, BLOCKED, NEEDS_DECISION, REFUSED, MAINTAINER_ONLY, DRAFT = 0, 1, 3, 4, 5, 6, 7, 8
UNREVIEWED = 9  # an agent's code PR no review record covers (spec 055)
QUEUED = 10  # a held PR outside the land window or inside its spacing (spec 056)
VERDICT_NAMES = {
    READY: "READY",
    FAILED: "FAILED",
    PENDING: "PENDING",
    QUEUED: "QUEUED",
    BLOCKED: "BLOCKED",
    NEEDS_DECISION: "NEEDS_DECISION",
    REFUSED: "REFUSED",
    MAINTAINER_ONLY: "MAINTAINER_ONLY",
    DRAFT: "DRAFT",
    UNREVIEWED: "UNREVIEWED",
}
# the worst verdict last: MAINTAINER_ONLY ranks above NEEDS_DECISION and below REFUSED (spec 030); DRAFT
# ranks above BLOCKED and below the verdicts that ask something of the maintainer (D-52, kept by D-67);
# QUEUED (spec 056) and UNREVIEWED (spec 055) rank between PENDING and BLOCKED, QUEUED first: it
# only waits, an unreviewed PR waits on a review
RANK = (READY, FAILED, PENDING, QUEUED, UNREVIEWED, BLOCKED, DRAFT, NEEDS_DECISION, MAINTAINER_ONLY, REFUSED)

# github-issue-triage's specs.py: same-approval compares a spec PR's answered and judged heads (D-81),
# its command run in a child in the checkout it compares in (S-148-9: no path to a script)
SPECS_COMMAND = child(SCRIPT, "specs")
CONFIG = ".github/shipmill.toml"
REVERT_LEVELS = ("observe", "propose", "act")  # [autonomy] revert, observe by default (spec 079)
HOLD_LABEL = "shipmill-hold"  # shipmill's autonomy.HOLD_LABEL
INCIDENT_LABEL = "incident"  # the default of [operate] incident_label (#1481)
INCIDENT_LIMIT = 1000  # the open incidents read; as many stops the gate rather than judging a partial list
REVERT_TITLE = 'Revert "'  # GitHub's own revert pull request's title (#1481)
HOTFIX_BRANCH = re.compile(r"hotfix/.+")  # a hotfix's base branch, whatever the config (#1481)
RELEASE_BRANCH = re.compile(r"release/[0-9]+\.[0-9]+")  # the [lanes.hotfix] lane's branch, release/X.Y

DIRECTION = "docs/product.md"
DIRECTION_DIR = "docs/product/"
REVIEW = "REVIEW.md"
PROTECTED = "Protected areas"
LIST_SECTIONS = {"Users": "U", "Goals": "G", "Non-goals": "N", "Quality bar": "Q"}
DIRECTION_SECTIONS = ("Mission", *LIST_SECTIONS)
PLAN_FIELDS = ("Serves", "Files", "Order", "Proof")
QUALITY_BAR = "quality bar"

_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_ITEM = re.compile(r"^- ([A-Za-z]+)-([1-9][0-9]*): \S.*$")
_MEASURE = re.compile(r"^  measure: \S.*$")  # a goal's measure line (spec 027)
_SERVES = re.compile(r"^  serves: \S.*$")  # a component goal's serves line (spec 071)
_MOVED = re.compile(r"^See \[([^\]]+)\]\(product/([A-Za-z0-9][A-Za-z0-9_-]*\.md)\)\.$")
_PROTECTED_ITEM = re.compile(r"- `([^`]*)`: (\S.*)")
_PLAN_FIELD = re.compile(r"^\s*(?:[-*]\s+)?(" + "|".join(PLAN_FIELDS) + r"):(.*)$")
_GOAL = re.compile(r"G-[1-9][0-9]*")
_QUALITY = re.compile(r"Q-[1-9][0-9]*")
# `quality bar (Q-4, Q-6)` in a `Serves:` line, read before the line is split on commas (#1016)
_QUALITY_IDS = re.compile(r"quality bar \(([^()]*)\)")
# a check's startedAt: seconds, an optional fraction, and a zone, Z or an offset (#962)
TIMESTAMP = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]+))?(Z|[+-][0-9]{2}:[0-9]{2})"
)
# a changed file's path that is a spec file, as specs.py's NAME names one, under docs/specs/ (spec 053)
SPEC_PATH = re.compile(r"docs/specs/[0-9]{3,}-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
SPEC_BUILT = re.compile(r"\+status: built")  # a patch's added line setting a spec built, as specs.py's STATUS reads it
NO_ISSUE = (
    "names no feature issue: open it with the `spec open` command, or record the reading of a person's body "
    "(`readings record <PR> --of body ... spec_for=#N`) for the open issue it specifies"
)
# shipmill's own body (D-62), which holds no prose to record a reading of (#3441): what clears it
# depends on whether `spec adopt` can write the pair into it
ADOPT = (
    "names no feature issue: no `item spec_for=` pair opens its body; run `spec adopt`, which checks the spec and the "
    "issue its `Spec for #N` line names and writes the pair"
)
NOT_OPEN = (
    "names no feature issue: the `item spec_for=` pair that opens its body names no open issue of the repo; reopen "
    "that issue, or open the spec's pull request for another with `spec open`"
)
NOT_THE_APPS = (
    "names no feature issue: its body carries the agent marker with no `item spec_for=` pair, and shipmill's App "
    "didn't open it, so no command writes the pair; open the spec's pull request with `spec open`"
)
GRAPHQL_INT = 2**31 - 1  # an issue number past it is no issue, and GraphQL refuses the query
# a base check that finished so is not red: the PR's green, and a run cancelled or gone stale (D-75)
NOT_RED = GREEN | {"CANCELLED", "STALE"}
# the ids an Actions or check run URL names, as a repairs= URL names the failed base run
_ACTIONS_URL = re.compile(r"https://[^/]+/[^/]+/[^/]+/actions/runs/([0-9]+)(?:/job/([0-9]+)|/attempts/[0-9]+)?/?")
_CHECK_RUN_URL = re.compile(r"https://[^/]+/[^/]+/[^/]+/runs/([0-9]+)/?")


class GateError(Exception):
    """A state the gate can't judge: it stops with exit 2 and the message"""


class Reason(str):
    """A reason line's text with the code --json gives it (spec 154): a str, so the line prints
    as it always has, and the code rides beside it from where the reason is found; so does the
    command that clears it when that isn't the code's own, "" for none (refusals)"""

    code: Code
    fix: str | None

    def __new__(cls, code: Code, text: str, fix: str | None = None) -> Self:
        made = super().__new__(cls, text)
        made.code = code
        made.fix = fix
        return made


@dataclass(frozen=True)
class Check:
    name: str
    done: bool
    conclusion: str
    # a pending check's own word, its pending line's suffix (#1014): queued, running since HH:MM
    # UTC, or a status context's pending; a queued check waits, it isn't stalled
    waits: str = ""


@dataclass(frozen=True)
class Gate:
    number: int
    state: str
    mergeable: str
    base: str
    head: str  # the full headRefOid it judged, the verdict line's head= for --match-head-commit (#1017)
    checks: tuple[Check, ...]
    refused: tuple[str, ...] = ()  # why an agent's PR is refused for its plan, or any PR for its closers (D-76)
    asks: tuple[str, ...] = ()  # why the PR waits on the maintainer
    never: tuple[str, ...] = ()  # the never zones: only the maintainer merges it, by hand (spec 030)
    notices: tuple[str, ...] = ()  # the notify zones: decided without waiting, the verdict kept
    draft: bool = False  # a person's is theirs until marked ready (D-67)
    spec: tuple[str, ...] = ()  # why a spec PR is refused: it names no open feature issue (spec 053)
    own: bool = False  # a draft the --bot-login authored: a gate session marks it ready (D-67, #914)
    base_red: tuple[str, ...] = ()  # the base head's failed checks the PR doesn't repair (D-75)
    base_repairs: tuple[str, ...] = ()  # the ones it repairs (repairs_of), for the reviewer to check
    base_pending: tuple[str, ...] = ()  # the base head's checks rerunning after a failure, not green yet (#1310)
    unreviewed: str = ""  # why an agent's code PR that reads READY otherwise has no review record (spec 055)
    queued: tuple[str, ...] = ()  # why a held PR waits for the land window or its spacing (spec 056)
    vetoes: tuple[str, ...] = ()  # the unhandled vetoes of a decision taken at notify (D-48, #1309)
    # a text owed a reading with none bound, or a malformed marker line, on it or its issues (S-160-13)
    unread: tuple[str, ...] = ()
    spec_asks: tuple[str, ...] = ()  # the approved specs it changes past format: the answer lifts them (#1311)
    revert: str = ""  # why the App's revert PR waits for a person below [autonomy] revert = "act" (spec 079)
    incidents: tuple[str, ...] = ()  # the open incidents on the latest deploy that hold it (#1481)
    files: tuple[str, ...] = ()  # an agent's changed files its issues don't allow, or why that can't be read (spec 085)
    carried: str = ""  # the answer carried over a rebase that only brought main's changes (S-055-20, D-108)
    behind: str = ""  # why an otherwise READY head lacks its base branch's current tip (#1944)
    questions: tuple[str, ...] = ()  # the issues it names that wait on their question: only it lifts them (#1942)
    # --park: how a MAINTAINER_ONLY PR (#2341), or a reviewed one with no checks in a repo without
    # pull-request CI (#2712), was parked for the maintainer
    parked: str = ""

    @property
    def verdict(self) -> int:
        if self.state != "OPEN":
            return BLOCKED
        if self.draft:
            return DRAFT
        if self.mergeable == "CONFLICTING" or self.vetoes or self.unread:
            return BLOCKED
        if self.refused or self.spec:
            return REFUSED
        if self.never:
            return MAINTAINER_ONLY
        if self.asks or self.spec_asks or self.files or self.questions:
            return NEEDS_DECISION
        if self.base_red or any(c.done and c.conclusion not in GREEN for c in self.checks):
            return FAILED
        if (
            not self.checks
            or any(not c.done for c in self.checks)
            or self.mergeable != "MERGEABLE"
            or self.base_pending
        ):
            return PENDING
        if self.unreviewed:
            return UNREVIEWED
        if self.behind or self.revert or self.incidents:  # only an otherwise READY PR carries them (#1944, spec 079)
            return BLOCKED
        if self.queued:  # QUEUED only takes READY's place (spec 056)
            return QUEUED
        return READY


@dataclass(frozen=True)
class Protected:
    glob: str
    why: str
    file: str  # the REVIEW.md that lists it

    def covers(self, path: str) -> bool:
        """The glob from the repo's root, or, in a subdirectory's REVIEW.md, from its folder
        too (`shipmill review protect --dir` writes it so); matching more is the safe side"""
        folder = self.file[: -len(REVIEW)]
        inner = path[len(folder) :] if folder and path.startswith(folder) else None
        return matches(self.glob, path) or (inner is not None and matches(self.glob, inner))


@dataclass(frozen=True)
class Base:
    """What the default branch holds: the direction's ids (None without docs/product.md),
    every REVIEW.md, read for the files a PR changes, and whether its config has [agents]
    (spec 030: then `shipmill decide classify` at ref names the zones)"""

    ids: frozenset[str] | None
    reviews: dict[str, str]  # REVIEW.md path -> its text
    agents: bool = False
    ref: str | None = None  # the ref it was read at
    # the users [agents.roles] maintainer lists, lowercased; none: a login with admin on the repo is
    # the maintainer (a relayed answer counts only when it names one, spec 055)
    maintainers: frozenset[str] = frozenset()
    window: bool = False  # the config has [land.window]: `shipmill window` reads it (spec 056)
    revert: str = "observe"  # the config's [autonomy] revert (spec 079)
    environments: tuple[str, ...] = ()  # the config's [environments], whose latest deploys an incident holds (#1481)
    incident_label: str = INCIDENT_LABEL  # the config's [operate] incident_label
    hotfix_lane: bool = False  # the config has [lanes.hotfix]: a PR into release/X.Y is a hotfix
    config: str | None = None  # its .github/shipmill.toml, whose lanes' release workflows base_head reads (#1485)
    fragments: str | None = None  # the config's [changelog] fragments folder (spec 013), covered by any allowance

    def protected(self, files: tuple[str, ...]) -> list[Protected]:
        wanted = {REVIEW}
        for path in files:
            parts = path.split("/")[:-1]
            wanted.update("/".join(parts[: i + 1]) + "/" + REVIEW for i in range(len(parts)))
        found: list[Protected] = []
        for name in sorted((n for n in self.reviews if n in wanted), key=lambda n: (n.count("/"), n)):
            found.extend(protected_areas(self.reviews[name], name))
        return found


def check_of(entry: dict[str, Any]) -> Check:
    """A CheckRun (status, conclusion) or a StatusContext (state)"""
    if "state" in entry and "status" not in entry:
        state = str(entry["state"])
        pending = state == "PENDING"
        return Check(str(entry.get("context", "?")), not pending, state, "pending" if pending else "")
    status = str(entry.get("status", ""))
    done = status == "COMPLETED"
    return Check(str(entry.get("name", "?")), done, str(entry.get("conclusion") or ""), "" if done else waits_of(entry))


def waits_of(entry: dict[str, Any]) -> str:
    """What a CheckRun not completed does, from its own status and startedAt: running since
    its start, else its status (queued, waiting, ...) lowercased"""
    status = str(entry.get("status", ""))
    if status != "IN_PROGRESS":
        return status.lower() or "pending"
    started = started_of(entry)
    if started is None:
        return "running"
    return f"running since {started.astimezone(timezone.utc).strftime('%H:%M UTC')}"  # noqa: UP017 (3.10)


def started_of(entry: dict[str, Any]) -> datetime | None:
    """When the entry started, as gh gives it for both shapes (a StatusContext's createdAt);
    None when it hasn't (missing, or gh's zero time for a queued run)"""
    raw = entry.get("startedAt")
    if raw is None or raw == "":
        return None
    started = moment(raw, "a check's startedAt")
    return None if started.year == 1 else started


def moment(raw: object, what: str) -> datetime:
    """A GitHub timestamp, with its zone; anything else stops the gate"""
    found = TIMESTAMP.fullmatch(raw) if isinstance(raw, str) else None
    if found is None:
        raise GateError(f"{what} is not a timestamp: {raw!r}")
    seconds, fraction, zone = found.groups()
    # Python 3.10's fromisoformat takes neither Z nor a fraction other than 3 or 6 digits
    micro = "." + (fraction + "000000")[:6] if fraction else ""
    try:
        return datetime.fromisoformat(seconds + micro + ("+00:00" if zone == "Z" else zone))
    except ValueError as error:
        raise GateError(f"{what} is not a timestamp: {raw!r}") from error


def newest_checks(rollup: Iterable[dict[str, Any]]) -> tuple[Check, ...]:
    return tuple(check_of(entry) for entry in newest_entries(rollup))


def key_of(entry: dict[str, Any]) -> tuple[str, ...]:
    """Which check an entry is a run of: a CheckRun's (workflowName, name), a StatusContext's context"""
    if "state" in entry and "status" not in entry:
        return ("status", str(entry.get("context", "?")))
    return ("run", str(entry.get("workflowName") or ""), str(entry.get("name", "?")))


def newest_entries(rollup: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """One check per CheckRun (workflowName, name) or StatusContext context: a head checked
    twice (a PR closed and reopened) lists both runs, and only the newest counts (#962). The
    later start wins; without both starts the later rollup entry does, except that a run
    not started and not done is never replaced by a started one, so a run in flight is
    never hidden behind an older pass wherever the rollup lists it"""
    newest: dict[tuple[str, ...], tuple[datetime | None, dict[str, Any]]] = {}
    for entry in rollup:
        key = key_of(entry)
        started = started_of(entry)
        kept = newest.get(key)
        if kept is None or started is None:
            newest[key] = (started, entry)
        elif kept[0] is None:
            if check_of(kept[1]).done:
                newest[key] = (started, entry)
        elif started >= kept[0]:
            newest[key] = (started, entry)
    return [entry for _, entry in newest.values()]


def sections(text: str) -> list[tuple[int, str | None, list[tuple[int, str]]]]:
    """Split at level-one and level-two headings outside fenced code, as review.py does; the
    first entry, level 0 and headed None, holds the text before the first heading"""
    found: list[tuple[int, str | None, list[tuple[int, str]]]] = [(0, None, [])]
    fence: str | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        opened = _FENCE.match(line)
        if fence is not None:
            if opened is not None and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence):
                fence = None
        elif opened is not None:
            fence = opened.group(1)
        else:
            heading = _HEADING.match(line)
            if heading is not None and len(heading.group(1)) <= 2:
                found.append((len(heading.group(1)), (heading.group(2) or "").strip(), []))
                continue
        found[-1][2].append((number, line))
    return found


def protected_areas(text: str, file: str) -> list[Protected]:
    """A REVIEW.md's Protected areas items, with review.py's line rule; a line that breaks
    it stops the gate, since a glob it can't read could guard anything"""
    found: list[Protected] = []
    for _, heading, body in sections(text):  # a level-one heading counts too, as in review.py
        if heading != PROTECTED:
            continue
        for number, line in body:
            if not line.strip():
                continue
            item = _PROTECTED_ITEM.fullmatch(line)
            if item is None or not item.group(1) or item.group(1) != item.group(1).strip():
                raise GateError(
                    f"{file}:{number}: a Protected areas item is one line ``- `<glob>`: <why>``; "
                    "fix it on the default branch (`shipmill review check`)"
                )
            found.append(Protected(item.group(1), item.group(2).strip(), file))
    return found


def matches(glob: str, path: str) -> bool:
    """fnmatch, where `*` also matches `/`, or the path sits under the glob's directory"""
    stem = glob.rstrip("*").rstrip("/")
    return path == glob or fnmatch.fnmatchcase(path, glob) or (bool(stem) and path.startswith(stem + "/"))


def direction_ids(read: Callable[[str], str | None]) -> frozenset[str]:
    """Every item id docs/product.md lists, moved sections followed; a list line that isn't
    `- <prefix>-<n>: <text>` with its section's prefix, or a broken link, stops the gate; a
    goal's `  measure: ...` line right under its item line (spec 027), and its `  serves: ...`
    line right under that or its item line (spec 071), are skipped. `shipmill product check`
    holds the full grammar"""
    text = read(DIRECTION)
    if text is None:
        raise GateError(f"no {DIRECTION} on the default branch")
    ids: set[str] = set()
    for level, heading, body in sections(text):
        if level < 2:  # the text before the name, and the name
            continue
        if heading not in DIRECTION_SECTIONS:
            raise GateError(f"{DIRECTION}: `## {heading}` is not a direction heading; run `shipmill product check`")
        prefix = LIST_SECTIONS.get(heading)
        if prefix is None:
            continue
        lines = [(n, line.rstrip()) for n, line in body if line.strip()]
        file, listed = DIRECTION, body
        if len(lines) == 1 and lines[0][1].startswith("See ["):
            moved = _MOVED.match(lines[0][1])
            if moved is None or moved.group(1) != heading:
                raise GateError(f"{DIRECTION}:{lines[0][0]}: a broken `See [...]` line; run `shipmill product check`")
            file = DIRECTION_DIR + moved.group(2)
            linked = read(file)
            if linked is None:
                raise GateError(f"{DIRECTION}:{lines[0][0]}: {file} doesn't exist; run `shipmill product check`")
            parts = sections(linked)
            heads = [(lv, h) for lv, h, _ in parts[1:]]
            if heads != [(2, heading)] or any(line.strip() for _, line in parts[0][2]):
                raise GateError(f"{file} holds only `## {heading}`; run `shipmill product check`")
            listed = parts[1][2]
        # the lines the next may be: a goal's measure line, then its serves line, read no more from
        follows: tuple[re.Pattern[str], ...] = ()
        for number, raw in listed:
            line = raw.rstrip()
            if not line.strip():
                follows = ()
                continue
            tail = next((i for i, form in enumerate(follows) if form.match(line)), None)
            if tail is not None:  # specs 027 and 071
                follows = follows[tail + 1 :]
                continue
            item = _ITEM.match(line)
            if item is None or item.group(1) != prefix:
                raise GateError(f"{file}:{number}: not a `- {prefix}-<n>: <text>` item; run `shipmill product check`")
            ids.add(f"{prefix}-{item.group(2)}")
            follows = (_MEASURE, _SERVES) if prefix == "G" else ()
    return frozenset(ids)


def plan_fields(body: str) -> dict[str, list[str]] | str:
    """The `## Plan` section's field lines, each field's values in order, or why there is no one
    section to read them from"""
    plans = [lines for level, heading, lines in sections(body) if level == 2 and heading == "Plan"]
    if not plans:
        return "no `## Plan` section; an agent's pull request carries its plan (Serves, Files, Order, Proof)"
    if len(plans) > 1:
        return "a second `## Plan` section; the body holds one"
    fields: dict[str, list[str]] = {}
    for _, line in plans[0]:
        field = _PLAN_FIELD.match(line)
        if field is not None:
            fields.setdefault(field.group(1), []).append(field.group(2).strip())
    return fields


def plan_serves(body: str) -> str | None:
    """The plan's one non-empty `Serves:` line, or None when plan_problems refuses it for that line"""
    fields = plan_fields(body)
    if isinstance(fields, str) or len(fields.get("Serves", [])) != 1:
        return None
    return fields["Serves"][0] or None


def plan_problems(body: str, ids: frozenset[str]) -> list[str]:
    """Why a PR body's plan doesn't hold: no `## Plan` section, a missing field, or a
    `Serves:` naming something other than listed goal ids, `quality bar`, or listed quality-bar
    ids, alone (`Q-6`) or in `quality bar (Q-4, Q-6)`"""
    fields = plan_fields(body)
    if isinstance(fields, str):
        return [fields]
    problems = [f"the plan has no `{name}:` line" for name in PLAN_FIELDS if name not in fields]
    problems += [f"the plan has {len(v)} `{k}:` lines; it holds one" for k, v in fields.items() if len(v) > 1]
    serves = fields.get("Serves", [""])[0]
    if "Serves" in fields and not serves:
        problems.append(f"`Serves:` is empty; it names goal ids from {DIRECTION}, `{QUALITY_BAR}`, or quality-bar ids")
    grouped = [part.strip() for found in _QUALITY_IDS.finditer(serves) for part in found.group(1).split(",")]
    for name in (part.strip() for part in _QUALITY_IDS.sub(QUALITY_BAR, serves).split(",") if serves):
        if name == QUALITY_BAR:
            continue
        if not (_GOAL.fullmatch(name) or _QUALITY.fullmatch(name)):
            problems.append(
                f"`Serves:` names {name!r}; it names goal ids (G-n), `{QUALITY_BAR}`, or quality-bar ids (Q-n)"
            )
        elif name not in ids:
            problems.append(f"`Serves:` names {name}, which {DIRECTION} doesn't list")
    for name in grouped:
        if not _QUALITY.fullmatch(name):
            problems.append(f"`Serves:` names {name!r} in `{QUALITY_BAR} (...)`; it holds quality-bar ids (Q-n)")
        elif name not in ids:
            problems.append(f"`Serves:` names {name}, which {DIRECTION} doesn't list")
    return problems


def direction_edits(files: Iterable[str]) -> list[str]:
    """The files that edit the product's direction, docs/product.md or one under docs/product/,
    which only the maintainer changes (D-34); fleet.py queue reads a spec PR's by it too"""
    return [f for f in files if f == DIRECTION or f.startswith(DIRECTION_DIR)]


def unfenced(text: str) -> list[str]:
    """The lines of a body outside fenced code, with sections()' fence rule"""
    found: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        opened = _FENCE.match(line)
        if fence is not None:
            if opened is not None and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence):
                fence = None
        elif opened is not None:
            fence = opened.group(1)
        else:
            found.append(line)
    return found


def spec_refs(body: str, reading: model.Marker | None = None) -> list[tuple[str | None, int]]:
    """The issue a spec pull request is for, its owner/repo (None for a plain #N) and number:
    shipmill's own body (D-62) names it by the `item spec_for=` pair that opens it as spec open
    writes it (spec 160); a person's body by the `read spec_for=` of the reading bound to it
    (body_reading), read against item_marks.HOME as the pair is. A `Spec for` line counts for
    nothing"""
    if item_marks.signed(body):
        own = item_marks.spec_for(body)
        return [] if own is None else [own]
    ref = None if reading is None else reading.values.get("spec_for")
    if not isinstance(ref, model.ItemRef):
        return []
    return [(None if ref.repo == item_marks.HOME else ref.repo, ref.number)]


def thread_reading(threads: Callable[[], tuple[dict[str, Any], Issues]], bot_login: str | None) -> model.Marker | None:
    """body_reading of the thread threads reads, read when first asked (spec_problems)"""
    return body_reading(threads()[0], bot_login)


def body_reading(thread: dict[str, Any] | None, bot_login: str | None) -> model.Marker | None:
    """The reading bound to the pull request's body (spec 160 section 3), from its thread's read,
    which gives its body and comments; its refs read against item_marks.HOME, so a plain #N reads
    as the pull request's own repo. None without a thread or a reading"""
    return None if thread is None else readings.node_reading(thread, item_marks.HOME, bot_login)


# What runs the gate's gh calls and its `uvx shipmill` calls (classify, window, roles, --park's edit):
# a command and the env it runs with (None: the gate's own) to its result. main's execute sets it for
# its run, so a test runs the gate in-process with a stand-in (#2513); unset, each runs as a process
Execute = Callable[[list[str], "dict[str, str] | None"], "subprocess.CompletedProcess[str]"]
EXECUTE: contextvars.ContextVar[Execute | None] = contextvars.ContextVar("pr_gate_execute", default=None)
# the wait before a transient gh read's rerun: main's pause sets it, so a test waits for none (#3141)
PAUSE: contextvars.ContextVar[Callable[[float], None]] = contextvars.ContextVar("pr_gate_pause", default=time.sleep)


def gh_run(cmd: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """A gh call through gh_call.run, its rerun rules kept, by main's execute when given; its
    ledger line names this script as its caller (S-155-2)"""
    execute = EXECUTE.get()
    if execute is None:
        return gh_call.run(cmd, env=env, pause=PAUSE.get(), caller=gh_call.script_caller("pr_gate.py", env))
    return gh_call.run(cmd, env=env, execute=lambda words: execute(words, env), pause=PAUSE.get())


def tool_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """A `uvx shipmill` call, by main's execute when given; FileNotFoundError when uvx isn't found"""
    execute = EXECUTE.get()
    if execute is None:
        return subprocess.run(cmd, capture_output=True, text=True)
    return execute(cmd, None)


def run(cmd: list[str], what: str) -> str:
    proc = gh_call.run(cmd)
    if proc.returncode != 0:
        raise GateError(f"{what} failed: {proc.stderr.strip()}")
    return proc.stdout


def git(checkout: str, *args: str) -> str:
    return run(["git", "-C", checkout, *args], f"git {args[0]} in {checkout}")


NO_BASE = Base(None, {})  # nothing to read: the gate judges CI alone, as before spec 024


def quiet(checkout: str, *args: str) -> str | None:
    """A git call whose failure is an answer (no such ref, not a checkout): its output or None"""
    proc = subprocess.run(["git", "-C", checkout, *args], capture_output=True, text=True)
    return proc.stdout.strip() if proc.returncode == 0 else None


def same_repo(url: str, repo: str) -> bool:
    """Whether origin's URL names -R's [HOST/]OWNER/NAME; GitHub's names ignore case"""
    tail = re.split(r"[:/]", re.sub(r"(\.git)?/*$", "", url.lower()))[-2:]
    return tail == repo.lower().strip("/").split("/")[-2:]


class Bases:
    """The default branch's REVIEW.md files and direction, read once per ref. Outside a git
    checkout, or in a checkout of another repo than -R names, there is nothing to read"""

    def __init__(self, checkout: str | None, repo: str | None, cwd: str = ".", err: TextIO | None = None) -> None:
        """Without --checkout, cwd: the gate's own by default; err, where its note goes"""
        self.checkout = checkout or cwd
        self.read: dict[str, Base] = {}
        self.inside = quiet(self.checkout, "rev-parse", "--is-inside-work-tree") == "true"
        if not self.inside and checkout is not None:
            raise GateError(f"--checkout {checkout} is not a git checkout")
        if self.inside and repo:
            url = quiet(self.checkout, "remote", "get-url", "origin") or ""
            if not same_repo(url, repo):
                print(
                    f"note: {self.checkout} is not a checkout of {repo}; REVIEW.md and the direction unread",
                    file=err or sys.stderr,
                )
                self.inside = False
        self.default = (
            quiet(self.checkout, "symbolic-ref", "--short", "refs/remotes/origin/HEAD") if self.inside else None
        )

    def base(self, base_branch: str) -> Base:
        """origin/HEAD, or the PR's own base branch at origin when origin/HEAD isn't set"""
        if not self.inside:
            return NO_BASE
        ref = self.default or f"origin/{base_branch}"
        if ref not in self.read:
            if quiet(self.checkout, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") is None:
                raise GateError(
                    f"neither origin/HEAD nor {ref} is in {self.checkout}: run `git -C {self.checkout} fetch origin`"
                )
            self.read[ref] = read_base(self.checkout, ref)
        return self.read[ref]


def read_base(checkout: str, ref: str) -> Base:
    names = [n for n in git(checkout, "ls-tree", "-r", "-z", "--name-only", ref).split("\0") if n]
    tree = set(names)

    def read(path: str) -> str | None:
        return git(checkout, "show", f"{ref}:{path}") if path in tree else None

    reviews = {n: git(checkout, "show", f"{ref}:{n}") for n in names if n.rsplit("/", 1)[-1] == REVIEW}
    ids = direction_ids(read) if DIRECTION in tree else None
    config = read(CONFIG)
    where = f"{CONFIG} at {ref}"
    agents = config is not None and has_agents(config, where)
    maintainers = frozenset() if config is None else maintainer_users(config, where)
    window = config is not None and has_land_window(config, where)
    revert = REVERT_LEVELS[0] if config is None else revert_level(config, where)
    environments, label, hotfix = ((), INCIDENT_LABEL, False) if config is None else operations(config, where)
    fragments = None if config is None else fragments_folder(config, where)
    return Base(ids, reviews, agents, ref, maintainers, window, revert, environments, label, hotfix, config, fragments)


def fragments_folder(text: str, where: str) -> str | None:
    """The config's [changelog] fragments folder (spec 013), whose files every pull request may add
    (spec 085); None when it sets none, or names no folder relative to the repo's root as
    changelog_guard.py reads one, so no file is covered by it: the safe side. On Python 3.10, without
    tomllib, a plain string key of a plain [changelog] table is read"""
    ws = watch_state()
    if ws.tomllib is None:
        folder: object = ws.toml_string(ws.toml_tables(text).get("changelog", ""), "fragments")
    else:
        try:
            raw = ws.tomllib.loads(text)
        except ws.tomllib.TOMLDecodeError as exc:
            raise GateError(f"{where}: {exc}") from None
        table = raw.get("changelog")
        folder = table.get("fragments") if isinstance(table, dict) else None
    if not isinstance(folder, str) or not folder or folder == ".":
        return None
    posix = PurePosixPath(folder)
    if posix.is_absolute() or ".." in posix.parts or posix.as_posix() != folder:
        return None
    return folder


def operations(text: str, where: str) -> tuple[tuple[str, ...], str, bool]:
    """The config's [environments] names, its [operate] incident_label (read only when it has
    environments), and whether it has [lanes.hotfix] (#1481), read as watch_state.py reads them:
    a form it can't read stops the gate"""
    ws = watch_state()
    policy = Path(where)
    try:
        if ws.tomllib is None:
            envs = ws.environments_310(text, policy)
            label = ws.incident_label_310(text, policy) if envs else INCIDENT_LABEL
            hotfix = "lanes.hotfix" in ws.toml_tables(text)
        else:
            try:
                raw = ws.tomllib.loads(text)
            except ws.tomllib.TOMLDecodeError as exc:
                raise GateError(f"{where}: {exc}") from None
            envs = ws.environments_toml(raw, policy)
            label = ws.incident_label_toml(raw, policy) if envs else INCIDENT_LABEL
            lanes = raw.get("lanes")
            hotfix = isinstance(lanes, dict) and "hotfix" in lanes
    except ws.Refused as refused:
        raise GateError(str(refused).removeprefix("error: ")) from None
    return tuple(str(e.name) for e in envs), str(label), hotfix


def revert_level(text: str, where: str) -> str:
    """The config's [autonomy] revert (spec 079), observe when it doesn't set it; any other
    value than the three levels stops the gate, as shipmill's own reading refuses it. On Python
    3.10, without tomllib, a plain string key of a plain [autonomy] table is read, and any other
    form stops the gate rather than being misread"""
    ws = watch_state()
    if ws.tomllib is None:
        try:
            value: object = ws.autonomy_string_310(text, Path(where), "revert")
        except ws.Refused as refused:
            raise GateError(str(refused).removeprefix("error: ")) from None
    else:
        try:
            raw = ws.tomllib.loads(text)
        except ws.tomllib.TOMLDecodeError as exc:
            raise GateError(f"{where}: {exc}") from None
        table = raw.get("autonomy", {})
        if not isinstance(table, dict):
            raise GateError(f"{where}: autonomy is not a table")
        value = table.get("revert")
    if value is None:
        return REVERT_LEVELS[0]
    if not isinstance(value, str) or value not in REVERT_LEVELS:
        raise GateError(f"{where}: [autonomy] revert must be one of {list(REVERT_LEVELS)}, got {value!r}")
    return value


def is_revert(body: str) -> bool:
    """Whether the body has a `Reverts #N` line, as retro.py reads one (spec 058), outside a fence,
    and repairs a run (repairs_of): the revert `shipmill revert open` opens (spec 079)"""
    reverts = retro().REVERTS
    return bool(repairs_of(body)) and any(reverts.match(line) for line in unfenced(body))


def revert_hold(level: str, number: int, repo: str | None) -> str:
    """Why the App's otherwise READY revert waits for a person (spec 079), or "" at act: below
    act a person merges it, and an open shipmill-hold issue reads act as propose (D-15), read
    only at act"""
    if level != "act":
        return f"[autonomy] revert is {level}; a person merges it"
    unkeyed(f"the open {HOLD_LABEL} issues")  # S-159-3
    holds = open_holds(number, repo)
    if not holds:
        return ""
    named = ", ".join(f"#{n}" for n in holds)
    return f"[autonomy] revert is act, propose under {HOLD_LABEL} {named}; a person merges it"


def open_holds(number: int, repo: str | None) -> list[int]:
    """The open shipmill-hold issues' numbers, oldest first"""
    cmd = ["gh", "issue", "list", "--label", HOLD_LABEL, "--state", "open", "--json", "number", "--limit", "100"]
    if repo:
        cmd += ["-R", repo]
    data = json.loads(gh(cmd, number))
    if not isinstance(data, list) or not all(isinstance(e, dict) and isinstance(e.get("number"), int) for e in data):
        raise GateError(f"gh issue list --label {HOLD_LABEL} printed no list of issues: {str(data)[:200]}")
    return sorted(e["number"] for e in data)


def lands_through_incident(data: dict[str, Any], own: bool, base: Base) -> bool:
    """Whether the PR lands while an incident is open (#1481): a revert (the App's, as `shipmill
    revert open` opens it, or one titled as GitHub's own revert titles it) or a hotfix (into a
    hotfix/* branch, or into release/X.Y when the config has [lanes.hotfix])"""
    if (own and is_revert(str(data.get("body") or ""))) or str(data.get("title") or "").startswith(REVERT_TITLE):
        return True
    branch = str(data["baseRefName"])
    return HOTFIX_BRANCH.fullmatch(branch) is not None or (
        base.hotfix_lane and RELEASE_BRANCH.fullmatch(branch) is not None
    )


@dataclass(frozen=True)
class Deploy:
    """An environment's newest deployment, as GitHub lists it"""

    environment: str
    tag: str  # its ref, refs/tags/ left off
    sha: str
    started: datetime


@dataclass(frozen=True)
class Incident:
    number: int
    text: str  # its title and body
    opened: datetime

    def on(self, deploy: Deploy) -> bool:
        """Whether it is open on that deploy: opened after it started, or naming its tag or its
        commit (a short sha of 7 or more), a whole word (an operate incident names the bad tag
        and the rollback's in its hidden line, so one a rollback left open still names it)"""
        if self.opened >= deploy.started:
            return True
        named = r"(?<![\w.\-/]){}(?![\w\-/]|\.\w)"
        tag = deploy.tag and re.search(named.format(re.escape(deploy.tag)), self.text)
        shas = re.findall(r"(?<![\w])[0-9a-f]{7,40}(?![\w])", self.text)
        return bool(tag) or any(deploy.sha.startswith(s) for s in shas)


class Incidents:
    """Each environment's latest deploy and the open incidents, read once a pass, and only for a
    PR that would otherwise read READY in a repo whose config has [environments] (#1481)"""

    def __init__(self, repo: str | None) -> None:
        self.repo = repo
        self.deploys: dict[str, Deploy | None] = {}
        self.open: dict[str, list[Incident]] = {}

    def holds(self, base: Base, number: int) -> tuple[str, ...]:
        """One line for each open incident on an environment's latest deploy"""
        lines = []
        for environment in base.environments:
            unkeyed(f"{environment}'s latest deployment")  # S-159-3, read now or before
            if environment not in self.deploys:
                self.deploys[environment] = latest_deploy(environment, number, self.repo)
            deploy = self.deploys[environment]
            if deploy is None:
                continue
            if base.incident_label not in self.open:
                self.open[base.incident_label] = open_incidents(base.incident_label, number, self.repo)
            lines += [
                f"#{i.number} is open on {environment}'s latest deploy, {deploy.tag or deploy.sha[:7]}: only a"
                " revert or a hotfix lands"
                for i in self.open[base.incident_label]
                if i.on(deploy)
            ]
        return tuple(lines)


def latest_deploy(environment: str, number: int, repo: str | None) -> Deploy | None:
    """The environment's newest deployment, whatever its state: GitHub lists them newest first"""
    query = ["-f", f"environment={environment}", "-f", "per_page=1"]
    cmd, env = api(["-X", "GET", "repos/{owner}/{repo}/deployments", *query], repo)
    data = json.loads(gh(cmd, number, env))
    what = f"the deployments of {environment}"
    if not isinstance(data, list) or not all(isinstance(d, dict) for d in data):
        raise GateError(f"{what} are no list of deployments: {str(data)[:200]}")
    if not data:
        return None
    newest = data[0]
    ref, sha = newest.get("ref"), newest.get("sha")
    if not isinstance(ref, str) or not isinstance(sha, str):
        raise GateError(f"{what}: a deployment with no ref or sha: {str(newest)[:200]}")
    started = moment(newest.get("created_at"), f"{what}: a deployment's created_at")
    return Deploy(environment, ref.removeprefix("refs/tags/"), sha, started)


def open_incidents(label: str, number: int, repo: str | None) -> list[Incident]:
    """The open issues labelled label, oldest first"""
    fields = "number,title,body,createdAt"
    cmd = ["gh", "issue", "list", "--label", label, "--state", "open", "--json", fields, "--limit", str(INCIDENT_LIMIT)]
    if repo:
        cmd += ["-R", repo]
    data = json.loads(gh(cmd, number))
    if not isinstance(data, list) or not all(isinstance(e, dict) and isinstance(e.get("number"), int) for e in data):
        raise GateError(f"gh issue list --label {label} printed no list of issues: {str(data)[:200]}")
    if len(data) >= INCIDENT_LIMIT:
        raise GateError(f"{INCIDENT_LIMIT} or more open issues labelled {label}: the gate judges no partial list")
    found = [
        Incident(
            e["number"],
            f"{e.get('title') or ''}\n{e.get('body') or ''}",
            moment(e.get("createdAt"), "an incident's createdAt"),
        )
        for e in data
    ]
    return sorted(found, key=lambda i: i.number)


def has_land_window(text: str, where: str) -> bool:
    """Whether the config has [land.window] (spec 056); `shipmill window` checks the section
    itself. On Python 3.10, without tomllib, a [land.window] header, a window key or dotted key
    under [land], or a land key or dotted key at the top counts: a form it can't read runs
    `shipmill window`, which reads it, rather than letting a held PR through"""
    ws = watch_state()
    if ws.tomllib is None:
        tables = ws.toml_tables(text)
        under = re.search(r"^\s*[\"']?window[\"']?\s*[.=]", tables.get("land", ""), re.MULTILINE)
        top = re.search(r"^\s*[\"']?land[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE)
        headers = any(n == "land.window" or n.startswith("land.window.") for n in tables)
        return headers or under is not None or top is not None
    try:
        raw = ws.tomllib.loads(text)
    except ws.tomllib.TOMLDecodeError as exc:
        raise GateError(f"{where}: {exc}") from None
    land = raw.get("land")
    return isinstance(land, dict) and "window" in land


def maintainer_users(text: str, where: str) -> frozenset[str]:
    """The users `[agents.roles] maintainer` lists, lowercased; a team names none here. A roles
    table the gate can't read stops it, as every reader of the config does (S-036-2); on Python
    3.10, without tomllib, an [agents.roles] table is not read but refused"""
    ws = watch_state()
    if ws.tomllib is None:
        if any(name == "agents.roles" or name.startswith("agents.roles.") for name in ws.toml_tables(text)):
            raise GateError(f"{where}: can't read [agents.roles] on Python 3.10: use 3.11+")
        return frozenset()
    try:
        raw = ws.tomllib.loads(text)
    except ws.tomllib.TOMLDecodeError as exc:
        raise GateError(f"{where}: {exc}") from None
    agents = raw.get("agents")
    roles = agents.get("roles") if isinstance(agents, dict) else None
    fillers = roles.get("maintainer") if isinstance(roles, dict) else None
    if roles is not None and not isinstance(roles, dict):
        raise GateError(f"{where}: [agents.roles] is not a table")
    if fillers is None:
        return frozenset()
    if not isinstance(fillers, list) or not all(isinstance(f, str) for f in fillers):
        raise GateError(f"{where}: [agents.roles] maintainer is not an array of logins and @org/team entries")
    return frozenset(f.lower() for f in fillers if not f.startswith("@"))


class Maintainers:
    """Whether a login a relay names is the maintainer's (spec 055): one [agents.roles] maintainer
    lists, or, when it lists no user, one whose permission on the repo is admin, read from GitHub
    once per login and only when asked; for an answer, a permission that can't be read is no
    maintainer's, the safe side, while the veto's view (vetoing) stops the gate on it (#1569)"""

    def __init__(self, listed: frozenset[str], repo: str | None) -> None:
        self.listed = listed
        self.repo = repo
        self.read: dict[str, bool | None] = {}  # None: the read failed

    def __contains__(self, login: object) -> bool:
        return self.admin_or_unread(login) is True

    def admin_or_unread(self, login: object) -> bool | None:
        """Whether login is the maintainer's, or None when its permission couldn't be read"""
        if not isinstance(login, str):
            return False
        if self.listed:
            return login.lower() in self.listed
        unkeyed(f"@{login}'s permission on the repo")  # S-159-3, read now or before
        if login not in self.read:
            self.read[login] = self.admin(login)
        return self.read[login]

    @property
    def vetoing(self) -> Vetoing:
        return Vetoing(self)

    def admin(self, login: str) -> bool | None:
        """Whether login's permission on the repo is admin; False on a 404, GitHub's answer that it
        is no collaborator; None when the read fails otherwise or its answer isn't one"""
        cmd, env = api([f"repos/{{owner}}/{{repo}}/collaborators/{login}/permission"], self.repo)
        proc = gh_run(cmd, env)
        if proc.returncode != 0:
            return False if "(HTTP 404)" in proc.stderr else None
        try:
            answer = json.loads(proc.stdout)
        except json.JSONDecodeError:
            return None
        if not isinstance(answer, dict) or not isinstance(answer.get("permission"), str):
            return None
        return bool(answer["permission"] == "admin")


def gate_permission(repo: str | None) -> author_rules.Permission:
    """D-223: the run's permission read, for an author whose association reads NONE or CONTRIBUTOR
    to the gate's token: once per login (forge.permission), through gh_run as every gate read, on
    -R's repo, else the checkout's. Each judgment that consults it read an input no verdict key
    names, so it records nothing (S-159-3)"""

    def read(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        words, env = api(cmd[2:], repo)
        return gh_run(words, env)

    lookup = permission.RepoPermission("{owner}/{repo}", read)

    def asked(login: str) -> str | None:
        unkeyed(f"@{login}'s permission on the repo")
        return lookup(login)

    return asked


class Vetoing:
    """The maintainers as a relayed veto reads them (D-103): a permission that can't be read stops
    the gate instead of dropping the veto, which would let the pull request land (#1569)"""

    def __init__(self, maintainers: Maintainers) -> None:
        self.maintainers = maintainers

    def __contains__(self, login: object) -> bool:
        found = self.maintainers.admin_or_unread(login)
        if found is None:
            raise GateError(
                f"can't read @{login}'s permission on the repo, which a relayed veto names: "
                "it decides whether the veto holds the pull request, so nothing is judged"
            )
        return found


def watch_state() -> ModuleType:
    """github-ship-watch's watch_state.py's logic, one reading of the config's [agents] and of the
    plugin's pinned CLI for every skill script: the package's shipmill.state.watch (S-148-7),
    loading no file"""
    return importlib.import_module("shipmill.state.watch")


def has_agents(text: str, where: str) -> bool:
    """Whether the config has an [agents] table, read as watch_state.py reads it"""
    ws = watch_state()
    try:
        return ws.agents_table(text, Path(where)) is not None
    except ws.Refused as refused:
        raise GateError(str(refused).removeprefix("error: ")) from None


@dataclass(frozen=True)
class Zone:
    """A zone `shipmill decide classify` detects, at the base's level, with why"""

    zone: str
    level: str
    reason: str

    def line(self) -> str:
        return f"{self.zone}: {self.reason}"


class Classifier:
    """`shipmill decide classify --pr N --ref <base> --json` in the checkout, once per PR head"""

    def __init__(self, checkout: str, tool: str | None) -> None:
        self.checkout = checkout
        self.tool = tool
        self.found: dict[tuple[int, str, str], tuple[Zone, ...]] = {}

    def zones(self, number: int, ref: str, head: str) -> tuple[Zone, ...]:
        key = (number, ref, head)
        if key not in self.found:
            self.found[key] = self.run(number, ref)
        return self.found[key]

    def run(self, number: int, ref: str) -> tuple[Zone, ...]:
        ws = watch_state()
        try:
            cli: list[str] = ws.shipmill_cli(self.tool)
        except ws.Refused as refused:
            raise GateError(str(refused).removeprefix("error: ")) from None
        cmd = [*cli, "--repo", self.checkout, "decide", "classify", "--pr", str(number), "--ref", ref, "--json"]
        try:
            proc = tool_run(cmd)
        except FileNotFoundError:
            raise GateError(
                f"{cmd[0]} is not on PATH: the gate reads the zones with `shipmill decide classify`; install uv, "
                "https://docs.astral.sh/uv/"
            ) from None
        if proc.returncode != 0:
            why = proc.stderr.strip() or proc.stdout.strip()
            raise GateError(f"`{' '.join(cmd)}` failed for #{number}: {why}; {self.fix(cli)}")
        return parse_zones(proc.stdout, number)

    def fix(self, cli: list[str]) -> str:
        """What to do when classify fails: the shipmill --tool names, or the release the plugin pins"""
        if self.tool is not None:
            return f"check that --tool {self.tool} is a shipmill uvx can run"
        return (
            f"{cli[-1]} is the release the plugin pins: if PyPI doesn't serve it yet, wait for its publish, "
            "or pass --tool <path or URL> to run another shipmill"
        )


@dataclass(frozen=True)
class Window:
    """What the gate reads of `shipmill window --json` (spec 056)"""

    timezone: str
    open: bool
    opens: datetime | None  # when closed: the next opening, in the window's zone
    labels: tuple[str, ...]
    bypass_labels: tuple[str, ...]
    next_merge: datetime  # when the spacing allows the next held merge, in the window's zone
    last_held_merge: datetime | None = None  # what next_merge comes from, kept with a stored verdict (S-159-8)

    def held(self, labels: Iterable[str]) -> tuple[str, ...]:
        """The PR's held labels: those of `labels` it carries, none when it carries a bypass label;
        compared by `model.LabelName`, case-blind as GitHub compares a label's name (spec 151)"""
        carried = model.Labels.of(labels)
        if any(label in carried for label in self.bypass_labels):
            return ()
        return tuple(label for label in self.labels if label in carried)

    def queued(self, labels: Iterable[str], now: datetime) -> tuple[str, ...]:
        """The queued: line of a held PR that would otherwise read READY, at now; none when the
        PR isn't held or the window and its spacing let it through: `model.queued`, the one
        window rule (S-159-17), each line with its code"""
        seen = model.WindowNow(self.timezone, self.open, self.opens, self.next_merge)
        return tuple(
            Reason(land_window.HOLD_CODES[line.hold], line.text) for line in model.queued(seen, self.held(labels), now)
        )


class Windows:
    """`shipmill --repo <checkout> window --json --ref <base>`, run as `decide classify` is, once
    per base ref and pass (spec 056); a run that fails or prints what the gate can't read stops
    the gate, so a malformed [land.window] holds every merge rather than letting a held one through"""

    def __init__(self, checkout: str, tool: str | None) -> None:
        self.checkout = checkout
        self.tool = tool
        self.found: dict[str, Window | None] = {}

    def window(self, ref: str) -> Window | None:
        if ref not in self.found:
            self.found[ref] = self.run(ref)
        return self.found[ref]

    def run(self, ref: str) -> Window | None:
        ws = watch_state()
        try:
            cli: list[str] = ws.shipmill_cli(self.tool)
        except ws.Refused as refused:
            raise GateError(str(refused).removeprefix("error: ")) from None
        cmd = [*cli, "--repo", self.checkout, "window", "--json", "--ref", ref]
        try:
            proc = tool_run(cmd)
        except FileNotFoundError:
            raise GateError(
                f"{cmd[0]} is not on PATH: the gate reads the land window with `shipmill window`; install uv, "
                "https://docs.astral.sh/uv/"
            ) from None
        if proc.returncode != 0:
            why = proc.stderr.strip() or proc.stdout.strip()
            raise GateError(f"`{' '.join(cmd)}` failed: {why}; every PR into {ref} waits until it reads")
        return parse_window(proc.stdout, ref)


def parse_window(text: str, ref: str) -> Window | None:
    """`shipmill window --json`'s object; None for `configured: false`, and anything the gate can't
    read stops it"""
    what = f"`shipmill window --json --ref {ref}`"
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise GateError(f"{what} printed no JSON: {exc}") from None
    if not isinstance(data, dict) or not isinstance(data.get("configured"), bool):
        raise GateError(f"{what} printed no configured flag")
    if not data["configured"]:
        return None

    def strings(key: str) -> tuple[str, ...]:
        found = data.get(key)
        if not isinstance(found, list) or not all(isinstance(s, str) for s in found):
            raise GateError(f"{what} printed {key} {found!r}, not a list of labels")
        return tuple(found)

    def when(key: str, missing: bool) -> datetime | None:
        found = data.get(key)
        if found is None and missing:
            return None
        if not isinstance(found, str):
            raise GateError(f"{what} printed {key} {found!r}, not a time")
        try:
            moment = datetime.fromisoformat(found)
        except ValueError:
            raise GateError(f"{what} printed {key} {found!r}, not a time") from None
        if moment.tzinfo is None:
            raise GateError(f"{what} printed {key} {found!r}, a time without a zone")
        return moment

    if not isinstance(data.get("open"), bool) or not isinstance(data.get("timezone"), str):
        raise GateError(f"{what} printed no open flag or timezone")
    next_merge = when("next_merge", False)
    assert next_merge is not None  # when() refuses a missing one
    return Window(
        data["timezone"],
        data["open"],
        when("opens", True),
        strings("labels"),
        strings("bypass_labels"),
        next_merge,
        when("last_held_merge", True),  # S-159-8: kept with a stored verdict
    )


def labels_of(number: int, repo: str | None) -> tuple[str, ...]:
    """The PR's labels, read only on a base with [land.window] (spec 056)"""
    cmd = ["gh", "pr", "view", str(number), "--json", "labels"]
    if repo:
        cmd += ["-R", repo]
    data = json.loads(gh(cmd, number))
    found = data.get("labels") if isinstance(data, dict) else None
    if not isinstance(found, list) or not all(isinstance(e, dict) and isinstance(e.get("name"), str) for e in found):
        raise GateError(f"gh pr view {number} --json labels printed no labels list: {str(data)[:200]}")
    return tuple(e["name"] for e in found)


MAINTAINER_LABEL = "role:maintainer"  # a person's item, the maintainer role's (spec 036)
LEGACY_LABEL = "human"  # the label before roles, which reads as role:maintainer (spec 036)
HAND_MERGE = "it waits on their hand merge"  # the parked: line's wait for a MAINTAINER_ONLY PR (#2341)
# #2712: the wait for a reviewed PR held PENDING only because the repo runs no pull-request CI,
# in the words of doctor's ci row (src/shipmill/doctor.py's NO_PR_CI)
NO_PR_CI_WAIT = (
    "no workflow under .github/workflows/ runs on pull_request, pull_request_target, or merge_group, so its head"
    " gets no checks: it waits on pull-request CI or their hand merge"
)

# #2712: the events a workflow's top-level `on:` names, as src/shipmill/workflows.py's events
# reads them (doctor's ci row), re-implemented here since a skill script imports no package code
PULL_REQUEST_EVENTS = frozenset({"pull_request", "pull_request_target", "merge_group"})
WORKFLOWS_DIR = ".github/workflows"
_WF_ON = re.compile(r"""^(?:on|'on'|"on"):(?:[ \t]+(?P<value>.*))?$""")
_WF_ITEM = re.compile(r"^-(?:[ \t]|$)")  # a block sequence's item at column 0
_WF_TOP = re.compile(r"^[^\s#]")  # a top-level key, or anything else at column 0 but a comment
_WF_COMMENT = re.compile(r"[ \t]+#.*$")
_WF_KEY = re.compile(r"^(?P<key>[\w-]+):(?:[ \t]+(?P<value>.*))?$")
# a pull-request event named anywhere in a workflow, in a shape the reading above may miss (a flow
# mapping, a quoted key, a flow list over lines, a BOM): --park reads it as running, never parking on a guess
_WF_MENTION = re.compile(r"\b(?:pull_request(?:_target)?|merge_group)\b")


def _wf_content(lines: list[str]) -> list[str]:
    """The lines that hold something: neither blank nor a comment"""
    return [line for line in lines if line.strip() and not line.lstrip().startswith("#")]


def _wf_indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def workflow_events(text: str) -> frozenset[str]:
    """The events a workflow's top-level `on:` names: a single one, a flow list, a block list, or
    a mapping's keys; none without the key"""
    lines = text.splitlines()
    for number, line in enumerate(lines):
        found = _WF_ON.match(line)
        if found is None:
            continue
        value = _WF_COMMENT.sub("", found["value"] or "").strip()
        if value:
            return frozenset(w.strip(" \t'\"") for w in value.strip("[]").split(",") if w.strip(" \t'\""))
        under: list[str] = []
        for following in lines[number + 1 :]:
            # a block sequence may sit at its key's column; its items end at the next top-level key
            held_so_far = _wf_content(under)
            sequence = not held_so_far or _WF_ITEM.match(held_so_far[0]) is not None
            if _WF_TOP.match(following) and not (_WF_ITEM.match(following) and sequence):
                break
            under.append(following)
        held = _wf_content(under)
        indent = _wf_indent(held[0]) if held else 0
        names: set[str] = set()
        for item in held:
            if _wf_indent(item) != indent:
                continue
            entry = item[indent:]
            if entry.startswith("-"):
                names.add(_WF_COMMENT.sub("", entry[1:]).strip().strip("'\""))
            else:
                key = _WF_KEY.match(entry)
                if key is not None:
                    names.add(key["key"])
        return frozenset(names)
    return frozenset()


def runs_pr_ci(checkout: str, ref: str) -> bool:
    """#2712: whether a workflow under .github/workflows/ at ref (the base the gate reads, not the
    PR) runs on pull_request, pull_request_target, or merge_group, as doctor's ci row tests the
    checkout; a reusable-only one (workflow_call) doesn't count. A workflow that isn't UTF-8, or
    that names one of those events anywhere the reading doesn't find it, reads as running, so the
    gate parks nothing it can't read"""
    folder = f"{ref}:{WORKFLOWS_DIR}"
    if quiet(checkout, "cat-file", "-t", folder) != "tree":
        return False  # no such folder at ref
    for entry in git(checkout, "ls-tree", "-z", folder).split("\0"):
        meta, _, name = entry.partition("\t")
        if meta.split(" ")[1:2] != ["blob"] or not name.endswith((".yml", ".yaml")):
            continue  # a folder named like a workflow: GitHub runs none
        raw = subprocess.run(["git", "-C", checkout, "show", f"{folder}/{name}"], capture_output=True, check=False)
        if raw.returncode != 0:
            raise GateError(f"git show {folder}/{name} failed: {raw.stderr.decode(errors='replace').strip()}")
        try:
            text = raw.stdout.decode("utf-8")
        except UnicodeDecodeError:
            return True
        if workflow_events(text) & PULL_REQUEST_EVENTS or _WF_MENTION.search(text):
            return True
    return False


def held_by_no_checks(g: Gate) -> bool:
    """#2712: PENDING only for the zero checks on its head (render's `no checks:` line), with
    nothing else pending: mergeable, and no base check rerunning a failure (#1310)"""
    return g.verdict == PENDING and not g.checks and g.mergeable == "MERGEABLE" and not g.base_pending


class NoCi:
    """#2712: --park's second source, a reviewed PR PENDING only because its repo runs no
    pull-request CI; each base ref's workflows are read once, and a PR's reviews only once the
    cheaper tests hold, in the final render alone, so --wait polls as before"""

    def __init__(
        self,
        bases: Bases,
        repo: str | None,
        bot_login: str | None,
        read: dict[int, tuple[dict[str, Any], Base]],
        pushed: dict[tuple[int, str], tuple[PullCommit, ...]],
    ) -> None:
        self.bases = bases
        self.repo = repo
        self.bot_login = bot_login
        self.read = read
        self.pushed = pushed
        self.ci: dict[str, bool] = {}  # whether each base ref runs pull-request CI

    def parks(self, g: Gate) -> bool:
        if not held_by_no_checks(g) or not self.bases.inside or g.number not in self.read:
            return False
        data, base = self.read[g.number]
        if base.ref is None:
            return False
        if base.ref not in self.ci:
            self.ci[base.ref] = runs_pr_ci(self.bases.checkout, base.ref)
        if self.ci[base.ref]:
            return False
        at_head = (g.number, g.head)
        commits = commits_once(self.pushed, at_head, functools.partial(pull_commits, g.number, self.repo))
        checkout, inside = self.bases.checkout, self.bases.inside
        return not unreviewed(data, g.number, self.repo, self.bot_login, checkout, inside, commits)


class Parker:
    """--park (#2341): a MAINTAINER_ONLY PR is labelled role:maintainer and assigned the maintainer
    role's users through `shipmill gh`, so watch_state.py parks it as WITH_PERSON (#853) and the gate
    hands it to no session while it waits on the maintainer's hand merge. The users come from `shipmill
    --repo <checkout> roles --json`, run as `decide classify` is, once a run and only for such a PR; a
    role naming no user, a read or a write that fails, stops the gate with exit 2"""

    def __init__(self, checkout: str, repo: str | None, tool: str | None) -> None:
        self.checkout = checkout
        self.repo = repo
        self.tool = tool
        self.users: tuple[str, ...] | None = None

    def cli(self) -> list[str]:
        ws = watch_state()
        try:
            cli: list[str] = ws.shipmill_cli(self.tool)
        except ws.Refused as refused:
            raise GateError(str(refused).removeprefix("error: ")) from None
        return cli

    def shipmill(self, args: list[str], what: str) -> str:
        cmd = [*self.cli(), "--repo", self.checkout, *args]
        try:
            proc = tool_run(cmd)
        except FileNotFoundError:
            raise GateError(
                f"{cmd[0]} is not on PATH: --park {what} with `shipmill`; install uv, https://docs.astral.sh/uv/"
            ) from None
        if proc.returncode != 0:
            why = proc.stderr.strip() or proc.stdout.strip()
            raise GateError(f"`{' '.join(cmd)}` failed (exit {proc.returncode}): {why}")
        return proc.stdout

    def maintainers(self) -> tuple[str, ...]:
        """The maintainer role's users, as `shipmill roles --json` resolves them, read once"""
        if self.users is None:
            self.users = parse_maintainers(self.shipmill(["roles", "--json"], "reads the maintainer"))
        return self.users

    def park(self, number: int, waits: str = HAND_MERGE, issue: int = 2341) -> str:
        """The PR's parked: line, after adding what it lacks: the label, and the maintainer's users
        when none of them is assigned; a PR carrying both is left as it is. waits says what it
        waits on, issue the issue its park comes from"""
        cmd = ["gh", "pr", "view", str(number), "--json", "labels,assignees"]
        if self.repo:
            cmd += ["-R", self.repo]
        data = json.loads(gh(cmd, number))
        labels = data.get("labels") if isinstance(data, dict) else None
        assignees = data.get("assignees") if isinstance(data, dict) else None
        if not isinstance(labels, list) or not all(
            isinstance(e, dict) and isinstance(e.get("name"), str) for e in labels
        ):
            raise GateError(f"gh pr view {number} --json labels,assignees printed no labels list: {str(data)[:200]}")
        if not isinstance(assignees, list) or not all(
            isinstance(e, dict) and isinstance(e.get("login"), str) for e in assignees
        ):
            raise GateError(f"gh pr view {number} --json labels,assignees printed no assignees list: {str(data)[:200]}")
        names = model.Labels.of(str(e["name"]) for e in labels if e["name"])  # spec 151: case-blind
        assigned = {str(e["login"]).lower() for e in assignees}
        users = self.maintainers()
        edit: list[str] = []
        if MAINTAINER_LABEL not in names and LEGACY_LABEL not in names:
            edit += ["--add-label", MAINTAINER_LABEL]
        if not assigned & {u.lower() for u in users}:
            edit += [a for user in users for a in ("--add-assignee", user)]
        logins = " ".join(f"`@{u}`" for u in users)
        if not edit:
            return f"left as it is: labelled {MAINTAINER_LABEL} and assigned {logins}; {waits}"
        target = ["-R", self.repo] if self.repo else []
        self.shipmill(["gh", "pr", "edit", str(number), *target, *edit], f"parks #{number}")
        return f"labelled {MAINTAINER_LABEL} and assigned {logins}; {waits} (#{issue})"


def parse_maintainers(text: str) -> tuple[str, ...]:
    """The maintainer role's users from `shipmill roles --json`; a role naming none (teams alone,
    which can't be assigned), or anything the gate can't read, stops it"""
    what = "`shipmill roles --json`"
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise GateError(f"{what} printed no JSON: {exc}") from None
    roles = data.get("roles") if isinstance(data, dict) else None
    role = roles.get("maintainer") if isinstance(roles, dict) else None
    users = role.get("users") if isinstance(role, dict) else None
    if not isinstance(users, list) or not all(isinstance(u, str) and u for u in users):
        raise GateError(f"{what} printed no maintainer users list")
    if not users:
        raise GateError(
            f"{what} names no maintainer user to assign (a team can't be assigned): list a login in "
            "[agents.roles] maintainer, then run the gate again"
        )
    return tuple(users)


def parse_zones(text: str, number: int) -> tuple[Zone, ...]:
    """classify's JSON zones, each a known zone at a known level; anything else stops the gate"""
    decisions = importlib.import_module("shipmill.policy.decide")  # the zone table (S-171-10)
    what = f"`shipmill decide classify --pr {number} --json`"
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise GateError(f"{what} printed no JSON: {exc}") from None
    listed = data.get("zones") if isinstance(data, dict) else None
    if not isinstance(listed, list):
        raise GateError(f"{what} printed no zones list")
    found = []
    for entry in listed:
        if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) for k in ("zone", "level", "reason")):
            raise GateError(f"{what} printed a zone that isn't {{zone, level, reason}}: {entry!r}")
        if entry["zone"] not in decisions.ZONES or entry["level"] not in decisions.Level:
            raise GateError(
                f"{what} printed zone {entry['zone']!r} at {entry['level']!r}, which this gate doesn't know"
            )
        found.append(Zone(entry["zone"], entry["level"], entry["reason"]))
    return tuple(found)


def author_of(entry: dict[str, Any]) -> str:
    """The login as REST and --bot-login spell it: gh prints an App's as `app/<slug>`"""
    login = str(entry.get("login") or "")
    if login.startswith("app/"):
        return login[len("app/") :] + "[bot]"
    if entry.get("is_bot") and not login.endswith("[bot]"):
        return login + "[bot]"
    return login


# the fields the gate reads; the github-pr-triage eval cases record this read, so a change here
# re-records it there (#673)
# updatedAt: what a stored verdict's key holds as the pull request's, read with the judgment's own inputs (S-159-1)
FIELDS = (
    "state,isDraft,mergeable,baseRefName,headRefOid,statusCheckRollup,author,body,files,changedFiles,commits,title,"
    "updatedAt"
)


def fetch(number: int, repo: str | None) -> dict[str, Any]:
    cmd = ["gh", "pr", "view", str(number), "--json", FIELDS]
    if repo:
        cmd += ["-R", repo]
    data: dict[str, Any] = json.loads(gh(cmd, number))
    data["files"] = tuple(str(f["path"]) for f in data.get("files") or ())
    return data


def gh(cmd: list[str], number: int, env: dict[str, str] | None = None) -> str:
    """gh's output; a failure exits 1 with the message, as the gate always has"""
    proc = gh_run(cmd, env)
    if proc.returncode != 0:
        sys.exit(f"pr_gate: gh failed for #{number}: {proc.stderr.strip()}")
    return proc.stdout


def all_files(data: dict[str, Any], number: int, repo: str | None) -> tuple[str, ...]:
    """Every file the PR changes: gh pr view lists the first 100, so past them the files API is
    read, which pages where `gh pr diff` refuses a diff over 300 files (#630). Each file is its
    path after the change, as gh pr view's `path` is; the API lists at most 3000, and a partial
    list stops the gate rather than being judged"""
    files: tuple[str, ...] = data["files"]
    if len(files) >= int(data.get("changedFiles") or 0):
        return files
    data["statuses"] = files_api(data, number, repo)
    return tuple(data["statuses"])


def api(args: list[str], repo: str | None) -> tuple[list[str], dict[str, str] | None]:
    """A `gh api` call and its env: gh fills {owner}/{repo} in from GH_REPO, which takes what -R
    takes, else from the cwd's repo, as gh pr view does"""
    cmd = ["gh", "api", *args]
    env = None
    if repo:
        # the place's env, the gate's read token when base_red reads in the watch's process (S-148-12)
        env = {**gh_call.environ(), "GH_REPO": repo}
        host = re.fullmatch(r"([^/:]+)/[^/]+/[^/]+", repo.strip("/"))  # [HOST/]OWNER/NAME: gh api's host is its own
        cmd[2:2] = ["--hostname", host.group(1)] if host else []
    return cmd, env


def files_api(data: dict[str, Any], number: int, repo: str | None) -> dict[str, str]:
    """Every file the PR changes, from the files API, each with its status (added, modified,
    renamed, ...); a list short of changedFiles stops the gate. A renamed file's old path is kept
    in data["previous"]: the review check reads it as a file the PR touches too (spec 055)"""
    changed = int(data.get("changedFiles") or 0)
    cmd, env = api(["--paginate", f"repos/{{owner}}/{{repo}}/pulls/{number}/files?per_page=100", "--jq", ".[]"], repo)
    entries = [json.loads(line) for line in gh(cmd, number, env).splitlines() if line.strip()]
    statuses = {str(e["filename"]): str(e["status"]) for e in entries}
    data["previous"] = tuple(str(e["previous_filename"]) for e in entries if e.get("previous_filename"))
    # a file's patch, None where GitHub omits it past its size limit; a pure rename changes no line (#1486)
    data["patch_of"] = {
        str(e["filename"]): str(e["patch"]) if "patch" in e else "" if e.get("changes") == 0 else None for e in entries
    }
    if len(statuses) < changed:
        sys.exit(
            f"pr_gate: #{number} changes {changed} files but GitHub lists {len(statuses)} (its files API stops at "
            "3000); the gate judges no partial list: review and land it by hand"
        )
    return statuses


def added_specs(data: dict[str, Any], number: int, repo: str | None) -> tuple[str, ...]:
    """The spec files the PR adds (spec 053). The files API is read only when a listed file has a
    spec's path, or gh pr view lists only part of the files, and not again after all_files read it"""
    statuses: dict[str, str] | None = data.get("statuses")
    if statuses is None:
        files: tuple[str, ...] = data["files"]
        whole = len(files) >= int(data.get("changedFiles") or 0)
        if whole and not any(SPEC_PATH.fullmatch(f) for f in files):
            return ()
        statuses = files_api(data, number, repo)
    data["statuses"] = statuses  # read once: the answer's spec comparison asks again (spec 055)
    return tuple(f for f, status in statuses.items() if status == "added" and SPEC_PATH.fullmatch(f))


# the state read of a spec PR's `Spec for` issues (spec 053) with its updatedAt, which a stored
# verdict's key holds (S-159-1); what a closing keyword names reads CLOSED_ISSUE, its updatedAt too,
# and a pull request it names reads its state alone, without updatedAt, so nothing is kept
SPEC_STATE = "state updatedAt"


@dataclass
class Inputs:
    """S-159-1, S-159-3: what one pull request's judgment read beyond its own read, gathered as it
    reads: each issue or pull request whose thread or state it read, with its updatedAt as read
    (None when the read gave none, or two reads gave two), and why it read an input a key can't
    name. One per pull request across --wait's passes, since a pass reuses an earlier one's reads"""

    threads: dict[int, str | None] = field(default_factory=dict)
    unkeyed: list[str] = field(default_factory=list)

    def thread(self, number: int, node: object) -> None:
        updated = node.get("updatedAt") if isinstance(node, dict) else None
        found = updated if isinstance(updated, str) else None
        if number in self.threads and self.threads[number] != found:
            found = None  # read twice, and it moved between: no one time names what was judged
        self.threads[number] = found
        comments = node.get("comments") if isinstance(node, dict) else None
        info = comments.get("pageInfo") if isinstance(comments, dict) else None
        if isinstance(info, dict) and info.get("hasPreviousPage") is True:
            self.unkeyed.append(f"#{number}'s thread is cut off at 100 comments")


INPUTS: contextvars.ContextVar[Inputs | None] = contextvars.ContextVar("pr_gate_inputs", default=None)


def unkeyed(why: str) -> None:
    """S-159-3: the judgment in progress read an input no key names, so it records nothing"""
    inputs = INPUTS.get()
    if inputs is not None:
        inputs.unkeyed.append(why)


def read_thread(number: int, node: object) -> None:
    """The judgment in progress read number's thread or state (S-159-1)"""
    inputs = INPUTS.get()
    if inputs is not None:
        inputs.thread(number, node)


def cut_off(number: int, thread: dict[str, Any]) -> None:
    """S-159-3: the pull request's own thread cut off at 100 comments is an input no key names"""
    comments = thread.get("comments")
    info = comments.get("pageInfo") if isinstance(comments, dict) else None
    if isinstance(info, dict) and info.get("hasPreviousPage") is True:
        unkeyed(f"#{number}'s thread is cut off at 100 comments")


def issues_read(numbers: list[int], wanted: str = "state", pull: str = "", on_pull: str = "") -> list[str]:
    """`gh api`'s arguments for the GraphQL read of the numbers, each under the alias i<N>, an issue
    with the wanted fields, and a pull request with the on_pull fields when any are named (#1321),
    after pull (a pullRequest field of the same repository, or nothing); the github-pr-triage eval
    cases record this read, so a change here re-records it there"""
    as_pull = f" ... on PullRequest {{ {on_pull} }}" if on_pull else ""
    fields = " ".join(
        f"i{n}: issueOrPullRequest(number: {n}) {{ __typename ... on Issue {{ {wanted} }}{as_pull} }}" for n in numbers
    )
    query = (
        "query($owner: String!, $repo: String!) { repository(owner: $owner, name: $repo) { nameWithOwner "
        f"{pull + ' ' if pull else ''}{fields} }} }}"
    )
    return ["graphql", "-F", "owner={owner}", "-F", "repo={repo}", "-f", f"query={query}"]


def issues_of(
    numbers: list[int], number: int, repo: str | None, wanted: str = "state", on_pull: str = ""
) -> tuple[str, dict[int, dict[str, Any] | None]]:
    """The repo's owner/name and, for each number, its issue or pull request ({__typename} and, for
    an issue, the wanted fields, for a pull request the on_pull ones), or None for a number the repo
    lacks: one GraphQL read. A NOT_FOUND error for one of the numbers is an answer; any other
    failure exits 1, as gh's always has"""
    found, nodes = repository_of(numbers, number, repo, wanted, on_pull=on_pull)
    return found["nameWithOwner"], nodes


def repository_of(
    numbers: list[int], number: int, repo: str | None, wanted: str = "state", pull: str = "", on_pull: str = ""
) -> tuple[dict[str, Any], dict[int, dict[str, Any] | None]]:
    """issues_of's read, with pull's field too: the repository object GraphQL answers and the
    numbers' nodes"""
    aliases = {f"i{n}": n for n in numbers}
    cmd, env = api(issues_read(numbers, wanted, pull, on_pull), repo)
    proc = gh_run(cmd, env)
    try:
        answer = json.loads(proc.stdout) if proc.stdout.strip() else None
    except json.JSONDecodeError:
        answer = None
    data = answer.get("data") if isinstance(answer, dict) else None
    found = data.get("repository") if isinstance(data, dict) else None
    errors = (answer.get("errors") if isinstance(answer, dict) else None) or []
    missing = all(
        isinstance(e, dict) and e.get("type") == "NOT_FOUND" and e.get("path") in [["repository", a] for a in aliases]
        for e in errors
    )
    if not isinstance(found, dict) or not isinstance(found.get("nameWithOwner"), str) or not missing:
        sys.exit(f"pr_gate: gh failed for #{number}: {proc.stderr.strip() or proc.stdout.strip()}")
    if proc.returncode != 0 and not errors:
        sys.exit(f"pr_gate: gh failed for #{number}: {proc.stderr.strip()}")
    nodes = {n: found.get(alias) for alias, n in aliases.items()}
    for n, node in nodes.items():
        read_thread(n, node)  # S-159-1: an issue the judgment read
    pulled = found.get("pullRequest")
    if isinstance(pulled, dict):
        cut_off(number, pulled)
    return found, nodes


def spec_problems(
    data: dict[str, Any],
    number: int,
    repo: str | None,
    reading: Callable[[], model.Marker | None] = lambda: None,
    bot_login: str | None = None,
) -> list[str]:
    """Why a spec PR is refused (spec 053): it adds a spec file, and its body names no open issue
    of the repo it is the spec for (spec_refs: its `item spec_for=` pair, or a person's `read
    spec_for=` reading, read only for a person's body that adds one); a PR that adds none, or
    edits a spec, isn't checked"""
    if not added_specs(data, number, repo):
        return []
    body = str(data.get("body") or "")
    own = item_marks.signed(body)
    refs = spec_refs(body, None if own else reading())
    refused = [own_refusal(data, body, number, bot_login) if own else NO_ISSUE]
    numbers = sorted({n for _, n in refs if 0 < n <= GRAPHQL_INT})
    if not numbers:
        return refused
    name, nodes = issues_of(numbers, number, repo, SPEC_STATE)
    for owner_repo, n in refs:
        if owner_repo is not None and owner_repo.lower() != name.lower():
            continue  # another repo's issue: the spec's feature issue is this repo's
        node = nodes.get(n)
        if isinstance(node, dict) and node.get("__typename") == "Issue" and node.get("state") == "OPEN":
            return []
    return refused


def own_refusal(data: dict[str, Any], body: str, number: int, bot_login: str | None) -> Reason:
    """Why shipmill's own spec pull request names no open issue, with the command that clears it
    (#3441), "" when none does: `spec adopt` only on a body with no pair, in a pull request the App
    opened. Its `Spec for` line is prose, which `spec adopt` reads and this doesn't (S-160-21)"""
    if item_marks.spec_for(body) is not None:
        return Reason(Code.SPEC_NO_ISSUE, NOT_OPEN, "")
    author = author_of(data.get("author") or {})
    if author != bot_login if bot_login is not None else not author.endswith("[bot]"):
        return Reason(Code.SPEC_NO_ISSUE, NOT_THE_APPS, "")
    return Reason(Code.SPEC_NO_ISSUE, ADOPT, f"{shipmill.UVX} spec adopt {number}")


@dataclass(frozen=True)
class BaseRead:
    """base_head's read of a base branch: its head commit, the checks that count (a release job
    left out, #1485) and every check it read, which GitHub's rollup of the head counts too, so the
    verdict key compares that rollup with them (#3076 N-1)"""

    sha: str
    entries: list[dict[str, Any]]
    read: list[dict[str, Any]]


def base_head(branch: str, number: int, repo: str | None, config: str | None = None) -> BaseRead:
    """The base branch's head commit and its checks, the newest run of each as newest_checks reads
    the PR's (#962): one read of the commit's statuses, which names the commit, then one of its
    check runs, every page, every attempt (filter=all; the default lists only the latest). Each
    check is rollup-shaped, with the URLs a repairs= URL may name, and marked rerunning when it
    is not done and its previous attempt on the head failed (#1310). A failed job of a release
    workflow the default branch's config dispatches is left out of the checks that count (#1485,
    not_released), and kept among those read"""

    def read(args: list[str]) -> str:
        cmd, env = api(args, repo)
        return gh(cmd, number, env)

    sha, entries = head_checks(branch, read)
    return BaseRead(sha, not_released(entries, config, read), entries)


def behind(branch: str, tip: str, head: str, number: int, repo: str | None) -> str:
    """The `behind:` line when head lacks tip, the base branch's current head, else "" (#1944):
    GitHub's compare of tip with head, whose behind_by counts the tip's commits the head lacks. A
    compare that isn't a count stops the gate, so no head reads READY on it. A head behind only by
    commits that change documentation alone reads as current (D-151, docs_since)"""
    cmd, env = api([f"repos/{{owner}}/{{repo}}/compare/{tip}...{head}", "--jq", ".behind_by"], repo)
    out = gh(cmd, number, env).strip()
    if not out.isascii() or not out.isdigit():
        raise GateError(f"GitHub's compare of {branch}@{tip[:7]} with the head {head[:7]} is not a count: {out!r}")
    if not int(out) or docs_since(tip, head, number, repo):
        return ""
    return f"the head lacks origin/{branch} at {tip[:7]}"


# D-151: the files GitHub's compare of a head with the base's tip lists, the base's change since
# their merge-base, each as [its path, a renamed file's old path or null, its patch or null], the
# patch read only under docs/specs/, where builds_spec reads it (#2406); GitHub lists at most 300
GAINED = (
    "[(.files // [])[] | [.filename, .previous_filename,"
    ' (if (.filename | startswith("docs/specs/")) then .patch else null end)]]'
)
COMPARE_FILES_CAP = 300


def docs_since(tip: str, head: str, number: int, repo: str | None) -> bool:
    """Whether every file the base changed since the head's merge-base with it is documentation,
    as docs_only reads a path, a renamed file's old path too, and none a spec it sets to built
    (D-151, #2406): one read of GitHub's compare of the head with the tip. A list of 300 files may
    be cut, and an empty list or one the gate can't read shows nothing, so each reads as code: the
    behind: line stays"""
    cmd, env = api([f"repos/{{owner}}/{{repo}}/compare/{head}...{tip}", "--jq", GAINED], repo)
    try:
        entries = json.loads(gh(cmd, number, env))
    except json.JSONDecodeError:
        return False
    if isinstance(entries, list) and len(entries) >= COMPARE_FILES_CAP:
        unkeyed(f"a compare of {len(entries)} files, which may be cut")  # S-159-3
    if not isinstance(entries, list) or not entries or len(entries) >= COMPARE_FILES_CAP:
        return False
    for entry in entries:
        if not isinstance(entry, list) or len(entry) != 3 or not isinstance(entry[0], str) or not entry[0]:
            return False
        path, previous, patch = entry
        if not isinstance(previous, str | None) or not isinstance(patch, str | None):
            return False
        if not all(documentation(name) for name in (path, previous) if name):
            return False
        if builds_spec(path, patch):
            return False
    return True


# D-218, #3166: a fork's approved pull request lands before any other into its base
FORK_FIRST = "fork #{fork} lands first: its approved run at {sha7} holds every other landing and branch update (D-218)"
FORK_FIELDS = FIELDS + ",labels,closingIssuesReferences"  # its judgment's read too, one per pass
OPEN_PRS_CAP = 1000  # gh pr list --limit: a list this long may be cut, which stops the gate
DECISION_LABEL = "needs-decision"  # a fork waiting on the maintainer holds nothing


def gh_json(cmd: list[str], number: int, what: str, env: dict[str, str] | None = None) -> Any:
    """gh's output read as JSON (D-218's reads); output that isn't JSON stops the gate"""
    out = gh(cmd, number, env)
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        raise GateError(f"{what} printed no JSON: {out[:200]!r}") from None


def open_forks(branch: str, number: int, repo: str | None) -> list[int]:
    """The open pull requests into branch whose head is in another repo, not drafts, by number
    (D-218): one gh pr list; a list that isn't one, or one at the cap, stops the gate"""
    cmd = ["gh", "pr", "list", "--state", "open", "--base", branch]
    cmd += ["--json", "number,isCrossRepository,isDraft", "--limit", str(OPEN_PRS_CAP)]
    if repo:
        cmd += ["-R", repo]
    data = gh_json(cmd, number, f"gh pr list --base {branch}")
    shaped = isinstance(data, list) and all(
        isinstance(e, dict)
        and isinstance(e.get("number"), int)
        and isinstance(e.get("isCrossRepository"), bool)
        and isinstance(e.get("isDraft"), bool)
        for e in data
    )
    if not shaped:
        raise GateError(f"gh pr list --base {branch} printed no list of pull requests: {str(data)[:200]}")
    if len(data) >= OPEN_PRS_CAP:
        raise GateError(f"gh pr list --base {branch} listed {len(data)} open pull requests, which may be cut")
    return sorted(e["number"] for e in data if e["isCrossRepository"] and not e["isDraft"])


def approved_fork(
    fork: int, repo: str | None, judged: Callable[[int, dict[str, Any]], Judgment], bot_login: str | None
) -> str | None:
    """The fork's head when its pull request holds the base (D-218): open, not a draft, not
    conflicting, waiting on no person (a needs-decision, role:maintainer or human label on it, or
    needs-decision on an issue it closes), its head's checks all green or pending with at least
    one, its head's pull_request workflow runs approved (approved_runs), and its own judgment,
    judged's on the one read of it and without this step, letting it land (lands_itself), its
    head holding the base's tip included, and no item it waits on still open (waits_on_an_item);
    None otherwise"""
    cmd = ["gh", "pr", "view", str(fork), "--json", FORK_FIELDS]
    if repo:
        cmd += ["-R", repo]
    data = gh_json(cmd, fork, f"gh pr view {fork}")
    head = data.get("headRefOid") if isinstance(data, dict) else None
    labels = data.get("labels") if isinstance(data, dict) else None
    closing = data.get("closingIssuesReferences") if isinstance(data, dict) else None
    if (
        not isinstance(head, str)
        or not head
        or not isinstance(labels, list)
        or not all(isinstance(e, dict) and isinstance(e.get("name"), str) for e in labels)
        or not isinstance(closing, list)
        or not all(isinstance(e, dict) and isinstance(e.get("url"), str) and e["url"] for e in closing)
    ):
        raise GateError(f"gh pr view {fork} printed no head, labels and closing issues: {str(data)[:200]}")
    if data.get("state") != "OPEN" or data.get("isDraft") is not False or data.get("mergeable") == "CONFLICTING":
        return None
    if waits_on_a_person(model.Labels.of(e["name"] for e in labels if e["name"])):
        return None
    checks = newest_checks(data.get("statusCheckRollup") or ())
    if not checks or any(c.done and c.conclusion not in GREEN for c in checks):
        return None
    if not approved_runs(head, fork, repo):
        return None
    if any(DECISION_LABEL in issue_labels(str(e["url"]), fork) for e in closing):  # #1942: its question
        return None
    data["files"] = tuple(str(f["path"]) for f in data.get("files") or ())  # as fetch reads them
    own = judged(fork, data)
    if not lands_itself(own.gate) or own.thread is None:
        return None
    return None if waits_on_an_item(own.thread, fork, repo, bot_login) else head


def waits_on_an_item(thread: dict[str, Any], fork: int, repo: str | None, bot_login: str | None) -> bool:
    """Whether a fork's pull request depends on an item still open, by its waits-on record or its
    body's reading, as the watch parks it WAITS_ON (pull_depends, S-160-23; #3385): nobody lands it
    until that item closes, so it can't hold its base meanwhile, least of all from the pull request
    it waits on. The states are one read, only when it names an item; an item GitHub gives no state
    for counts as open, as the watch reads it, and an answer with no data stops the gate"""
    ts = triage_state()
    owner, _, name = dig_repo(thread, fork).partition("/")
    refs = sorted(set(ts.pull_depends({**thread, "number": fork}, (owner, name), bot_login)))
    if not refs:
        return False
    cmd, env = api(["graphql", "-f", f"query={ts.states_query(refs)}"], repo)
    proc = gh_run(cmd, env)  # an item it can't read is an error beside the others' states, exit 1
    try:
        answer = json.loads(proc.stdout) if proc.stdout.strip() else None
    except json.JSONDecodeError:
        answer = None
    data = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(data, dict):
        why = proc.stderr.strip() or proc.stdout.strip()[:200]
        raise GateError(f"the states of what fork #{fork} waits on can't be read: {why}")
    states, _ = ts.read_states(data, refs)
    return any(states[ref] not in item_rules.HOLD_CLOSED for ref in refs)


def lands_itself(g: Gate) -> bool:
    """Whether a fork's own judgment, without the fork-first step, lets it land (D-219): READY, or
    PENDING only on checks still running. A fork refused, held, asked about, or waiting on its
    review can't land itself, so it holds no other pull request"""
    return g.verdict == READY or (g.verdict == PENDING and running_only(g))


def running_only(g: Gate) -> bool:
    """Whether g reads PENDING only for checks still running: with them green it reads READY"""
    if not g.checks or all(c.done for c in g.checks):
        return False
    green = tuple(c if c.done else replace(c, done=True, conclusion="SUCCESS") for c in g.checks)
    return replace(g, checks=green).verdict == READY


def ready(g: Gate, fork_step: bool) -> bool:
    """Whether the READY-only steps (the review, behind, the revert, an incident) judge g: READY,
    or, in a fork's own judgment (fork_step False, D-219), PENDING only on checks still running"""
    return g.verdict == READY or (not fork_step and running_only(g))


def waits_on_a_person(labels: model.Labels) -> bool:
    """A fork's pull request that waits on its question or a hand merge holds nothing (D-218):
    needs-decision, role:maintainer, or human, case-blind (spec 151)"""
    return any(name in labels for name in (DECISION_LABEL, MAINTAINER_LABEL, LEGACY_LABEL))


# D-218: a fork's head's runs of the repo's pull_request workflows, every page, each run's conclusion
HEAD_RUNS = "repos/{{owner}}/{{repo}}/actions/runs?head_sha={head}&event=pull_request&per_page=100"


def approved_runs(head: str, fork: int, repo: str | None) -> bool:
    """Whether a maintainer approved the fork's run at head (D-218): its head has at least one run
    of a pull_request workflow and none waits on approval (conclusion action_required), read on
    every page. A check another app or a pull_request_target workflow writes on the head runs
    without approval, so green checks alone prove nothing; a list the gate can't read stops it"""
    what = f"the workflow runs of #{fork}'s head {head[:7]}"
    cmd, env = api(["--paginate", HEAD_RUNS.format(head=head), "--jq", ".workflow_runs[] | {conclusion}"], repo)
    found: list[object] = []
    for line in gh(cmd, fork, env).splitlines():
        if not line.strip():
            continue
        try:
            run_ = json.loads(line)
        except json.JSONDecodeError:
            raise GateError(f"{what} printed no JSON: {line[:200]!r}") from None
        if not isinstance(run_, dict) or "conclusion" not in run_:
            raise GateError(f"{what} are no list of conclusions: {line[:200]}")
        found.append(run_["conclusion"])
    if not all(c is None or isinstance(c, str) for c in found):
        raise GateError(f"{what} are no list of conclusions: {found!r:.200}")
    return bool(found) and "action_required" not in found


def issue_labels(url: str, fork: int) -> model.Labels:
    """The labels of an issue a fork's pull request closes, by its URL (D-218)"""
    data = gh_json(["gh", "issue", "view", url, "--json", "labels"], fork, f"gh issue view {url}")
    found = data.get("labels") if isinstance(data, dict) else None
    if not isinstance(found, list) or not all(isinstance(e, dict) and isinstance(e.get("name"), str) for e in found):
        raise GateError(f"gh issue view {url} --json labels printed no labels list: {str(data)[:200]}")
    return model.Labels.of(e["name"] for e in found if e["name"])


@dataclass(frozen=True)
class First:
    """fork_first's read of a base (D-218, #3166): whether a fork's pull request is open there
    (then the read is an input no verdict key names, S-159-3), and the one that lands first, with
    its head, if one holds the base"""

    forks: bool
    holder: tuple[int, str] | None


def fork_first(
    branch: str,
    number: int,
    repo: str | None,
    judged: Callable[[int, dict[str, Any]], Judgment],
    bot_login: str | None,
) -> First:
    """The fork's pull request that lands first into branch, with its head (D-218, #3166): the
    lowest-numbered one approved_fork reads as holding the base; number is the pull request whose
    judgment reads it; judged, a fork's own judgment without this step, once a pass"""
    forks = open_forks(branch, number, repo)
    for fork in forks:
        head = approved_fork(fork, repo, judged, bot_login)
        if head is not None:
            return First(True, (fork, head))
    return First(bool(forks), None)


@dataclass(frozen=True)
class Judgment:
    """One pull request's judgment in a pass (gate_main's judged_pr): its gate and base, the thread
    it read, and, but for a draft (None: nothing kept), the verdict before the land window's step,
    with its held labels and the window's last held merge, the one kept (S-159-8)"""

    gate: Gate
    base: Base
    before: Gate | None = None
    held: tuple[str, ...] = ()
    last: datetime | None = None
    thread: dict[str, Any] | None = None


@dataclass(frozen=True)
class PassReads:
    """What a pass reads once for every pull request it judges: each base branch's head (D-75),
    the fork that lands first into each base and each fork's own judgment (D-218), each base's land
    window (spec 056), and the latest deploys and open incidents (#1481)"""

    windows: Windows
    incidents: Incidents
    heads: dict[str, BaseRead] = field(default_factory=dict)
    firsts: dict[str, First] = field(default_factory=dict)
    forks: dict[int, Judgment] = field(default_factory=dict)


RELEASE_KEYS = ("dispatch", "after_publish")  # a lane's workflows shipmill dispatches for a tag


def not_released(
    entries: list[dict[str, Any]], config: str | None, read: Callable[[list[str]], str]
) -> list[dict[str, Any]]:
    """The head's checks but each failed job of a lane's release workflow or an environment's
    deploy workflow dispatched (#1485, #2198): shipmill dispatches it on the branch for a tag, so
    GitHub records its run on the head though the run tests or deploys the tag; github-ship-watch
    reports its failure. A failed job's workflow run is read, once, only when the config names
    such a workflow"""
    failed = {run for e in entries if is_red(e) and (run := run_of(e)) is not None}
    workflows = release_workflows(config, CONFIG) if config is not None and failed else frozenset()
    if not workflows:
        return entries
    runs = {r for r in sorted(failed) if dispatched_release(read_run(r, read), workflows)}
    return [e for e in entries if not (is_red(e) and run_of(e) in runs)]


def read_run(run: int, read: Callable[[list[str]], str]) -> dict[str, Any]:
    data = json.loads(read([f"repos/{{owner}}/{{repo}}/actions/runs/{run}"]))
    if not isinstance(data, dict):
        raise GateError(f"workflow run {run} is not an object: {str(data)[:200]}")
    return data


def is_red(entry: dict[str, Any]) -> bool:
    """A check that completed failed, as base_failures reads red"""
    check = check_of(entry)
    return check.done and check.conclusion not in NOT_RED


def run_of(entry: dict[str, Any]) -> int | None:
    """The workflow run an Actions job's check run belongs to, from its URLs"""
    for url in entry.get("urls") or ():
        found = _ACTIONS_URL.fullmatch(url)
        if found is not None:
            return int(found.group(1))
    return None


def dispatched_release(run: dict[str, Any], workflows: frozenset[str]) -> bool:
    """Whether a workflow run is one of release_workflows, started by workflow_dispatch: its path
    is .github/workflows/<the file a lane or an environment names>. The same workflow on a push,
    a pull request, or a schedule tests the head, and so does a dispatched workflow none names"""
    path = run.get("path")
    if run.get("event") != "workflow_dispatch" or not isinstance(path, str):
        return False
    return path.split("@", 1)[0] in {f".github/workflows/{w}" for w in workflows}


def release_workflows(text: str, where: str) -> frozenset[str]:
    """The workflow files the config's lanes name in dispatch or after_publish (#1485), and each
    [environments.<name>] table's deploy workflow, which land dispatches on the tag too (#2198).
    Read with tomllib on 3.11+; on 3.10, plain [lanes.<name>] tables with each key one array of
    strings and plain [environments.<name>] tables with workflow one string, and any other form
    stops the gate rather than being misread"""
    ws = watch_state()
    if ws.tomllib is None:
        return release_workflows_310(text, where, ws) | deploy_workflows_310(text, where, ws)
    try:
        raw = ws.tomllib.loads(text)
    except ws.tomllib.TOMLDecodeError as exc:
        raise GateError(f"{where}: {exc}") from None
    return lane_workflows(raw, where) | deploy_workflows(raw, where, ws)


def lane_workflows(raw: dict[str, Any], where: str) -> frozenset[str]:
    """The workflow files the parsed config's lanes name in dispatch or after_publish"""
    lanes = raw.get("lanes", {})
    if not isinstance(lanes, dict):
        raise GateError(f"{where}: lanes is not a table")
    found: set[str] = set()
    for name, table in lanes.items():
        if not isinstance(table, dict):
            raise GateError(f"{where}: lanes.{name} is not a table")
        for key in RELEASE_KEYS:
            value = table.get(key, [])
            if not isinstance(value, list) or not all(isinstance(w, str) for w in value):
                raise GateError(f"{where}: lanes.{name} {key} is not an array of workflow files: {value!r}")
            found.update(value)
    return frozenset(found)


def release_workflows_310(text: str, where: str, ws: ModuleType) -> frozenset[str]:
    """release_workflows on Python 3.10, without tomllib"""
    unreadable = GateError(f"{where}: can't read [lanes] on Python 3.10: use 3.11+ or plain [lanes.<name>] tables")
    tables = ws.toml_tables(text)
    if re.search(r"^\s*[\"']?lanes[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE) or not ws.blank(
        tables.get("lanes", "")
    ):
        raise unreadable
    found: set[str] = set()
    for name, body in tables.items():
        parts = name.split(".")
        if parts[0] != "lanes" or len(parts) == 1:
            continue
        if len(parts) != 2:
            raise unreadable
        for key in RELEASE_KEYS:
            opened = re.search(rf"^\s*[\"']?{key}[\"']?\s*=\s*\[", body, re.MULTILINE)
            if opened is None:
                if re.search(rf"^\s*[\"']?{key}[\"']?\s*=", body, re.MULTILINE):
                    raise unreadable
                continue
            found.update(array_strings(body[opened.end() :], unreadable))
    return frozenset(found)


def deploy_workflows(raw: dict[str, Any], where: str, ws: ModuleType) -> frozenset[str]:
    """The workflow file each [environments.<name>] table of the parsed config names (#2198),
    its tables read as watch_state.py reads them: a form it refuses stops the gate"""
    try:
        envs = ws.environments_toml(raw, Path(where))
    except ws.Refused as refused:
        raise GateError(str(refused).removeprefix("error: ")) from None
    tables = raw.get("environments", {})
    found: set[str] = set()
    for env in envs:
        value = tables[env.name].get("workflow")
        if value is None:
            continue
        if not isinstance(value, str):
            raise GateError(f"{where}: environments.{env.name} workflow is not a workflow file: {value!r}")
        found.add(value)
    return frozenset(found)


def deploy_workflows_310(text: str, where: str, ws: ModuleType) -> frozenset[str]:
    """deploy_workflows on Python 3.10, without tomllib: plain [environments.<name>] tables, as
    watch_state.py reads them, with workflow one string"""
    try:
        envs = ws.environments_310(text, Path(where))
    except ws.Refused as refused:
        raise GateError(str(refused).removeprefix("error: ")) from None
    tables = ws.toml_tables(text)
    found: set[str] = set()
    for env in envs:
        body = tables[f"environments.{env.name}"]
        if re.search(r"^\s*[\"']?workflow[\"']?\s*=", body, re.MULTILINE) is None:
            continue
        value = _PLAIN_WORKFLOW.search(body)
        if value is None:
            raise GateError(
                f"{where}: can't read environments.{env.name} workflow on Python 3.10: use 3.11+ or one string"
            )
        found.add(value["basic"] if value["basic"] is not None else value["literal"])
    return frozenset(found)


# a workflow key that is one single-line string, unescaped, alone on its line but for a comment
_PLAIN_WORKFLOW = re.compile(
    r"^\s*[\"']?workflow[\"']?\s*=\s*(?:\"(?P<basic>[^\"\\\n]*)\"|'(?P<literal>[^'\n]*)')\s*(?:#[^\n]*)?$",
    re.MULTILINE,
)


_ARRAY_TOKEN = re.compile(r"\"([^\"\\\n]*)\"|'([^'\n]*)'|(\])|#[^\n]*|[\s,]+|.")


def array_strings(rest: str, unreadable: GateError) -> list[str]:
    """The strings of a TOML array of plain strings, read from just past its [ to its ]: a
    comment is skipped, quotes or a ] in it included, and anything else stops the gate"""
    strings: list[str] = []
    for token in _ARRAY_TOKEN.finditer(rest):
        double, single, close = token.groups()
        if close is not None:
            return strings
        if double is not None or single is not None:
            strings.append(double if double is not None else single)
        elif not token.group().startswith("#") and token.group().strip(" \t\r\n,"):
            raise unreadable
    raise unreadable


def head_checks(branch: str, read: Callable[[list[str]], str]) -> tuple[str, list[dict[str, Any]]]:
    """base_head's reading of a branch's head and its checks, through read, which runs `gh api`
    with the arguments given and returns its output; base_red.py reads a red default branch by
    it (spec 079), so the two never disagree on which check is red or rerunning"""
    ref = urllib.parse.quote(branch, safe="")
    combined = json.loads(read([f"repos/{{owner}}/{{repo}}/commits/{ref}/status?per_page=100"]))
    sha = combined.get("sha") if isinstance(combined, dict) else None
    statuses = combined.get("statuses") if isinstance(combined, dict) else None
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{7,64}", sha) or not isinstance(statuses, list):
        raise GateError(f"the status of {branch}'s head is not a combined status: {combined!r}")
    if len(statuses) < int(combined.get("total_count") or 0):
        raise GateError(f"{branch}@{sha[:7]} has more than 100 commit statuses; the gate judges no partial list")
    entries = [status_entry(s, branch) for s in statuses]
    path = f"repos/{{owner}}/{{repo}}/commits/{sha}/check-runs?per_page=100&filter=all"
    lines = read(["--paginate", path, "--jq", ".check_runs[]"]).splitlines()
    entries += [run_entry(json.loads(line), branch) for line in lines if line.strip()]
    return sha, [{**entry, "rerunning": rerunning(entry, entries)} for entry in newest_entries(entries)]


def rerunning(entry: dict[str, Any], entries: list[dict[str, Any]]) -> bool:
    """Whether a check not done is a rerun of a failure (#1310): the newest earlier attempt of the
    same check (its check suite and name) that completed failed, as base_failures reads red. A
    commit status lists its newest state alone, so it is never a rerun here"""
    if check_of(entry).done:
        return False
    earlier = [e for e in entries if e is not entry and key_of(e) == key_of(entry) and check_of(e).done]
    if not earlier:
        return False
    oldest = datetime.min.replace(tzinfo=timezone.utc)  # noqa: UP017 (3.10)
    previous = max(earlier, key=lambda e: started_of(e) or oldest)
    return check_of(previous).conclusion not in NOT_RED


def status_entry(status: object, branch: str) -> dict[str, Any]:
    """A commit status as the rollup's StatusContext, with its target URL"""
    if not isinstance(status, dict) or not all(isinstance(status.get(k), str) for k in ("context", "state")):
        raise GateError(f"a commit status on {branch}'s head is not {{context, state}}: {status!r}")
    return {
        "context": status["context"],
        "state": status["state"].upper(),
        "startedAt": status.get("created_at"),
        "urls": [str(status.get("target_url") or "")],
    }


def run_entry(run_: object, branch: str) -> dict[str, Any]:
    """A check run as the rollup's CheckRun, keyed by its check suite, which a rerun of its jobs
    stays in, with its id (an Actions job's) and its URLs"""
    suite = run_.get("check_suite") if isinstance(run_, dict) else None
    if (
        not isinstance(run_, dict)
        or not isinstance(run_.get("id"), int)
        or not all(isinstance(run_.get(k), str) for k in ("name", "status"))
        or not isinstance(suite, dict)
        or not isinstance(suite.get("id"), int)
    ):
        raise GateError(f"a check run on {branch}'s head is not {{id, name, status, check_suite}}: {run_!r}")
    return {
        "workflowName": f"suite {suite['id']}",
        "name": run_["name"],
        "status": run_["status"].upper(),
        "conclusion": str(run_.get("conclusion") or "").upper(),
        "startedAt": run_.get("started_at"),
        "urls": [str(run_.get(k) or "") for k in ("html_url", "details_url")],
        "id": run_["id"],
        "app": app.get("id") if isinstance(app := run_.get("app"), dict) else None,  # base_red.py's (spec 079)
    }


def repairs_of(body: str, reading: model.Marker | None = None) -> list[str]:
    """The failed run's URL a pull request repairs: shipmill's own body (D-62) by the `item
    repairs=` pair that opens it (spec 160); a person's body by the `read repairs=` of the
    reading bound to it (body_reading). A `Repairs:` line counts for nothing"""
    if item_marks.signed(body):
        found = item_marks.read(body, item_marks.HOME)
        return [] if found is None or found.repairs is None else [found.repairs]
    named = None if reading is None else reading.values.get("repairs")
    return [] if not isinstance(named, model.Token) else [named.text]


def repaired(entry: dict[str, Any], named: list[str]) -> bool:
    """Whether a repairs= URL names the failed check: its workflow run's URL, its job's, its check
    run's, or, for a commit status, its exact target URL"""
    urls = {u for u in entry["urls"] if u}
    runs = {int(found.group(1)) for found in map(_ACTIONS_URL.fullmatch, urls) if found is not None}
    for url in named:
        actions, check_run = _ACTIONS_URL.fullmatch(url), _CHECK_RUN_URL.fullmatch(url)
        if url in urls:
            return True
        if actions is not None and actions.group(2) is not None:
            if int(actions.group(2)) == entry.get("id"):
                return True
        elif actions is not None and int(actions.group(1)) in runs:
            return True
        if check_run is not None and int(check_run.group(1)) == entry.get("id"):
            return True
    return False


def base_failures(
    branch: str, sha: str, entries: list[dict[str, Any]], named: list[str]
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """The base head's failed checks no run the pull request repairs names (repairs_of), those one
    does, and the checks rerunning after a failure there, which are not green yet (D-75, #1310)"""
    red: list[str] = []
    repairs: list[str] = []
    pending: list[str] = []
    for entry in entries:
        check = check_of(entry)
        if check.done and check.conclusion not in NOT_RED:
            (repairs if repaired(entry, named) else red).append(f"{check.name} failed on {branch}@{sha[:7]}")
        elif entry.get("rerunning"):
            pending.append(f"{check.name} rerunning on {branch}@{sha[:7]}")
    return tuple(red), tuple(repairs), tuple(pending)


def triage_state() -> ModuleType:
    """triage_state.py's logic, imported on first use: no load from a file (S-148-9)"""
    return importlib.import_module("shipmill.state.triage")


def commit_messages(data: dict[str, Any], number: int) -> list[tuple[str, str]]:
    """Each of the PR's commits, its short sha and its whole message, as gh pr view lists them"""
    commits = data.get("commits")
    if not isinstance(commits, list):
        raise GateError(f"gh pr view {number} listed no commits")
    found = []
    for commit in commits:
        if not isinstance(commit, dict) or not isinstance(commit.get("oid"), str):
            raise GateError(f"a commit of #{number} is not {{oid, messageHeadline, messageBody}}: {commit!r}")
        message = f"{commit.get('messageHeadline') or ''}\n{commit.get('messageBody') or ''}"
        found.append((commit["oid"][:7], message))
    return found


# An issue a closing keyword names, read with its body's facts and its comments, so a person's body
# is told to have a check by its `read check=yes` reading alone (spec 160 section 3)
CLOSED_ISSUE = (
    "state body updatedAt createdAt lastEditedAt author { __typename login } authorAssociation comments(last: 100) { "
    "nodes { databaseId author { __typename login } authorAssociation body createdAt lastEditedAt } }"
)


def closing_problems(
    data: dict[str, Any], number: int, repo: str | None, thread: dict[str, Any], bot_login: str | None = None
) -> list[str]:
    """Why the PR is refused for its closing keywords (D-76, D-79). A commit's keyword counts
    anywhere in its message, as GitHub closes by it: commit_closes' rule (#988). The title is read
    by triage_state.py's title_closes, the rule shipped.py reads too: one anywhere outside a code
    span, naming owner/repo#N naming nothing, as the squash commit it becomes (D-96, #987). The body
    closes by GitHub's closing references alone (closing_refs, spec 160 E5), never its keywords'
    text. The title's or a commit's keyword naming the issue the pull request builds part of
    (parts_of: the `item part_of=` pair, or a person's `read part_of=`), then the title's, a
    commit's, or a closing reference's naming an open issue of the repo with a check (the
    `item check=yes` pair of shipmill's body, the `read check=yes` reading of a person's, as
    triage_state.py's has_check reads it, never a `## Check` section), read once in GraphQL for
    every number the keywords name; a commit naming owner/repo#N or an issue's URL takes that
    read even when nothing else is named, since it names the PR's repo. In the same read, a keyword
    naming an open pull request other than this one (#1321). And, read
    from the text alone, a title or a commit writing a Dependabot alert as #N (dependabot_alerts)"""
    ts = triage_state()
    title_text = str(data.get("title") or "")
    messages = commit_messages(data, number)
    alerts = [("the title", n) for n in dependabot_alerts(title_text)]
    alerts += [(f"commit {sha}", n) for sha, text in messages for n in dependabot_alerts(text)]
    parts = parts_of(data, thread, bot_login)
    title = [("the title", n) for n in sorted(ts.title_closes(title_text))]
    commits = [(f"commit {sha}", ref) for sha, text in messages for ref in commit_closes(ts, text)]
    in_body = [("the body", n) for n in closing_refs(thread, number)]
    read: tuple[str, dict[int, dict[str, Any] | None]] | None = None
    if any(owner is not None for _, (owner, _) in commits):
        every = {n for _, n in title + in_body} | {n for _, (_, n) in commits}
        wanted = sorted(n for n in every if 0 < n <= GRAPHQL_INT)
        read = issues_of(wanted, number, repo, CLOSED_ISSUE, "state") if wanted else ("", {})
    own = read[0].lower() if read is not None else ""
    # the title and the commits: what lands as commits under a squash merge
    landed = title + [(where, n) for where, (owner, n) in commits if owner is None or owner.lower() == own]
    parted = [(where, n) for where, n in landed if n in parts]
    problems: list[str] = [
        Reason(Code.CLOSES_PART_OF, f"{where} closes #{n}, which the pull request builds part of")
        for where, n in parted
    ]
    problems += [
        Reason(Code.DEPENDABOT_NUMBER, f"{where} writes Dependabot alert #{n}: write alert {n} or its URL")
        for where, n in alerts
    ]
    named = [pair for pair in landed if pair not in parted] + in_body
    numbers = sorted({n for _, n in named if 0 < n <= GRAPHQL_INT})
    if not numbers:
        return problems
    _, nodes = read if read is not None else issues_of(numbers, number, repo, CLOSED_ISSUE, "state")
    for where, n in named:
        node = nodes.get(n)
        if not isinstance(node, dict) or node.get("state") != "OPEN":
            continue
        if node.get("__typename") == "PullRequest" and n != number:
            problems.append(Reason(Code.CLOSES_PULL_REQUEST, f"{where} closes #{n}, an open pull request"))
        elif node.get("__typename") == "Issue" and item_rules.has_check(node, bot_login):
            checked = f"{where} closes #{n}, an open issue with a ## Check: link it with --part-of {n} instead"
            problems.append(Reason(Code.CLOSES_CHECKED_ISSUE, checked))
    return problems


# a Dependabot alert written as #N (#1321): `Dependabot #N`, `Dependabot alert #N`, `Dependabot
# alerts #N and #M`, `#N, #M` and `#N, and #M` too, in any case; each #N of it is an alert's number,
# which GitHub reads as the repo's issue or pull request of that number
DEPENDABOT = re.compile(
    r"\bdependabot(?:\s+alerts?)?:?\s+#[0-9]+\b(?:\s*(?:,\s*(?:and\s+)?|and\s+|&\s*)#[0-9]+\b)*", re.IGNORECASE
)


def dependabot_alerts(text: str) -> list[int]:
    """The alert numbers a text writes as #N after Dependabot, in order, each once"""
    found: list[int] = []
    for match in DEPENDABOT.finditer(text):
        found += [n for n in map(int, re.findall(r"#([0-9]+)", match.group(0))) if n not in found]
    return found


def commit_closes(ts: ModuleType, message: str) -> list[tuple[str | None, int]]:
    """Each issue a commit message's closing keywords name, as GitHub closes by them once the
    commit reaches the default branch (D-79, #988): any of triage_state.py's KEYWORDS as a whole
    word, in any case, an optional colon, whitespace, then #N, owner/repo#N, or an issue's URL
    https://github.com/owner/repo/issues/N (#993; a /pull/N URL names nothing), anywhere in the
    message, mid-line, in backticks, and in a fence too. Each with its owner/repo, None for #N; a
    number past 18 digits (`domain.grammar`'s NUMBER) names nothing"""
    closer = re.compile(
        rf"\b{ts.KEYWORDS}:?\s+(?:([\w.-]+/[\w.-]+)?#([0-9]{{1,18}})"
        r"|https://github\.com/([\w.-]+/[\w.-]+)/issues/([0-9]{1,18}))\b",
        re.IGNORECASE,
    )
    return [(owner or url_owner or None, int(n or url_n)) for owner, n, url_owner, url_n in closer.findall(message)]


def retro() -> ModuleType:
    """retro.py's logic, imported on first use: no load from a file (S-148-9)"""
    return importlib.import_module("shipmill.scripts.retro")


def specs_script() -> ModuleType:
    """specs.py's logic, imported on first use: no load from a file (S-148-9)"""
    return importlib.import_module("shipmill.scripts.specs")


# what the answer is read from (spec 055): a pull request's or an issue's creation and its newest
# comments, and a pull request's force-pushes; the github-pr-triage eval cases record this read
THREAD = (
    "createdAt comments(last: 100) { pageInfo { hasPreviousPage } "
    "nodes { databaseId author { __typename login } authorAssociation body createdAt lastEditedAt url } }"
)
FORCE_PUSHES = (
    "timelineItems(last: 100, itemTypes: [HEAD_REF_FORCE_PUSHED_EVENT]) { pageInfo { hasPreviousPage } "
    "nodes { ... on HeadRefForcePushedEvent { createdAt beforeCommit { oid } } } }"
)
# an issue's thread, and its labels: a needs-decision label holds a pull request naming it (#1942)
OPENED_BY = "author { __typename login } authorAssociation"  # who opened the pull request (S-055-7)
# an issue's thread with its body, which may name the spec it builds, and who wrote it (S-122-7)
ISSUE_BODY = f"{THREAD} body lastEditedAt {OPENED_BY} updatedAt"  # updatedAt: the verdict's key (S-159-1)
ISSUE_THREAD = f"{ISSUE_BODY} labels(first: 100) {{ nodes {{ name }} }}"
FULL_SHA = re.compile(r"[0-9a-f]{40}")
# the head a question on a pull request was asked at, in full, is its needs-decision marker's head key
# (needs-decision.md, question_family.head); a 7-hex prefix is no name, since a commit sharing it can
# be made to order
DIFFERS = "answered at {sha7}, and the change differs since"
NOT_RECOMMENDED = "the answer doesn't take the recommended option"
RELAY_NOT_COUNTED = "relay not counted: {reason}"  # a relay out of its grammar (D-93)
NO_HEAD = (
    "the question names no head: ask again with the `decision ask` command, which names it in the needs-decision "
    "marker's head key"
)


# Spec 158: the pull request's facts the thread's read takes too, so the item cache gets them in full
PULL_FACT_FIELDS = (
    "number title body lastEditedAt state closedAt updatedAt labels(first: 100) { nodes { name } } headRefOid "
    "baseRefName isDraft mergeStateStatus isCrossRepository assignees(first: 100) { nodes { login } } "
    "commits(last: 1) { nodes { commit { statusCheckRollup { state } } } } repository { nameWithOwner }"
)
PULL_FACT_KEYS = ("number", "state", "updatedAt", "labels", "headRefOid", "mergeStateStatus", "repository")
# S-159-1: the base branch's head commit and its check rollup, which a stored verdict's key holds
BASE_REF = "baseRef { target { ... on Commit { oid statusCheckRollup { state } } } }"


def pull_field(number: int) -> str:
    """The GraphQL field of pull request number's thread, and its head branch's name (#1943), with
    its closing references (spec 160 E5), its facts (spec 158) and its base branch's head (spec 159)"""
    return (
        f"pullRequest(number: {number}) {{ headRefName {OPENED_BY} {THREAD} {FORCE_PUSHES} {CLOSING_REFS} "
        f"{PULL_FACT_FIELDS} {BASE_REF} }}"
    )


def record_pull(
    thread: dict[str, Any], checkout: str, read_at: datetime, err: TextIO, bot_login: str | None = None
) -> None:
    """Spec 158: the pull request's facts from its thread's read, written to the item cache of the
    checkout, the --bot-login's App alone writing shipmill's own text (D-62); a thread read without
    them (an older answer) writes nothing, and a cache that can't be written says why on err"""
    if not all(key in thread for key in PULL_FACT_KEYS):
        return
    from shipmill import item_cache  # only when a read writes: it imports the triage read

    folder = item_cache.state_folder(Path(checkout))
    if folder is None:
        return
    owner, name = str(thread["repository"]["nameWithOwner"]).split("/")
    if (thread["comments"].get("pageInfo") or {}).get("hasPreviousPage") is not False:
        # #2960: facts are read from a whole thread; the item cache reads this one itself
        err.write(f"item cache: not written: #{thread['number']}'s read holds only its newest comments\n")
        return
    whole = {**thread, "comments": {"nodes": thread["comments"]["nodes"]}}
    facts = triage_state().pull_facts(whole, (owner, name), bot_login=bot_login)
    why = item_cache.record(folder, [facts], read_at, login=bot_login)  # S-158-31: the login it extracted with
    if why is not None:
        err.write(f"item cache: read-only: {why}\n")


def thread_read(number: int) -> list[str]:
    """`gh api`'s arguments for the GraphQL read of pull request number's thread"""
    query = (
        "query($owner: String!, $repo: String!) { repository(owner: $owner, name: $repo) { "
        f"{pull_field(number)} }} }}"
    )
    return ["graphql", "-F", "owner={owner}", "-F", "repo={repo}", "-f", f"query={query}"]


def pr_thread(number: int, repo: str | None) -> dict[str, Any]:
    """The pull request's thread, one GraphQL read; a gh failure exits 1, a shape the gate can't
    read stops it"""
    cmd, env = api(thread_read(number), repo)
    answer = json.loads(gh(cmd, number, env))
    data = answer.get("data") if isinstance(answer, dict) else None
    found = data.get("repository") if isinstance(data, dict) else None
    node = found.get("pullRequest") if isinstance(found, dict) else None
    if not isinstance(node, dict):
        raise GateError(f"GitHub's GraphQL gave no thread for #{number}: {answer!r}")
    cut_off(number, node)
    return node


def named_issues(data: dict[str, Any], number: int, thread: dict[str, Any], bot_login: str | None) -> list[int]:
    """The issues the pull request names (spec 160 E1, E5): those GitHub's closing references link
    (closing_refs), those its title closes as the squash commit it becomes (triage_state.py's
    title_closes, D-96), and the one it builds part of (parts_of). A body's closing keyword or
    `Part of #N` line counts for nothing beyond what GitHub links"""
    refs = triage_state().title_closes(str(data.get("title") or ""))
    refs |= {*closing_refs(thread, number), *parts_of(data, thread, bot_login)}
    return sorted(n for n in refs if 0 < n <= GRAPHQL_INT and n != number)


# GitHub's closing references of a pull request, read with its thread (spec 160 E5)
CLOSING_REFS = "closingIssuesReferences(first: 100) { nodes { number repository { nameWithOwner } } }"


def closing_refs(thread: dict[str, Any], number: int) -> list[int]:
    """The issues of the pull request's own repo GitHub's closing references link (spec 160 E5):
    what GitHub reads in its body, or a link by hand, never a keyword's text. The first 100; a
    shape the gate can't read stops it"""
    found = thread.get("closingIssuesReferences")
    nodes = found.get("nodes") if isinstance(found, dict) else None
    if not isinstance(nodes, list):
        raise GateError(f"the thread of #{number} has no closingIssuesReferences nodes: {found!r}")
    own = dig_repo(thread, number).lower()
    named: set[int] = set()
    for node in nodes:
        repository = node.get("repository") if isinstance(node, dict) else None
        name = repository.get("nameWithOwner") if isinstance(repository, dict) else None
        if not isinstance(name, str) or not isinstance(node.get("number"), int):
            raise GateError(f"a closing reference of #{number} names no issue: {node!r}")
        if name.lower() == own:
            named.add(node["number"])
    return sorted(named)


def parts_of(data: dict[str, Any], thread: dict[str, Any] | None, bot_login: str | None) -> set[int]:
    """The issue the pull request builds part of (spec 160 E1): shipmill's own body (D-62) by the
    `item part_of=` pair opening it, as `shipmill pr open --part-of` writes it; a person's by the
    `read part_of=` of the reading bound to it (body_reading), a plain #N, as spec_refs reads a
    spec pull request. A `Part of #N` line counts for nothing"""
    body = str(data.get("body") or "")
    if item_marks.signed(body):
        own = item_marks.part_of(body)
        return set() if own is None else {own}
    reading = body_reading(thread, bot_login)
    ref = None if reading is None else reading.values.get("part_of")
    return {ref.number} if isinstance(ref, model.ItemRef) and ref.repo == item_marks.HOME else set()


Issues = dict[int, dict[str, Any] | None]  # the named issues' threads, by number (None: no such issue)


def threads_of(
    data: dict[str, Any], number: int, repo: str | None, bot_login: str | None = None
) -> tuple[dict[str, Any], Issues]:
    """The pull request's thread and then, in one more GraphQL read, the threads of the issues it
    names (named_issues, which reads GitHub's closing references and the reading of a person's body
    from the thread), with their labels (ISSUE_THREAD), which the veto (#1309), the answer (spec
    055), and an issue's open question (#1942) read; without such an issue, pr_thread's read alone"""
    thread = pr_thread(number, repo)
    numbers = named_issues(data, number, thread, bot_login)
    if not numbers:
        return thread, {}
    return thread, repository_of(numbers, number, repo, ISSUE_THREAD)[1]


# a trusted veto of a decision taken at notify, not handled (D-48, #1309)
VETOED = "vetoed by @{login} at {at}, not handled"
# a thread cut off at the newest 100 comments, holding a veto its read can't place (#1330)
VETO_CUT_OFF = (
    "the thread of {where} is cut off at 100 comments: a veto in it can't be ruled out handled or not, "
    "so a person looks"
)


def open_veto_in(ts: ModuleType, read: list[Any], bot_login: str | None, maintainers: Container[str]) -> bool:
    """Whether a window of a thread's comments holds a veto (triage_state.py's vetoes_or_relays) that
    no newer veto-handled marker by the --bot-login or an OWNER, MEMBER, or COLLABORATOR in it
    answers: the decided marker may be older than the window, so such a veto may count (#1330)"""
    veto, handled = -1, -1
    for i, comment in enumerate(read):  # triage_state.py's Comment, the reading bound to each (spec 160)
        handles = thread_marks.opens(comment.body, thread_marks.VETO_HANDLED)
        if handles and ts.trusted(comment.login, comment.association, bot_login):
            handled = i
        elif item_rules.vetoes_or_relays(read[i], bot_login, maintainers):
            veto = i
    return veto > handled


def vetoes_of(
    data: dict[str, Any],
    number: int,
    thread: dict[str, Any],
    issues: Issues,
    bot_login: str | None,
    maintainers: Container[str],
) -> tuple[str, ...]:
    """Each unhandled veto of a decision taken at notify on the pull request or on an issue it closes
    (GitHub's closing references, closing_refs, or its title's keyword, title_closes), read as
    triage_state.py reads VETOED (unhandled_veto): after the first decided marker by the --bot-login or
    an OWNER, MEMBER, or COLLABORATOR, a comment by an OWNER, MEMBER, or COLLABORATOR other than the
    --bot-login, without the agent marker, whose reading records `veto=yes` (spec 160 section 3), or
    the --bot-login's relay of a veto naming a login in maintainers, as the relayed answer names one
    (spec 055; D-103, #1482), with no newer veto-handled marker by such an author; a relayed veto's
    line names the maintainer. The newest 100 comments of each are read, as for the answer; a thread
    with older ones unread, where unhandled_veto finds none but the window holds such a veto with no
    newer veto-handled marker, fails closed with VETO_CUT_OFF, since its decided marker may be older
    than the window (#1330)"""
    ts = triage_state()
    closes = {*ts.title_closes(str(data.get("title") or "")), *closing_refs(thread, number)}
    nodes = [(f"#{number}", thread)]
    for n in sorted(closes):
        issue = issues.get(n)
        if isinstance(issue, dict) and issue.get("__typename") == "Issue":
            nodes.append((f"#{n}", issue))
    found: list[str] = []
    for where, node in nodes:
        comments, whole = comments_of(node, where)
        read = item_rules.comment_tuples(node, bot_login)
        at = item_rules.unhandled_veto(read, bot_login, maintainers)
        if at is not None:
            when = moment(comments[at]["createdAt"], f"a comment of {where}'s createdAt")
            stamp = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: UP017 (3.10)
            who = item_rules.relayed_veto(read[at], bot_login, maintainers) or read[at].login
            found.append(Reason(Code.VETO_OPEN, VETOED.format(login=who, at=stamp)))
        elif not whole and open_veto_in(ts, read, bot_login, maintainers):
            found.append(Reason(Code.VETO_CUT_OFF, VETO_CUT_OFF.format(where=where)))
    return tuple(found)


def unread_of(
    data: dict[str, Any],
    number: int,
    thread: dict[str, Any],
    issues: Issues,
    bot_login: str | None,
    recorded: Callable[[], Sequence[datetime]] = tuple,
) -> tuple[str, ...]:
    """S-160-13, S-160-14 (spec 160 section 3): the pull request, and each issue it closes or builds
    part of (named_issues), whose texts the prose rule reads MARKER_MALFORMED or UNREAD: a
    marker line of shipmill's own that breaks the grammar, or a trusted person's text (its body or
    a comment, the --bot-login's without the agent marker where no App is set) with no reading
    bound to it. Each holds the pull request, `#N: unread: @alice's comment of 2026-12-15`, so no
    answer, veto or hold a person wrote is merged past before triage reads it. The newest 100
    comments of each are read, from the thread the veto reads; a thread with older comments than
    those holds it too (UNREAD_CUT_OFF), since an unread comment among them can't be ruled out.
    S-160-33, S-160-34 (D-199): a legacy text of shipmill's own holds it too (LEGACY_TEXT): on an
    issue it names until a newer verdict pair of shipmill's own there, on the pull request until a
    newer review record by the --bot-login (``recorded``, read only then)"""
    repo = str(dig_repo(thread, number))
    nodes = [(number, thread)]
    for n in named_issues(data, number, thread, bot_login):
        issue = issues.get(n)
        if isinstance(issue, dict) and issue.get("__typename") == "Issue":
            nodes.append((n, issue))
    found: list[str] = []
    for n, node in nodes:
        _, whole = comments_of(node, f"#{n}")
        texts = readings.node_texts(node, repo, bot_login)
        lift = None if n == number else readings.ISSUE_LIFT
        held = readings.item_rule_of(texts, bot_login, lift=lift)
        if held is not None and held.state == model.LEGACY and n == number:
            held = readings.item_rule_of(texts, bot_login, lift=lift, lifted=recorded())
        if held is not None:
            found.append(Reason(PROSE_CODES[held.state], f"#{n}: {held.note}"))
        if not whole:
            found.append(Reason(Code.UNREAD_TEXT, UNREAD_CUT_OFF.format(where=f"#{n}")))
    return tuple(found)


# The gate's code for each state the prose rule holds a pull request or its issue with (spec 160)
PROSE_CODES = {
    model.MARKER_MALFORMED: Code.MARKER_MALFORMED,
    model.UNREAD: Code.UNREAD_TEXT,
    model.LEGACY: Code.LEGACY_TEXT,
}


def recorded_at(number: int, repo: str | None, bot_login: str | None) -> tuple[datetime, ...]:
    """S-160-33: when each review record of shipmill's own on the pull request was submitted, the
    review pair opening it (review_marks.verdict): by the --bot-login where it is given, else one
    carrying the agent marker by a trusted person, not a Bot (D-16, D-62 without the App: sessions
    write as the maintainer); one read of
    its reviews"""
    bot = None if bot_login is None else bot_login.lower()
    found = []
    for review in reviews_of(number, repo):
        login = str((review.get("user") or {}).get("login") or "").lower()
        body = str(review.get("body") or "")
        # without the App, a session writes as a trusted person (D-16, D-62): an outsider's or a
        # Bot's marked review is no record of shipmill's own, as record_of reads it
        user = review.get("user") or {}
        person = user.get("type") != "Bot" and author_rules.trusted(
            str(review.get("author_association")), user.get("login")
        )
        own = (person and agent_marker.carries(body)) if bot is None else login == bot
        if not own or review_marks.verdict(body) is None:
            continue
        submitted = review.get("submitted_at")
        if isinstance(submitted, str) and submitted:
            found.append(moment(submitted, f"a review of #{number}'s submitted_at"))
    return tuple(found)


# A thread past the newest 100 comments the gate reads: an older comment no reading covers can't be
# ruled out, so it holds the pull request until a person looks (S-160-13, fail closed)
UNREAD_CUT_OFF = "{where} has more than 100 comments; only the newest 100 were read"


def dig_repo(thread: dict[str, Any], number: int) -> str:
    """The pull request's repo, owner/name, as its thread's read gives it (PULL_FACT_FIELDS)"""
    found = thread.get("repository")
    name = found.get("nameWithOwner") if isinstance(found, dict) else None
    if not isinstance(name, str) or name.count("/") != 1:
        raise GateError(f"the thread of #{number} names no repository: {found!r}")
    return name


def comments_of(node: dict[str, Any], where: str) -> tuple[list[dict[str, Any]], bool]:
    """A thread's comments, oldest first, and whether they are all of them"""
    comments = node.get("comments")
    nodes = comments.get("nodes") if isinstance(comments, dict) else None
    info = comments.get("pageInfo") if isinstance(comments, dict) else None
    if not isinstance(nodes, list) or not isinstance(info, dict):
        raise GateError(f"the comments of {where} are not {{nodes, pageInfo}}: {comments!r}")
    for comment in nodes:
        if not isinstance(comment, dict) or not all(isinstance(comment.get(k), str) for k in ("body", "createdAt")):
            raise GateError(f"a comment of {where} is not {{body, createdAt}}: {comment!r}")
    return nodes, info.get("hasPreviousPage") is False


# spec 085: the comments whose first line gives an issue's allowed files, and the gate's lines for them
ALLOWING = ("Triage: **implement**", "Proposed plan:")
FILES_SHOWN = 20  # the outside paths printed one a line; the rest are counted
OUTSIDE = "{path} is outside what {issues} {verb}"
OUTSIDE_MORE = "and {more} more outside the allowed files"
CHANGED_SINCE = ", and changed since the answer at {sha7}"  # S-085-14, D-131: why it asks again
FILES_UNREAD = "#{issue}'s allowed files can't be read: {why}"
FILES_CUT_OFF = "the thread of #{issue} is cut off at 100 comments: its allowed files can't be read, so a person looks"
FILES_EDITED = "the allowance on #{issue} changed after this pull request opened"  # S-085-13, D-106


@dataclass(frozen=True)
class Allowance:
    """What an issue lets an agent's pull request change (spec 085): the paths of its counting
    comment's `Files:` lines, None when it declares no allowance, or the line saying why they can't
    be read, which holds the pull request (fail closed)"""

    issue: int
    paths: tuple[str, ...] | None = None
    unread: str = ""


def allowance(node: object, issue: int, opened: datetime, bot_login: str | None) -> Allowance:
    """Issue's allowed files, read from its thread as GraphQL gives it (THREAD): the newest comment
    whose first line past its leading marker lines (allowing_line) starts `Triage: **implement**` or
    `Proposed plan:`, by the --bot-login or an
    OWNER, MEMBER, or COLLABORATOR (retro.py's trusted), created before the pull request opened
    (opened). Each of its lines outside a fence that starts `Files:`, after an optional list bullet,
    adds its backticked paths (metrics.py's FILES_LINE and BACKTICKED, the plan's reading); such a
    line naming no path, or an empty, absolute, or `..` one, can't be read. A counting comment with
    no `Files:` line, no counting comment, or a number that is no issue declares none, save a thread
    cut off at its newest 100 comments with no counting comment among them, which can't be read.
    A counting comment edited when or after the pull request opened (its lastEditedAt; absent or
    null, never edited) holds it with FILES_EDITED, whatever the edit says (S-085-13, D-106)"""
    if not isinstance(node, dict) or node.get("__typename") != "Issue":
        return Allowance(issue)
    rt = retro()
    bots = frozenset({bot_login}) if bot_login else frozenset()
    comments, whole = comments_of(node, f"#{issue}")
    counting = [
        c
        for c in comments
        if allowing_line(c["body"]).startswith(ALLOWING)
        and rt.trusted(c, bots)
        and moment(c["createdAt"], f"a comment of #{issue}'s createdAt") < opened
    ]
    if not counting:
        cut_off = Reason(Code.ALLOWANCE_CUT_OFF, FILES_CUT_OFF.format(issue=issue))
        return Allowance(issue) if whole else Allowance(issue, unread=cut_off)
    if any(edited_since(c, issue, opened) for c in counting):
        return Allowance(issue, unread=Reason(Code.ALLOWANCE_EDITED, FILES_EDITED.format(issue=issue)))
    paths, why = files_lines(counting[-1]["body"])
    if why:
        return Allowance(issue, unread=Reason(Code.ALLOWANCE_UNREADABLE, FILES_UNREAD.format(issue=issue, why=why)))
    return Allowance(issue, paths)


def files_lines(body: str) -> tuple[tuple[str, ...] | None, str]:
    """The allowed files a counting comment's body names, and why they can't be read ("" when
    they can): each of its lines outside a fence that starts `Files:`, after an optional list
    bullet (metrics.py's FILES_LINE), adds its backticked paths (BACKTICKED); the first such line
    files_problem refuses gives the why. None with no `Files:` line. shipmill gh's write-side check
    reads a verdict by it too, before it is posted (#2708)"""
    paths: list[str] = []
    count = 0
    for line in unfenced(body):
        found = FILES_LINE.match(line)
        if found is None:
            continue
        count += 1
        named = BACKTICKED.findall(found.group("paths"))
        why = files_problem(named)
        if why:
            return None, why
        paths += named
    return (tuple(paths) if count else None), ""


def allowing_line(body: str) -> str:
    """The line of a comment ALLOWING is matched against: its first line past the leading
    `<!-- shipmill:... -->` marker lines (marker_text.marker_line), each with the visible line
    right above it (spec 160), so a `Proposed plan:` written under the needs-decision pair, as
    `shipmill triage verdict plan` writes it, counts (#1594); a marker after text, or another HTML
    comment, is the line itself"""
    lines = body.lstrip().split("\n")
    lead = 0
    while lead < len(lines):
        if marker_text.marker_line(lines[lead]):
            lead += 1
        elif lead + 1 < len(lines) and lines[lead].strip() and marker_text.marker_line(lines[lead + 1]):
            lead += 2  # a marker's visible line, then the marker
        else:
            break
    first: str = retro().first_line("\n".join(lines[lead:]))
    return first


def edited_since(comment: dict[str, Any], issue: int, opened: datetime) -> bool:
    """Whether comment was edited when or after the pull request opened: its lastEditedAt, which
    THREAD asks and GitHub gives as null for a comment never edited; a value that is no timestamp
    stops the gate"""
    raw = comment.get("lastEditedAt")
    return raw is not None and moment(raw, f"a comment of #{issue}'s lastEditedAt") >= opened


def files_problem(named: list[str]) -> str:
    """Why a `Files:` line's backticked paths can't be read, or "" when they can"""
    if not named:
        return "`Files:` names no path in backticks"
    for path in named:
        if not path.strip():
            return "`Files:` names an empty path"
        if path.startswith("/"):
            return f"`Files:` names an absolute path, `{path}`"
        if ".." in path:
            return f"`Files:` names a path holding `..`, `{path}`"
    return ""


# #1943: an agent branch's name, <prefix>/<N>-<slug> (D-91's shape, such as fix/1943-y), names issue N
BRANCH_ISSUE = re.compile(r"[A-Za-z0-9._-]+/([1-9][0-9]*)-[A-Za-z0-9._-]+")


def branch_issue(thread: dict[str, Any], number: int) -> int | None:
    """The issue the pull request's head branch names, `<prefix>/<N>-<slug>` (BRANCH_ISSUE), from its
    headRefName, which pull_field asks and GitHub answers whenever asked: a thread without the field
    (a read that didn't ask it), a name of another shape, or the pull request's own number names
    none, and a name that is no string stops the gate (#1943)"""
    if "headRefName" not in thread:
        return None
    name = thread["headRefName"]
    if not isinstance(name, str):
        raise GateError(f"#{number}'s headRefName is not a branch name: {name!r}")
    found = BRANCH_ISSUE.fullmatch(name)
    if found is None:
        return None
    issue = int(found.group(1))
    return issue if issue <= GRAPHQL_INT and issue != number else None


def scoped_issues(data: dict[str, Any], number: int, thread: dict[str, Any], bot_login: str | None) -> list[int]:
    """The issues whose allowed files hold the pull request (spec 085): those it closes or builds
    part of (named_issues) and the one its head branch names (branch_issue), whatever the body
    links, so a body edited to drop its link drops no hold (#1943)"""
    named = named_issues(data, number, thread, bot_login)
    extra = branch_issue(thread, number)
    return named if extra is None or extra in named else sorted({*named, extra})


def with_branch_issue(
    data: dict[str, Any], number: int, repo: str | None, thread: dict[str, Any], issues: Issues
) -> Issues:
    """issues, the threads threads_of read, and the thread of the issue the head branch names when
    the body names it not: one GraphQL read then, a number that is no issue answering None (#1943)"""
    extra = branch_issue(thread, number)
    if extra is None or extra in issues:
        return issues
    return {**issues, **issues_of([extra], number, repo, ISSUE_BODY)[1]}


@dataclass(frozen=True)
class Outside:
    """The changed paths no declared allowance covers (spec 085), and the issues declaring one"""

    paths: tuple[str, ...]
    issues: tuple[int, ...]

    def lines(self, lifted: Container[str] = (), answered: str | None = None) -> tuple[str, ...]:
        """A files: line for each path not lifted, naming every issue that declares an allowance,
        and, past an answer at the head answered, that the path changed since (S-085-14, D-131),
        FILES_SHOWN of them, then how many more"""
        kept = [path for path in self.paths if path not in lifted]
        names = ", ".join(f"#{issue}" for issue in self.issues)
        verb = "allows" if len(self.issues) == 1 else "allow"
        tail = CHANGED_SINCE.format(sha7=answered[:7]) if answered else ""
        lines = [
            Reason(Code.FILE_OUTSIDE, OUTSIDE.format(path=path, issues=names, verb=verb) + tail)
            for path in kept[:FILES_SHOWN]
        ]
        if len(kept) > FILES_SHOWN:
            lines.append(Reason(Code.FILE_OUTSIDE, OUTSIDE_MORE.format(more=len(kept) - FILES_SHOWN)))
        return tuple(lines)


def files_hold(
    data: dict[str, Any],
    number: int,
    repo: str | None,
    thread: dict[str, Any],
    issues: Issues,
    bot_login: str | None,
    base: Base,
) -> tuple[tuple[str, ...], Outside | None]:
    """The files: lines of an agent's open pull request (spec 085), from the threads threads_of read
    and with_branch_issue's: each scoped issue's (scoped_issues: named, or its branch's) allowance
    that can't be read, else the changed paths outside the declared allowances (outside_of), with
    those paths, which an answer may lift one by one (S-085-14, D-131); none when no scoped issue
    declares one, and then the files aren't read"""
    opened = moment(thread.get("createdAt"), f"#{number}'s createdAt")
    found = [allowance(issues.get(n), n, opened, bot_login) for n in scoped_issues(data, number, thread, bot_login)]
    unread = tuple(a.unread for a in found if a.unread)
    if unread:
        return unread, None
    if all(a.paths is None for a in found):
        return (), None
    outside = outside_of(found, changed_paths(data, number, repo), base.fragments)
    return (outside.lines() if outside else ()), outside


def outside_of(allowances: Iterable[Allowance], changed: Iterable[str], fragments: str | None) -> Outside | None:
    """Each changed path no declared allowance covers (metrics.py's covered: equal, under a path
    ending in `/`, or a match by spec 061's grammar), a file directly inside the fragments folder
    always covered, with every issue that declares one; None when none declares one"""
    declared = [a for a in allowances if a.paths is not None]
    if not declared:
        return None
    union = [p for a in declared for p in a.paths or ()]

    def fragment(path: str) -> bool:
        return fragments is not None and PurePosixPath(path).parent.as_posix() == fragments

    outside = [path for path in dict.fromkeys(changed) if not covered(path, union) and not fragment(path)]
    return Outside(tuple(outside), tuple(sorted(a.issue for a in declared)))


# S-122-7, S-122-8, D-139: the files an approved spec its issue builds allows to its build
SPEC_PATH = re.compile(r"docs/specs/[0-9]{3,}-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
NAMING_SECTIONS = frozenset({"Behaviour", "Acceptance criteria"})
SECTION_HEADING = re.compile(r"^## (.+?)\s*$")
GLOB_CHARS = ("*", "?", "[", "{")


def spec_paths(text: str) -> list[str]:
    """The relative paths a spec writes in code spans in its Behaviour or Acceptance criteria
    section: a span with no white space or glob character that files_problem reads as a path, and
    holds a `/` or ends in a file's extension (specs.py's EXTENSION); a folder, ending in `/`, is none"""
    sp = specs_script()
    section, lines = "", []
    for line in text.splitlines():
        heading = SECTION_HEADING.match(line)
        if heading is not None:
            section = heading.group(1)
        elif section in NAMING_SECTIONS:
            lines.append(line)
    found = []
    for _, span in sp.SPAN.findall("\n".join(lines)):
        span = span.strip()
        if not span or any(c.isspace() for c in span) or any(c in span for c in GLOB_CHARS):
            continue
        if files_problem([span]) or span.startswith("-") or span.endswith("/"):
            continue
        if "/" in span or sp.EXTENSION.match(span):
            found.append(span)
    return found


NOT_TESTS = frozenset({"conftest.py", "__init__.py"})  # fixtures and package setup every test runs


def is_test_file(path: str) -> bool:
    """A test file (S-122-8): under a tests/ directory, or named test_* or *_test.*; never one
    under .github/ (a workflow), nor a conftest.py or __init__.py, which other tests import"""
    pure = PurePosixPath(path)
    if pure.parts[0] == ".github" or pure.name in NOT_TESTS:
        return False
    return "tests" in pure.parts[:-1] or pure.name.startswith("test_") or pure.stem.endswith("_test")


def proven_ids(text: str) -> set[str]:
    """The criterion ids text's lines name as specs.py coverage reads a test's name or a
    `proves:` line"""
    sp = specs_script()
    ids = set()
    for pattern in (sp.PY_NAME, sp.GO_NAME, sp.RS_NAME):
        ids |= {f"S-{int(m.group(2)):03d}-{int(m.group(3))}" for m in pattern.finditer(text)}
    for m in sp.JS_NAME.finditer(text):
        spec, k = (m.group(2), m.group(3)) if m.group(1) else (m.group(5), m.group(6))
        ids.add(f"S-{int(spec):03d}-{int(k)}")
    for pattern in (sp.HASH_PROVES, sp.SLASH_PROVES):
        for line in pattern.finditer(text):
            ids |= {f"S-{int(a):03d}-{int(b)}" for a, b in sp.PROVEN_ID.findall(line.group(1))}
    return ids


def issue_builds(node: dict[str, Any], bot_login: str | None) -> str | None:
    """The spec file an issue builds part of (S-122-7, #3039): the `item builds=` pair opening
    shipmill's own body (D-62, the App's where a --bot-login names it), or the `read builds=`
    reading bound to a person's body at its edited time, so an edit after the reading binds none;
    never a path its prose names. None for any other issue, or a path that is no spec file"""
    texts = readings.node_texts(node, item_marks.HOME, bot_login)
    body = next((text for text in texts if text.of.id is None), None)
    if body is None:
        return None
    if body.own:
        found = item_marks.of_text(body)
        path = None if found is None else found.builds
    else:
        reading = readings.body_reading(texts)
        named = None if reading is None else reading.values.get("builds")
        path = named.text if isinstance(named, model.Token) else None
    return path if path is not None and SPEC_PATH.fullmatch(path) else None


def spec_allowed(
    outside: Outside,
    data: dict[str, Any],
    number: int,
    thread: dict[str, Any],
    issues: Issues,
    checkout: str,
    bot_login: str | None,
) -> Outside:
    """outside without the paths an approved spec allows its build (S-122-7, S-122-8, D-139): for
    each scoped issue that builds a spec file (issue_builds) whose text on origin/<base> says
    `status: approved` or `status: built`, each path its Behaviour or Acceptance criteria name in a
    code span (spec_paths), covered as an allowed path is, and a test file whose own change adds a
    test named for one of its criteria. A head the checkout can't read lifts no test file"""
    base_ref = base_of(data, checkout)
    read = file_in(checkout)
    named: list[str] = []
    criteria: set[str] = set()
    sp = specs_script()
    bots = frozenset({bot_login}) if bot_login else frozenset()
    for n in scoped_issues(data, number, thread, bot_login):
        node = issues.get(n)
        if not isinstance(node, dict) or node.get("__typename") != "Issue":
            continue
        # an outsider's body widens nothing, read or not (S-085-13's reading, D-106)
        if not retro().trusted(node, bots):
            continue
        spec = issue_builds(node, bot_login)
        if spec is not None:
            text = read(base_ref, spec)
            if text is None or spec_status(text) not in APPROVED_STATUSES:
                continue
            named += spec_paths(text)
            spec_id = f"S-{int(spec.split('/')[-1].split('-')[0]):03d}"
            for line in text.splitlines():
                found = sp.CRITERION.match(line)
                if found is not None and f"S-{found.group(1)}" == spec_id:
                    criteria.add(f"{spec_id}-{int(found.group(2))}")
    if not named and not criteria:
        return outside
    own: list[dict[bytes, LineChange] | None] = []

    def proves(path: str) -> bool:
        if not criteria or not is_test_file(path):
            return False
        if not own:
            own.append(own_lines(checkout, base_ref, str(data["headRefOid"])))
        lines = own[0]
        change = lines.get(diff_key(path)) if lines is not None else None
        if change is None:
            return False
        added = b"\n".join(change[2]).decode("utf-8", "replace")
        return bool(proven_ids(added) & criteria)

    kept = tuple(p for p in outside.paths if not covered(p, named) and not proves(p))
    return Outside(kept, outside.issues)


def files_outside(allowances: Iterable[Allowance], changed: Iterable[str], fragments: str | None) -> tuple[str, ...]:
    """outside_of's files: lines, FILES_SHOWN of them, then how many more"""
    outside = outside_of(allowances, changed, fragments)
    return outside.lines() if outside else ()


def changed_paths(data: dict[str, Any], number: int, repo: str | None) -> tuple[str, ...]:
    """Every path the pull request changes, past gh pr view's first hundred too, and each renamed
    file's old path, from the files API (spec 085)"""
    data["files"] = all_files(data, number, repo)
    if "previous" not in data:
        data["statuses"] = files_api(data, number, repo)
    return (*data["files"], *data["previous"])


# #1767: the gate's line for a plan that misses the goals its issue's triage verdict serves
SERVES_MISSED = "`Serves:` names {serves}, but the triage verdict on #{issue} serves {goals}: name one of its goals"


def verdict_goals(node: object, issue: int, opened: datetime, bot_login: str | None) -> tuple[str, ...]:
    """The goals issue's triage verdict serves (#1767), read from its thread as GraphQL gives it
    (THREAD): the newest comment a verdict pair opens (spec 160, `verdicts`), by the --bot-login or
    an OWNER, MEMBER, or COLLABORATOR (retro.py's trusted), created before the pull request opened,
    the allowance's newest-wins rule (spec 085, D-106); the goal ids its marker's `serves` names.
    None without such a comment (a thread cut off at 100 comments with none among them too), a
    verdict naming no goal (a bug fix), or a number that is no issue: the plan is then read as
    before"""
    if not isinstance(node, dict) or node.get("__typename") != "Issue":
        return ()
    rt = retro()
    bots = frozenset({bot_login}) if bot_login else frozenset()
    comments, _ = comments_of(node, f"#{issue}")
    found = [
        read
        for c in comments
        if (read := verdicts.read(c["body"], verdicts.REPO)) is not None
        and rt.trusted(c, bots)
        and moment(c["createdAt"], f"a comment of #{issue}'s createdAt") < opened
    ]
    return tuple(goal.goal for goal in found[-1].serves) if found else ()


def serves_missed(
    data: dict[str, Any],
    number: int,
    thread: dict[str, Any],
    issues: Issues,
    bot_login: str | None,
    ids: frozenset[str],
) -> tuple[str, ...]:
    """The refused: lines of an agent's pull request whose plan's `Serves:` names none of the goals
    an issue's triage verdict serves (verdict_goals) that the direction still lists (ids; a plan
    can't name an unlisted one), one for each such issue it closes or builds part of, from the
    threads threads_of read (#1767); none for a plan without one `Serves:` line, which
    plan_problems refuses already"""
    serves = plan_serves(str(data.get("body") or ""))
    if serves is None:
        return ()
    named = {part.strip() for part in _QUALITY_IDS.sub(QUALITY_BAR, serves).split(",")}
    opened = moment(thread.get("createdAt"), f"#{number}'s createdAt")
    found: list[str] = []
    for n in named_issues(data, number, thread, bot_login):
        goals = tuple(g for g in verdict_goals(issues.get(n), n, opened, bot_login) if g in ids)
        if goals and not named.intersection(goals):
            missed = SERVES_MISSED.format(serves=serves, issue=n, goals=", ".join(goals))
            found.append(Reason(Code.SERVES_OTHER_GOAL, missed))
    return tuple(found)


def newest_question(comments: list[dict[str, Any]], bots: frozenset[str]) -> int | None:
    """The index of the newest needs-decision question, as retro.py reads one: it carries the
    needs-decision marker, by an OWNER, MEMBER, or COLLABORATOR or the --bot-login"""
    rt = retro()
    for i in range(len(comments) - 1, -1, -1):
        if is_question(comments[i]["body"]) and rt.trusted(comments[i], bots):
            return i
    return None


# #1942: an issue the pull request names that waits on its needs-decision question holds it
WAITS_ON_QUESTION = "#{issue} waits on its question"


def label_names(node: dict[str, Any], where: str) -> model.Labels:
    """An issue's labels, from its labels as ISSUE_THREAD asks them, which GitHub answers
    whenever asked, compared case-blind as GitHub compares them (spec 151): a node without the
    field (a read that didn't ask it) has none, and any other shape the gate can't read stops it"""
    if "labels" not in node:
        return model.Labels()
    labels = node["labels"]
    nodes = labels.get("nodes") if isinstance(labels, dict) else None
    if not isinstance(nodes, list) or not all(
        isinstance(n, dict) and isinstance(n.get("name"), str) and n["name"] for n in nodes
    ):
        raise GateError(f"the labels of {where} are not {{nodes: [{{name}}]}}: {labels!r}")
    return model.Labels.of(n["name"] for n in nodes)


def open_questions(
    data: dict[str, Any], number: int, issues: Issues, bot_login: str | None, maintainers: Container[str]
) -> tuple[str, ...]:
    """The needs-decision lines of a pull request, whoever opened it, naming each issue it closes or
    builds part of (named_issues) that carries the needs-decision label (triage_state.py's
    DECISION_LABEL) while its newest question (newest_question: by the --bot-login or an OWNER,
    MEMBER, or COLLABORATOR) has no answer after it as retro.py's answers_at reads one (a trusted
    person's reply, or the --bot-login's relay naming a maintainer), from the threads threads_of
    read (#1942). A thread cut off at 100 comments with no question among them holds it too, since
    its question may be older; an issue without the label, or a number that is no issue, holds
    nothing. Only the answer on that issue, or the label coming off, lifts it: an answer on the pull
    request doesn't"""
    rt = retro()
    bots = frozenset({bot_login}) if bot_login else frozenset()
    label = item_rules.DECISION_LABEL
    found: list[str] = []
    for n in sorted(issues):  # threads_of read the named issues' threads (named_issues)
        node = issues.get(n)
        if not isinstance(node, dict) or node.get("__typename") != "Issue":
            continue
        if label not in label_names(node, f"#{n}"):
            continue
        comments, whole = comments_of(node, f"#{n}")
        read = rt.readings_of(comments, bots)
        comments = rt.live(comments, bots)
        asked = newest_question(comments, bots)
        if asked is None:
            if not whole:
                found.append(WAITS_ON_QUESTION.format(issue=n))
            continue
        if rt.answered_before(comments, asked, bots, maintainers, read=read) is not None:
            continue  # D-182: it asks again what the maintainer already answered
        question = rt.comment_id(comments[asked])
        if rt.newest_answer_at(comments[asked + 1 :], bots, maintainers, question, read=read) is None:
            found.append(WAITS_ON_QUESTION.format(issue=n))
    return tuple(found)


def issue_question(
    data: dict[str, Any],
    number: int,
    repo: str | None,
    bots: frozenset[str],
    thread: dict[str, Any],
    bot_login: str | None,
    issues: Issues | None = None,
) -> tuple[list[dict[str, Any]], int, Mapping[int, Any]] | None:
    """The newest question on an issue the pull request names (named_issues: it closes it, or builds
    part of it), with that issue's comments and the reading bound to each of its whole thread
    (retro.py's readings_of): one GraphQL read, or none when issues holds threads_of's read of them;
    None without one"""
    numbers = named_issues(data, number, thread, bot_login)
    if not numbers:
        return None
    nodes = issues_of(numbers, number, repo, THREAD)[1] if issues is None else issues
    newest: tuple[datetime, list[dict[str, Any]], int, Mapping[int, Any]] | None = None
    for n in numbers:
        node = nodes.get(n)
        if not isinstance(node, dict) or node.get("__typename") != "Issue":
            continue
        comments, _ = comments_of(node, f"#{n}")
        read = retro().readings_of(comments, bots)
        comments = retro().live(comments, bots)
        asked = newest_question(comments, bots)
        if asked is None:
            continue
        at = moment(comments[asked]["createdAt"], f"a comment of #{n}'s createdAt")
        if newest is None or at > newest[0]:
            newest = (at, comments, asked, read)
    return None if newest is None else (newest[1], newest[2], newest[3])


def asked_at(question: str) -> str | None:
    """The full head a question names in its needs-decision marker's head key; None without one
    (S-055-5): a commit's date is its author's to set, a force-push's beforeCommit may be a head
    pushed after the answer, and a 7-hex prefix can be matched by a commit made to order, so none
    of them names what was answered"""
    return question_family.head(question)


def takes_recommended_reply(said: str) -> bool:
    """Whether an answer, as retro.py's answers_at gives it, takes the question's recommended
    option (S-055-8, spec 160 section 4): a relay's option=1 (S-160-24) or a person's reading of
    `question= option=1`, retro.py's takes; no reply's or question's text is read"""
    return bool(retro().takes(said))


def has_commit(checkout: str, sha: str) -> bool:
    """Whether the checkout holds the commit, fetched from origin when it doesn't yet"""
    if quiet(checkout, "cat-file", "-e", f"{sha}^{{commit}}") is not None:
        return True
    quiet(checkout, "fetch", "--quiet", "origin", sha)
    return quiet(checkout, "cat-file", "-e", f"{sha}^{{commit}}") is not None


def own_change(checkout: str, base_ref: str, sha: str, leaving: tuple[str, ...] = ()) -> str:
    """The pull request's own change at a head: the patch from its merge-base with the base to it,
    leaving out the files named"""
    merge_base = git(checkout, "merge-base", base_ref, sha).strip()
    paths = ("--", ".", *(f":(exclude,literal){path}" for path in leaving)) if leaving else ()
    return git(checkout, "diff", "--no-color", "--no-ext-diff", merge_base, sha, *paths)


def same_approval(checkout: str, base_ref: str, spec: str, answered: str, head: str) -> bool:
    """specs.py same-approval (D-81): exit 0 covers the judged head, any other exit doesn't"""
    cmd = [*SPECS_COMMAND, "same-approval", "--base", base_ref, spec, answered, head]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=checkout).returncode == 0


APPROVED_STATUSES = ("approved", "built")  # a spec whose Behaviour a change asks about (D-81, #1311)
CHANGES_APPROVED = "{spec} changes approved Behaviour"
# the sections filled in on an approved spec after its approval, which same-approval reads as a
# change but which ask nothing here: Issues, by the split's docs PR (spec-gate.md, Split it, step 5),
# and Verification, by the build PR beside its status: line (spec-gate.md, Verify the whole spec)
FILLED_AFTER_APPROVAL = frozenset({"Issues", "Verification"})


def modified_specs(data: dict[str, Any], number: int, repo: str | None) -> tuple[str, ...]:
    """The spec files the PR modifies (the files API's `status: modified`), read as added_specs
    reads the ones it adds, and from the same read"""
    added_specs(data, number, repo)
    statuses: dict[str, str] = data.get("statuses") or {}
    return tuple(f for f, status in statuses.items() if status == "modified" and SPEC_PATH.fullmatch(f))


def spec_status(text: str) -> str | None:
    """A spec's status, its first `status: <word>` line, as specs.py reads it; None without one"""
    for line in text.splitlines():
        found = specs_script().STATUS.match(line)
        if found is not None:
            status: str = found.group(1)
            return status
    return None


def approved_edits(data: dict[str, Any], number: int, repo: str | None, checkout: str) -> list[str]:
    """Each approved or built spec the PR changes past its format (D-81, #1311): for every spec file
    it modifies whose text on origin/<base> says `status: approved` or `status: built`, specs.py
    same-approval --base origin/<base> compares the PR's own change to it, base against head (the
    merge-base as the answered head, whose own change is none). Exit 0, only format or the status:
    line, keeps the verdict, and so does exit 1 when every section it names is Issues or
    Verification, which the split's docs PR and the build PR fill in; any other section asks. An
    approved spec the PR renames (the files API's previous_filename) asks by its old path, unread:
    same-approval reads one path at both commits. A spec PR's added spec is spec_problems'"""
    approved, moved = approved_on_base(data, number, repo, checkout)
    found = [CHANGES_APPROVED.format(spec=s) for s in moved]
    if not approved:
        return found
    base_ref = base_of(data, checkout)
    head = str(data["headRefOid"])
    if not has_commit(checkout, head):
        raise GateError(f"#{number}'s head {head[:7]} is not in {checkout}: run `git -C {checkout} fetch origin`")
    merge_base = git(checkout, "merge-base", base_ref, head).strip()
    for spec in approved:
        cmd = [*SPECS_COMMAND, "same-approval", "--base", base_ref, spec, merge_base, head]
        proc = subprocess.run(cmd, capture_output=True, text=True, cwd=checkout)
        if proc.returncode not in (0, 1):
            raise GateError(f"specs.py same-approval {spec} failed for #{number}: {proc.stderr.strip()}")
        sections = {line[3:].strip() for line in proc.stdout.splitlines() if line.startswith("## ")}
        if proc.returncode == 1 and not sections <= FILLED_AFTER_APPROVAL:
            found.append(CHANGES_APPROVED.format(spec=spec))
    return found


def approved_on_base(data: dict[str, Any], number: int, repo: str | None, checkout: str) -> tuple[list[str], list[str]]:
    """The approved or built specs the PR edits, by their text on origin/<base>: the ones it
    modifies, and the old paths of the ones it renames, from the files API read"""
    candidates = modified_specs(data, number, repo)
    moved = tuple(p for p in data.get("previous") or () if SPEC_PATH.fullmatch(p))
    if not candidates and not moved:
        return [], []
    base_ref = base_of(data, checkout)
    read = file_in(checkout)

    def approved(spec: str) -> bool:
        return spec_status(read(base_ref, spec) or "") in APPROVED_STATUSES

    return [s for s in candidates if approved(s)], [s for s in moved if approved(s)]


def file_in(checkout: str) -> Callable[[str, str], str | None]:
    """A reader of a file's text at a commit of the checkout, None when the commit hasn't it"""

    def read(commit: str, path: str) -> str | None:
        if quiet(checkout, "cat-file", "-e", f"{commit}:{path}") is None:
            return None
        return git(checkout, "show", f"{commit}:{path}")

    return read


def log_entries(text: str) -> dict[str, str]:
    """A decisions log by entry: each `## D-n: <title>` heading's D-n to its lines, the heading's
    included, and "" to the lines before the first; blank lines at either end of one dropped"""
    found: dict[str, list[str]] = {"": []}
    key = ""
    for line in text.splitlines():
        heading = specs_script().DECISION_HEADING.match(line)
        if heading is not None:
            key = f"D-{int(heading.group(1))}"
            found.setdefault(key, [])  # an id twice reads as one entry of both: a change all the same
        found[key].append(line.rstrip())
    return {k: "\n".join(lines).strip("\n") for k, lines in found.items()}


def renumbered(text: str, moved: dict[int, int]) -> str:
    """text with each D-n moved names written as the D-n it moved to, in one pass; any other id
    stays as written (a zero-padded D-01 too)"""
    ids: re.Pattern[str] = specs_script().DECISION_ID
    return ids.sub(lambda m: f"D-{moved[int(m.group(1))]}" if int(m.group(1)) in moved else m.group(0), text)


def log_change(
    read: Callable[[str, str], str | None], merge_base: str, sha: str, log: str, moved: dict[int, int]
) -> dict[str, tuple[str | None, str | None]]:
    """The pull request's own change to a decisions log at a head, by entry: each entry it adds,
    edits, or removes, before and after, its text at the head with the D-n ids moved renumbered"""
    before = log_entries(read(merge_base, log) or "")
    after = log_entries(renumbered(read(sha, log) or "", moved))
    return {k: (before.get(k), after.get(k)) for k in before.keys() | after.keys() if before.get(k) != after.get(k)}


def file_patches(patch: str) -> list[str]:
    """A patch split by file, each piece from its `diff --git` line"""
    return [piece for piece in re.split(r"(?m)^(?=diff --git )", patch) if piece]


def without_index(piece: str) -> str:
    """A file's patch without its `index <blob>..<blob>` line, which names the blobs' hashes"""
    return re.sub(r"(?m)^index [0-9a-f]+\.\.[0-9a-f]+.*\n", "", piece, count=1)


def same_patches(answered: str, head: str, moved: dict[int, int]) -> bool:
    """Whether two own changes' patches are the same, file by file: byte for byte, or, for a text
    file whose lines cite a D-n moved, the same once the answered side's ids are renumbered, the
    index line aside (the renumbering changes the blob)"""
    then, now = file_patches(answered), file_patches(head)
    if len(then) != len(now):
        return False
    for before, after in zip(then, now, strict=True):
        mapped = renumbered(before, moved)
        if mapped == before or "\n@@ " not in mapped:  # nothing moved, or binary: byte for byte
            if before != after:
                return False
        elif without_index(mapped) != without_index(after):
            return False
    return True


def same_change(checkout: str, base_ref: str, answered: str, head: str, specs: tuple[str, ...]) -> bool:
    """Whether the answered head's own change is the judged head's, each against its own merge-base:
    a spec PR's spec files by same-approval (D-81), the decisions log by entry, every other file's
    patch byte for byte, or, when main changed one of those files since, the judged head being what
    git itself makes of the answered head on its new base (own_merge, #2074). A D-n the PR claims
    (a heading its change to the log adds) renumbered by a
    rebase (D-49) is format, matched by its title as same-approval matches it: the one id mapping
    old to new is applied to the answered side's log and other files, so an entry that differs
    only in its id, and the lines citing it, read the same, while a changed entry, a second new
    one, or a line citing another decision differs; when main changed a file citing it too, git's
    merge reads the same once the lines the PR added citing it are renumbered (#2389). A head the
    checkout can't read isn't"""
    if not has_commit(checkout, answered) or not has_commit(checkout, head):
        return False
    if not all(same_approval(checkout, base_ref, spec, answered, head) for spec in specs):
        return False
    sp, read = specs_script(), file_in(checkout)
    answered_base = git(checkout, "merge-base", base_ref, answered).strip()
    head_base = git(checkout, "merge-base", base_ref, head).strip()
    moved = sp.renumbering(sp.claimed(answered_base, answered, read), sp.claimed(head_base, head, read))
    logs = tuple(log.as_posix() for log in sp.DECISION_LOGS)
    for log in logs:
        if log_change(read, answered_base, answered, log, moved) != log_change(read, head_base, head, log, {}):
            return False
    leaving = (*specs, *logs)
    if same_patches(
        own_change(checkout, base_ref, answered, leaving), own_change(checkout, base_ref, head, leaving), moved
    ):
        return True
    return own_merge(checkout, head_base, answered, head, leaving, moved)


def own_merge(
    checkout: str,
    head_base: str,
    answered: str,
    head: str,
    leaving: tuple[str, ...],
    moved: dict[int, int] | None = None,
) -> bool:
    """Whether the judged head is what git itself makes of the answered head on the judged head's
    base (#2074): `git merge-tree --write-tree` merges the answered head into head_base, the judged
    head's merge-base with the base, without a conflict, and the tree it writes has every file as
    the judged head has it, the files named aside, which same_change reads its own way. So a
    rebase or a merge of the base that git did on its own keeps the same own change, whatever
    main changed in the pull request's files since, and a line, a file, or a place in a file that
    differs from git's merge doesn't. With moved, the D-n ids the rebase moved (D-49), two
    things more read the same (#2389), since main took the id the PR claimed: a conflict only in
    the files named, the decisions log both appended an entry to, and a file that differs from
    git's merge only where a line the answered head's own change put there cites a moved id,
    written there as the id it moved to (only_renumbered). Any other
    conflict, which someone resolved (S-055-20's case), a git that can't write the tree (before
    2.38), or any other failure reads as a difference. The names are read as bytes, as git wrote
    them: quiet() strips white space, and a file named as one of the files named after a space
    would pass for it"""
    moved = moved or {}
    aside = {path.encode() for path in leaving}
    cmd = ["git", "-C", checkout, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z"]
    merging = subprocess.run([*cmd, head_base, answered], capture_output=True)
    tree, *conflicted = merging.stdout.split(b"\0")
    # a conflict only in the files same_change reads its own way, over a claim main took
    spared = merging.returncode == 1 and bool(moved) and all(path in aside for path in conflicted if path)
    if not tree or not (merging.returncode == 0 or spared):
        return False
    cmd = ["git", "-C", checkout, "diff", "--no-renames", "--name-only", "-z", tree.decode(), head]
    differing = subprocess.run(cmd, capture_output=True)
    if differing.returncode != 0:
        return False
    left = [path for path in differing.stdout.split(b"\0") if path and path not in aside]
    if not left:
        return True
    if not moved:
        return False
    return all(only_renumbered(checkout, head_base, tree.decode(), head, path, moved) for path in left)


# a hunk's first line removed and its lines removed, its first line added and its lines added
Hunk = tuple[int, list[str], int, list[str]]
HUNK_HEADER = re.compile(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def hunks(checkout: str, old: str, new: str, path: bytes, lines_only: bool) -> list[Hunk] | None:
    """The hunks of a text file's change from old to new, without context; None when git fails
    or for a binary file, and, lines_only, for a file added, removed, or whose mode or newline at
    its end changed, which no line pair shows"""
    proc = subprocess.run(["git", "-C", checkout, *LINE_DIFF, old, new, "--", os.fsdecode(path)], capture_output=True)
    if proc.returncode != 0:
        return None
    found: list[Hunk] = []
    for raw in proc.stdout.split(b"\n"):
        line = raw.decode(errors="surrogateescape")
        if line.startswith(("Binary files ", "GIT binary patch")):
            return None
        if lines_only and line.startswith(("\\", *(mode.decode() for mode in MODE_LINES))):
            return None
        if line.startswith("@@ "):
            header = HUNK_HEADER.match(line)
            if header is None:
                return None
            found.append((int(header.group(1)), [], int(header.group(2)), []))
        elif found and line.startswith("-"):
            found[-1][1].append(line[1:])
        elif found and line.startswith("+"):
            found[-1][3].append(line[1:])
    return found


def only_renumbered(checkout: str, head_base: str, merged: str, head: str, path: bytes, moved: dict[int, int]) -> bool:
    """Whether a file of the judged head differs from git's merge of the answered head (merged,
    a tree) only by the moved D-n ids (#2389): each hunk of git diff between them removes lines
    and adds as many, each the removed line with a moved id written as the id it moved to, and
    every line removed is, by its place in merged, one git's merge put there over head_base: the
    answered head's own. So a line of main's, such as one citing the D-n main took, renumbered,
    even one written as a line of the PR's, a changed line beyond the id, a line citing another
    decision, or a line more or fewer still differs"""
    change = hunks(checkout, merged, head, path, lines_only=True)
    own = hunks(checkout, head_base, merged, path, lines_only=False)
    if not change or own is None:
        return False
    own_places = {start + i for _, _, start, added in own for i in range(len(added))}
    for start, removed, _, added in change:
        if len(removed) != len(added) or not {start + i for i in range(len(removed))} <= own_places:
            return False
        if any(renumbered(old, moved) != new or old == new for old, new in zip(removed, added, strict=True)):
            return False
    return True


CARRIED = "answer carried over from {sha7}: only main's changes since"  # S-055-20, D-108
# the change between two commits as lines, the hunks' positions and context left out
LINE_DIFF = ("diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--unified=0")
MODE_LINES = (b"new file mode ", b"deleted file mode ", b"old mode ", b"new mode ")
LineChange = tuple[list[bytes], list[bytes], list[bytes]]  # a file's mode lines, lines removed, lines added


def line_changes(checkout: str, old: str, new: str) -> dict[bytes, LineChange] | None:
    """The lines git diff removes and adds from old to new, file by file (each file by its
    `diff --git` line), with its mode lines, each list sorted, so where a hunk falls doesn't count;
    a `\\ No newline at end of file` marker stays with its line. None when git fails, or for a
    binary file, whose change no line shows (fail closed, D-108)"""
    proc = subprocess.run(["git", "-C", checkout, *LINE_DIFF, old, new, "--"], capture_output=True)
    if proc.returncode != 0:
        return None
    files: dict[bytes, LineChange] = {}
    current: LineChange | None = None
    last: list[bytes] | None = None  # the list the previous hunk line went to
    hunk = False
    for line in proc.stdout.split(b"\n"):
        if line.startswith(b"diff --git "):
            current, last, hunk = ([], [], []), None, False
            files[line] = current
        elif current is None:
            if line:
                return None  # output git didn't start with a file: not read
        elif line.startswith(b"@@"):
            hunk = True
        elif not hunk:
            if line.startswith((b"Binary files ", b"GIT binary patch")):
                return None
            if line.startswith(MODE_LINES):
                current[0].append(line)
        elif line.startswith((b"-", b"+")):
            last = current[1] if line.startswith(b"-") else current[2]
            last.append(line[1:])
        elif line.startswith(b"\\") and last:
            last[-1] += b"\n\\"
    for change in files.values():
        for lines in change:
            lines.sort()
    return files


def main_change_only(checkout: str, base_ref: str, answered: str, head: str, specs: tuple[str, ...]) -> bool:
    """Whether the change from the answered head to the judged head is exactly main's change
    between their merge-bases with the base, file by file on the lines git diff removes and adds
    (line_changes), and every spec named passes specs.py same-approval between the two heads
    (S-055-20, D-108): a rebase that only resolved conflicts with main. same-approval alone
    carries nothing, and a git read that fails, or a binary file, reads as a difference"""
    if not has_commit(checkout, answered) or not has_commit(checkout, head):
        return False
    answered_base = quiet(checkout, "merge-base", base_ref, answered)
    head_base = quiet(checkout, "merge-base", base_ref, head)
    if not answered_base or not head_base:
        return False
    if not all(same_approval(checkout, base_ref, spec, answered, head) for spec in specs):
        return False
    ours = line_changes(checkout, answered, head)
    return ours is not None and ours == line_changes(checkout, answered_base, head_base)


# S-122-1, D-136: an answer carried over main's change and pins moved to the base's plugin version
CARRIED_PINS = "answer carried over from {sha7}: only main's changes and pins moved to {version} since"
PLUGIN_JSON = ".claude-plugin/plugin.json"
PIN_TEXT = b"uvx shipmill" + b"=="  # split so the release stamp leaves it alone
PIN = re.compile(re.escape(PIN_TEXT) + rb"([0-9A-Za-z.+-]+)")  # a pin: the text, then its version
Block = tuple[list[bytes], list[bytes]]  # a hunk's change block: a run of removed lines, then of added
LineBlocks = tuple[list[bytes], list[Block]]  # a file's mode lines and its change blocks, in order


def plugin_version(checkout: str, commit: str) -> str | None:
    """The version .claude-plugin/plugin.json names at commit; None when the file is missing,
    isn't a JSON object, or names no version as a string"""
    if quiet(checkout, "cat-file", "-e", f"{commit}:{PLUGIN_JSON}") is None:
        return None
    try:
        found = json.loads(git(checkout, "show", f"{commit}:{PLUGIN_JSON}"))
    except ValueError:
        return None
    version = found.get("version") if isinstance(found, dict) else None
    return version if isinstance(version, str) and version else None


def line_blocks(checkout: str, old: str, new: str) -> dict[bytes, LineBlocks] | None:
    """The change from old to new file by file, as line_changes reads it but in order: each
    file's mode lines and its change blocks, a block a run of removed lines followed directly by a
    run of added lines; None when git fails, or for a binary file (fail closed)"""
    proc = subprocess.run(["git", "-C", checkout, *LINE_DIFF, old, new, "--"], capture_output=True)
    if proc.returncode != 0:
        return None
    files: dict[bytes, LineBlocks] = {}
    current: LineBlocks | None = None
    block: Block | None = None
    last: list[bytes] | None = None
    hunk = False
    for line in proc.stdout.split(b"\n"):
        if line.startswith(b"diff --git "):
            current, block, last, hunk = ([], []), None, None, False
            files[line] = current
        elif current is None:
            if line:
                return None
        elif line.startswith(b"@@"):
            hunk, block = True, None
        elif not hunk:
            if line.startswith((b"Binary files ", b"GIT binary patch")):
                return None
            if line.startswith(MODE_LINES):
                current[0].append(line)
        elif line.startswith((b"-", b"+")):
            removing = line.startswith(b"-")
            if block is None or (removing and block[1]):  # a removed line after added ones starts a block
                block = ([], [])
                current[1].append(block)
            last = block[0] if removing else block[1]
            last.append(line[1:])
        elif line.startswith(b"\\") and last:
            last[-1] += b"\n\\"
    return files


def pin_pair(old: bytes, new: bytes, version: bytes) -> bool:
    """Whether a removed and an added line are a pin pair (S-122-1): equal once each pin's
    version is set aside, the same number of pins, at least one version moved, and every pin on
    the added line naming version"""
    before, after = PIN.findall(old), PIN.findall(new)
    if not after or len(before) != len(after) or before == after:
        return False
    if PIN.sub(PIN_TEXT, old) != PIN.sub(PIN_TEXT, new):
        return False
    return all(v == version for v in after)


def only_pins_left(blocks: list[Block], mains: LineChange, version: bytes) -> bool:
    """Whether a file's change blocks are main's lines plus pin pairs: main's removed and added
    lines are set aside first, each once, in order; every line left pairs at its offset in a
    block whose runs have the same length with a line left on the other side as a pin pair"""
    removed, added = Counter(mains[1]), Counter(mains[2])

    def aside(lines: list[bytes], left: Counter[bytes]) -> list[bool]:
        marks = []
        for line in lines:
            marks.append(left[line] > 0)
            if left[line] > 0:
                left[line] -= 1
        return marks

    marked = [(aside(r, removed), aside(a, added)) for r, a in blocks]
    if +removed or +added:  # a line of main's change the change since doesn't carry
        return False
    for (r, a), (r_aside, a_aside) in zip(blocks, marked, strict=True):
        for i, line in enumerate(r):
            if r_aside[i]:
                continue
            if len(r) != len(a) or a_aside[i] or not pin_pair(line, a[i], version):
                return False
        for i in range(len(a)):
            if not a_aside[i] and (len(r) != len(a) or r_aside[i]):
                return False
    return True


def pins_moved(checkout: str, base_ref: str, answered: str, head: str, specs: tuple[str, ...]) -> str | None:
    """The plugin version when the change from the answered head to the judged head is main's
    change between their merge-bases plus pin pairs moving a pin to the version
    .claude-plugin/plugin.json names at the judged head's merge-base, and every spec named passes
    specs.py same-approval between the two heads (S-122-1, D-136); None otherwise: a line in no
    pin pair, a pin moved to another version, a line moved, a binary file, a git read that fails,
    a base with no plugin version"""
    if not has_commit(checkout, answered) or not has_commit(checkout, head):
        return None
    answered_base = quiet(checkout, "merge-base", base_ref, answered)
    head_base = quiet(checkout, "merge-base", base_ref, head)
    if not answered_base or not head_base:
        return None
    version = plugin_version(checkout, head_base)
    if version is None:
        return None
    if not all(same_approval(checkout, base_ref, spec, answered, head) for spec in specs):
        return None
    mains = line_changes(checkout, answered_base, head_base)
    ours = line_blocks(checkout, answered, head)
    if mains is None or ours is None or not set(mains) <= set(ours):
        return None
    for key, (modes, blocks) in ours.items():
        main = mains.get(key, ([], [], []))
        if sorted(modes) != main[0] or not only_pins_left(blocks, main, version.encode()):
            return None
    return version


def pins_aside(lines: list[bytes]) -> list[bytes]:
    """Lines with each pin's version set aside, sorted again"""
    return sorted(PIN.sub(PIN_TEXT, line) for line in lines)


def own_lines(checkout: str, base_ref: str, sha: str) -> dict[bytes, LineChange] | None:
    """A head's own change as line_changes reads it, from its merge-base with the base; None when
    git can't read it or a file is binary (fail closed)"""
    if not has_commit(checkout, sha):
        return None
    merge_base = quiet(checkout, "merge-base", base_ref, sha)
    return line_changes(checkout, merge_base, sha) if merge_base else None


def diff_key(path: str) -> bytes:
    """The `diff --git` line line_changes keys a file by, for a path git writes unquoted"""
    return f"diff --git a/{path} b/{path}".encode()


@dataclass(frozen=True)
class Since:
    """What changed from the answered head's own change to the judged head's, file by file on the
    lines git diff removes and adds (line_changes), each against its own merge-base (S-085-14, D-131)"""

    then: dict[bytes, LineChange]
    now: dict[bytes, LineChange]

    def same(self, path: str, pins: bool = False) -> bool:
        """Whether both heads change path, and its own change is the same at both; with pins,
        once each pin's version is set aside, for an answer carried over moved pins (S-122-3)"""
        key = diff_key(path)
        if key not in self.then or key not in self.now:
            return False
        then, now = self.then[key], self.now[key]
        if pins:
            pairs = zip(then[1:], now[1:], strict=True)
            return then[0] == now[0] and all(pins_aside(a) == pins_aside(b) for a, b in pairs)
        return then == now

    def touched(self, path: str) -> bool:
        """Whether the answered head's own change changes path (S-167-1): the file was in the
        scope its answer accepted"""
        return diff_key(path) in self.then


def since(checkout: str, base_ref: str, answered: str, head: str) -> Since | None:
    """Since between two heads, None when either can't be read"""
    then, now = own_lines(checkout, base_ref, answered), own_lines(checkout, base_ref, head)
    return None if then is None or now is None else Since(then, now)


def acceptance(
    data: dict[str, Any],
    number: int,
    repo: str | None,
    bot_login: str | None,
    checkout: str,
    maintainers: Maintainers,
    thread: dict[str, Any] | None = None,
    issues: Issues | None = None,
) -> Answer:
    """Whether the maintainer's answer covers the judged head (spec 055), and, when it doesn't,
    the needs-decision line that says why (None for no line), and whether it covers the head by
    the head its question names or by its same change, which lifts every files: line of spec 085;
    and the head the question of an answer that counts names, at which each files: line whose
    file's own change is the same lifts (S-085-14, D-131): an answer on an issue before the pull
    request opened covers every head for the other asks, as does one carried over a rebase
    (S-055-20, D-108), and those lift a files: line only that way.
    The newest question on the pull
    request, else, for a pull request the --bot-login or an OWNER, MEMBER, or COLLABORATOR
    opened, on an issue it closes or builds part of; its newest trusted answer, by
    retro.py's newest_answer_at (a relay by the --bot-login counts when it names one of
    maintainers, D-89, and no other comment than the question on its question=, #2625), so a
    bare number after words takes the option and words after a bare number hold it again; a
    relay out of its grammar not counted, `relay not counted: format`
    (its relay marker's refused=, D-93, S-160-24); its whole reply taking the (recommended) option,
    by takes_recommended_reply; given on an issue before the pull request opened, or at the
    head the question names in full (its needs-decision marker's head key) or one whose own
    change is the judged head's, or carried over from that head when the change since it is only
    main's (main_change_only, S-055-20, D-108), the covered answer's line then CARRIED. Anything
    else leaves the question open. A withdrawn question is skipped (retro.py's live), and a
    question with no answer that asks again what an earlier one asked (retro.py's answered_before)
    is judged by that question's answer when it covers the head (D-182, #2737). thread is the pull
    request's, and issues the threads of the issues it names, when this pass already read them"""
    rt = retro()
    bots = frozenset({bot_login}) if bot_login else frozenset()
    thread = pr_thread(number, repo) if thread is None else thread
    comments, whole = comments_of(thread, f"#{number}")
    read = rt.readings_of(comments, bots)
    comments = rt.live(comments, bots)  # D-182: a withdrawn question is skipped
    asked = newest_question(comments, bots)
    on_issue = False
    if asked is None:
        if not whole:
            return Answer(False)  # its own question may be older than the comments read
        if not rt.trusted(thread, bots):
            return Answer(False)  # anyone may write `Fixes #N` in a body: an outsider's PR asks its own
        found = issue_question(data, number, repo, bots, thread, bot_login, issues)
        if found is None:
            return Answer(False)
        (comments, asked, read), on_issue = found, True
    # D-182, #2737: a question asking again what the maintainer already answered, with no answer of
    # its own, is judged by that answer when it covers the head; else the open question stands
    before = rt.answered_before(comments, asked, bots, maintainers, read=read)
    if before is not None:
        judged = answer_to(
            data, number, repo, checkout, thread, comments, before, on_issue, bot_login, maintainers, read
        )
        if judged.covered:
            return judged
    return answer_to(data, number, repo, checkout, thread, comments, asked, on_issue, bot_login, maintainers, read)


def answer_to(
    data: dict[str, Any],
    number: int,
    repo: str | None,
    checkout: str,
    thread: dict[str, Any],
    comments: list[dict[str, Any]],
    asked: int,
    on_issue: bool,
    bot_login: str | None,
    maintainers: Maintainers,
    read: Mapping[int, Any],
) -> Answer:
    """acceptance's reading of the answer to the question at asked in comments (live's, on the
    pull request, or on the issue it names when on_issue), as acceptance says; read is the
    reading bound to each comment of the whole thread (retro.py's readings_of)"""
    rt = retro()
    bots = frozenset({bot_login}) if bot_login else frozenset()
    later = comments[asked + 1 :]
    # #2625: a relay naming another comment than the question, by its question=, answers it not
    answer = rt.newest_answer_at(later, bots, maintainers, rt.comment_id(comments[asked]), read=read)
    if answer is None:
        return Answer(False)
    index = answer[0]
    refused = rt.relay_refused(later[index], bots)  # S-160-24: the relay marker's refused=
    if refused is not None:
        return Answer(False, Reason(Code.RELAY_UNCOUNTED, RELAY_NOT_COUNTED.format(reason=refused)))
    if not takes_recommended_reply(answer[1]):
        return Answer(False, Reason(Code.ANSWER_NOT_RECOMMENDED, NOT_RECOMMENDED))
    head = str(data["headRefOid"])
    answered = asked_at(comments[asked]["body"])

    def covers_head() -> bool:
        if answered is None:
            return False
        if answered == head:
            return True
        return same_change(checkout, base_of(data, checkout), answered, head, added_specs(data, number, repo))

    at = moment(later[index]["createdAt"], f"the answer on #{number}'s createdAt")
    if on_issue and at < moment(thread.get("createdAt"), f"#{number}'s createdAt"):
        # given before the pull request opened: it covers every head for the other asks, and a
        # files: line by the head its question names (S-085-14, D-131)
        return Answer(True, None, covers_head(), answered)
    if answered is None:
        return Answer(False, Reason(Code.QUESTION_NO_HEAD, NO_HEAD))
    if covers_head():
        return Answer(True, None, True, answered)
    specs = added_specs(data, number, repo)
    base_ref = base_of(data, checkout)
    edited, moved = approved_on_base(data, number, repo, checkout)
    if not moved and main_change_only(checkout, base_ref, answered, head, (*specs, *edited)):
        # S-055-20, D-108: it lifts the other asks, and a files: line by its file (S-085-14, D-131)
        return Answer(True, CARRIED.format(sha7=answered[:7]), False, answered)
    version = None if moved else pins_moved(checkout, base_ref, answered, head, (*specs, *edited))
    if version is not None:
        # S-122-1, D-136: main's change and pins moved to the plugin version: every ask, as above
        return Answer(True, CARRIED_PINS.format(sha7=answered[:7], version=version), False, answered, True)
    differs = Reason(Code.ANSWER_DIFFERS, DIFFERS.format(sha7=answered[:7]))
    return Answer(False, differs, False, answered, question=str(comments[asked]["body"]))


# S-122-10, D-140: an answer that doesn't cover the judged head still lifts a spec's asks there
SAME_ASKED = "answer carried over from {sha7}: the asked files' own change is the same"
# S-167-1, D-221: a scope answer lifts the files: line of a file its head touched once the judged
# head's independent review passes
REVIEWED_SCOPE = "answer carried over from {sha7}: no file beyond the answered ones, and the review of {head7} passed"
SCOPE = "scope"
# S-167-2, S-167-4: a record of the judged head that refuses keeps the files: lines asked; any
# other reason it isn't reviewed yet waits on the review instead
REFUSING = (Code.REVIEW_REFUSES, Code.REVIEW_UNCONFIRMED)
APPROVAL_ZONES = ("scope", "accepted-spec")


def spec_asks_lifted(judged: Gate, data: dict[str, Any], checkout: str, answered: str, question: str) -> Gate:
    """The judged head's asks with each spec ask lifted whose spec file passes specs.py
    same-approval between the answered head and the judged head (S-122-10, D-140): a scope or
    accepted-spec ask for a spec whose status becomes approved, when it read approved at the
    answered head too and the answered question's zone line names scope or accepted-spec, so an
    answer to another question approves no spec, and a `<spec> changes approved Behaviour` ask. A
    head the checkout can't read lifts nothing"""
    head = judged.head
    if not has_commit(checkout, answered) or not has_commit(checkout, head):
        return judged
    base_ref = base_of(data, checkout)
    read = file_in(checkout)
    known: dict[str, bool] = {}

    def same(spec: str) -> bool:
        if spec not in known:
            known[spec] = same_approval(checkout, base_ref, spec, answered, head)
        return known[spec]

    # classify's ask for each spec the pull request changes whose status becomes approved, by its
    # zone (spec 067), composed as classify composes it rather than read back from the ask
    approving = {
        f"{zone}: {becomes_approved(path)}": path for path in data.get("files") or () for zone in APPROVAL_ZONES
    }

    def lifted(ask: str) -> bool:
        spec = approving.get(ask)
        if spec is None:
            return False
        # a question's zone (needs-decision.md, The needs-decision marker): what the answered question asked
        zone = question_family.zone(question)
        if zone is None or zone not in APPROVAL_ZONES:
            return False
        return spec_status(read(answered, spec) or "") == "approved" and same(spec)

    asks = tuple(a for a in judged.asks if not lifted(a))
    edits = {CHANGES_APPROVED.format(spec=s): s for s in specs_of(judged.spec_asks)}
    spec_asks = tuple(a for a in judged.spec_asks if not (a in edits and same(edits[a])))
    return replace(judged, asks=asks, spec_asks=spec_asks)


def specs_of(spec_asks: Iterable[str]) -> list[str]:
    """The spec each `<spec> changes approved Behaviour` ask names"""
    suffix = CHANGES_APPROVED.format(spec="")
    return [a[: -len(suffix)] for a in spec_asks if a.endswith(suffix)]


@dataclass(frozen=True)
class Answer:
    """acceptance's reading of the maintainer's answer (spec 055)"""

    covered: bool  # it covers the judged head: the asks lift
    why: str | None = None  # the line saying why it doesn't, or that it was carried over (S-055-20)
    at_head: bool = False  # it covers the head by the head its question names or its same change
    named: str | None = None  # the head the question of an answer that counts names (S-085-14, D-131)
    pins: bool = False  # carried over pins moved to the plugin version: files compare pins aside (S-122-3)
    question: str = ""  # the answered question's body, whose zone line says what it asked (S-122-10)


# The spec of accepted work at notify (spec 067): the --bot-login's decided comment covers its head
ACCEPTED_SPEC = "accepted-spec"
NO_BOT = "no --bot-login names who posts the decided comment, so none counts"
NOT_DECIDED = (
    "no decided comment of {bot} on record; post one with the `decision decide` command, which names the head in "
    "its decided marker's head key"
)
OTHER_ZONE = "the newest decided comment of {bot} is for the zone {zone}; post one for accepted-spec naming the head"
DECIDED_NO_HEAD = (
    "the decided comment names no head: post it again with the `decision decide` command, which names it in the "
    "decided marker's head key"
)
DECIDED_DIFFERS = "decided at {sha7}, and the change differs since; post a new decided comment naming the head"


def notify_zone(zones: tuple[Zone, ...] | None, zone: str) -> bool:
    """Whether classify reports the zone at notify, the level it read from the base"""
    return any(z.zone == zone and z.level == "notify" for z in zones or ())


def decided(
    data: dict[str, Any], number: int, repo: str | None, bot_login: str | None, checkout: str, thread: dict[str, Any]
) -> str | None:
    """Why the spec of accepted work at notify isn't decided at the judged head (spec 067), or None
    when it is: the --bot-login's newest decided comment on the pull request, its zone accepted-spec,
    naming in full in its decided marker's head key the judged head or a head whose own
    change is the judged head's (same_change: the spec files by specs.py same-approval, D-81, the
    decisions log by entry, a claimed D-n renumbered read the same, every other file byte for
    byte or by git's own merge). A decided comment by anyone else never counts, the maintainer's too:
    the maintainer approves by an answer (D-49)"""
    if not bot_login:
        return NO_BOT
    rt = retro()
    comments, _ = comments_of(thread, f"#{number}")
    bot = bot_login.lower()
    mine = [
        found
        for c in comments
        if bot in rt.login_names(c.get("author")) and (found := question_family.decided(c["body"])) is not None
    ]
    if not mine:
        return NOT_DECIDED.format(bot=bot_login)
    newest = mine[-1]
    if newest.zone != ACCEPTED_SPEC:
        return OTHER_ZONE.format(bot=bot_login, zone=newest.zone)
    named = newest.head
    if named is None:
        return DECIDED_NO_HEAD
    head = str(data["headRefOid"])
    if named == head:
        return None
    if same_change(checkout, base_of(data, checkout), named, head, added_specs(data, number, repo)):
        return None
    return DECIDED_DIFFERS.format(sha7=named[:7])


def undecided(why: str) -> Reason:
    """The needs-decision ask of the spec of accepted work that decided reads not decided (spec 067)"""
    return Reason(Code.ACCEPTED_SPEC_UNDECIDED, f"{ACCEPTED_SPEC}: {why}")


# a review of the merging head (spec 055): the records the App writes with `shipmill review record`,
# read from their opening pairs (`review_marks`, spec 160 part 3d)
TRUSTED = author_rules.TRUSTED  # D-16, D-29: whose approval is a record; with write access too (D-223)
DOC_SUFFIXES = (".md", ".mdx", ".rst")  # outside docs/: a .txt there is code (#2406)
TEST_FOLDERS = frozenset({"tests", "test", "fixtures", "fixture"})  # their markdown is what a test reads (#2406)
INSTRUCTION_DIRS = ("skills/", ".claude/", ".claude-plugin/")  # the agents' instructions: code to review
INSTRUCTION_NAMES = frozenset({"CLAUDE.md", "AGENTS.md", "REVIEW.md"})
NO_REVIEW = "no review of {sha7} on record; review it, then record it with shipmill review record"
REVIEW_REFUSED = (
    "the newest review of {sha7} on record refuses it on {confirmed} confirmed finding(s); fix them, review it "
    "again, then record it with shipmill review record"
)
REVIEW_UNVERIFIED = (
    "the newest review of {sha7} on record refuses it on findings no second reviewer checked; verify them "
    "(reviewer-brief.md, Verify a refusal), then record it again"
)
# spec 118: the sessions the pull request's commits name
SESSION_TRAILER = re.compile(r"shipmill-session:[ \t]*([A-Za-z0-9-]{1,64})", re.IGNORECASE)
COMMITS_CAP = 250  # GitHub lists at most 250 commits of a pull request, so a list that long may be cut
NO_WRITER = (
    "the review of {sha7} on record names no writer; review it again, then record it with shipmill review record"
)
TOO_MANY_COMMITS = (
    "#{number} has 250 commits or more, more than the gate reads, so no record shows its review is another "
    "session's; a person's approval of {sha7} lands it"
)
WRITER_PUSHED = (
    "the review of {sha7} on record is by session {writer}, which pushed commit {c7} to it; review it in another "
    "session, then record it with shipmill review record"
)
NO_SESSION = (
    "commit {c7} names no session, so no record shows its review is another session's; a person's approval of "
    "{sha7} lands it"
)


@dataclass(frozen=True)
class PullCommit:
    """A commit of the pull request as `pulls/<n>/commits` lists it: its SHA, the sessions its
    message names on `Shipmill-Session: <id>` lines of their own (lowercase), and its parents' count"""

    sha: str
    sessions: frozenset[str]
    parents: int


def writer_of(review: dict[str, Any]) -> str | None:
    """S-118-11: the session a record's `writer` pair names among its opening pairs (spec 160
    D16), in lowercase, else None"""
    record = review_marks.read(str(review.get("body") or ""))
    return None if record is None else record.writer


def pull_commits(number: int, repo: str | None) -> tuple[PullCommit, ...]:
    """The pull request's commits, oldest first, every page: one read; a gh failure exits 1, a
    commit the gate can't read stops it"""
    path = f"repos/{{owner}}/{{repo}}/pulls/{number}/commits?per_page=100"
    jq = ".[] | {sha: .sha, message: .commit.message, parents: (.parents | length)}"
    cmd, env = api(["--paginate", path, "--jq", jq], repo)
    found = []
    for line in gh(cmd, number, env).splitlines():
        if not line.strip():
            continue
        commit = json.loads(line)
        if (
            not isinstance(commit, dict)
            or not isinstance(commit.get("sha"), str)
            or not isinstance(commit.get("message"), str)
            or not isinstance(commit.get("parents"), int)
        ):
            raise GateError(f"a commit of #{number} is not {{sha, message, parents}}: {commit!r}")
        named = (SESSION_TRAILER.fullmatch(text.strip()) for text in commit["message"].splitlines())
        sessions = frozenset(match.group(1).lower() for match in named if match)
        found.append(PullCommit(commit["sha"], sessions, commit["parents"]))
    return tuple(found)


def commits_once(
    pushed: dict[tuple[int, str], tuple[PullCommit, ...]],
    key: tuple[int, str],
    read: Callable[[], tuple[PullCommit, ...]],
) -> Callable[[], tuple[PullCommit, ...]]:
    """S-118-15: read, for a pull request at a head (key), made the first time it is asked for
    and kept in pushed, so a --wait reads each head's commits once"""

    def once() -> tuple[PullCommit, ...]:
        if key not in pushed:
            pushed[key] = read()
        return pushed[key]

    return once


def not_independent(writer: str | None, commits: Callable[[], tuple[PullCommit, ...]], number: int, sha7: str) -> str:
    """S-118-9 to S-118-13: why a merge record isn't another session's review, the first check
    that fails, in the spec's order, or "" when it passes; commits are read only past a writer"""
    if writer is None:
        return Reason(Code.REVIEW_NO_WRITER, NO_WRITER.format(sha7=sha7))
    listed = commits()
    if len(listed) >= COMMITS_CAP:
        return Reason(Code.COMMITS_UNREAD, TOO_MANY_COMMITS.format(number=number, sha7=sha7))
    for commit in listed:
        if writer in commit.sessions:
            pushed = WRITER_PUSHED.format(sha7=sha7, writer=writer, c7=commit.sha[:7])
            return Reason(Code.REVIEWER_PUSHED, pushed)
    for commit in listed:
        if commit.parents < 2 and not commit.sessions:
            return Reason(Code.COMMIT_WITHOUT_SESSION, NO_SESSION.format(c7=commit.sha[:7], sha7=sha7))
    return ""


def documentation(path: str) -> bool:
    """Whether a changed file is documentation (spec 055): a path under docs/, or, outside it, a
    name ending .md, .mdx, or .rst with no folder named tests, test, fixtures, or fixture on its
    path (#2406: requirements.txt and a test's fixture are code); never the agents' instructions"""
    folders, _, name = path.rpartition("/")
    if path.startswith(INSTRUCTION_DIRS) or name in INSTRUCTION_NAMES:
        return False
    if path.startswith("docs/"):
        return True
    return name.endswith(DOC_SUFFIXES) and TEST_FOLDERS.isdisjoint(folders.split("/"))


def sets_built(patch: str | None) -> bool:
    """Whether a spec's patch adds a `status: built` line, as specs.py reads a status (#1486); a
    patch GitHub omitted (None) reads as one, so a spec the gate can't read needs a review"""
    if patch is None:
        return True
    return any(SPEC_BUILT.fullmatch(line) for line in patch.splitlines())


def builds_spec(path: str, patch: str | None) -> bool:
    """Whether a changed file is a spec its patch sets to built (#1486), the one check docs_only
    and docs_since both apply to documentation (#2406)"""
    return bool(SPEC_PATH.fullmatch(path)) and sets_built(patch)


def docs_only(data: dict[str, Any], number: int, repo: str | None) -> bool:
    """Whether every file the PR touches is documentation: each path gh pr view lists, past its
    first hundred too, and, read from the files API once they all are, each renamed file's old
    path, so a rename out of code reads as touching code; a spec the PR sets to built is not
    (#1486), from the same read's patches, so no other PR costs a call"""
    data["files"] = all_files(data, number, repo)
    if not all(documentation(path) for path in data["files"]):
        return False
    if "patch_of" not in data:
        data["statuses"] = files_api(data, number, repo)
    if not all(documentation(path) for path in data["previous"]):
        return False
    patches: dict[str, str | None] = data["patch_of"]
    return not any(builds_spec(path, patch) for path, patch in patches.items())


def reviews_of(number: int, repo: str | None) -> list[dict[str, Any]]:
    """The pull request's reviews, oldest first, every page: one read; a gh failure exits 1, a
    review the gate can't read stops it"""
    path = f"repos/{{owner}}/{{repo}}/pulls/{number}/reviews?per_page=100"
    cmd, env = api(["--paginate", path, "--jq", ".[]"], repo)
    found = []
    for line in gh(cmd, number, env).splitlines():
        if not line.strip():
            continue
        review = json.loads(line)
        user = review.get("user") if isinstance(review, dict) else None
        if (
            not isinstance(review, dict)
            or not isinstance(review.get("state"), str)
            or not isinstance(review.get("body") or "", str)
            or not (user is None or isinstance(user, dict))
        ):
            raise GateError(f"a review of #{number} is not {{state, body, user, commit_id}}: {review!r}")
        found.append(review)
    return found


def record_of(review: dict[str, Any], bot: str | None, ts: ModuleType) -> str | None:
    """What a review records (spec 055): `merge` or `refuse` for the --bot-login's marked review,
    `approved` for a trusted person's APPROVED review without the agent marker, else None"""
    user = review.get("user") or {}
    login = str(user.get("login") or "").lower()
    body = str(review.get("body") or "")
    state = review["state"]
    if bot is not None and login == bot:
        if state in ("PENDING", "DISMISSED"):
            return None
        return review_marks.verdict(body)  # the `review` pair that opens it (spec 160 part 3d)
    if state != "APPROVED" or user.get("type") == "Bot":
        return None
    if not author_rules.trusted(str(review.get("author_association")), user.get("login")):
        return None
    return None if ts.by_agent(body) else "approved"


def confirmed_of(review: dict[str, Any]) -> int | None:
    """S-075-7: the confirmed count of a record's `findings` pair among its opening pairs (spec
    160 D16), or None for a record without one"""
    record = review_marks.read(str(review.get("body") or ""))
    return None if record is None or record.findings is None else record.findings.confirmed


def unreviewed(
    data: dict[str, Any],
    number: int,
    repo: str | None,
    bot_login: str | None,
    checkout: str,
    inside: bool,
    commits: Callable[[], tuple[PullCommit, ...]],
    approvals: bool = True,
) -> str:
    """Why an agent's code pull request has no review record covering its judged head (spec 055),
    or "" when one does: the --bot-login's newest record covering it, else, with approvals, a
    trusted person's approval covering it (S-167-2: an accepted scope answer carries only on the
    record). A record covers the head at its commit_id, or, in a checkout of the repo,
    at a head whose own change is the same, as same_change reads it for the maintainer's answer. A
    merge record counts only when another session than any its commits name wrote it (spec 118),
    else it reads as none: a person's approval still lands it, and without one its line is why"""
    ts = triage_state()
    bot = bot_login.lower() if bot_login else None
    head = str(data["headRefOid"])
    records = []
    for review in reviews_of(number, repo):
        kind = record_of(review, bot, ts)
        commit = review.get("commit_id")
        if kind is not None and isinstance(commit, str) and FULL_SHA.fullmatch(commit):
            records.append((commit, kind, review))
    known: dict[str, bool] = {head: True}

    def covers(commit: str) -> bool:
        if commit not in known:
            known[commit] = inside and same_change(checkout, base_of(data, checkout), commit, head, specs())
        return known[commit]

    def specs() -> tuple[str, ...]:
        return added_specs(data, number, repo)

    why: str = Reason(Code.UNREVIEWED_HEAD, NO_REVIEW.format(sha7=head[:7]))
    for commit, kind, review in reversed(records):
        if kind != "approved" and covers(commit):
            if kind == "refuse":
                confirmed = confirmed_of(review)
                if confirmed is None:
                    return Reason(Code.REVIEW_UNCONFIRMED, REVIEW_UNVERIFIED.format(sha7=head[:7]))
                return Reason(Code.REVIEW_REFUSES, REVIEW_REFUSED.format(sha7=head[:7], confirmed=confirmed))
            why = not_independent(writer_of(review), commits, number, head[:7])
            if not why:
                return ""
            break
    if approvals and any(kind == "approved" and covers(commit) for commit, kind, _ in records):
        return ""
    return why


def base_of(data: dict[str, Any], checkout: str) -> str:
    """origin/<the PR's base>, which a head's own change is read against; one the checkout lacks
    stops the gate"""
    base_ref = f"origin/{data['baseRefName']}"
    if quiet(checkout, "rev-parse", "--verify", "--quiet", f"{base_ref}^{{commit}}") is None:
        raise GateError(f"{base_ref} is not in {checkout}: run `git -C {checkout} fetch origin`")
    return base_ref


def judge(
    data: dict[str, Any],
    number: int,
    base: Base,
    agent: bool,
    zones: tuple[Zone, ...] | None = None,
    spec: tuple[str, ...] = (),
) -> Gate:
    """zones, classify's for the PR, are given when the base's config has [agents] (spec 030);
    they replace the direction and Protected areas checks. spec is spec_problems' answer, which
    the maintainer's answer doesn't lift (spec 053); the asks are lifted only by acceptance, read
    after this (spec 055). A draft is judged for nothing else (D-67); agent, for a draft, says the
    --bot-login authored it, so its line says to mark it ready"""
    checks = newest_checks(data.get("statusCheckRollup") or ())
    if data["isDraft"]:
        head = data["headRefOid"]
        return Gate(number, data["state"], data["mergeable"], data["baseRefName"], head, checks, draft=True, own=agent)
    files: tuple[str, ...] = data["files"]
    refused: list[str] = []
    if agent and base.ids is not None:
        refused = [Reason(Code.PLAN_REFUSED, p) for p in plan_problems(str(data.get("body") or ""), base.ids)]
    refused += data.get("closes") or ()  # whoever opened it (D-76)
    asks: list[str] = []
    never: list[str] = []
    notices: list[str] = []
    if zones is not None:
        never = [z.line() for z in zones if z.level == "never"]  # no answer lifts it (D-48)
        asks = [Reason(Code.ZONE_ASK, z.line()) for z in zones if z.level == "ask"]
        notices = [z.line() for z in zones if z.level == "notify"]
    elif base.ids is not None or base.reviews:
        edited = direction_edits(files)
        asks += [
            Reason(Code.DIRECTION_EDIT, f"{f} edits the product's direction, which only the maintainer changes (D-34)")
            for f in edited
        ]
        for area in base.protected(files):
            asks += [
                Reason(Code.PROTECTED_AREA, f"{f} matches `{area.glob}` ({area.file}): {area.why}")
                for f in files
                if area.covers(f)
            ]
    return Gate(
        number,
        data["state"],
        data["mergeable"],
        data["baseRefName"],
        data["headRefOid"],
        checks,
        tuple(refused),
        tuple(asks),
        tuple(never),
        tuple(notices),
        spec=spec,
    )


def render(gate: Gate) -> str:
    green = sum(c.done and c.conclusion in GREEN for c in gate.checks)
    failed = [c for c in gate.checks if c.done and c.conclusion not in GREEN]
    pending = [c for c in gate.checks if not c.done]
    lines = [
        f"#{gate.number} {VERDICT_NAMES[gate.verdict]} state={gate.state} mergeable={gate.mergeable} base={gate.base} "
        f"head={gate.head} checks={len(gate.checks)} green={green} pending={len(pending)} failed={len(failed)}"
    ]
    lines += [f"  failed: {c.name} ({c.conclusion})" for c in failed]
    lines += [f"  pending: {c.name} ({c.waits})" for c in pending]
    if not gate.checks and gate.verdict == PENDING:  # the PR head's own checks, not the base's (D-75, #1776)
        lines.append(f"  no checks: {no_checks(gate)}")
    lines += [f"  base: red: {line}" for line in gate.base_red]
    lines += [f"  base: repairs: {line}" for line in gate.base_repairs]
    lines += [f"  base: pending: {line}" for line in gate.base_pending]
    lines += [f"  refused: {reason}" for reason in gate.refused]
    lines += [f"  spec: {reason}" for reason in (*gate.spec, *gate.spec_asks)]
    lines += [f"  maintainer-only: {reason}" for reason in gate.never]
    lines += [f"  parked: {gate.parked}"] if gate.parked else []
    lines += [f"  needs-decision: {reason}" for reason in (*gate.asks, *gate.questions)]
    lines += [f"  files: {line}" for line in gate.files]
    lines += [f"  accepted: {gate.carried}"] if gate.carried else []
    lines += [f"  notify: {reason}" for reason in gate.notices]
    lines += [f"  decided: {veto}" for veto in gate.vetoes]
    lines += [f"  unread: {line}" for line in gate.unread]
    lines += [f"  unreviewed: {gate.unreviewed}"] if gate.verdict == UNREVIEWED else []
    lines += [f"  behind: {gate.behind}"] if gate.behind else []
    lines += [f"  revert: {gate.revert}"] if gate.revert else []
    lines += [f"  incident: {line}" for line in gate.incidents]
    if gate.verdict == QUEUED:
        lines += [f"  queued: {reason}" for reason in gate.queued]
    if gate.verdict == DRAFT:
        lines.append(f"  draft: {draft(gate)}")
    return "\n".join(lines)


def no_checks(gate: Gate) -> str:
    """The `no checks:` line's text: the PR head's own checks, not the base's (D-75, #1776)"""
    return f"none ran on {gate.head[:7]}; a repository that runs no CI on pull requests stays PENDING"


def draft(gate: Gate) -> str:
    """The `draft:` line's text: the App's own draft has no owner (#914), a person's is theirs (D-67)"""
    if gate.own:
        return (
            "the App's own, no session owns it: once nothing it waits on is open, mark it ready"
            f" (gh pr ready {gate.number}, through shipmill gh) and run the gate again (D-67)"
        )
    return "left to its author until marked ready (D-67)"


def coded(reasons: Iterable[str], default: Code) -> list[tuple[Code, str]]:
    """Each reason with its code: the one it was found with (Reason), else the field's own"""
    return [(reason.code if isinstance(reason, Reason) else default, reason) for reason in reasons]


def refusals(gate: Gate) -> list[Refusal]:
    """S-154-7, S-154-8: every coded condition of the pull request, built beside render from the
    same reasons: first the conditions its verdict line names (state, then mergeable), then one
    for each line render prints under it that refuses something, in the order it prints them, the
    message the line's text after its `<kind>: `. A READY pull request has none"""
    uvx = shipmill.UVX
    n = gate.number
    wait = f"{uvx} script pr-gate {n} --wait"
    edit = f"{uvx} gh pr edit {n} --body-file <file>"
    fixes = {
        Code.HEAD_CHECK_PENDING: wait,
        Code.MERGEABILITY_PENDING: wait,
        Code.BASE_CHECK_RERUNNING: wait,
        Code.PLAN_REFUSED: edit,
        Code.SERVES_OTHER_GOAL: edit,
        Code.SPEC_NO_ISSUE: f"{uvx} readings record {n} --of body --edited <time> spec_for=#<issue>",
        Code.BEHIND_BASE: f"{uvx} gh pr update-branch {n}",
        Code.DRAFT_OWN: f"{uvx} gh pr ready {n}",
    }
    nexts = {
        **dict.fromkeys((Code.HEAD_CHECK_PENDING, Code.MERGEABILITY_PENDING, Code.BASE_CHECK_RERUNNING), Next.YOU),
        **dict.fromkeys(
            (
                Code.PR_CLOSED,
                Code.APPROVED_SPEC_CHANGED,
                Code.ZONE_NEVER,
                Code.ZONE_ASK,
                Code.DIRECTION_EDIT,
                Code.PROTECTED_AREA,
                Code.ISSUE_QUESTION_OPEN,
                Code.FILE_OUTSIDE,
                Code.ALLOWANCE_UNREADABLE,
                Code.ALLOWANCE_CUT_OFF,
                Code.ALLOWANCE_EDITED,
                Code.VETO_CUT_OFF,
                Code.COMMITS_UNREAD,
                Code.COMMIT_WITHOUT_SESSION,
                Code.REVERT_HELD,
                Code.DRAFT_PERSON,
            ),
            Next.MAINTAINER,
        ),
    }
    # NO_CHECKS is the maintainer's once --park parked the pull request for it in this run (D-178)
    parked = gate.verdict == PENDING and bool(gate.parked)
    found: list[tuple[Code, str]] = []
    if gate.state != "OPEN":
        found.append((Code.PR_CLOSED, f"state={gate.state}: the pull request is not open"))
    if gate.mergeable == "CONFLICTING":
        found.append((Code.HEAD_CONFLICTS, "mergeable=CONFLICTING: the head conflicts with its base"))
    if gate.mergeable == "UNKNOWN":
        found.append((Code.MERGEABILITY_PENDING, "mergeable=UNKNOWN: GitHub hasn't computed whether it merges yet"))
    found += [
        (Code.HEAD_CHECK_FAILED, f"{c.name} ({c.conclusion})")
        for c in gate.checks
        if c.done and c.conclusion not in GREEN
    ]
    found += [(Code.HEAD_CHECK_PENDING, f"{c.name} ({c.waits})") for c in gate.checks if not c.done]
    if not gate.checks and gate.verdict == PENDING:  # render's `no checks:` line
        found.append((Code.NO_CHECKS, no_checks(gate)))
    found += [(Code.BASE_CHECK_FAILED, line) for line in gate.base_red]
    found += [(Code.BASE_CHECK_RERUNNING, line) for line in gate.base_pending]
    found += coded(gate.refused, Code.PLAN_REFUSED)
    found += coded(gate.spec, Code.SPEC_NO_ISSUE)
    found += [(Code.APPROVED_SPEC_CHANGED, reason) for reason in gate.spec_asks]
    found += [(Code.ZONE_NEVER, reason) for reason in gate.never]
    found += coded(gate.asks, Code.ZONE_ASK)
    found += [(Code.ISSUE_QUESTION_OPEN, reason) for reason in gate.questions]
    found += coded(gate.files, Code.FILE_OUTSIDE)
    found += coded(gate.vetoes, Code.VETO_OPEN)
    found += coded(gate.unread, Code.UNREAD_TEXT)
    found += coded([gate.unreviewed] if gate.verdict == UNREVIEWED else [], Code.UNREVIEWED_HEAD)
    found += [(Code.BEHIND_BASE, gate.behind)] if gate.behind else []
    found += [(Code.REVERT_HELD, gate.revert)] if gate.revert else []
    found += [(Code.INCIDENT_HOLDS, line) for line in gate.incidents]
    found += coded(gate.queued if gate.verdict == QUEUED else (), Code.WINDOW_CLOSED)
    if gate.verdict == DRAFT:
        found.append((Code.DRAFT_OWN if gate.own else Code.DRAFT_PERSON, draft(gate)))
    return [
        Refusal(
            code,
            str(message),
            (message.fix or None) if isinstance(message, Reason) and message.fix is not None else fixes.get(code),
            Next.MAINTAINER if code is Code.NO_CHECKS and parked else nexts.get(code, Next.GATE),
        )
        for code, message in found
    ]


def gate_object(gates: list[Gate], code: int) -> dict[str, Any]:
    """S-154-7: --json's one object, each pull request with its verdict, refusals, and the lines
    render prints for it without --json"""
    return {
        "ok": code == READY,
        "operation": "pr-gate",
        "exit": code,
        "prs": [
            {
                "number": g.number,
                "verdict": VERDICT_NAMES[g.verdict],
                "exit": g.verdict,
                "state": g.state,
                "mergeable": g.mergeable,
                "base": g.base,
                "head": g.head,
                "refusals": [r.as_dict() for r in refusals(g)],
                "lines": render(g).split("\n"),
            }
            for g in gates
        ],
    }


def failed_object(message: str, code: int) -> dict[str, Any]:
    """S-154-9: --json's object for a state the gate can't judge (2) or a gh failure (1): no pull
    request, and one FAILED refusal holding the message the gate prints after `pr_gate: `"""
    failed = Refusal(Code.FAILED, message)
    return {"ok": False, "operation": "pr-gate", "exit": code, "prs": [], "refusals": [failed.as_dict()]}


# --wait's cheap poll (#2790): GitHub answers a conditional read of an unchanged resource 304
# Not Modified, which spends no rate limit
NOT_MODIFIED = 304
PROBE_PAGE = 100  # a list of check runs or statuses longer than its page always reads as moved


class Probe:
    """--wait's poll between judgments (#2790): a conditional GET of each PR, its head's check
    runs and commit statuses, and each base branch head's, with the ETag of the last answer.
    moved says whether any of them changed since the last call; the call before each judgment
    takes the ETags it is compared with, so no change after it is missed. An answer that is no
    304 to a held ETag reads as moved: a change, a failed read (which the judgment then reads and
    reports), or a list longer than one page, whose ETag covers its first page alone"""

    def __init__(self, repo: str | None) -> None:
        self.repo = repo
        self.etags: dict[str, str] = {}
        self.pulls: dict[int, tuple[str, str]] = {}  # each PR's head sha and base branch, from its read

    def read(self, path: str) -> tuple[bool, object]:
        """Whether path moved since its held ETag, and its answer's body when it was read whole"""
        etag = self.etags.pop(path, None)
        cmd, env = api([*(["-H", f"If-None-Match: {etag}"] if etag is not None else []), path], self.repo)
        proc = gh_run(cmd, env)
        status = getattr(proc, "status", None)  # gh_call's Response: a single-page read runs with --include
        if etag is not None and status == NOT_MODIFIED:
            self.etags[path] = etag
            return False, None
        if status != 200:
            return True, None
        try:
            body = json.loads(proc.stdout)
        except ValueError:
            return True, None
        listed = body.get("check_runs", body.get("statuses")) if isinstance(body, dict) else None
        whole = not isinstance(listed, list) or len(listed) >= int(body.get("total_count") or 0)
        found = getattr(proc, "headers", {}).get("etag")
        if whole and isinstance(found, str) and found:
            self.etags[path] = found
        return True, body

    def moved(self, numbers: Iterable[int]) -> bool:
        """Whether any PR, or a head or base branch head's checks, changed since the last call:
        every one is read, so each holds its newest ETag for the next"""
        changed = False
        for number in numbers:
            moved, body = self.read(f"repos/{{owner}}/{{repo}}/pulls/{number}")
            changed = changed or moved
            head = body.get("head") if isinstance(body, dict) else None
            base = body.get("base") if isinstance(body, dict) else None
            sha = head.get("sha") if isinstance(head, dict) else None
            ref = base.get("ref") if isinstance(base, dict) else None
            if isinstance(sha, str) and isinstance(ref, str):
                self.pulls[number] = (sha, ref)
            elif moved:
                self.pulls.pop(number, None)
        commits = {sha for sha, _ in self.pulls.values()} | {ref for _, ref in self.pulls.values()}
        for commit in sorted(commits):
            at = urllib.parse.quote(commit, safe="")
            for listing in ("check-runs", "status"):
                moved, _ = self.read(f"repos/{{owner}}/{{repo}}/commits/{at}/{listing}?per_page={PROBE_PAGE}")
                changed = changed or moved
        return changed


def polls(gates: list[Gate]) -> bool:
    """Whether --wait polls again: while the worst verdict is PENDING, or is NEEDS_DECISION and a
    NEEDS_DECISION PR has a check still pending on its own head, so the question waits for its CI
    (#1028); a base check rerunning a failure makes its PR PENDING (#1310), and every other
    verdict stops the wait"""
    worst = max((g.verdict for g in gates), key=RANK.index)
    if worst == PENDING:
        return True
    return worst == NEEDS_DECISION and any(
        g.verdict == NEEDS_DECISION and any(not c.done for c in g.checks) for g in gates
    )


# -- spec 159: each judgment's verdict kept for reuse, keyed by every input it read ----------------


class Policies:
    """S-159-1: the commit of each ref the gate read its policy from (origin/HEAD, or the PR's base
    branch at origin), read once; None outside a checkout, where it reads none"""

    def __init__(self, bases: Bases) -> None:
        self.bases = bases
        self.read: dict[str, str | None] = {}

    def of(self, base: Base) -> str | None:
        if base.ref is None or not self.bases.inside:
            return None
        if base.ref not in self.read:
            commit = f"{base.ref}^{{commit}}"
            self.read[base.ref] = quiet(self.bases.checkout, "rev-parse", "--verify", "--quiet", commit)
        return self.read[base.ref]


def rules_of(tool: str | None) -> tuple[str, ...] | None:
    """S-159-1: the rules that judge: this shipmill's version, and the command `decide classify`
    and `shipmill window` run as (its own pinned `uvx shipmill`, or --tool's); None when either
    can't be named, and nothing is kept"""
    import importlib.metadata

    try:
        version = importlib.metadata.version("shipmill")
    except importlib.metadata.PackageNotFoundError:
        return None
    ws = watch_state()
    try:
        cli: list[str] = ws.shipmill_cli(key_tool(tool))
    except ws.Refused, OSError, ValueError:
        return None
    return (f"shipmill {version}", " ".join(cli))


def verdict_args(bot_login: str | None, agent: bool, tool: str | None) -> tuple[str, ...]:
    """S-159-1: the arguments that change a verdict, in one order: --bot-login, --agent, --tool,
    --tool in its normal form (key_tool)"""
    found: list[str] = []
    found += [] if bot_login is None else ["--bot-login", bot_login]
    found += ["--agent"] if agent else []
    normal = key_tool(tool)
    found += [] if normal is None else ["--tool", normal]
    return tuple(found)


# F-7 (#3076): a requirement as uvx --from reads one: a package name, its extras, then a version
# specifier or uv's `@<version>`
_TOOL_REQUIREMENT = re.compile(
    r"(?P<name>[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)\s*(?P<extras>\[[^\]]*\])?\s*(?P<spec>(?:[=<>!~]|@).*)?"
)
_TOOL_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+)*(?:(?:a|b|rc)[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?")


def key_tool(tool: str | None) -> str | None:
    """F-7 (#3076): --tool as the verdict key names it, one form for spellings `uvx --from` reads
    as one tool: surrounding space dropped; a URL (`://`) as typed; a path (a `/`, or a leading `.`
    or `~`) absolute and normalised, as uvx resolves it from this process's folder; a requirement
    with its name normalised (PEP 503: lower case, each run of `-`, `_` and `.` one `-`), its
    extras and specifier without spaces, and uv's `name@<version>` as `name==<version>`. Anything
    else is kept as typed; the gate runs --tool as typed either way"""
    if tool is None:
        return None
    text = tool.strip()
    if "://" in text:
        return text
    if "/" in text or "\\" in text or text.startswith((".", "~")):
        return os.path.normpath(os.path.abspath(os.path.expanduser(text)))
    found = _TOOL_REQUIREMENT.fullmatch(text)
    if found is None:
        return text
    name = re.sub(r"[-_.]+", "-", found["name"]).lower()
    extras = re.sub(r"\s+", "", found["extras"] or "").lower()
    spec = re.sub(r"\s+", "", found["spec"] or "")
    if spec.startswith("@") and _TOOL_VERSION.fullmatch(spec[1:]):
        spec = f"=={spec[1:]}"
    return f"{name}{extras}{spec}"


def head_rollup(node: object) -> tuple[bool, model.Rollup | None]:
    """A commit's check rollup state as GraphQL gives it: (read, its state or None without checks);
    read False for a shape no state can be named from"""
    if not isinstance(node, dict):
        return False, None
    rollup = node.get("statusCheckRollup")
    if rollup is None:
        return True, None
    state = rollup.get("state") if isinstance(rollup, dict) else None
    if state not in {r.value for r in model.Rollup}:
        return False, None
    return True, model.Rollup(state)


def rollup_class(rollup: model.Rollup | None) -> str:
    """A check rollup state as one of none, failure, pending or success"""
    if rollup is None:
        return "none"
    return {model.Rollup.FAILURE: "failure", model.Rollup.ERROR: "failure", model.Rollup.SUCCESS: "success"}.get(
        rollup, "pending"
    )


def checks_class(checks: Iterable[Check]) -> str:
    """The checks a judgment read, as rollup_class names a rollup: failure when one finished not
    green, else pending while one runs, else success, and none without checks"""
    found = list(checks)
    if not found:
        return "none"
    if any(c.done and c.conclusion not in GREEN for c in found):
        return "failure"
    return "pending" if any(not c.done for c in found) else "success"


def stamp_of(text: object) -> datetime | None:
    """A GitHub timestamp, or None for anything else"""
    try:
        return moment(text, "a timestamp")
    except GateError:
        return None


def verdict_key(
    number: int,
    data: dict[str, Any],
    thread: dict[str, Any] | None,
    tip: str | None,
    inputs: Inputs,
    policy: str | None,
    rules: tuple[str, ...] | None,
    words: tuple[str, ...],
    *,
    head_checks: Iterable[Check],
    base_checks: Iterable[Check],
) -> model.VerdictKey | None:
    """S-159-1, S-159-3: the key of a pull request's judgment, from what it read: its thread's read
    (its repo, head, head's rollup, updatedAt and base branch's head), the base head the base
    checks read (tip), each issue its judgment read and the policy, rules and arguments; base_checks
    is every check the base checks read, a release job left out of them included (#3076 N-1). None, and
    nothing is kept, when it read an input no key names, or a part can't be named: no thread (a
    draft, a closed pull request), a read without the part, or two reads that disagree. No part is
    read later than the input it stands for: the thread's updatedAt is `gh pr view`'s, and its
    head and base rollups agree with the head_checks the judgment read and the base_checks the
    base checks read (#3009 review F-1, F-2)"""
    if thread is None or inputs.unkeyed or rules is None:
        return None
    repository = thread.get("repository")
    repo = repository.get("nameWithOwner") if isinstance(repository, dict) else None
    head = data.get("headRefOid")
    if not isinstance(repo, str) or not isinstance(head, str) or thread.get("headRefOid") != head:
        return None
    commits = thread.get("commits")
    nodes = commits.get("nodes") if isinstance(commits, dict) else None
    last = nodes[-1].get("commit") if isinstance(nodes, list) and nodes and isinstance(nodes[-1], dict) else None
    known, checks = head_rollup(last)
    base_ref = thread.get("baseRef")
    target = base_ref.get("target") if isinstance(base_ref, dict) else None
    seen, base_rollup = head_rollup(target)
    oid = target.get("oid") if isinstance(target, dict) else None
    updated = stamp_of(thread.get("updatedAt"))
    if not known or not seen or tip is None or oid != tip or updated is None:
        return None
    if stamp_of(data.get("updatedAt")) != updated:
        return None  # a push, comment or edit between the two reads: the judgment read the older
    if rollup_class(checks) != checks_class(head_checks) or rollup_class(base_rollup) != checks_class(base_checks):
        return None  # a check finished or started between the reads
    threads: list[tuple[model.ItemRef, datetime]] = []
    for n, at in sorted(inputs.threads.items()):
        when = stamp_of(at)
        if when is None:
            return None
        threads.append((model.ItemRef(repo, n), when))
    try:
        base = model.BaseHead(str(data["baseRefName"]), tip, base_rollup)
        pull = model.ItemRef(repo, number)
        return model.VerdictKey(pull, head, checks, updated, tuple(threads), base, policy, rules, words)
    except ReleaseError:
        return None


def stored_verdict(
    gate: Gate, held: tuple[str, ...], last: datetime | None, judged_at: datetime
) -> model.StoredVerdict:
    """S-159-4, S-159-8: a verdict as kept: its word, lines and refusals as printed before the
    window's step, the held labels and the window's last held merge it read, and when its reads
    began"""
    refused = tuple(model.StoredRefusal(r.code.value, r.source, r.message, r.fix, r.next.value) for r in refusals(gate))
    lines = tuple(render(gate).split("\n"))
    return model.StoredVerdict(VERDICT_NAMES[gate.verdict], lines, refused, held, last, judged_at)


def put_all(store: model.VerdictStore, kept: list[tuple[model.VerdictKey, model.StoredVerdict]]) -> None:
    """Each verdict into store; a store that fails stops the recording and nothing else (S-159-5)"""
    for key, verdict in kept:
        try:
            store.put(key.pull, key, verdict)
        except ReleaseError:
            return


def record(
    kept: list[tuple[model.VerdictKey, model.StoredVerdict]], store: model.VerdictStore | None, bases: Bases
) -> None:
    """S-159-4, S-159-5: the run's verdicts into store, or, without one, into the checkout's item
    cache (`stored`); recording never changes a verdict, a line or an exit code"""
    if not kept:
        return
    if store is not None:
        put_all(store, kept)
        return
    if bases.inside:
        stored(bases.checkout, kept)


def stored(checkout: str, kept: list[tuple[model.VerdictKey, model.StoredVerdict]]) -> None:
    """The entry point's adapter (spec 159, section 6): the checkout's item cache as a
    `model.VerdictStore`, opened for writing, else nothing is recorded; a run from a source
    checkout records nothing, since its version doesn't name its rules (S-159-3)"""
    from shipmill import item_cache  # the adapter, built here alone (S-159-15)

    if item_cache.source_checkout():
        return
    folder = item_cache.state_folder(Path(checkout))
    if folder is None:
        return
    with item_cache.verdict_store(folder) as store:
        if store is not None:
            put_all(store, kept)


MAINTAINER_ACCEPTED_GONE = (
    "--maintainer-accepted is gone (spec 055): the maintainer's acceptance is read from their answer on GitHub, "
    "the newest trusted reply to the newest needs-decision question taking its (recommended) option at the head "
    "its needs-decision marker names; ask that question and run the gate again"
)


class Parser(argparse.ArgumentParser):
    """The gate's parser: given err, its usage and error go there rather than to sys.stderr"""

    def __init__(self, prog: str | None, err: TextIO | None) -> None:
        super().__init__(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
        self.err = err

    def error(self, message: str) -> NoReturn:
        """As argparse's own: the usage and the error, exit 2"""
        if self.err is None:
            super().error(message)
        self.print_usage(self.err)
        self.err.write(f"{self.prog}: error: {message}\n")
        raise SystemExit(2)


def main(
    argv: list[str] | None = None,
    execute: Execute | None = None,
    cwd: str | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    store: model.VerdictStore | None = None,
    pause: Callable[[float], None] = time.sleep,
) -> int:
    """The gate's exit code. argv, its arguments (default: the command line's); execute runs its gh and
    `uvx shipmill` calls (default: each as a process); cwd, the checkout it reads without --checkout
    (default: its own); out and err, where it prints (default: its own); store, where its verdicts
    are kept (default: the checkout's item cache, opened by `stored`, spec 159); pause, the wait
    before a transient gh read's rerun (default: the real sleep, #3141). A failed gh read
    still exits 1 through SystemExit with its message, as the gate always has (#2513); input the
    item rules refuse exits 2 with its `error:` line, as the triage read's fail (#3114)"""
    token = EXECUTE.set(execute)
    paused = PAUSE.set(pause)
    inputs = INPUTS.set(None)
    try:
        return gate_main(argv, cwd, out or sys.stdout, err, store)
    except item_rules.RulesFailed as failed:
        sys.stderr.write(f"error: {failed}\n")
        raise SystemExit(2) from None
    finally:
        INPUTS.reset(inputs)
        PAUSE.reset(paused)
        EXECUTE.reset(token)


def gate_main(
    argv: list[str] | None, cwd: str | None, out: TextIO, err: TextIO | None, store: model.VerdictStore | None = None
) -> int:
    parser = Parser(None if argv is None else Path(__file__).name, err)  # in-process, sys.argv[0] is the caller's
    parser.add_argument("prs", nargs="+", type=int, help="PR numbers")
    parser.add_argument("-R", "--repo", help="owner/name; default: the current checkout's repo")
    parser.add_argument(
        "--wait",
        action="store_true",
        help="poll until no check is pending, on a NEEDS_DECISION PR's head too, so its question waits for CI;"
        " between judgments, conditional reads that spend no rate limit while nothing moved (#2790)",
    )
    parser.add_argument("--interval", type=int, default=30, help="seconds between polls (default 30)")
    parser.add_argument("--timeout", type=int, default=1800, help="seconds before --wait gives up (default 1800)")
    parser.add_argument(
        "--checkout",
        help="the repo's checkout, read at origin/HEAD, else at the PR's base branch on origin (default: ., "
        "and outside a checkout nothing is read)",
    )
    parser.add_argument("--bot-login", help="the login agents write as, such as <slug>[bot]; its PRs are agents'")
    parser.add_argument("--agent", action="store_true", help="every PR named is an agent's (a handover)")
    # gone (spec 055): parsed only to refuse it by name, before any read
    parser.add_argument("--maintainer-accepted", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--tool",
        help="with [agents] on the base: where uvx gets shipmill for `decide classify` (default: "
        "shipmill==<the plugin.json version>)",
    )
    parser.add_argument(
        "--park",
        action="store_true",
        help="label each MAINTAINER_ONLY PR role:maintainer and assign the maintainer through shipmill gh, "
        "so the gate stops handing it (#2341), and each reviewed PR PENDING only for no checks in a repo with "
        "no workflow on pull_request, pull_request_target, or merge_group, its verdict kept (#2712); a "
        "land-stage write: pass it at land act or propose",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="write no pull request's facts to the item cache: the gate's tick reads and writes no row (S-158-8)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print one JSON object after the last pass: each PR's verdict, its lines as printed without --json, "
        "and its refusals, each with its code, rule, fix, and who takes the next step; nothing on stderr, the "
        "exit code the same (spec 154)",
    )
    args = parser.parse_args(argv)
    if args.maintainer_accepted:
        parser.error(MAINTAINER_ACCEPTED_GONE)
    if args.interval < 1 or args.timeout < 1:
        parser.error("--interval and --timeout must be positive")
    if args.bot_login is not None and not args.bot_login.strip():
        parser.error("--bot-login names a login, such as <slug>[bot]")
    with author_rules.permissions(gate_permission(args.repo)):  # D-223: once per author this run
        return judge_all(args, cwd, out, err, store)


def judge_all(
    args: argparse.Namespace, cwd: str | None, out: TextIO, err: TextIO | None, store: model.VerdictStore | None
) -> int:
    """gate_main's run once its arguments are read"""
    deadline = time.monotonic() + args.timeout
    try:
        # with --json nothing goes to stderr, its note neither (S-154-7)
        bases = Bases(args.checkout, args.repo, cwd or ".", io.StringIO() if args.json else err)
        classifier = Classifier(bases.checkout, args.tool)
        specs: dict[tuple[int, str, str], tuple[str, ...]] = {}  # by PR, head, and body: a --wait reads each once
        # the same, the title, and its closing references and part_of, for its closing keywords (D-76, #987)
        closings: dict[tuple[int, str, str, str, tuple[tuple[int, ...], tuple[int, ...]]], tuple[str, ...]] = {}
        edits: dict[tuple[int, str], tuple[str, ...]] = {}  # the approved specs each head changes (#1311)
        maintainers: dict[frozenset[str], Maintainers] = {}  # who a relayed answer may name (spec 055)
        pushed: dict[tuple[int, str], tuple[PullCommit, ...]] = {}  # each head's commits, read once (S-118-15)
        probe = Probe(args.repo)  # #2790: --wait's next judgment runs once what it reads moved
        # spec 159: each judgment's reads, its key and the verdict kept for reuse, recorded at the end
        inputs_of: dict[int, Inputs] = {}
        kept: dict[int, tuple[model.VerdictKey, model.StoredVerdict]] = {}
        policies = Policies(bases)
        rules = rules_of(args.tool)
        words = verdict_args(args.bot_login, args.agent, args.tool)
        if args.wait:
            probe.moved(args.prs)  # the ETags the first poll compares with, read before the first judgment

        def judged_pr(
            number: int, data: dict[str, Any], read_at: datetime, reads: PassReads, fork_step: bool = True
        ) -> Judgment:
            """Pull request number's judgment in a pass, data its read; fork_step False is a fork's own
            judgment, which D-218's step reads (D-219): it takes no fork-first step (no recursion), runs the
            READY-only steps on checks still running too (lands_itself), and stops before the window"""
            base = bases.base(str(data["baseRefName"]))
            own = args.bot_login is not None and author_of(data.get("author") or {}) == args.bot_login
            if data["isDraft"]:  # neither its files nor its zones are read (D-67)
                return Judgment(judge(data, number, base, own), base)
            if base.ids is not None or base.reviews:
                data["files"] = all_files(data, number, args.repo)
            # the agent marker on a line of its own makes it an agent's, whoever opened it (spec 055, D-62)
            # --agent names the PRs judged, not a fork read beside them (D-219)
            handed = args.agent and number in args.prs
            agent = handed or own or triage_state().by_agent(str(data.get("body") or ""))
            spec: tuple[str, ...] = ()
            # the PR's thread and its issues', read once a pass for the checks below, and first
            # for a person's spec PR, whose body's reading names its issue (spec 160)
            read_threads = functools.cache(functools.partial(threads_of, data, number, args.repo, args.bot_login))
            thread: dict[str, Any] | None = None
            issues: Issues | None = None
            if data["state"] == "OPEN":  # a closed PR reads BLOCKED: nothing to read for it
                key = (number, str(data["headRefOid"]), str(data.get("body") or ""))
                if key not in specs:
                    reading_of = functools.partial(thread_reading, read_threads, args.bot_login)
                    specs[key] = tuple(spec_problems(data, number, args.repo, reading_of, args.bot_login))
                spec = specs[key]
                pulled, _ = read_threads()  # its closing references and part_of (spec 160 E1, E5)
                links = (tuple(closing_refs(pulled, number)), tuple(parts_of(data, pulled, args.bot_login)))
                closing = (*key, str(data.get("title") or ""), links)
                if closing not in closings:
                    closings[closing] = tuple(closing_problems(data, number, args.repo, pulled, args.bot_login))
                data["closes"] = closings[closing]
            zones = None
            if base.agents and base.ref is not None:
                zones = classifier.zones(number, base.ref, str(data["headRefOid"]))
            judged = judge(data, number, base, agent, zones, spec)
            if data["state"] == "OPEN" and bases.inside:  # D-81, #1311
                edit = (number, str(data["headRefOid"]))
                if edit not in edits:
                    edits[edit] = tuple(approved_edits(data, number, args.repo, bases.checkout))
                judged = replace(judged, spec_asks=edits[edit])
            outside: Outside | None = None  # the files its issues don't allow, by path (spec 085)
            if base.maintainers not in maintainers:  # one per base read: its permission reads too
                maintainers[base.maintainers] = Maintainers(base.maintainers, args.repo)
            who = maintainers[base.maintainers]
            if data["state"] == "OPEN":  # an unhandled veto of a notify decision blocks it (D-48, #1309)
                thread, issues = read_threads()
                if not args.no_cache and bases.inside:
                    record_pull(
                        thread,
                        bases.checkout,
                        read_at,
                        io.StringIO() if args.json else err or sys.stderr,
                        args.bot_login,
                    )
                # a maintainer's veto relayed by the --bot-login counts too (D-103, #1482)
                # a permission it can't read stops the gate there rather than dropping the veto (#1569)
                vetoes = vetoes_of(data, number, thread, issues, args.bot_login, who.vetoing)
                # an issue it names that waits on its question holds it, whoever opened it (#1942)
                questions = open_questions(data, number, issues, args.bot_login, who)
                # a text owed a reading that none bound holds it until triage reads it (S-160-13)
                unread = unread_of(
                    data,
                    number,
                    thread,
                    issues,
                    args.bot_login,
                    functools.partial(recorded_at, number, args.repo, args.bot_login),
                )
                judged = replace(judged, vetoes=vetoes, questions=questions, unread=unread)
            if thread is not None and issues is not None and agent:  # the files its issues allow (spec 085)
                # the issue its branch names holds it too, whatever its body links (#1943)
                scoped = with_branch_issue(data, number, args.repo, thread, issues)
                files, outside = files_hold(data, number, args.repo, thread, scoped, args.bot_login, base)
                if outside is not None and outside.paths and bases.inside:  # S-122-7, S-122-8, D-139
                    outside = spec_allowed(outside, data, number, thread, scoped, bases.checkout, args.bot_login)
                    files = outside.lines()
                judged = replace(judged, files=files)
                if base.ids is not None:  # the plan serves a goal its issues' verdicts name (#1767)
                    missed = serves_missed(data, number, thread, issues, args.bot_login, base.ids)
                    judged = replace(judged, refused=(*judged.refused, *missed))
            if thread is not None and notify_zone(zones, ACCEPTED_SPEC):  # spec 067
                why = decided(data, number, args.repo, args.bot_login, bases.checkout, thread)
                if why is not None:
                    judged = replace(judged, asks=(*judged.asks, undecided(why)))
            if judged.verdict == NEEDS_DECISION:  # the answer on GitHub lifts the asks (spec 055)
                answer = acceptance(data, number, args.repo, args.bot_login, bases.checkout, who, thread, issues)
                files = () if answer.at_head else judged.files
                reviewed: set[str] = set()  # the files: lines S-167-1 lifted
                waiting = ""  # S-167-4: why the judged head isn't reviewed yet, its touched lines lifted meanwhile
                asked: tuple[str, ...] = files  # the files: lines as they read without S-167's lift
                if not answer.at_head and answer.named is not None and outside is not None:
                    # S-085-14, D-131: a file whose own change is the same as at the head the
                    # answered question names lifts its files: line; security and protected
                    # paths are asks, which only a covering answer lifts
                    read = since(bases.checkout, base_of(data, bases.checkout), answer.named, judged.head)
                    if read is not None:
                        same = {p for p in outside.paths if read.same(p, answer.pins)}
                        touched = {p for p in outside.paths if p not in same and read.touched(p)}
                        if touched and not answer.covered and question_family.zone(answer.question) == SCOPE:
                            # S-167-1, D-221: a file the answered head touched keeps the answered
                            # scope once the judged head's independent review passes
                            at_head = (number, str(data["headRefOid"]))
                            commits = commits_once(pushed, at_head, functools.partial(pull_commits, number, args.repo))
                            record = unreviewed(
                                data,
                                number,
                                args.repo,
                                args.bot_login,
                                bases.checkout,
                                bases.inside,
                                commits,
                                approvals=False,
                            )
                            if not record:
                                reviewed = touched
                            elif not (isinstance(record, Reason) and record.code in REFUSING):
                                waiting = record
                        asked = outside.lines(lifted=same | reviewed, answered=answer.named)
                        files = outside.lines(lifted=same | touched, answered=answer.named) if waiting else asked
                if answer.covered:  # why, on a covered answer, says it was carried (S-055-20)
                    judged = replace(judged, asks=(), spec_asks=(), files=files, carried=answer.why or "")
                else:
                    judged = replace(judged, files=files)
                    if answer.named is not None:  # S-122-10, D-140: the spec asks lift on the spec alone
                        judged = spec_asks_lifted(judged, data, bases.checkout, answer.named, answer.question)
                    left = bool(judged.asks or judged.spec_asks or judged.files or judged.questions)
                    if waiting and left:  # S-167-4: anything else left asks, with every files: line
                        judged = replace(judged, files=asked)
                    if waiting and not left:  # S-167-4: the head waits for its review, nothing is asked
                        judged = replace(judged, unreviewed=waiting)
                    elif answer.named is not None and not left and reviewed:
                        line = REVIEWED_SCOPE.format(sha7=answer.named[:7], head7=judged.head[:7])
                        judged = replace(judged, carried=line)
                    elif answer.named is not None and not left:
                        judged = replace(judged, carried=SAME_ASKED.format(sha7=answer.named[:7]))
                    elif answer.why and left:
                        judged = replace(judged, asks=(*judged.asks, answer.why))
            if data["state"] == "OPEN":
                branch = str(data["baseRefName"])
                if branch not in reads.heads:
                    reads.heads[branch] = base_head(branch, number, args.repo, base.config)
                named = repairs_of(str(data.get("body") or ""), body_reading(thread, args.bot_login))
                red, repairs, rerun = base_failures(branch, reads.heads[branch].sha, reads.heads[branch].entries, named)
                judged = replace(judged, base_red=red, base_repairs=repairs, base_pending=rerun)
            # a review of the merging head (spec 055), before the window: QUEUED only takes READY's place
            if ready(judged, fork_step) and agent and not docs_only(data, number, args.repo):
                at_head = (number, str(data["headRefOid"]))
                commits = commits_once(pushed, at_head, functools.partial(pull_commits, number, args.repo))
                why = unreviewed(data, number, args.repo, args.bot_login, bases.checkout, bases.inside, commits)
                judged = replace(judged, unreviewed=why)
            # a fork's approved PR lands first, so no other landing or branch update moves its
            # base under it (D-218, #3166): before the behind check, so a held PR asks no update
            if fork_step and judged.verdict == READY:
                branch = str(data["baseRefName"])
                if branch not in reads.firsts:
                    judging = functools.partial(own_judgment, reads)
                    reads.firsts[branch] = fork_first(branch, number, args.repo, judging, args.bot_login)
                first = reads.firsts[branch]
                if first.forks:  # S-159-3: with no fork's PR open the list holds nothing a key misses
                    unkeyed(f"the open fork pull requests into {branch}")
                if first.holder is not None and first.holder[0] != number:
                    line = FORK_FIRST.format(fork=first.holder[0], sha7=first.holder[1][:7])
                    judged = replace(judged, queued=(Reason(Code.FORK_FIRST, line),))
            # a head without its base branch's current tip is rebased first, so two PRs green on
            # stale bases never land together (#1944); the tip is the one the base checks read
            if ready(judged, fork_step):
                branch = str(data["baseRefName"])
                tip = reads.heads[branch].sha
                judged = replace(judged, behind=behind(branch, tip, judged.head, number, args.repo))
            # the App's revert waits for a person below [autonomy] revert = "act" (spec 079)
            if ready(judged, fork_step) and own and is_revert(str(data.get("body") or "")):
                judged = replace(judged, revert=revert_hold(base.revert, number, args.repo))
            # an open incident on the latest deploy holds all but a revert or a hotfix (#1481)
            if ready(judged, fork_step) and base.environments and not lands_through_incident(data, own, base):
                judged = replace(judged, incidents=reads.incidents.holds(base, number))
            if not fork_step:  # D-218: a fork's own judgment needs nothing past here
                return Judgment(judged, base, judged, thread=thread)
            # S-159-8: the verdict before the window's step is the one kept, with its held labels
            # and the window's last held merge: a reader applies the window on read
            before, last = judged, None
            held: tuple[str, ...] = ()
            # one window per repo, for PRs into the branch its config was read from (spec 056)
            if data["state"] == "OPEN" and base.window and base.ref == f"origin/{data['baseRefName']}":
                window = reads.windows.window(base.ref)  # read for every PR there: a failure stops them all
                if window is not None and judged.verdict == READY:
                    now = datetime.now(timezone.utc)  # noqa: UP017 (3.10)
                    labels = labels_of(number, args.repo)
                    held, last = window.held(labels), window.last_held_merge
                    judged = replace(judged, queued=window.queued(labels, now))
            return Judgment(judged, base, before, held, last, thread)

        def own_judgment(reads: PassReads, fork: int, data: dict[str, Any]) -> Judgment:
            """A fork's own judgment without the fork-first step, once a pass (D-219), data its read:
            its reads go to no key's inputs, since a judgment beside an open fork keeps nothing"""
            if fork not in reads.forks:
                token = INPUTS.set(Inputs())
                try:
                    reads.forks[fork] = judged_pr(fork, data, datetime.now(UTC), reads, fork_step=False)
                finally:
                    INPUTS.reset(token)
            return reads.forks[fork]

        while True:
            gates = []
            # each base's head (D-75), fork that lands first (D-218), land window (spec 056), and the
            # latest deploys and open incidents (#1481), read once a pass
            reads = PassReads(Windows(bases.checkout, args.tool), Incidents(args.repo))
            judged_reads: dict[int, tuple[dict[str, Any], Base]] = {}  # each PR's read and base, for --park (#2712)
            for number in args.prs:
                read_at = datetime.now(UTC)  # the facts' read time: before the reads (spec 158)
                kept.pop(number, None)  # S-159-6: only this pass's judgment is kept
                inputs = inputs_of.setdefault(number, Inputs())
                INPUTS.set(inputs)  # what this judgment reads goes to its inputs (S-159-1)
                data = fetch(number, args.repo)
                found = judged_pr(number, data, read_at, reads)
                gates.append(found.gate)
                if found.before is None:  # a draft: nothing kept (D-67)
                    continue
                judged_reads[number] = (data, found.base)
                based = reads.heads.get(str(data["baseRefName"]))
                tip, base_entries = (None, []) if based is None else (based.sha, based.read)
                keyed = verdict_key(
                    number,
                    data,
                    found.thread,
                    tip,
                    inputs,
                    policies.of(found.base),
                    rules,
                    words,
                    head_checks=found.before.checks,
                    base_checks=[check_of(e) for e in base_entries],
                )
                if keyed is not None:  # S-159-4: kept, and recorded once the run's last pass is done
                    kept[number] = (keyed, stored_verdict(found.before, found.held, found.last, read_at))
            worst = max((g.verdict for g in gates), key=RANK.index)
            if not args.wait or not polls(gates) or time.monotonic() >= deadline:
                if args.park:  # the maintainer's hand merge: parked as WITH_PERSON, so no session is handed it (#2341)
                    parker = Parker(bases.checkout, args.repo, args.tool)
                    unready = NoCi(bases, args.repo, args.bot_login, judged_reads, pushed)  # #2712
                    gates = [
                        replace(g, parked=parker.park(g.number))
                        if g.verdict == MAINTAINER_ONLY
                        else replace(g, parked=parker.park(g.number, NO_PR_CI_WAIT, 2712))
                        if unready.parks(g)
                        else g
                        for g in gates
                    ]
                else:  # S-159-4, S-159-5: before it prints; --park writes, so it records nothing
                    record(list(kept.values()), store, bases)
                if args.json:  # spec 154: the same judgment, as one object
                    print(json.dumps(gate_object(gates, worst)), file=out)
                else:
                    print("\n".join(render(g) for g in gates), file=out)
                return worst
            while True:  # #2790: the next judgment waits until something it reads moved, or the timeout
                time.sleep(args.interval)
                if time.monotonic() >= deadline or probe.moved(args.prs):
                    break
    except GateError as exc:
        if args.json:  # S-154-9
            print(json.dumps(failed_object(str(exc), 2)), file=out)
        else:
            print(f"pr_gate: {exc}", file=err or sys.stderr)
        return 2
    except SystemExit as exc:  # a gh failure's exit 1 with its message
        if not args.json or not isinstance(exc.code, str):
            raise
        print(json.dumps(failed_object(exc.code.removeprefix("pr_gate: "), 1)), file=out)  # S-154-9
        return 1


if __name__ == "__main__":  # `python -m`: the arguments, read as the script's own (its prog)
    sys.exit(main(sys.argv[1:]))
