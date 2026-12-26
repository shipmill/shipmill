### Changed

- `shipmill gate` runs v2's gate, and the old one is gone with its module `shipmill.gate`. A tick decides, launches, prints and records as before, and reads the state the old gate left. Two texts differ: a malformed argument is told as every v2 command tells it (`shipmill: BAD_ARGUMENTS: …`, exit 2 as before), and `--help` is laid out anew (#3634)
