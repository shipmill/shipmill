### Fixed

- `move-major-tag.yml` installs the release's shipmill once, while it waits for PyPI, and mints the App's token with that install. It no longer asks PyPI's index again after the wait, so an older page of the index can't fail the token's check as a bad key (#3734)
