### Fixed

- Item cache: a read begun before a write and ended after it, in the same process or another, no longer brings back or serves the item as it was before the write, and a list read that finishes late no longer replaces a newer one; a locked or damaged cache is a shipmill error naming the file, and processes that first open it at once all open it (S-171-45, #3510)
