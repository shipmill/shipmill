### Fixed

- A server error, a rate limit or an answer that isn't JSON from GitHub while it refreshes a person's expired token no longer deletes their stored login: this write goes as the App, saying so, and the next one tries again. An OAuth error GitHub names, such as `bad_refresh_token`, still deletes it (#3813)
