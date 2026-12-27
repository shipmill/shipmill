### Fixed

- `decision ask` refuses a question on a pull request whose checks haven't started, as it does while they run, where CI runs on pull requests. When none starts within five minutes of the pull request's last change, the question may be asked (#3693)
