#!/bin/sh
# Build the vendor_boot image that carries the UniXNU payload.
#
#   scripts/make-vendor-boot.sh              # writes out/vendor_boot.img
#
# This ABL hands the firmware the vendor_boot ramdisk as /chosen/initrd and
# never the boot image's own ramdisk, so the payload has to live here. The
# stock image is header v3 (a 2238-byte ramdisk, a 1613832-byte device tree and
# the vendor command line); `unixnu vendor_boot` only rebuilds v4, which this
# loader refuses, so the stock header, command line and device tree are reused
# and only the ramdisk is replaced.
#
# The result is padded to the partition size and given an AVB hash footer; the
# slot does not start without one.
#
# Inputs
#   STOCK  stock vendor_boot image (default ../.cache/ota/vendor_boot.img)
#   PAYLOAD   payload image (default ../UniXNU/out/*/*/*/payload/payload.img)
#   CMDLINE  vendor command line override (default: the stock one)
#   OUT      output file (default ../UniXNU/out/vendor_boot.img)
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
device=$(CDPATH= cd -- "$here/.." && pwd)
root=$(CDPATH= cd -- "$device/.." && pwd)

stock=${STOCK:-$device/.cache/ota/vendor_boot.img}
avbtool=${AVBTOOL:-$device/.cache/ota/avbtool.py}
mkbootimg=$root/uefi-min/Resources/Scripts/mkbootimg.py

payload=""
for candidate in "$root"/UniXNU/out/*/*/*/payload/payload.img; do
    [ -f "$candidate" ] && payload=$candidate
done
payload=${PAYLOAD:-$payload}
out=${OUT:-$root/UniXNU/out/vendor_boot.img}

[ -f "$stock" ] || { echo "make-vendor-boot: no stock image at $stock" >&2; exit 1; }
[ -n "$payload" ] && [ -f "$payload" ] || { echo "make-vendor-boot: no payload image" >&2; exit 1; }
[ -f "$avbtool" ] || { echo "make-vendor-boot: no avbtool.py at $avbtool" >&2; exit 1; }

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# Header v3: page 4096, ramdisk at 0x1000000, tags at 0x100, dtb at 0x1f00000.
python3 - "$stock" "$work" <<'PY'
import pathlib, struct, sys
stock, work = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
data = stock.read_bytes()
if data[:8] != b'VNDRBOOT':
    raise SystemExit('make-vendor-boot: not a vendor_boot image')
version, page = struct.unpack_from('<2I', data, 8)
if version != 3:
    raise SystemExit(f'make-vendor-boot: header v{version}, this script handles v3')
cmdline = data[28:28 + 2048].split(b'\0')[0].decode()
dtb_size = struct.unpack_from('<I', data, 2096 + 4)[0]
ramdisk_size = struct.unpack_from('<I', data, 24)[0]
dtb_offset = page + ((ramdisk_size + page - 1) // page) * page
(work / 'cmdline').write_text(cmdline)
(work / 'dtb').write_bytes(data[dtb_offset:dtb_offset + dtb_size])
print(f'make-vendor-boot: stock v3, page {page}, ramdisk {ramdisk_size}, dtb {dtb_size} at {dtb_offset:#x}')
PY

python3 "$mkbootimg" \
    --vendor_boot "$work/vendor_boot.img" \
    --vendor_ramdisk "$payload" \
    --dtb "$work/dtb" \
    --header_version 3 --pagesize 4096 \
    --base 0 --kernel_offset 0x8000 --ramdisk_offset 0x1000000 \
    --tags_offset 0x100 --dtb_offset 0x1f00000 \
    --vendor_cmdline "${CMDLINE:-$(cat "$work/cmdline")}"

python3 "$avbtool" add_hash_footer \
    --image "$work/vendor_boot.img" \
    --partition_size 0x6000000 \
    --partition_name vendor_boot \
    --algorithm NONE \
    --salt 00000000000000000000000000000000

mkdir -p "$(dirname "$out")"
cp "$work/vendor_boot.img" "$out"
size=$(stat -c %s "$out")
[ "$size" -le $((0x6000000)) ] || { echo "make-vendor-boot: $size bytes exceed the partition" >&2; exit 1; }
echo "make-vendor-boot: $out ($size bytes)"
sha256sum "$out"
