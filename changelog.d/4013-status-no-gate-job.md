### Fixed

- `shipmill status` no longer says the gate takes the work in `next` on a host with no launchd job for the repo's gate: that work reads `taken_by` `nobody` with the reason that no launchd job runs the gate on this host, while work a running session holds stays the session's and a host with no launchd keeps today's answer (#4013)
