### Changed

- `shipmill items show` no longer imports the gate, the walk, the claims, the App or GitHub's client: the gate's handed.json and tick.json readers move to `gate_files` and a triage line's `Issue` to `triage_line`, so the command loads 36 shipmill modules instead of 89 (#3178)
