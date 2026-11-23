# UniXNU-psyche

Board repository for Xiaomi 12X (`psyche`), SM8250 / Adreno650v3.

## State

Hardware evidence is collected, recorded and cross-checked: `porting.toml`
carries six `device-verified` areas, and `../UniXNU-sm8250-common/docs/mainline-review.md`
compares the shared device tree against the pinned mainline revision.

Stage 1 is verified on the device. `boot_b` holding the packed image (header v3,
uncompressed kernel, `os_version` `0x16000165`) leaves fastboot, runs SEC/PEI/DXE
and prints the Silicium banner on the panel. There is no UniXNU menu yet: the
firmware volume carries SiliciumPkg only, with no `UniXNUPkg` and no block driver
for the phone's storage.

`board.example` is `false`. The SoC feed still resolves from a local checkout,
so `unixnu status` reports the build as not reproducible.

## Verified inputs

- Hardware inventory: `../psyche-hardware-inventory.md`
- Dumped firmware: `.cache/firmware/dumps/` (gitignored; hashes in
  `proprietary-files.txt`)
- SoC scaffold: `../UniXNU-sm8250-common`, pinned in `soc.toml` to
  torvalds/linux commit `389a0144c511316cf21d5dc2aa30028de87f9d00`

## Boot image rules

This board's ABL only executes header **v3** with an **uncompressed** kernel and
an OS version copied from the stock image (`11.0.0` / `2022-05`,
`0x16000165`). `Resources/Configs/psyche.toml` in `uefi-min` carries those
values. `fastboot boot` is a stub on this ABL: it prints `Booting OKAY` and
never jumps, so only a slot write executes an image.

## Blockers

Include `UniXNUPkg` and `DarwinBoot` in the firmware volume (needs the
`uefi-psyche` platform tree); decide the payload transport, since the current FD
has no UFS driver; fill UniqueChipID; select an IPSW and its kernel inputs.
Still missing hardware data: QCA6390 node/firmware, codec and regulator
inventory. Publishing the SM8250 common repository and pinning it in `feeds.toml`
removes the local-source warning.

## Layout

`board.toml`, `feeds.toml`, `porting.toml`, `proprietary-files.txt`,
`configs/psyche_defconfig`, `dts/psyche.dtsi`, `scripts/bootimg.sh`
(DTB + boot image), `.github/workflows/porting-record.yml`, empty
`patches/xnu/series`.
