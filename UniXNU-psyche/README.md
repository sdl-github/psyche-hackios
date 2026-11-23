# UniXNU-psyche

Board repository for Xiaomi 12X (`psyche`), SM8250 / Adreno650v3.

## State

Hardware evidence is mostly collected. RAM map, UFS, GPU SMMU, GENI SPI, touch
and panel values are in `dts/psyche.dtsi` and `porting.toml` (five areas are
`device-verified`). `example = true` stays until a UEFI port and a published
SM8250 feed exist; no image has ever been built or booted.

## Verified inputs

- Hardware inventory: `../psyche-hardware-inventory.md`
- Dumped firmware: `.cache/firmware/dumps/` (gitignored; hashes in
  `proprietary-files.txt`)
- SoC scaffold: `../UniXNU-sm8250-common`, pinned in `soc.toml` to
  torvalds/linux commit `389a0144c511316cf21d5dc2aa30028de87f9d00`

## Blockers

Publish the SM8250 common repository and pin its commit in `feeds.toml`;
provide a Mu-Silicium UEFI port for `psyche`; fill UniqueChipID; select an IPSW
and its kernel inputs. Still missing hardware data: GMU firmware, QCA6390
node/firmware, codec and regulator inventory.

## Layout

`board.toml`, `feeds.toml`, `porting.toml`, `proprietary-files.txt`,
`configs/psyche_defconfig`, `dts/psyche.dtsi`, empty `patches/xnu/series`.
