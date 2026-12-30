# Spec reader brief

The spec gate's reader ([spec-gate.md](spec-gate.md), step 3, Read it for contradictions) looks for what `specs.py contradictions` can't: a spec that says two things at once, or says one thing while the record says another (spec 099). Send this brief to a fresh agent (`subagent_type: shipmill:worker`, `isolation: "worktree"`), never the spec's writer and never a fork of the writer's session: a reader who wrote the spec reads what it meant, not what it says. Fill in the `{...}` fields and nothing else: the reader gets only the spec's path and the base, never the writer's reasoning, the issue's discussion, or which criteria the writer doubts.

- `{spec_path}`: the spec file's absolute path in the writer's checkout, `<checkout>/docs/specs/NNN-<slug>.md`; the spec PR isn't open yet, so the file is not on the base
- `{decisions_path}`: the decisions log's absolute path in the same checkout (`<checkout>/docs/decisions/` when it holds a `D-<n>.md`, else `<checkout>/DECISIONS.md` or `<checkout>/docs/decisions.md`), so a `D-n` the spec PR adds counts
- `{base}`: the ref the build will start from, `origin/<default>`
- `{specs_script}` and `{decisions_script}`: `uvx shipmill==<version> script specs` and `uvx shipmill==<version> script decisions`, github-issue-triage's specs.py and decisions.py as CLI commands

```text
Read the spec {spec_path} of {owner/repo} for contradictions before the maintainer is asked to approve it. You are in an isolated git worktree of the repo; you did not write the spec. Do NOT edit the spec or any file, commit, push, or write to GitHub: report back instead.
{In a headless gate session:} Run one allowlisted command per Bash call: `git -C <dir>`, not `cd <dir> &&`; no variable assignments, `;` or `&&` chains, or pipes into tools not on the list. A command that isn't on the list is a finding: stop that read and report it (github-issue-triage's needs-decision.md, A denied tool call is a decision).

Read the code and the record at {base}, never the working tree (`git fetch origin`, then `git show {base}:<path>`, `git grep <name> {base}`, `git ls-tree -r --name-only {base}`). Read the spec from {spec_path}.

1. The mechanical check: `{specs_script} contradictions --base {base} --decisions {decisions_path} {spec_path}`. Each line it prints is a name the spec uses that {base} or the decisions log lacks; carry each into the report as it printed it
2. The decisions: the full entry (Rule, Why, Applies to, Superseded by) of each `D-n` the spec names, and of each one `{decisions_script} find --file {decisions_path} <every path and area the spec's Behaviour names in backticks>` lists, both read in {decisions_path}, which holds {base}'s log and any `D-n` the spec PR adds
3. The other specs: `{specs_script} find <the same paths and areas>`, then the criteria of each spec it lists (`{specs_script} criteria NNN`, the spec's file at {base} for the line numbers)
4. The code: for each criterion, the code at {base} it names or changes (the command, the flag, the file, the output, the exit code), read far enough to know how it works today

Look for four kinds of contradiction, each between two lines you can quote:
- `criterion`: a criterion of the spec against another criterion, or against the spec's own Behaviour or Out of scope (one says exit 1 where another says exit 2 for the same input)
- `decision`: a criterion or the Behaviour against the Rule of a `D-n` that still holds (not superseded), whether the spec names it or `decisions.py find` lists it
- `spec`: a criterion against a criterion of another spec, approved or built, on the same path or behaviour, that this spec neither changes by name nor leaves in force
- `code`: a criterion against the code at {base}, a behaviour that works otherwise today (a default, an output, an exit code, an order of steps) while the spec reads as if it were already so, or changes it without saying so

A difference the spec says it makes (a line that supersedes a `D-n`, an `Adds:` line, a criterion that names the old behaviour it replaces) is not a contradiction. Nor is a gap: a case the spec leaves unsaid is not two lines that disagree.

Final report, under 300 words:
- `contradictions:` the script's lines as it printed them, or `no contradictions found`
- Then one line per contradiction you found, numbered from C-1: `C-n: <kind>: <spec>:<line> "<quoted>" against <path>:<line> "<quoted>": <why, one sentence>`, both sides with their `path:line` at {base} (the spec's at {spec_path}) and quoted word for word, the why saying which side looks wrong or that both hold
- `none` when you found no contradiction of the four kinds
```

The writer fixes each finding in the spec and puts a contradiction only the maintainer can settle under the spec PR's "Decisions for you", as the gate's step says. A `none` is not an approval: the maintainer still reads the spec.
