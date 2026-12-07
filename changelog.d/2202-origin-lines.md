### Added

- With `[agents] app_id` set, `shipmill gh pr create` and the API's pull request create read the body's `Shipmill-Session:` and `Shipmill-Origin:` lines before any token: outside a gate session a body missing either, giving one twice or out of form, or naming origin `gate` exits 2; in a gate session a body with neither gets both above the agent marker from `SHIPMILL_SESSION`, which `shipmill gate` now sets in each headless session's env; a pull request's body edit keeps its current lines (spec 119) (#2202)
