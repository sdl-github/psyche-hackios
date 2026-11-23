# Agent instructions

This repository owns the Xiaomi 12X (`psyche`) board configuration.
Keep shared SM8250 resources in `../UniXNU-sm8250-common`. Do not commit
proprietary firmware; the inputs in `proprietary-files.txt` stay in
`.cache/firmware`.

Read before editing:

1. https://unixnu.com/porting/
2. https://unixnu.com/porting/device-repository
3. https://unixnu.com/porting/records
4. https://unixnu.com/porting/device-tree
5. `../psyche-hardware-inventory.md`

Every code change updates the affected areas of `porting.toml`.
