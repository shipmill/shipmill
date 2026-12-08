### Added

- `shipmill doctor` warns in a `sessions` row when `[agents] mode = "interactive"` sets `max_sessions` above 1, which the gate reads as 1 there, and the setup skill and the install guide describe `max_sessions`: default 1, 1 to 8, headless mode only, a worktree per session above 1, and a usage limit that drains up to M times faster (spec 116) (#2215)
