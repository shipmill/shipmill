### Fixed

- A body handed to shipmill with a bare `<!-- shipmill:agent -->` line now goes out with `Written by shipmill.` right above it, so the item no longer reads MARKER_MALFORMED; a body that already carries the pair is written byte for byte as it was (#3933)
