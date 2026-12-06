### Changed

- shipmill's own repository turns `[agents] state_labels` off until #2208 lands: spec 117's labels only display a state the full read already computed, and their reconcile and writes spent the App installation's hourly GitHub limit on 2026-12-06; #2208 makes the gate read state from them and turns them back on
