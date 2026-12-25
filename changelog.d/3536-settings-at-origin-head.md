### Changed

- `state watch`, `state triage`, `state intake`, `state upstream`, `items show`, `product plans`, `roles`, `usage`, `script trends` and `review history` read the settings the default branch has, at `origin/HEAD`, not the working tree's, as `status` does, so a branch can't set the rules it is read by. `--config` still wins where a command takes it, and `roles` takes it now. A checkout whose `origin/HEAD` names no commit is refused with the two git commands that set it (#3536)

### Fixed

- `items show`, `review history` and `script trends` refuse a config that is not UTF-8 text by its name instead of ending in `INTERNAL` (#3536)
- `decide classify` and `decide record` find the checkout's top from a subfolder, where `decide classify` lost the decisions that may cover the change and `decide record` found no settings (#3536)
