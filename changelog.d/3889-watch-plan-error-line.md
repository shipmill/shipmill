### Fixed

- The watch's `BOT_PLAN_FAILED` row names the error `shipmill plan` failed with, then its fix, as `<error>; fix: <fix>`, instead of the `shipmill: fix:` line under the error alone; its `shipmill: next:` and `shipmill: written:` lines no longer stand in for the error either (#3889)
