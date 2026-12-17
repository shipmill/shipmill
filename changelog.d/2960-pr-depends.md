### Changed

- A pull request's dependencies come from its body's reading's `depends=` and the `waits-on` pairs shipmill posts on it, never a `Depends on #N` line: the gate's change check, the watch's `WAITS_ON` part, `shipmill status` and the item cache read them so, `shipmill link` posts the `waits-on` pair on shipmill's own pull request and refuses a person's, whose dependency its reading records, and `shipmill wait` links no pull request (#2960)
