### Changed

- The skills no longer name `items show --fresh`: a session the gate didn't start claims a build with `shipmill claim N --build`, a check run that waits writes its holds with `shipmill progress N --body-file F --holds`, and a move's result and a stored verdict are read with the default `items show N`; a test keeps `--fresh` out of `skills/` (#3198)
