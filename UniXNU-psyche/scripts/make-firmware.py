#!/usr/bin/env python3
"""Build the psyche UEFI firmware volume from a uefi-sheng checkout.

    scripts/make-firmware.py            # regenerate psychePkg, build, print the FD hash

The tree in ../uefi-psyche is a checkout of https://github.com/UniXNU/uefi-sheng
with its submodules. psychePkg is derived from aliothPkg, the SM8250-AC
reference package: the two boards share one memory map and configuration map
(see ../psyche-hardware-inventory.md and the porting record), so only names,
the platform GUID and the UniXNU modules differ.

The platform GUID is fixed, but EDK2 stamps the build time into every PE
header, so a rebuild that relinks changes the volume's sha256. Compare runs by
module list and size (108 files, identical GUIDs and sizes) rather than by
hash.

Board-specific decisions encoded here, each learned on the device:

* LimitsDxe is left out. It walks NPU clock limits and hangs before the boot
  menu without its limits configuration.
* UniXNURamDiskDxe is left out while there is no payload. It faults with a
  second-level translation abort at start when no initrd exists; the script
  includes it automatically once out/*/*/payload/payload.img exists.
* The ACPI table package stays out. The Silicium-ACPI submodule does not carry
  a psyche package, and the firmware menu does not need the tables.
* mu_nasm is disabled. It is an x86 assembler fetched through NuGet, which
  needs Mono, and an AARCH64 CLANGPDB build does not use it.

Environment overrides: UEFI_DIR, UNIXNU_DIR.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

GUID = "17FB5F78-6E0A-4AF2-8C88-FA0837633C78"

# Embedded in this order into the firmware volume.
MODULES = [
    "UniXNUPkg/Application/UniXNU/UniXNU.inf",
    "UniXNUPkg/Driver/UniXNUDxe/UniXNUDxe.inf",
    "DarwinBootPkg/Driver/DarwinBoot.inf",
]

CONFIG = """\
#
# Device Status
#
[status]
model_count = 1

#
# Boot Shim Configs
#
[boot_shim]
requires_kernel_header = true

#
# UEFI FD Configs
#
# Same window as the XBL configuration extracted from xbl_a.img: the FD is
# loaded at 0x9FC00000 and must fit 3 MiB.
#
[uefi_fd]
base = 0x9FC00000
size = 0x00300000

#
# Android Boot Image Kernel Configs
#
# The psyche ABL only executes header v3 with an uncompressed kernel; a v0 gzip
# image is accepted with "Booting OKAY" and then silently dropped.
#
[boot_image_kernel]
kernel_compression = "none"
append_dtb         = true

#
# Android Boot Image Configs
#
[boot_image]
header_version = 3
"""


def fail(message):
    sys.exit(f"make-firmware: {message}")


def edit(path, transform):
    text = path.read_text()
    updated = transform(text)
    path.write_text(updated)


def payload_image(root):
    """The payload ramdisk, if one has been built; drives UniXNURamDiskDxe."""
    if os.environ.get("PAYLOAD") == "0":
        return None
    matches = sorted(root.glob("UniXNU/out/*/*/*/payload/payload.img"))
    return matches[-1] if matches else None


BOARD_MAP = Path(__file__).resolve().parent.parent / "firmware/MemoryMapLib.c"


def make_package(uefi, unixnu, payload):
    board_map = BOARD_MAP
    if not board_map.is_file():
        fail(f"{board_map} missing: the board memory map is a tracked file")
    source = uefi / "Platforms/Xiaomi/aliothPkg"
    target = uefi / "Platforms/Xiaomi/psychePkg"
    if not source.is_dir():
        fail(f"{source} missing: UEFI_DIR must be a uefi-sheng checkout")
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    for old, new in (("alioth.dsc", "psyche.dsc"),
                     ("alioth.fdf", "psyche.fdf"),
                     ("alioth.dec", "psyche.dec")):
        (target / old).rename(target / new)

    def rename(text):
        text = text.replace("aliothPkg", "psychePkg")
        text = re.sub(r"PLATFORM_NAME(\s*)=(\s*)alioth\b", r"PLATFORM_NAME\1=\2psyche", text)
        text = text.replace('"alioth"', '"psyche"')
        text = text.replace("'alioth'", "'psyche'")
        text = text.replace("psychePkg/alioth.dsc", "psychePkg/psyche.dsc")
        text = text.replace("psychePkg/alioth.fdf", "psychePkg/psyche.fdf")
        return text

    for name in ("psyche.dsc", "psyche.fdf", "psyche.dec"):
        edit(target / name, rename)
    for name in ("DeviceBuild.py",):
        edit(target / name, rename)
    for name in ("APRIORI.inc", "DXE.inc", "RAW.inc"):
        # Binaries/alioth/... stays: those are the prebuilt SM8250-AC drivers.
        edit(target / "Include" / name, rename)

    # Board memory map. aliothPkg ships the K40 map, whose gaps leave the
    # ABL-provided device tree (x0, e.g. 0xA5DFD000) unmapped and fault on the
    # first read. This file is generated from uefiplatLA.cfg extracted from this
    # board's xbl_a.img; TZApps is trimmed to 0x03C00000 because the vendor
    # table overlaps PIL Reserved by 2 MiB.
    shutil.copyfile(board_map, target / "Library/MemoryMapLib/MemoryMapLib.c")

    # The payload ramdisk must be published before the disk stack binds and
    # before UniXNU scans for a configuration volume.
    apriori = target / "Include/APRIORI.inc"

    def add_ramdisk_first(text):
        marker = "MdeModulePkg/Universal/Disk/DiskIoDxe/DiskIoDxe.inf"
        for line in text.splitlines():
            if marker in line:
                return text.replace(
                    line,
                    "  # Publish the payload ramdisk before DiskIo/Fat bind and before the app scans\n"
                    "  INF UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.inf\n" + line, 1)
        fail("APRIORI.inc has no DiskIoDxe entry to anchor the ramdisk module")
    edit(apriori, add_ramdisk_first)

    def platform(text):
        return re.sub(r"PLATFORM_GUID(\s*)=(\s*)[0-9A-Fa-f-]{36}",
                      lambda m: f"PLATFORM_GUID{m.group(1)}={m.group(2)}{GUID}", text)

    edit(target / "psyche.dsc", platform)

    def drop_acpi(text):
        return text.replace(
            "  alioth/AcpiTables.inf\n",
            "  # alioth/AcpiTables.inf - the Silicium-ACPI submodule has no psyche package\n",
        )

    edit(target / "psyche.dsc", drop_acpi)

    def dsc_modules(text):
        text = text.replace(
            "  INF RuleOverride = ACPITABLE alioth/AcpiTables.inf\n",
            "  # INF RuleOverride = ACPITABLE alioth/AcpiTables.inf\n",
        )
        if "UniXNUPkg/Application" not in text:
            block = "".join(f"  INF {module}\n" for module in MODULES)
            if payload:
                block += "  INF UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.inf\n"
            else:
                block += ("  # UniXNURamDiskDxe faults on a translation abort without an initrd payload\n")
                block += "  # INF UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.inf\n"
            text = text.replace("  !include Include/DXE.inc\n",
                                "  !include Include/DXE.inc\n\n" + block)
        return text

    edit(target / "psyche.fdf", dsc_modules)

    def dsc_components(text):
        if "UniXNULib" not in text:
            text = text.replace(
                "[Components]",
                "  UniXNULib|UniXNUPkg/Library/UniXNULib/UniXNULib.inf\n\n[Components]",
            )
        if "UniXNUPkg/Application" not in text:
            block = "\n  #\n  # UniXNU boot manager, its DXE driver and DarwinBoot\n  #\n"
            block += "".join(f"  {module}\n" for module in MODULES)
            if payload:
                block += "  UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.inf\n"
            else:
                block += "  # UniXNURamDiskDxe stays out until an initrd payload exists\n"
                block += "  # UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.inf\n"
            text = text.rstrip("\n") + "\n" + block
        return text

    edit(target / "psyche.dsc", dsc_components)

    def dxe(text):
        return text.replace(
            "  INF Binaries/alioth/QcomPkg/Drivers/LimitsDxe/LimitsDxe.inf\n",
            "  # LimitsDxe hangs on NPU clock limits without its configuration\n"
            "  # INF Binaries/alioth/QcomPkg/Drivers/LimitsDxe/LimitsDxe.inf\n",
        )

    edit(target / "Include/DXE.inc", dxe)

    def paths(text):
        if '"UniXNU"' in text:
            return text
        return text.replace('        "Silicon/Silicium",\n',
                            '        "Silicon/Silicium",\n        "UniXNU",\n')

    edit(target / "DeviceBuild.py", paths)

    # UniXNU and DarwinBoot sources, copied so the build is self-contained.
    host = uefi / "UniXNU"
    if host.exists():
        shutil.rmtree(host)
    host.mkdir()
    shutil.copytree(unixnu / "package/UniXNUPkg", host / "UniXNUPkg")
    shutil.copytree(unixnu / "drivers/DarwinBoot/DarwinBootPkg", host / "DarwinBootPkg")
    print(f"make-firmware: psychePkg rebuilt from aliothPkg in {target}")


def main():
    device = Path(__file__).resolve().parent.parent
    root = device.parent
    uefi = Path(os.environ.get("UEFI_DIR", root / "uefi-psyche")).resolve()
    unixnu = Path(os.environ.get("UNIXNU_DIR", root / "UniXNU")).resolve()
    if not uefi.is_dir():
        fail(f"{uefi} missing: clone https://github.com/UniXNU/uefi-sheng with submodules")

    payload = payload_image(root)
    make_package(uefi, unixnu, payload)
    print("make-firmware: payload " + ("included as a ramdisk module" if payload else "absent; UniXNURamDiskDxe stays out"))

    config = uefi / "Resources/Configs/psyche.toml"
    config.write_text(CONFIG)
    nasm = uefi / "Mu_Basecore/BaseTools/Bin/nasm_ext_dep.yaml"
    if nasm.is_file():
        nasm.rename(nasm.with_suffix(".yaml.disabled"))

    # Build through the official driver: it reads board.toml [firmware], builds
    # BaseTools and calls edk2 with the board's package list.
    result = subprocess.run([str(unixnu / "unixnu"), "build", "firmware",
                             "-D", str(device), "--uefi", str(uefi)], cwd=unixnu)
    if result.returncode != 0:
        fail("./unixnu build firmware failed")

    fd = uefi / "Build/psychePkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd"
    if not fd.is_file():
        fail(f"{fd} missing after the build")
    size = fd.stat().st_size
    if size > 0x300000:
        fail(f"firmware volume is {size:#x} bytes, over the 0x300000 window")
    import hashlib
    digest = hashlib.sha256(fd.read_bytes()).hexdigest()
    print(f"make-firmware: {fd}")
    print(f"make-firmware: {size} bytes, sha256 {digest}")
    print("make-firmware: pack it with scripts/bootimg.sh")


if __name__ == "__main__":
    main()
