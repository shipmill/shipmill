### Added

- Delivery hook: two rules of spec 118, on exactly where app-writes is: `session-trailer` refuses a `git commit` without `--trailer "Shipmill-Session: <id>"` naming the hook input's session, and `review-writer` refuses `shipmill review record` without `--writer <id>`; an input with no session id refuses both. `shipmill doctor`'s hooks block prints both, and its hook self-test now also expects `git commit -m x` refused under a config with `app_id` and the App available (#2192)
