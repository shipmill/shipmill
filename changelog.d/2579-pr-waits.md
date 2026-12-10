### Changed

- `shipmill gate` hands an open pull request again without waiting `retry_hours` on the first walk after every item its `Depends on` lines name merged or closed after its hand, or after a push to it finished its checks once its session ended `ok`; while that push's checks run, the `UNCHANGED` line adds `(or once the checks on <sha7> finish)`, and a hand with neither keeps `retry_hours` and the idle rules as before (#2579)
