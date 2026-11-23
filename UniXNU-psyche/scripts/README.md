# Board scripts

## `bootimg.sh`

Compiles `dts/psyche.dtsi` and packs the Stage-1 boot image.

```sh
scripts/bootimg.sh
```

- `dtc` builds the DTB into `<output>/tree/build/psyche/psyche.dtb`, the path
  `board.toml [bootimg] dtb` points at, so `unixnu bootimg` needs no `--dtb`.
- Any `dtc` warning fails the run. The script also asserts that the memory node
  keeps its two-cell size and that eight CPUs are present.
- Prints the DTB and image hashes plus the flash commands.

The image is header v3 with an uncompressed kernel: this board's ABL silently
drops the v0/gzip form. `fastboot boot` is a stub here, so flash a slot.

## `make-firmware.py`

Rebuilds the 3 MiB firmware volume from `../uefi-psyche`.

```sh
scripts/make-firmware.py          # UEFI_DIR and UNIXNU_DIR override the paths
```

`../uefi-psyche` is a checkout of https://github.com/UniXNU/uefi-sheng with its
submodules. The script regenerates `Platforms/Xiaomi/psychePkg` from
`aliothPkg` (the SM8250-AC reference package, which shares this board's memory
and configuration maps), copies `UniXNUPkg` and `DarwinBootPkg` from
`../UniXNU`, writes `Resources/Configs/psyche.toml`, and builds with
`build_uefi.py`.

Board decisions encoded in the script:

| Decision | Reason |
| --- | --- |
| `LimitsDxe` left out | hangs on NPU clock limits without its configuration |
| `UniXNURamDiskDxe` left out | second-level translation abort at start with no initrd |
| ACPI table package left out | the Silicium-ACPI submodule has no psyche package |
| `mu_nasm` disabled | x86 assembler fetched through NuGet; needs Mono, unused on AARCH64 |

An unchanged build tree gives an identical volume, but a rebuild that relinks
produces a different sha256: EDK2 stamps the build time into the PE headers.
Compare runs by module list and size, not by hash. The build goes through
`./unixnu build firmware`, which reads `board.toml [firmware]`.
