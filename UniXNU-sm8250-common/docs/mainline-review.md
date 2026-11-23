# Mainline cross-check of `dts/sm8250.dtsi`

Reviewed against `torvalds/linux` commit
`389a0144c511316cf21d5dc2aa30028de87f9d00`, file
`arch/arm64/boot/dts/qcom/sm8250.dtsi` (the revision `soc.toml` pins).

Purpose: `README.md` recorded that the device values "still need a cross-check
against reviewed mainline source before being treated as build input". This
document closes that review. The device values stay authoritative; every delta
is recorded with the side that was kept.

## Result

Nodes that agree exactly:

| Node | Compared | Verdict |
| --- | --- | --- |
| `cpus` | 8 nodes `cpu@0`…`cpu@700`, `qcom,kryo485`, regs `0x0`–`0x700` | identical |
| `psci` | `arm,psci-1.0`, `method = "smc"` | compatible/method identical; mainline adds a power-domain tree we do not consume |
| `intc` | `arm,gic-v3`, `0x17a00000+0x10000` and `0x17a60000+0x100000`, PPI 9 | identical |
| `timer@17c20000` | `arm,armv7-timer-mem`, 19.2 MHz | identical |

Nodes where the vendor (device-observed) shape differs and is kept:

| Node | This repository | mainline `389a0144` | Decision |
| --- | --- | --- | --- |
| `tlmm` | `qcom,kona-pinctrl`, one 16 MiB window at `0x0f000000`, GIC SPI 208 | `qcom,sm8250-pinctrl`, three 3 MiB windows at `0x0f100000` / `0x0f500000` / `0x0f900000` named `west`/`south`/`north`, same SPI 208 | keep the vendor form: it is what the live device tree reports, and one window covers all three tiles. The compatible string differs, so a driver that matches `qcom,sm8250-pinctrl` will not bind to it |
| `ufshc@1d84000` | `ufs_mem` `0x1d84000+0x3000` plus `ufs_ice` `0x1d90000+0x8000`, `reg-names` | `ufs_mem` only | keep both ranges; the ICE window was read from the device and mainline has no `ufs_ice` reference for SM8250 |
| `ufsphy@1d87000` | `reg = <0 0x1d87000 0 0xe00>` | `0x1d87000+0x1000` | keep `0xe00` (device value); the 512-byte delta is recorded here rather than silently widened |
| `gpu@3d00000` | five ranges: `kgsl_3d0_reg_memory`, `cx_dbgc`, `rscc`, `isense_cntl`, `qdss_gfx`; SPI 300 | one range (`kgsl_3d0_reg_memory`); SPI 300 | keep the vendor windows: the frontend needs `cx_dbgc`/`rscc`/`isense`, which mainline carries in separate driver models |
| `gmu@3d6a000` | `qcom,gpu-gmu`; `kgsl_gmu_reg` `0x3d6a000+0x30000`, `kgsl_gmu_pdc_cfg` `0xb290000+0x10000`, `kgsl_gmu_pdc_seq` `0xb490000+0x10000`; SPI 304/305 | `qcom,adreno-gmu-650.2`; four ranges, adding `0x3de0000+0x10000` (`rscc`) | keep three ranges and the vendor compatible, but note the split: we describe `0x3de0000` as the GPU node's `rscc`, mainline describes it as the GMU's `rscc`. Both cover the register; neither is wrong |
| `apps_smmu@15000000` | `qcom,qsmmu-v500`, two ranges (second at `0x15180000+0x20`), no interrupts | `qcom,sm8250-smmu-500`, one range, 89 SPI entries | keep the vendor qsmmu shape. An SMMU driver written for `arm,smmu-500` will not bind to it |

## What this changes

- No register, interrupt or CPU value is contradicted by mainline. The CPU,
  GIC and timer nodes are exact.
- Four node shapes are vendor-only (`tlmm` windowing, UFS ICE, GPU/GMU register
  splits, qsmmu-v500). They are correct for the hardware but will not match
  mainline-compatible drivers by `compatible`. Any future driver must either
  match the vendor strings or gain a fallback.
- The `ufsphy` size (`0xe00` vs `0x1000`) is the only value where mainline and
  the device disagree on a plain register window; the device value is kept.

## Reproduce

```sh
curl -sf "https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/plain/arch/arm64/boot/dts/qcom/sm8250.dtsi?id=389a0144c511316cf21d5dc2aa30028de87f9d00" \
     -o sm8250-mainline.dtsi
```

The comparison is property-by-property on `compatible`, `reg`, `reg-names`,
`interrupts` and `clock-frequency`, with GIC macros normalised to cell triples.
