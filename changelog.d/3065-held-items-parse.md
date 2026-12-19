### Fixed

- `shipmill items show` reads a start record's holds through the start predicate's own parser, so a hold the gate refuses (one with no `on`, say) is refused with exit 2 and its reason, not a `KeyError` traceback (#3065)
