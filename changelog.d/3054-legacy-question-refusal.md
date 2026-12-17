### Fixed

- `decision answer` on an item whose question is a legacy text, written by a shipmill older than the marker grammar such as 0.336.0, names that comment and says to ask the question again through the current release, instead of pointing to `decision note`; shipmill's own config now requires 0.337.0, so an older shipmill stops before it writes another legacy text (#3054)
