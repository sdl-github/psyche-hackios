# Xiaomi 12X (`psyche`) hardware inventory

Working notes for the UniXNU port. `UniXNU-psyche/porting.toml` is the
authoritative record; this file is the readable inventory that `AGENTS.md`
asks for and that the READMEs reference as `../psyche-hardware-inventory.md`.

Provenance: live merged device tree read as root under OrangeFox
(`/sys/firmware/fdt`, 929782 bytes), `/proc/cmdline`, `/proc/meminfo`,
`/sys/firmware/fdt` overlay dumps, and the XBL configuration embedded in
`xbl_a.img`. Firmware dumps live in `.cache/firmware/dumps/` (gitignored,
hashes in `proprietary-files.txt`).

## Identity

| Item | Value |
| --- | --- |
| Marketing name | Xiaomi 12X |
| Codename | `psyche` |
| SoC | Qualcomm SM8250 (Kona) |
| GPU | Adreno 650v3 |
| `qcom,msm-id` | `0x164 0x20001` |
| hw-revision | `20001` |
| Build model string | Qualcomm Technologies, Inc. xiaomi psyche |
| OS profile targeted | `ipados-17.7.11-21H461` (XNU 10063.141.1, Darwin 23.6.0) |
| ADT chip id | `0x8011` (j120ap) |

## Memory

Two physical banks, 7.93 GiB total (`MemTotal` 7790912 kB):

| Bank | Start | Size |
| --- | --- | --- |
| low | `0x80000000` | `0x3bb00000` (954 MiB) |
| high | `0xc0000000` | `0x1c0000000` (7 GiB) |

The `0xbbb00000`–`0xc0000000` gap is not RAM. The board DTS hands the ADT one
contiguous span, `0x80000000 + 0x2_00000000`, with the gap reserved. The size
must occupy **two cells**; a single cell truncates 8 GiB to zero.

Reservations carried in `dts/psyche.dtsi`:

| Region | Address | Size | Source |
| --- | --- | --- | --- |
| cmd-db | `0x80860000` | `0x20000` | live DT |
| XBL log | `0x80880000` | `0x14000` | live DT |
| SMEM | `0x80900000` | `0x200000` | live DT |
| removed | `0x80b00000` | `0x5300000` | live DT |
| WLAN FW (PIL) | `0x86700000` | `0x100000` | live DT |
| DRAM hole | `0xbbb00000` | `0x4500000` | live DT |
| UEFI FD window | `0x9fc00000` | `0x300000` | `uefiplatLA.cfg` |
| cont_splash_region | `0x9c000000` | — | ABL mapping (framebuffer source) |
| HYP unusable | `0x80000000` | `0x600000` | `uefiplatLA.cfg` |

## CPU / interrupts

| Item | Value |
| --- | --- |
| Cores | 8 × `qcom,kryo485`, MPIDR `0x0`–`0x700` |
| Clusters | 4 × 1.8048 GHz, 3 × 2.4192 GHz, 1 × 3.1872 GHz |
| GIC | GICv3 at `0x17a00000` (distributor) + `0x17a60000` (redistributors, 1 MiB) |
| Timer | `arm,armv7-timer-mem` at `0x17c20000`, 19.2 MHz timebase |
| PSI | `arm,psci-1.0`, `smc` conduit |

CPU, GIC and timer nodes match mainline `389a0144` exactly; see
`UniXNU-sm8250-common/docs/mainline-review.md`.

## Storage

| Item | Value |
| --- | --- |
| UFS host | `ufshc@1d84000`, `qcom,sm8250-ufshc`, `ufs_mem` `0x3000` |
| Inline crypto | `ufs_ice` at `0x1d90000`, `0x8000` |
| PHY | `ufsphy@1d87000`, `qcom,ufs-phy-qmp-v4`, `0xe00` |
| Interrupt | GIC SPI 265, level high |
| SMMU | **none** — the node has no `iommus` property |
| Card controller | `ufshc_card@1da4000`, status disabled |

Partitions seen over fastboot: `boot_a`/`boot_b` 192 MiB each (`0xc000000`),
`vendor_boot` 96 MiB, `dtbo` 32 MiB, `vbmeta` 128 KiB (`0x20000`), A/B with two
slots.

## Display

| Item | Value |
| --- | --- |
| Panel | `qcom,mdss_dsi_l3a_mp_42_02_0a_dsc_cmd` (`mi,panel-id` `0x4c3341` / `0x420200`) |
| Resolution | 1080 × 2400 |
| Mode | DSI command mode, DSC 10 bpc / 8 bpp, slice 1080×12, 2 slices per packet, DSC 1.1 |
| Timing @60 Hz | hfp 260, hbp 260, hpw 125, vbp 260, vfp 260, vpw 121 |
| Other timings | 90 Hz and 120 Hz exist in the same overlay node |
| DSI clock | 1.1 GHz; PHY timings `00 24 0a 0a 1a 25 09 0a 0a 09 02 04 1e 0f` |
| Backlight | `bl_ctrl_dcs` (DCS brightness), no PMIC/WLED GPIO |
| ESD | enabled, error IRQ on TLMM GPIO 51 |

The display controller (`qcom,mdss_mdp@ae00000`) is not modelled. The firmware
gets a GOP from `SimpleFbDxe` over `cont_splash_region`; UEFI output has been
confirmed on the panel.

## Input

| Item | Value |
| --- | --- |
| Controller | Synaptics ST-series (`st,spi`, firmware `st_fts_l3a.ftb`) |
| Bus | GENI QUPv3 SPI, `spi@990000` (SE 5), 8 MHz |
| Interrupt | GIC SPI 605 |
| GPIOs | irq `tlmm 39` (flag `0x2008`), reset `tlmm 33` |
| Resolution | `fts,x-max` 10800, `fts,y-max` 24000 (10× units → 1080 × 2400) |
| FOD region | lx 4330, ly 20560, size 2140 × 2140 |

Fragment 87 of the stock DTBO carries a `synaptics,dsx-i2c` variant for other
panels and must not be used for this board.

## GPU

| Item | Value |
| --- | --- |
| GPU | Adreno 650v3, `kgsl-3d0@3d00000`, GIC SPI 300 |
| Register windows | `kgsl_3d0_reg_memory`, `cx_dbgc`, `rscc`, `isense_cntl`, `qdss_gfx` |
| GMU | `gmu@3d6a000`, GIC SPI 304/305, PDC regions `0xb290000` and `0xb490000` |
| `gfx3d_user` | stream id `0x0`, mask `0x401` |
| `gfx3d_secure` | stream id `0x2`, mask `0x400` |
| `gmu_user` / `gmu_kernel` | context banks `0x4` / `0x5`, mask `0x400` |
| Firmware | `a650_gmu.bin`, `a650_sqe.fw`, `a650_zap.*` (hashes in `proprietary-files.txt`) |

Adreno 740 / AdrenoMetal components do not apply to this SoC.

## Network, audio, power (not yet collected)

- Wi-Fi is QCA6390. IPA SMMU streams are known (`wlan 0x5c1`, `ap 0x5c0`,
  `uc 0x5c2`, `11ad 0x5c3`) but there is no WLAN node, firmware file list or
  interrupt wiring in hand.
- Audio: only the audio ION SMMU stream `0x1801` was recovered; no codec,
  machine driver or route evidence.
- Power: no regulator, charger or battery unit inventory. Boot state observed:
  bootloader unlocked, verified boot orange.

## Firmware and boot

| Item | Value |
| --- | --- |
| UEFI FD | base `0x9fc00000`, size `0x300000` (from `uefiplatLA.cfg` in `xbl_a.img`) |
| FD contents today | SiliciumPkg + `UFPLoader`; crypto `SimpleFbDxe`, `RamManagerDxe`, `SmBiosTableDxe`; **no** UFS/SCSI/NVMe/SDCC driver, no UniXNU |
| Boot format | header **v3**, uncompressed kernel, `os_version` `0x16000165` (Android 11.0.0, patch 2022-05) |
| `fastboot boot` | **stub** on this ABL: accepted (`Booting OKAY`), never executed |
| Working path | `fastboot flash boot_b` + `fastboot --set-active=b` |

The boot-format and `fastboot boot` rules were established on the device
(2026-11-23) and are recorded in `UniXNU-psyche/porting.toml`.

## Still unknown

- GMU firmware loading and the Adreno 6xx frontend ABI.
- QCA6390 node, firmware files and interrupt wiring.
- Codec, regulator and battery inventory.
- UFS gear and LUN layout; ICE keyslots (UEFI does not provision them).
- `UniqueChipID` for the ADT (kept out of the repository; passed per unit).
