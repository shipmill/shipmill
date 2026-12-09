### Removed

- The gate's desktop notification: no code path runs `osascript` or `notify-send` any more, for a waiting interactive session, a `needs-decision` item without `app_id`, a failing Claude Code login or refused credential, a failing `[agents] verify` check, a denied tool, or a lagging plugin install (D-158). `waiting.json`, `needs-decision.json`, `denied.json`, `claude-auth.json` and `verify.json` keep their shapes, with `notified` null; `gate --json` drops `plugin_notice` and the `notified` and `error` keys of its `waiting` and `decisions` items, and a newly denied tool prints `recorded denied: ...` (#2487)

### Deprecated

- `[agents] notify` and `remind_hours`: they still load and are checked, but nothing reads them, and `doctor` warns while a config sets them; delete them. `doctor` also warns that `[agents] max_wait_minutes` does nothing under `mode = "headless"`, and `shipmill-setup` writes none of the three keys into a headless section (#2487)
