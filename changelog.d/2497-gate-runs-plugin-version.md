### Changed

- `shipmill gate` runs on the version of the plugin its sessions load: a tick that starts on another version (the launchd job's `shipmill@latest`) re-executes once as `uvx shipmill==<plugin version>` with the same arguments before it reads GitHub, and records it in `tick.json`, its journal line and `gate --json` under `switched`; a re-exec uvx can't run is reported and the tick runs on its own version. No launch reads PyPI any more: the `PYPI_WAIT` decision, its status row and `gate --json`'s `pypi` are gone (D-164) (#2497)
