### Fixed

- `shipmill queue` and `status --item` read an item the gate marked idle whose hand waits on another open item (its newest waits-on marker by the bot, D-111) as waiting on that item, and through it on whoever holds it, instead of "a session that wrote nothing on it"; only an idle hand with no such item still reads so, and a pull request the landing path holds for an answer on another item carries the waits-on marker (#1981)
