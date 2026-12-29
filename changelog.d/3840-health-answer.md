### Fixed

- `shipmill operate`: a health answer holding a number of more than 4300 digits, or JSON nested too deep to read, no longer ends the run in an internal error. It names no version, like any answer that isn't JSON, so the check goes by its status and time alone (#3840)
