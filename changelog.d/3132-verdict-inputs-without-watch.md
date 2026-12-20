### Changed

- `items show` no longer imports the watch script (`shipmill.state.watch`, about 46 ms a call) to name this shipmill in a pull request's verdict key: `plugin_version`, `shipmill_cli`, `package_command`, `gh_call_module`, `PLUGIN_JSON` and `PLUGIN_VERSION` move into `shipmill.plugin_pin`, which the watch re-exports (#3132)
