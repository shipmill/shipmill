### Added

- `[agents] self_found_held_since`, a TOML date that will turn on spec 165's self-found hold; without `[agents] app_id` the key is refused, naming it and why, and the rest of the config still loads. `shipmill gh issue create` now opens every issue body it files with a `filed origin=gate|steered` pair, placed under any `item` pair the body opens with. A body that already holds a `filed` pair is refused with `WRITER_BY_OPERATION` before gh runs (#3322)
