# UniXNU-sm8250-common

Shared support for Qualcomm SM8250 / SM8250-AC (Kona).

## Scope

CPU topology, shared controller resources, DTSI, platform operations and ordered
XNU patches. Board wiring, peripherals, firmware and partitions belong in
`UniXNU-<device>`.

## Current state

Source pinned to torvalds/linux commit
`389a0144c511316cf21d5dc2aa30028de87f9d00`. `dts/sm8250.dtsi` now carries the
reviewed CPU, GIC and timer nodes plus device-observed UFS (memory + ICE + PHY),
TLMM, GPU/GMU, `kgsl-smmu` context banks and `apps-smmu@15000000`. The device
values came from the live merged device tree of a Xiaomi 12X.

The mainline cross-check is done: `docs/mainline-review.md` compares every node
against the pinned revision. CPU, GIC and timer are exact. Four shapes are
vendor-only and kept deliberately (single-window TLMM, the UFS ICE range, the
GPU/GMU register split, and the `qcom,qsmmu-v500` SMMU), and `ufsphy` keeps the
device's `0xe00` window instead of mainline's `0x1000`.

No kernel flags are verified and no XNU patches exist. The firmware image built
from this device repository boots on the device; no XNU kernel has been booted.
Observations: `../psyche-hardware-inventory.md`.

## Inputs still required

- Board DTS/DTBO, RAM size and reservations for Xiaomi 12X (`psyche`).
- Remaining SMMU stream IDs, GENI SPI wiring per SE, clocks, resets and power
  domains. GPU and UFS are resolved (UFS has no SMMU attachment).
- Panel, touch, Wi-Fi (QCA6390) and modem integration in the device repository.
- A Mu-Silicium UEFI port that provides framebuffer, input, block I/O and
  filesystem access.
- Target IPSW, kernelcache, trust cache, Data seed and platform seed.

## Build

Do not build until the device repository and its OS inputs exist. Then, from the
UniXNU checkout:

```sh
./unixnu defconfig psyche_defconfig -D ../UniXNU-psyche
./unixnu fetch
./unixnu status --json
```

## Verified devices

None yet. Target: Xiaomi 12X (`psyche`), SM8250, Adreno650v3.
