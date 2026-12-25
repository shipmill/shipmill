### Fixed

- The delivery hook's `app-writes` rule holds every write of gh's own commands and every `gh api` write however its flags are written, each refused with its `shipmill gh` form. Reads pass as before (#3593)
