### Changed

- `tests/test_v2_names.py` holds one class name per area of `domain`: a name declared twice in one area, the base counting as one, fails unless `REPEATED` lists it with its modules and why, and an entry whose name its area declares once fails, so the list only shrinks (spec 170, slice 3) (#3454)
