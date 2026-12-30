### Fixed

- A refusal printed as lines on stderr, as `shipmill gh` and other commands print theirs, keeps its `shipmill: <CODE>: <message>` line and now adds `shipmill: fix: <fix>` under it when its message doesn't already hold the fix, `shipmill: next: <next>` when the next step is the maintainer's or a gate's, and one `shipmill: written: <url>` line for each write a failed operation had already made (#3841)
