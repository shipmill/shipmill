### Changed

- `shipmill queue` is now an alias of `shipmill gate owner/name --dry-run --walk`: it runs the gate's own walk in this host's gate checkout of the repo (its launchd job's working directory), else in the `--repo` checkout, and prints its listing byte for byte with its exit code; `--view holder|tier` orders it. A dry run now writes nothing in the gate's state directory: its tier reads keep known.json and the patched snapshot.json in a scratch copy. `queue --fleet` is removed and exits 2: read each repo with its own `queue owner/name` (#2851)
