### Changed

- `state setup` reads the plugin install a gate session loads, and whether it is older than the latest release, from fields the watch fills on its version row (the install, the project the session loads as, and whether it lags) instead of reading the row's detail text back; what it prints, as text and with `--json`, is unchanged (#3818)
