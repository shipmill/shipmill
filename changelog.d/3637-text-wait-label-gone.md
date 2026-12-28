### Changed

- The `text-wait` label is gone: no command writes or reads it, and `shipmill setup` no longer asks for it. An issue
  waits on what its blocked-by relations and its marks name, and the gate's list read takes the marks' waits from the
  item cache, so an issue still wakes when an item it waits on closes. `doctor` drops its `text-wait` row. A label left
  on an issue means nothing and can be removed (#3637)
