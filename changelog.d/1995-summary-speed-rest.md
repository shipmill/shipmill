### Changed

- `shipmill status --summary`, `shipmill queue`, and `status --item` start base_red.py's read of the default branch beside the landing branch's fetch instead of after it, about 0.6 s off their longest read; the rows and which failure stops the read are unchanged (#1995)
