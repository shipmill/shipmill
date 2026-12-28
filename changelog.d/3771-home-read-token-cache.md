### Fixed

- A component's read of its product's home (`shipmill product show`, `product check`) keeps its token over the home alone in its own cache, `app-token-home-<owner>.json`, so a later `shipmill gh --product <home>` no longer takes that token and fails with `Could not resolve to a Repository` on the product's other repos until it nears expiry (#3771)
