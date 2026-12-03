### Added

- A gate on `--anthropic-api-key` pauses its key when a session's key is refused or the API's credit runs out (`credit balance is too low` now ends `limit`, counting no attempt): the pause is named by the key file's hash, an `auth` pause lifts once the key file changes and reads `until the key changes`, and the tick, `shipmill status`, and the watch give the key's fix (create a Console API key) instead of the token's; a `LAUNCH` line on a key says `as API key file` (#2106)
