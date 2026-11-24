#!/bin/sh
# Build the board DTB and the Stage-1 boot image for psyche.
#
#   scripts/bootimg.sh            # dtc -> unixnu bootimg, prints the hashes
#
# The ABL on this board only boots header v3 with an uncompressed kernel; those
# parameters live in Resources/Configs/psyche.toml inside uefi-min. The DTB goes
# to <output>/tree/build/psyche/psyche.dtb, which is what board.toml
# [bootimg] dtb points at, so `unixnu bootimg` needs no --dtb.
#
# Overrides: UNIXNU_DIR, UEFI_DIR, FD, SOC_DTS, DTB.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
device=$(CDPATH= cd -- "$here/.." && pwd)
root=$(CDPATH= cd -- "$device/.." && pwd)

unixnu=${UNIXNU_DIR:-$root/UniXNU}
uefi=${UEFI_DIR:-$root/uefi-min}
built_fd=$root/uefi-psyche/Build/psychePkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
# Prefer the volume scripts/make-firmware.py just built; fall back to the
# prebuilt one shipped in the workspace.
if [ -f "$built_fd" ]; then
    fd=${FD:-$built_fd}
else
    fd=${FD:-$root/fd/SILICIUM_UEFI.fd}
fi
soc_dts=${SOC_DTS:-$root/UniXNU-sm8250-common/dts}
source_dts=$device/dts/psyche.dtsi

for path in "$unixnu" "$uefi" "$fd" "$soc_dts" "$source_dts"; do
    [ -e "$path" ] || { echo "bootimg: missing $path" >&2; exit 1; }
done

out=$(cd "$unixnu" && ./unixnu status --json -D "$device" 2>/dev/null |
      python3 -c 'import json, sys; print(json.load(sys.stdin)["output"])')

dtb=${DTB:-$out/tree/build/psyche/psyche.dtb}
mkdir -p "$(dirname "$dtb")"

# dtc prints warnings on stderr and still exits 0, so treat any output as a failure.
if warnings=$(dtc -I dts -O dtb -i "$soc_dts" -o "$dtb" "$source_dts" 2>&1 >/dev/null); then
    [ -z "$warnings" ] || { echo "bootimg: dtc warned:" >&2; echo "$warnings" >&2; exit 1; }
else
    echo "bootimg: dtc failed" >&2
    exit 1
fi

# The 8 GiB span needs two size cells; a single cell compiles to 0 bytes.
reg=$(dtc -I dtb -O dts "$dtb" | tr -d '\t' | grep -A2 'memory@80000000' | grep 'reg =' || true)
case "$reg" in
    *"0x02 0x00"*) ;;
    *) echo "bootimg: unexpected memory reg: $reg" >&2; exit 1 ;;
esac
cpus=$(dtc -I dtb -O dts "$dtb" | grep -cE '^\s+cpu@[0-9a-f]+ \{' || true)
[ "$cpus" -eq 8 ] || { echo "bootimg: expected 8 cpus, found $cpus" >&2; exit 1; }

# A header v3 image places the ramdisk at 0x81000000 from the DRAM base. The
# firmware finds the payload through /chosen, and BootShim hands this DTB over
# in x0; without it the ramdisk driver has nothing to publish.
payload=""
for candidate in "$root"/UniXNU/out/*/*/*/payload/payload.img; do
    [ -f "$candidate" ] && payload=$candidate
done
if [ -n "$payload" ]; then
    initrd_bytes=$(stat -c %s "$payload")
    initrd_end=$(printf '0x%x' $((0x81000000 + initrd_bytes)))
    fdtput -c "$dtb" /chosen
    fdtput -t i "$dtb" /chosen linux,initrd-start 0x81000000
    fdtput -t i "$dtb" /chosen linux,initrd-end "$initrd_end"
    echo "bootimg: /chosen initrd 0x81000000-$initrd_end ($((initrd_bytes >> 20)) MiB)"
fi

# A built payload rides in the ramdisk; without one the image boots firmware only.
if [ -n "$payload" ]; then
    echo "bootimg: ramdisk $payload"
    ramdisk_arg="--ramdisk $payload"
else
    ramdisk_arg="--ramdisk none"
fi

cd "$unixnu"
# shellcheck disable=SC2086
./unixnu bootimg -D "$device" --uefi "$uefi" --fd "$fd" $ramdisk_arg "$@"

image=$out/boot/boot.img
echo
echo "dtb   $dtb"
echo "image $image"
sha256sum "$dtb" "$image"
cat <<EOF

Flash it (the ABL here ignores fastboot boot; only a slot write executes):

    fastboot flash boot_b $image
    fastboot --set-active=b
    fastboot reboot

Back to the A slot: fastboot --set-active=a
EOF
