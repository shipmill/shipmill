### Changed

- `status`, `factory` and `doctor` read the gate's sessions, the active workflow runs, and shipmill's latest release and plugin installs from fields the watch fills when it makes each row (whose session it is and what it does, a run's link, the latest release, the installs without their folders, the versions they name, and the install a session loads) instead of reading the row's detail text back, and an outdated install's update is always the row's own fix; what every command prints is unchanged (#3818)
