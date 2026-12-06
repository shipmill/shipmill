### Fixed

- A headless gate session whose every `gh` and `shipmill gh` call was refused or failed now ends `no_github` instead of `ok`: the gate reads it from the whole session log, records it in `handed.json`, and the tick, `shipmill history`, `shipmill status`, `shipmill queue`, and the watch's new `GATE_NO_GITHUB` row name it as a dead end whose fix is the gate's allowlist, `[agents.sandbox]`, or GitHub token. Spec 095 is built (#2090)
