### Changed

- v2: what the gate prints of a tick, `--json` and the lines of its log, is written anew in `domain/gate/tick_answer.py` and `views/gate.py`, and nothing runs it yet: `shipmill gate` works as before. Each recorded tick is now told by it too, word for word as before (#3634)
- The gate's small readers of its checkout, its sessions' logs and its own files moved out of `shipmill.gate` into `shipmill.host`, `shipmill.store` and `shipmill.domain`, where the gate's v2 command takes them from. No tick decides, prints or writes anything else (#3634)
