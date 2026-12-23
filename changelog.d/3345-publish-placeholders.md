### Fixed

- `[publish] tag_message` and `release_title` are checked when the config is read: a template that can't be formatted with `{name}` and `{version}`, such as `{nme}` or an unclosed `{name`, is refused naming the key, where it failed only after the release commit was pushed (#3345)
