### Changed

- v2's `domain` package is now a base (`errors`, `grammar`, `reference`, `author`, `leaks`) and five areas, `domain/marks/`, `domain/items/`, `domain/gate/`, `domain/measures/` and `domain/release/`, each module moved under its own name (`measures.py` as `domain/measures/weekly.py`), and the import test holds which area may import which; no command, flag or output changes (spec 170) (#3453)
