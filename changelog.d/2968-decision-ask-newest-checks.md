### Fixed

- `decision ask`: count only the newest check run per check name on a pull request head so superseded cancelled runs do not trip `CHECKS_FAILED` (#2968)
