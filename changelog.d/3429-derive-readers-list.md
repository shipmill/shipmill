### Changed

- A test now checks the claim that every reader uses the domain's one derivation (D-191) while spec 169 moves the readers: `tests/test_v2_derive_readers.py` lists each module that still derives an item's state or holder with the old rules rather than `derive` (`DERIVES_ALONE`), and each one outside `forge` and `store` that reads items through the forge without `ItemSource` (`READS_FORGE_ALONE`). Each entry names the slice or phase that removes it. A new such module fails the test, and so does an entry that no longer applies (#3429)
