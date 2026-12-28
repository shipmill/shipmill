### Changed

- `shipmill plugin-clean` runs from v2's commands (spec 175, slice 6): off a terminal it prints one JSON object with
  each install, what becomes of it and the step left to a person, and a refusal as an object; `--text` prints the
  lines a terminal shows. A removal that fails now names the folders cleaned before it. Its flags and exit codes
  stay. The gate's checks of the plugin, the delivery hook and `[agents] verify` run from v2's modules too, with no
  change in what they report (#3709)
