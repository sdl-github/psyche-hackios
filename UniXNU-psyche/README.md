# UniXNU-psyche

Board repository for Xiaomi 12X (`psyche`), SM8250 / Adreno650v3.

## State

Hardware evidence is collected, recorded and cross-checked: `porting.toml`
carries six `device-verified` areas, and `../UniXNU-sm8250-common/docs/mainline-review.md`
compares the shared device tree against the pinned mainline revision.

Stage 1 is verified on the device. `boot_b` holding the packed image (header v3,
uncompressed kernel, `os_version` `0x16000165`) leaves fastboot, runs SEC/PEI/DXE
and prints the Silicium banner on the panel.

Stage 2 is verified too: the firmware volume is built from public sources
(`scripts/make-firmware.py`) and carries `UniXNU`, `UniXNUDxe` and `DarwinBoot`,
and the UniXNU menu appears on the panel. The volume has no payload yet, so the
menu has nothing to boot.

`board.example` is `false`. The SoC feed still resolves from a local checkout,
so `unixnu status` reports the build as not reproducible.

## Verified inputs

- Hardware inventory: `../psyche-hardware-inventory.md`
- Dumped firmware: `.cache/firmware/dumps/` (gitignored; hashes in
  `proprietary-files.txt`)
- SoC scaffold: `../UniXNU-sm8250-common`, pinned in `soc.toml` to
  torvalds/linux commit `389a0144c511316cf21d5dc2aa30028de87f9d00`
- Firmware tree: `../uefi-psyche`, a checkout of
  https://github.com/UniXNU/uefi-sheng with submodules (gitignored)

## Boot image rules

This board's ABL only executes header **v3** with an **uncompressed** kernel and
an OS version copied from the stock image (`11.0.0` / `2022-05`,
`0x16000165`). `Resources/Configs/psyche.toml` in `uefi-min` carries those
values. `fastboot boot` is a stub on this ABL: it prints `Booting OKAY` and
never jumps, so only a slot write executes an image.

## Blockers

Build the payload (kernel, ADT, trust cache, ramdisk) and wire it to the menu;
fill UniqueChipID; select an IPSW and its kernel inputs. Still missing hardware
data: QCA6390 node/firmware, codec and regulator inventory. Publishing the
SM8250 common repository and pinning it in `feeds.toml` removes the local-source
warning. The firmware has no readable log channel yet: the panel is the only
output, and the QR exporter is not wired.

## Layout

`board.toml`, `feeds.toml`, `porting.toml`, `proprietary-files.txt`,
`configs/psyche_defconfig`, `dts/psyche.dtsi`, `scripts/bootimg.sh`
(DTB + boot image), `scripts/make-firmware.py` (firmware volume),
`.github/workflows/porting-record.yml`, empty `patches/xnu/series`.
