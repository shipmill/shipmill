### Changed

- `shipmill gh pr merge` as the App asks `script pr-gate` for its verdict in its own process rather than in a child process, and still merges only the head it judged READY; what it prints, its exit code and each refusal's code stay as they were, the merge API's PUT still refused before any token. A gate that breaks while it reads fails closed with `GATE_NO_VERDICT`, its traceback where a child's stderr stood (S-171-40, #3534)
