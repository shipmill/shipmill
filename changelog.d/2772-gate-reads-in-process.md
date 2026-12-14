### Changed

- The gate's tier reads and sweep call the watch in the gate's own process with the tick's read environment, rather than starting `watch_state.py` per read, and take its rows as typed findings; the watch calls chains and base_red in process too, and a read that raises still fails the tick naming its tier (#2772)
