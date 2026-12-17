### Changed

- Spec 161 drops `shipmill status --item` rather than moving it onto the item cache (D-205): `items show N` gains `start`, `conditions` and `step`, which the skills read, and the skills call it instead; `queue` and `status --summary` move onto the cache as before. S-161-2 and S-161-9 are dropped, S-161-1, S-161-3 to S-161-8 and S-161-17 rewritten for `items show`, and S-161-24 to S-161-26 added (#3046)
