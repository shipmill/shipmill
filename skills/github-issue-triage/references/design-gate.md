# Design gate and decisions log

Implementers are good at writing code and bad at staying consistent across thirty PRs written by thirty agents. The gate settles the design once, in the issue, before any agent starts; the log keeps what the user decided so the next design and the next review start from it.

## When an issue goes through the gate

An **implement** verdict goes through the gate when the change touches a contract other people rely on:

- A command, flag, argument, exit code, or env var name
- An output, wire, or file format, or a schema version
- A default or a limit
- A public API (exported names, signatures, raised errors)
- Stored state that an upgrade must read
- A new dependency, or a new module that other modules will call

A bug fix that restores documented behaviour skips the gate. So does an internal refactor with no visible change.

## The gate

1. **Read what's settled.** `decisions.py find <the paths and areas the change touches>`, plus the spec sections the issue names. A repo without a log has nothing settled yet; the first decision creates it
2. **Write the design in the triage comment**, under the plan (see the Implement template in [comments.md](comments.md)):
   - The contract change, exactly: the new flag, the field and its type, the default
   - At most two alternatives, and why this one
   - Compatibility: who breaks, and the migration or deprecation
   - The decisions it relies on (`D-n`), and how it will be tested

   When the answer will be recorded as a `D-n` (Recording a decision, below), list the log in the verdict's `Files:` too, `docs/decisions/` when each entry has a file of its own there, else the single file, `DECISIONS.md` or `docs/decisions.md`: the pull request that records it names the issue, so the merge gate holds it to the same allowed files, and without the path the maintainer is asked a second time about a decision they already made (#2902)
3. **Decide who decides.** In a repo whose config has `[agents]`, the design's zone and its level decide it, as [Who decides](needs-decision.md#who-decides) says (`contract-change` asks, `contract-addition` notifies, a departure is `rule-departure`); how to ask, below, holds for an `ask` level. Without `[agents]`: dispatch without asking only when the design follows from the spec and the log. Ask with AskUserQuestion, before dispatch, when:
   - it departs from a `D-n` entry or the spec
   - two designs are both reasonable and users would see the difference
   - it breaks existing users

   Ask in both places at once: write the question as the **Decision needed** block of the verdict comment ([comments.md](comments.md), Implement), so someone reading the issue can answer without attaching to the session, and ask the same question, with the same options in the same order, with AskUserQuestion. Put your recommendation first. Until the answer arrives no agent starts on it. The answer is whichever comes first: the AskUserQuestion reply, or a newer comment on the issue by an OWNER, MEMBER, or COLLABORATOR that picks an option or answers in its own words; read the issue's comments before asking again on a later pass. Then edit the verdict comment: replace the block with **Decided:** {the option}, by {who}, and go on. In a gate session, interactive or headless, the question goes to GitHub first as the [needs-decision protocol](needs-decision.md)'s own comment, with its marker and label, instead of in the verdict; an interactive one then also asks with AskUserQuestion, and headless asks only there (D-21)
4. **Hand the design to the implementer** as the agreed plan in its brief. A change of design during implementation is a "decision for you", never a quiet deviation

## Recording a decision

A repo's decisions log has one of two forms, and every command reads either: the folder `docs/decisions/`, a file for each entry named by its id (`docs/decisions/D-7.md`), with `docs/decisions.md` as the page that says what the log is; or a single file, `DECISIONS.md` or `docs/decisions.md`. `add` writes to the form the repo has, and starts the folder in a repo with no log. Where a step names `docs/decisions.md` for a new entry, such as the `--with docs/decisions.md` of a spec pull request ([spec-gate.md](spec-gate.md)), a repo with the folder names the entry's own file, `docs/decisions/D-<n>.md`. `script decisions split` turns a single file into the folder, so two pull requests that each add an entry stop conflicting; it is the maintainer's call, in a pull request of its own.

Record when the user settles something that later work must respect: an answer to a gate question, to a PR's "decisions for you", or to a **clarify** question about intended behaviour. Don't record what the code already makes obvious, or a one-off call about a single PR.

```bash
uvx shipmill==<version> script decisions add \
  --title "Representation is --format" \
  --rule "Output representation is chosen with --format; no command adds --output for it" \
  --why "--output names a destination file in the spec; one meaning per flag" \
  --applies "src/cli/*, CLI flags" --enforced "review" --source owner/repo#123
```

- **Rule** is one sentence a reviewer can check a diff against. "Prefer clarity" isn't a rule
- **Why** lets a later change tell whether the rule still holds when the situation changes
- **Applies to** uses paths or globs where it can, so `find` on a diff's file list returns it
- **Enforced by** names the test or lint that fails on a violation, or "review" until one exists
- **The id is reserved on GitHub** as the ref `refs/shipmill/ids/D-<n>` when `add` runs, so another branch never takes it (spec 177); don't run it to try it out, since a number is never given back. Where it exits 2 because no ref can be created, `--unreserved` counts the id from the checkout alone, and `script ids reserve D-<n>` reserves it before the pull request, whose CI refuses an id nobody reserved where it runs `script ids check`
- **To change a rule, supersede it** (`--supersedes D-n`) with the user's answer as the source. Never edit an old entry's rule

**Who records it.** The orchestrating session records a pass's decisions, before it dispatches implementers, in a docs PR opened with `shipmill pr open`, one for all of them or one each: a reserved id is never taken twice, so they don't collide. In a repo with a single-file log two such PRs still conflict at the file's end, and the second to land keeps both entries. It gives each implementer the rule's text and id in its brief; implementer agents never edit the log. Run `decisions.py check` before pushing; github-pr-triage runs it on review too.
