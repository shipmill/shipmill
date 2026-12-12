### Changed

- The subagents github-issue-triage and github-pr-triage dispatch (implementer, reviewer, second look, spec reader) run as the plugin's `shipmill:worker` agent, with the tools `Bash Read Edit Write Grep Glob Skill` and a short prompt, in place of `general-purpose`: each starts with about 18k tokens of context instead of about 37k (spec 140, #2692)
