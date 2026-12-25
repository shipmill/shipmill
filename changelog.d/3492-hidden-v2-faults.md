### Fixed

- A rule's refusal, such as a time without a timezone, ends every command with its message and exit 2, not as an internal error (#3492)
- Trust: a defect in the permission read stops the command instead of reading as no permission (#3492)
- An origin on a host whose name only ends in `github.com`, such as `notgithub.com`, is no GitHub repository (#3492)
- History: a session's `cost_usd` that is no finite number is refused, naming its line (#3492)
