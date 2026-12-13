### Fixed

- A person's read command that reads as the App (`shipmill status`, `queue`, `goals report`, `product plans`, spec 112) runs its gh reads, its scripts' included, through spec 114's budget at `report` priority on the App's installation, as D-124 says the reports do: they stop at the 20% reserve (waiting out a reset at most 5 minutes away, else exiting 75), so interactive reads can no longer spend the installation down to 0 and stall the gate's ticks, claims, pushes and merges; reads as the host keep the person's environment (#2801)
