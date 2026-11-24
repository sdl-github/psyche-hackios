#!/bin/sh
# Build the psyche kernel with the board's build defines.
#
# XNU_DT_PANIC_REGION=1 keeps check_for_panic_log() on the device-tree path.
# The arm64 baseline builds against the BCM2837 headers, which define
# PLATFORM_PANIC_LOG_PADDR 0x3c0fc000 (a Raspberry Pi peripheral address). On
# psyche that address is outside DRAM, and mapping it in ml_io_map_wcomb hangs
# the kernel before the platform expert runs. The DT path returns early because
# the board tree has no pram node.
#
#   scripts/make-kernel.sh            # passes its arguments to unixnu build kernel
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
device=$(CDPATH= cd -- "$here/.." && pwd)
root=$(CDPATH= cd -- "$device/.." && pwd)
cd "$root/UniXNU"
XNU_DT_PANIC_REGION=1 ./unixnu build kernel -D "$device" --skip-prelink -j "${JOBS:-12}" "$@"
