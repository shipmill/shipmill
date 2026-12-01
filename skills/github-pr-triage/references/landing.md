# Landing PRs

## Before any outward action

```bash
git fetch origin
gh pr view <n> -R <repo> --json state,mergeable,headRefOid,baseRefName
```

- `state: MERGED`: don't push to its branch; the push lands nowhere. Put the change in a follow-up PR that names the merged PR.
- `mergeable: UNKNOWN` just after a push or merge is transient; check again before concluding anything.
- If the default branch moved since you tested, rebase and re-run at least the checks the move could affect before pushing.
- A PR lands only with its base branch's current head in it (#1944). `pr_gate.py` reads a PR that would otherwise be READY as BLOCKED, exit 4, with a `behind: the head lacks origin/<base> at <sha7>` line, while its head lacks the head of the branch it targets (a stacked PR's base branch, not main). Rebase it onto `origin/<base>` as [Getting a fix onto a PR](#getting-a-fix-onto-a-pr) says, let CI run on the rebased head, and land it once the gate reads READY. Two PRs each green on a base that lacked the other merged four minutes apart and turned main red together.

## Getting a fix onto a PR

Pick the first option that applies:

1. **The fix commit's parent is the PR head** (`git rev-parse <fix>^` equals `headRefOid`): a plain push, `git push origin <fix>:refs/heads/<branch>`. It's non-destructive and needs no extra permission when the user asked to land fixes.
2. **The PR needs a rebase:** a force-push with lease, pinned to the head you reviewed: `git -C <worktree> push --force-with-lease=<branch>:<reviewed-head> origin <sha>:<branch>`. Only with the user's explicit OK. If a permission check blocks it, stop and ask. In a repo with `[agents]`, the plugin's delivery hook refuses a force push without a lease pinned to a commit (`--force`, `-f`, a `+` refspec, a bare `--force-with-lease`, or `--force-with-lease=<branch>` with no `:<sha>`) with exit 2 (spec 026).
3. **You can't force-push:** push a new branch and open a PR titled like the old one whose body starts "Replaces #N, rebased onto main, with the review fixes: ...". Once the user agrees, comment "Replaced by #M" on the old PR and close it.

Before pushing to a branch, `git merge-base --is-ancestor origin/<default> <sha>` confirms you're still on top of the current default branch.

Push an explicit commit (`<sha>:<branch>`) with `git -C <worktree>`, never a bare `HEAD` from whatever checkout the shell is in. A push of the shared checkout's HEAD once set a PR's branch to a commit already on main, and GitHub closed the PR as empty. After pushing, confirm the PR's head is the commit you pushed and that its diff is non-empty:

```bash
gh pr view <n> --json state,headRefOid,commits --jq '"\(.state) \(.headRefOid[0:7]) commits=\(.commits|length)"'
```

Guard the push itself, before it runs. A push chained after `&&` checks whose output was piped through `| tail` ran anyway, because a pipe's exit status is the `tail`'s. A rebase had stopped on a code conflict, so the "HEAD" it pushed was the rebase's onto-commit, already on main. GitHub closed the PR as empty within seconds. A closed PR whose branch was force-pushed afterwards can't be reopened, so it took a replacement PR. Run the checks with `set -euo pipefail`, and push only when all of these hold:

```bash
test ! -d "$(git rev-parse --git-path rebase-merge)" && test ! -d "$(git rev-parse --git-path rebase-apply)"
git merge-base --is-ancestor origin/<default> "$sha"
test "$(git rev-list --count origin/<default>.."$sha")" -gt 0
```

## Recording the review

`pr_gate.py` reads an agent's ready PR that changes code UNREVIEWED, exit 9, until a review record covers the head it judges (spec 055). A PR is an agent's when the `--bot-login` opened it, `--agent` names it, or its body carries the agent marker on a line of its own, whoever opened it. Code is every file but documentation (`.md`, `.mdx`, `.rst`, `.txt`, or under `docs/`), and the agents' instructions (under `skills/`, `.claude/`, `.claude-plugin/`, or named `CLAUDE.md`, `AGENTS.md`, `REVIEW.md`) count as code. A docs-only PR, reviewed inline, and a person's PR need no record.

Once the reviewer's head is the PR's head (its fixes pushed, as above), record the reviewer's verdict on it, with its report as the body, through the App:

```bash
uvx shipmill==0.202.0 review record <n> --head <reviewed head> --verdict merge|refuse --body-file <report>
```

A refusal is recorded only after the second look ([SKILL.md](../SKILL.md#3-verify-each-reviewers-report), spec 075), with `--findings` holding the verifier's counts of confirmed, rejected, and minor findings, `review record <n> --head <reviewed head> --verdict refuse --findings confirmed=N,rejected=N,minor=N --body-file <report>`, and a report that ends with its "Second look" part. A refusal it overturned (nothing confirmed) is recorded `merge` with its `--findings`, which is how the retro counts it; `review record` exits 2 writing nothing on `refuse` with `confirmed=0` or `merge` with a `confirmed` above 0. Without a second look, as for a reviewer's MERGE, leave `--findings` out.

It posts a COMMENT review at that head whose first line is `<!-- shipmill:review merge -->` or `<!-- shipmill:review refuse -->`, and whose body ends with a `## Landing` section: the landing level and one line per piece of evidence (`checks`, `size`, `record`, `kind`) that `decide classify --pr <n>` gives at the recorded head, by the default branch's levels (spec 083). It exits 2 writing nothing when the head isn't the full 40-character SHA, isn't the PR's current head (it moved since the review: review the new head), that classify fails, or the App isn't available (hard rule 8). Then run the gate again. A record covers the judged head at its own commit, and after a rebase or a merge of the base that leaves the PR's own change the same; a push that changes the PR's own change needs a review of the new head and a new record. The App's newest record covering the head counts, so a refuse keeps the PR UNREVIEWED until a merge record follows it. A trusted person's APPROVED review without the agent marker is a record too.

## Merge style

- **The method is `[agents] merge`** (D-96) in the default branch's `.github/shipmill.toml`: `"squash"`, the default and the method with no key, lands with `gh pr merge <n> --squash`, so main reads one commit per pull request with its number in the subject; `"merge"` lands with `gh pr merge <n> --merge`, a merge commit, so each of the branch's commits reaches the default branch, an agent's in-between commits ("fix lint", "address review") too. Never a rebase merge: it rewrites the PR's SHAs and keeps neither benefit.
- **A method the repo doesn't allow is reported, never swapped.** Where the repo's settings don't allow the method the setting names (`allow_squash_merge` or `allow_merge_commit`, Settings > General > Pull Requests), `shipmill gh pr merge` exits 2 naming both; report it for the maintainer to allow the method or change `[agents] merge`, and never land with the other method. `shipmill doctor`'s `merge` row warns about it ahead of time
- In a repo with `[agents]`, the plugin's delivery hook refuses a rebase merge (`gh pr merge --rebase` or `-r`, a `gh api` call with `merge_method=rebase`, or a `gh api graphql` `mergePullRequest` or `enablePullRequestAutoMerge` with `mergeMethod: REBASE`, or one whose method the hook can't read) with exit 2 and the setting's method to run instead (spec 026), and under `"merge"` refuses `--squash` (or `merge_method=squash`) with the `--merge` command (the `merge-method` rule, spec 072)
- `shipmill gh pr merge` (and its merge API `PUT`) exits 2 without merging, as the App, for a `never` zone and for a pull request still labelled `needs-decision`: take up the answer and remove the label first (spec 030). In every mode it refuses a `--match-head-commit` (or `sha` field) that isn't the full 40-character SHA; pass the `head=` of the `pr_gate.py` verdict line you merge on, the full head the gate judged (#1017), or read it with `gh pr view <n> --json headRefOid -q .headRefOid`
- **Stacked PRs:** under either value of `[agents] merge`, merge the base with a merge commit (`--merge`), then `gh pr edit <next> --base <default>`, check the gate again, and merge the next with the setting's method. A rebase-merge of the base rewrites its SHAs, so the next PR shows duplicate commits. Don't rely on branch deletion to retarget.
  - If the retarget restarts CI, the gate waits for the new run.
  - If the base PR changed after the child was cut (review fixes), rebase the child onto it before merging.
  - Under `"squash"` in a repo that doesn't allow merge commits, land the base with `--squash`, the setting's own method, then rebase the child onto the default branch. That's a force-push of the child's branch, so it needs the user's OK. Under `"merge"`, a repo that doesn't allow merge commits lands nothing: report it as above
- **Deleting a stacked base branch closes the child PR** instead of retargeting it when the base merged by rebase or squash. To recover, push the default branch to the deleted name (`git push origin origin/<default>:refs/heads/<base>`), then `gh pr reopen <child>`, `gh pr edit <child> --base <default>`, and delete the branch again. Then rebase the child with `--onto origin/<default> <old-base-tip>`, so the base's pre-merge commits drop out.
- `gh pr merge --delete-branch` also deletes the local branch, and a worktree that has it checked out loses its branch. Omit the flag for branches checked out in worktrees you still use, and delete them after removing the worktree.
- **A merge watcher outlives its decision.** A background "merge when green" job keeps running across turns. When a PR's scope changes after you started one (a trim, a split, a hold), stop the watcher (`ps aux | grep merge-when-green`, then kill it) and start a new one only on the user's go for the new scope. One watcher merged a PR hours later, after it had been trimmed.
- **Land serially when PRs share a CHANGELOG spot**, in a repo without changelog fragments. When `.github/shipmill.toml` sets `[changelog] fragments`, each PR adds its own file in that folder instead, two PRs never touch the same lines, and PRs that only shared a CHANGELOG spot land in parallel with no union; still run `changelog_guard.py check` after a rebase, which then fails a line added under Unreleased and a fragment that doesn't read. Parallel "merge when green" jobs cascade: each merge turns every other PR's CHANGELOG entry into a conflict, and their gates stop at CONFLICTING. With more than two such PRs, run one loop that, per PR, rebases onto origin/main (union the CHANGELOG with `changelog_guard.py union`, stop on any other conflict), runs `changelog_guard.py check` (on exit 1, `move`, `check` again, and the planner's dry run, as in [New entries in a released section](#conflicts)), pushes with a lease, waits for `pr_gate.py --wait`, and merges before touching the next. A PR stacked on an already-merged PR is retargeted to the default branch first; git drops the base's commits from the rebase because the merge commit kept their SHAs.
- To queue a second landing run after the first, wait on the first run's PID (`while kill -0 <pid>; do sleep 60; done; ...`). `pgrep -f "<script> ..."` also matches the waiting shell, whose own command line holds that text, so the waiter waits on itself forever.
- **A stacked branch after its base was rebased:** if the base PR got new SHAs before merging (a rebase onto a moved default branch), a child branch built on the base's old commits conflicts with the base's own changes when rebased. Move only the child's own commits: `git checkout -B land-<child> origin/<default>`, a branch named for the child's number, never a detached HEAD, which the gate's prune would keep forever (S-002-4), then `git cherry-pick <child commits>` (or `git rebase --onto origin/<default> <old base head> <child>`), rerun the tests covering the files both touched, then push with the lease on the child's old head. Right after that push, `gh pr view` can still report the old head for a few seconds; confirm with `git ls-remote` before a script reads it as the lease.
- In zsh, write refspecs with braces (`"${branch}:${old}"`, `"${sha}:refs/heads/${branch}"`): `$b:refs` applies the `:r` modifier and pushes nothing, and `set -- $var` doesn't split words as bash does.
- Order: the PR other PRs build on first, then the independent ones, riskiest last. When two PRs add to the same CHANGELOG spot, merge one, then rebase the other; with changelog fragments they don't.
- Merge only on `scripts/pr_gate.py <n>` exit 0, or on a documented exception (see ci-failures.md). No exception covers a `base: red:` line (D-75): the default branch's head failed, so only the PR whose `Repairs:` line names that run lands, and a failure from outside the code clears by re-running it on the default branch ([ci-failures.md](ci-failures.md#a-red-default-branch)). The App's revert of the merge that turned it red (a body with a `Reverts #N` and a `Repairs:` line) lands only while the default branch's `[autonomy] revert` is `act` with no `shipmill-hold` open (spec 079): below that it reads BLOCKED, exit 4, with a `revert: [autonomy] revert is <level>; a person merges it` line, so report it for a person to merge; at `act` it needs its review record and its zones like any PR. No exception covers a `decided: vetoed by @<login> at <time>, not handled` line (exit 4, D-48): a trusted veto of a `notify` decision on the PR or on an issue it closes holds it until the veto is taken up ([Taking up a veto](../../github-issue-triage/references/needs-decision.md#taking-up-a-veto)), nor a `decided: the thread of #N is cut off at 100 comments: ...` line (exit 4, #1330): a veto in the newest 100 comments the gate reads may follow an older decided marker, so a person reads the whole thread, nor a `behind: the head lacks origin/<base> at <sha7>` line (exit 4, #1944): rebase the PR and land it on the gate's READY after its CI. No exception covers exit 5 (a Protected areas glob or the direction, which waits on the maintainer; with `[agents]` on the default branch, an `ask` zone `decide classify` reports, such as `scope`, `security`, `contract-change`, or `protected`, named on its `needs-decision:` line), exit 6 (an agent's PR without a valid `## Plan`, or any PR whose closing keyword, in its title, a commit, or its body, names a `Part of` issue or an open one with a `## Check`, D-76; the title counts as the squash commit's subject, D-96), exit 7 (a `never` zone, such as a direction edit with `[agents]`), exit 8 (a draft: a person's is left to its author until marked ready; the App's own is marked ready once nothing on it is open and gated again, D-67), or exit 9 (UNREVIEWED: an agent's PR that changes code with no review record of its head, spec 055; record the review as [Recording the review](#recording-the-review) says). Exit 5 clears only once the maintainer's answer on GitHub accepts the change, which the gate reads itself (spec 055): a trusted answer to the needs-decision question that takes the `(recommended)` option, given at the judged head or one whose own change is the same; on a spec PR, a trusted answer that takes every recommendation is that acceptance (D-49). Exit 7 never clears for an agent, even after a yes: report it and leave it for the maintainer's hand merge.
- **A `files:` hold** (spec 085, exit 5): an agent's PR that changes a file outside what its issues allow (the `Files:` line of each named issue's verdict written before the PR opened) reads NEEDS_DECISION with a `files: <path> is outside what #<n> allows` line per file. Ask it with the needs-decision question on the pull request, naming each file outside and why the change needs it, and the head on its `<!-- shipmill:head <sha> -->` line; it lands on the maintainer's accepting answer, read by the same rules as the other exit 5 asks, never on a new verdict on the issue, which the gate doesn't read once the PR is open. When the file isn't needed, drop it from the PR instead of asking. A `files: #<n>'s allowed files can't be read` or `files: the thread of #<n> is cut off` line is asked the same way: a person reads the issue
- **The land window** (spec 056): with `[land.window]` on the default branch, a PR carrying one of its `labels` and none of its `bypass_labels` that would read READY reads QUEUED, exit 10, while the window is closed or its `spacing_minutes` since the last held merge hasn't passed. Its `queued:` line names the held labels and the next opening, or the spacing. Run its merge as for a READY one: `shipmill gh pr merge` exits 2 without merging and adds the window's `queued_label` as the App. Report it as queued, not refused, and land the rest. When the window opens, the gate hands the oldest queued PR (by when the label was last added) as LAND_DUE, and the next one once the spacing allows; that session gates it again, merges it on READY, and the merge removes `queued_label`. A revert or an incident fix carrying a `bypass_labels` label merges at any time
- **Cancelled jobs from a superseded run** (adding a label such as `full-ci` restarts CI and cancels the run in flight) make `pr_gate.py` report FAILED. Find the newest run for the head (`gh run list --branch <b> --json databaseId,headSha,conclusion,createdAt`), and merge on it if every job there is green and the run has the full job set the PR needs (a `full-ci` label adds Windows and macOS: the label's run and the push's run start together, and the one that survives may be the short Ubuntu-only run). Count the jobs; say so in the report. Adding the label before the first push avoids it.

## Downstream checks

In a library whose `.github/shipmill.toml` has `[downstream]` (spec 032), each pull request carries one check per dependent repository, `downstream: <name>`, the result of that repository's own tests against the PR's head. `pr_gate.py` reads it like any other check, with no special case:

- A red `downstream: <name>` (`FAILURE` or `TIMED_OUT`) is treated like any red job: the gate exits 1 and the PR doesn't land. Read the check's summary, which links the downstream run and names its failed jobs; a break the PR caused is the PR's to fix, never the downstream's to absorb
- A downstream's flaky test is rerun like a flaky job, but from the library: start the downstream tests again for the PR's head with `gh workflow run downstream.yml -f pr=<N> -f sha=<head SHA>`, through `shipmill gh` when `[agents] app_id` is set, then wait on the gate. The run tests only that SHA and refuses any other head (exit 1, nothing started), so read the head with `gh pr view <N> --json headRefOid` first. A rerun of the downstream's own run doesn't update the library's check
- A fork's PR gets `action_required` downstream checks, titled `a fork's pull request runs downstream tests only by hand`: no downstream run starts until the maintainer has read the change and starts it with that same command themselves, for the head SHA the maintainer read, which the check's summary names. It is the maintainer's to start, never an agent's: a run started as the App on a fork's PR is refused. A push after the read needs a new read and a start naming the new SHA. Report the PR as waiting on the maintainer
- A report-only downstream's check is `NEUTRAL` and counts green; its title still says whether it passed, so mention a `report-only: failed` in the report without holding the merge. One still `IN_PROGRESS` is pending (exit 3)

## Conflicts

**Changelog fragments:** when `.github/shipmill.toml` sets `[changelog] fragments` (such as `fragments = "changelog.d"`), a PR adds its entry as a new file in that folder and leaves `CHANGELOG.md` alone, so PRs don't conflict on the CHANGELOG, and the union, `move`, and released-section repairs below don't come up for new PRs. `changelog_guard.py check --base origin/<default>` then also exits 1 on a line the PR added under Unreleased, naming the fragment to write instead, and on a fragment the PR added or changed that fails to read; move such an entry into that fragment by hand. A PR opened before the switch that still edits Unreleased fails `check` the same way.

**CHANGELOG and other bullet lists:** keep both sides with `scripts/changelog_guard.py union CHANGELOG.md`, then continue the rebase.

**Code files where both sides appended (tests, registries):** "keep both sides" is not safe outside bullet lists. A conflict block can end partway through a function, so concatenating ours and theirs splices the other side's definitions into that function's body: a test helper lost its `return app` this way, and two tests failed with `'NoneType' object has no attribute 'run'`. Resolve code conflicts by whole definitions, check each conflicted function still ends where it should, and run that file's tests before continuing the rebase. A landing loop must stop on any conflict outside CHANGELOG, even when CHANGELOG is also conflicted.

**New entries in a released section:** when a release lands on the default branch between your commit and the rebase, git applies your hunk by context and can drop your entries into the new release's section, with no conflict. A union next to the release heading does the same: after 0.5.2 one put `### Added` and its entry inside `## [0.5.2]`. After every rebase, before the push, run:

```bash
scripts/changelog_guard.py check --base origin/<default>
# on exit 1:
scripts/changelog_guard.py move --base origin/<default>
scripts/changelog_guard.py check --base origin/<default>
git commit --amend --no-edit CHANGELOG.md  # the planner reads the committed CHANGELOG, not the working tree
# then the release planner's dry run, where the repo has one (shipmill: `uvx shipmill==0.202.0 plan --dry-run`, the release this plugin pins, in every session)
awk '/^## \[Unreleased\]/{p=1; print; next} /^## \[/{p=0} p' CHANGELOG.md
```

`check` exits 1 on a line added outside Unreleased, on a bullet under Unreleased with no `###` heading above it, and on the same `###` heading twice under Unreleased. When `[bump] from = "headings"` sets a `major` list, it also exits 1 on an entry whose text starts with `**Breaking**`, `**Breaking:**`, or `Breaking:` (any case) under a `###` heading that list doesn't name, under Unreleased, or in a fragment the PR added or changed when `[changelog] fragments` is set (D-78): it prints `<file>:<line>: a Breaking entry under ### Changed; [bump] major lists ### Breaking: move it under ### Breaking`. Move the entry there; never drop the marker to pass, since the entry would release as a minor. `move` carries each misplaced entry, continuation lines included, under its own heading in Unreleased: it appends to the heading when Unreleased has it, and otherwise creates it in Keep a Changelog order (Added, Changed, Deprecated, Removed, Fixed, Security, then any other heading). An entry right under a release heading, with no `###` heading of its own, is the shape a union leaves when git moved the PR's heading line, identical to the other side's, out of the conflict block: `move` files it under the nearest `###` heading above it. The released section ends up as the base has it. `move` exits 2 and changes nothing when an added line isn't a whole entry (a line added to a released entry, loose text, a bullet with no `###` heading anywhere above it) or a line was removed from a released section; move those by hand, and merge a duplicate heading by hand too. Amend before the planner's dry run, then re-run the checks that read the CHANGELOG (docs checks, doc tests), and the full suite if code also changed during the rebase. When you stack several fixes, give their entries one shared `### Fixed` heading, not one heading each.

Read the printed Unreleased section before pushing. The tools place entries but can't judge their wording: an entry that names a skill or flag by a name a later merge changed needs an edit by hand. Without changelog fragments, edit it where it sits. With `[changelog] fragments` set, `check` exits 1 on any line the PR adds under Unreleased, and editing a line adds one: fix stale wording in the fragment that holds the entry (read the fragments the PR adds or changes too, not only Unreleased). An entry still under Unreleased from before the switch stays as it is, or moves into a fragment in the same PR: remove its lines from Unreleased and add them, reworded, as a new fragment; `check` passes a removed Unreleased line.

**Headings after a union:** keeping both sides can leave a bullet with no `###` heading above it, or the same `### Added` twice under Unreleased. A release script that parses the CHANGELOG may refuse that: treaty's release bot failed its rc13 run on "an entry under Unreleased has no ### heading". `check` catches both, and `union` keeps a blank line where a heading meets the other side of a conflict block, but the planner's dry run stays the authority: run it after every rebase, before the push, and on the merge preview of a PR you merge without rebasing. After the last merge of a batch, read the Unreleased section once more before starting the bot. In treaty three releases stalled on a headless bullet before the dry run was added.

**Don't fix a duplicate heading by deleting the second one.** When both sides already have `### Breaking` and `### Added`, git can take one side's heading line as shared context, so the union's second `### Added` is real but a `### Breaking` line is silently gone: a merge of the duplicate then files the PR's Breaking entry under Added, and `check` passes. In a serial landing of eight treaty PRs this happened on the third. Rebuild the section instead: take the default branch's CHANGELOG, and add each Unreleased entry the PR added over its merge base under the heading the PR gave it (create a missing heading in Keep a Changelog order; leave the default branch's headings where they are). Then diff against the default branch: the only `+` lines must be the PR's own entries.

**A PR based before a release:** if a release landed on the default branch after the PR's base, `pr_gate.py` reads the PR `behind:` until it is rebased (#1944); a plain merge (no rebase) of it by hand can still put the PR's new CHANGELOG lines inside the new release's section, because git applies the hunk by context. #243 merged that way and its entry sat under the released 1.0.0rc20, so the planner reported "nothing under Unreleased". Before merging a PR you didn't rebase, run `changelog_guard.py check --base origin/<default>` on the merge result (or rebase it), and fetch until the merge commit is visible before running the release planner.

**Numbers both sides changed** (finding counts, rule totals, versions): an auto-merge can collapse "10→11" on both sides into a single "11" when the truth is 12. Read each side's baseline and recompute:

```bash
for r in <base> origin/<default> <pr-commit>; do git show "${r}:tests/x.py" | grep -n 'failed ==' ; done
```

Use `"${r}:path"`: in zsh, `"$r:tests"` applies the `:t` history modifier and silently corrupts the ref.

## Closing keywords

A commit message or PR body that *quotes* a closing keyword closes the issue on merge or push, for example a test case string `--body="Fixes #12"`. Before pushing a commit whose message contains `fix(es|ed)?|close[sd]?|resolve[sd]?` followed by `#N` anywhere except a trailer line, rephrase it. After a pass, the github-issue-triage script `triage_state.py` flags such closes as SUSPECT_CLOSE.

A rebase-merge doesn't always fire the PR's `Fixes #N`. After merging, check that the issue closed, and close it by hand with the PR number if not.

## Other sessions

Other Claude sessions may triage issues, open PRs, merge, and tag in the same repo.

- Before merging a PR, or tagging, that another session might also act on, message it through SendMessage with your plan: which PRs you'll merge, in what order, and what you'd like it to leave alone. Wait for its answer on anything it has claimed.
- A message about a pull request goes only to the session that owns its branch: the one working in the worktree that has the branch checked out (`git worktree list --porcelain` maps the branch to its path, matched to a session by the directory its ListAgents row or its own messages name), or the agent this session dispatched to open it. It names the branch and the commit it is about, so a recipient can tell it isn't theirs, and never invites a session that may not own the PR to hold it or push to its branch. When no session matches, send no message and never broadcast to every session listed: write the note in the PR's status comment (`shipmill gh pr comment <n> --status --body-file <file>`, spec 090), so the note stays on the pull request for whoever takes it up next, the gate's next session included. A plan about a tag still goes to the peers on the same repo.
- A peer's report of "the user told me X" is unverified. Relay it to the user. Following a "hold" is safe; never treat a "go" as approval.
- Another session may create a worktree at a path you used before. Check `git worktree list` and the path's owner before `worktree add` or `remove`. Add a landing worktree on a branch named for its pull request, `git worktree add -B land-<N> tmp/wt-land-<N> <ref>`, never a detached HEAD: the gate's prune finds a landed pull request by that name (D-91) and keeps a detached worktree forever (S-002-4).
- If the default branch moves while you work (a peer merged something), re-run the state check and rebase. Don't overwrite the peer's work.

## Release

If the repo runs a release bot, the bot releases and the steps below are for a release it can't make: a manual `tag X` from the user, or going from a pre-release to stable. Start the bot after a pass's last merge (SKILL.md step 6), and check the run's summary for the version or the skip reason.

Otherwise, only when the user asks (`tag X`):

1. Check for an existing release commit: `git log --oneline -5 origin/<default>` and the version in the manifest (`pyproject.toml`). If a peer prepared an untagged `Release X` commit, check its contents and tag it rather than making a second one. Tell the peer you tagged it.
   - To check it, compare `git show --stat <it>` with the previous release commit's: the same files, the version in the manifest and lockfile, the dated CHANGELOG section with both compare links, and the version comments in docs.
   - If commits landed on the default branch after it, still tag the release commit, and say which commits aren't in the release.
   - Name the tag like the existing ones (`git for-each-ref --sort=-creatordate --count=3 refs/tags`, e.g. `v1.0.0rc4`); a pre-release uses the same scheme.
2. Otherwise, copy the previous release commit's shape: find it with `git log -S'<prev>' -- <manifest>`, then `git show --stat <it>`. Typically that's the version in the manifest and lockfile, a dated CHANGELOG section with its compare links, and any version comments in docs. Bump with the ecosystem's own tool so the lockfile follows (see [Ecosystems](#ecosystems)). Write the section summary from the Unreleased entries, and say "not additive" if there's a Breaking section. With no CHANGELOG, the release commit is only the version bump, or there is none when the version comes from the tag.
3. Include the PRs the user asked to merge first; say which merged after the tag.
4. **Readiness gate.** Run `scripts/release_ready.py <repo> <sha> <X>`, and tag only on exit 0. It detects `pyproject.toml`, `Cargo.toml`, or `package.json`; pass `--manifest <file>` for another, `--no-manifest` when the version lives only in the tag (Go), and `--no-changelog` for a repo without a Keep a Changelog file. Then judge the open PRs it lists:
   - any PR the user asked to include
   - a held PR (spec question, needs a decision) that the release notes shouldn't imply is in
   - a security or data-loss fix that shouldn't wait for the next release

   Name each in the report as in or out of X. A peer's claim that the release is ready isn't this check.
   - Run the gate on its own and read its output; never chain the tag push onto it (`gate && git tag ... && git push`). If a check fails only because the repo never followed that convention (e.g. no CHANGELOG compare links in any past release), ask the user before skipping it with a flag such as `--no-changelog`: the push publishes
5. `git tag -a vX -m "<pkg> X" <sha>`, then `git push origin vX`. Read the publish workflow first: if it runs CI before uploading, a flaky failure blocks the upload rather than shipping a bad build. Then `gh run rerun <id> --failed` is enough, with no new tag.
6. Verify that the registry lists X and that a clean install of X runs, using the commands in [Ecosystems](#ecosystems). The first install right after the upload can fail on index lag; retry once before calling it broken. A repo that publishes nowhere stops at the tag.
7. **Post nothing on the fixed issues.** shipmill comments on no fixed issue (D-69): the issue's subscribers hear of its close and the fixing pull request from GitHub, and of the release from Watch → Releases and the release notes. When the user asks which issues the release fixed, run `scripts/shipped.py <repo> v<prev> vX` (or with `--json`, one object per issue: `number`, `tag`, `stage`, `source`) and report it. It finds them from commit trailers and the release's PRs, and a stable tag that promotes an rc reports every issue the rc fixed.
8. **GitHub Release page.** If the repo already publishes them (`gh release list -L 3` shows any), create one: `gh release create vX --title "<pkg> X" --notes-file <the CHANGELOG section>`, adding `--prerelease` for a pre-release. If it has never published one, don't start without asking.
9. Record the release state where the project keeps it (memory, HANDOFF).

## Ecosystems

Use the project's own tools; these are the common ones.

| Ecosystem | Bump | Registry lists X | Clean install runs | `--install` text |
|---|---|---|---|---|
| Python (uv) | `uv version X` | `curl -s https://pypi.org/pypi/<pkg>/X/json` | `uvx --refresh --from <pkg>==X <cli> --version` | `` `uv add <pkg>==X` `` |
| Python (other) | edit `pyproject.toml`, relock | same | `pipx run --spec <pkg>==X <cli> --version` | `` `pip install <pkg>==X` `` |
| Node | `npm version X --no-git-tag-version` | `npm view <pkg>@X version` | `npx -y <pkg>@X --version` | `` `npm i <pkg>@X` `` |
| Rust | edit `Cargo.toml`, `cargo update -p <crate>` | `cargo search <crate> --limit 1`, or `curl -s https://crates.io/api/v1/crates/<crate>/X` | `cargo install <crate> --version X` | `` `cargo add <crate>@X` `` |
| Go | none; the tag is the version | `GOPROXY=https://proxy.golang.org go list -m <module>@vX` | `go run <module>/cmd/<cli>@vX --version` | `` `go get <module>@vX` `` |
| No registry | none | skip | skip | the tag or GitHub Release link |

## Cleanup after a squash merge

`landed.py` matches commits by patch, so a multi-commit PR squash-merged into one commit reads NOT LANDED even though it landed. Its patch ids keep whitespace (`git patch-id --verbatim`, D-92), so a commit that only re-indents a landed one reads NOT LANDED; on a git older than 2.40, which lacks `--verbatim`, it matches by ancestry only and a rebased copy reads NOT LANDED too. Don't read its exit code through a pipe (`landed.py ... | grep -v warning; echo $?` reports grep's status, not the script's): a worktree was once deleted on that false "0". For a squash merge, compare trees instead: `git rev-parse <tested-head>^{tree}` against the squash commit's tree (`gh pr view <n> --json mergeCommit`). Identical trees mean it landed; otherwise run `git diff <tested-head> <squash-commit>` before deleting anything.
