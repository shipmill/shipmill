### Fixed

- An issue whose body is the needs-decision question, as `shipmill decision ask --new` files it, reads as asking that question: `items show` and `state triage` read it NEEDS_DECISION `waits on a reply` and DECIDED once the maintainer answers, `decision answer` takes an option of it, and `shipmill gh` lets the `needs-decision` label come off once it is answered, where each read only the comments and the item read `labelled, no question` (#3612)
