#!/bin/sh
# Build the psyche kernel with the board's build defines.
#
# XNU_DT_PANIC_REGION=1 keeps check_for_panic_log() on the device-tree path.
# The arm64 baseline builds against the BCM2837 headers, which define
# PLATFORM_PANIC_LOG_PADDR 0x3c0fc000 (a Raspberry Pi peripheral address); on
# psyche that address is outside DRAM and mapping it in ml_io_map_wcomb hangs
# the kernel before the platform expert runs.
#
# Two modes:
#   scripts/make-kernel.sh                  native only (--skip-prelink): enough to
#                                           reach IOKit, which then needs prelink
#   IPSW=/path/to.ipsw scripts/make-kernel.sh
#                                           prelink against the IPSW kernelcache,
#                                           which supplies the Apple kexts
#
# Extra arguments are passed to "unixnu build kernel".
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
device=$(CDPATH= cd -- "$here/.." && pwd)
root=$(CDPATH= cd -- "$device/.." && pwd)
cd "$root/UniXNU"

# SystemOS union for the unverified root: load_init_program mounts the
# SystemOS cryptex over / so launchd finds /usr/lib and the dyld cache. The
# mode checks require the owner root/trust path to be enabled; the driver's
# native_verified_block_* hooks keep it limited to the two UUIDs named in
# board.toml. Override any of these by exporting them first.
: "${XNU_OWNER_ROOT_AUDIT:=1}"
: "${XNU_OWNER_ROOT_TRUST:=1}"
: "${XNU_SOURCE_STORAGE:=1}"
: "${XNU_OWNER_CACHE_MOUNT:=1}"
: "${XNU_OWNER_CACHE_STARTUP:=1}"
: "${XNU_OWNER_UNION_SYSTEMOS:=1}"
: "${XNU_OWNER_CACHE_VOLUME_UUID:=8846FE78-2910-4297-AF97-D59BB6F8FC16}"
# Data is published as the third SHNGROOT/UFS window and mounted by the
# board's kern_exec hook. Keep the legacy owner-Data/RamBlock path disabled:
# XNU_NATIVE_RAM_BLOCK blocks the early UFS physically-contiguous allocation.
: "${XNU_OWNER_DATA_MOUNT:=0}"
: "${XNU_OWNER_BOOT_MANIFEST:=0}"
: "${XNU_NATIVE_RAM_BLOCK:=0}"
: "${XNU_OWNER_DATA_VOLUME_UUID:=FBADFD4B-359A-44C7-8D82-6D26A4ED1083}"
: "${XNU_RAM_BLOCK_STANDALONE:=0}"
export XNU_OWNER_ROOT_AUDIT XNU_OWNER_ROOT_TRUST XNU_SOURCE_STORAGE \
    XNU_OWNER_CACHE_MOUNT XNU_OWNER_CACHE_STARTUP XNU_OWNER_UNION_SYSTEMOS \
    XNU_OWNER_CACHE_VOLUME_UUID XNU_OWNER_DATA_MOUNT XNU_OWNER_BOOT_MANIFEST \
    XNU_NATIVE_RAM_BLOCK XNU_OWNER_DATA_VOLUME_UUID XNU_RAM_BLOCK_STANDALONE

if [ -n "${IPSW:-}" ]; then
    XNU_DT_PANIC_REGION=1 ./unixnu build kernel -D "$device" -j "${JOBS:-12}" --ipsw "$IPSW" "$@"
elif [ -n "${KERNELCACHE:-}" ]; then
    XNU_DT_PANIC_REGION=1 ./unixnu build kernel -D "$device" -j "${JOBS:-12}" --kernelcache "$KERNELCACHE" "$@"
else
    XNU_DT_PANIC_REGION=1 ./unixnu build kernel -D "$device" --skip-prelink -j "${JOBS:-12}" "$@"
fi
