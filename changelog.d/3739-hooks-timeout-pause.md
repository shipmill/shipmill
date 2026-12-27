### Fixed

- Gate: a hooks self-test that only timed out, as on a busy host, pauses the host's gates for 15 minutes instead of until the plugin's version changes, and the next launch tests the hooks again; from the third timeout in a row, status shows the pause as waiting on the maintainer (#3739)
