### Changed

- `shipmill items show N` on a warm cache makes no GitHub request: the host's login (`gh api user`, read when `[agents.roles]` names no maintainer) and the App bot's login (GET /app, with `[agents] app_id`) are kept in the item cache for an hour, as the rules' repo reads are, read again under `--fresh`, and a failed read is never kept. A `gh auth switch` shows in `items show` within the hour (#2913)
