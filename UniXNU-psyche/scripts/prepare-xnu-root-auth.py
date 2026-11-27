#!/usr/bin/env python3
"""Let this board mount the SHNGROOT root without a sealed-root signature.

bsd_init.c rejects a root whose FSIOC_KERNEL_ROOTAUTH ioctl fails:

    if (require_rootauth) {
        int autherr = VNOP_IOCTL(rootvnode, FSIOC_KERNEL_ROOTAUTH, ...);
        int owner_authorized = 0;
        ...
        if (autherr && !owner_authorized) {
            panic("rootvp not authenticated after mounting");
        }
    }

The owner_authorized path only becomes non-zero when XNU_OWNER_ROOT_AUDIT and
XNU_OWNER_ROOT_TRUST are both on and the mounted device carries a verified-root
policy. This board publishes an unverified SHNGROOT window (native-ufs-root=1
with native-ufs-allow-unverified=1), so that check can never pass.

Short-circuit only the panic: the root is mounted read-only and readable, and
the sealed-root signature tree is what is missing. The failure stays visible in
the kernel log.

The XNU sources only exist under <tree>/.cache/xnu-work after a kernel build has
unpacked them, so run this against the assembled tree root:

    scripts/prepare-xnu-root-auth.py <output>/tree

Like the piano board's script, it is idempotent.

SPDX-License-Identifier: BSD-2-Clause-Patent
"""
import argparse
import pathlib
import sys

PANIC = 'panic("rootvp not authenticated after mounting");'
PATCHED_MARK = 'ps: continuing, autherr='
PATCHED = '''/* psyche bring-up: the SHNGROOT window is read-only and
				 * mounted, but this image has no sealed-root signature and
				 * XNU_OWNER_ROOT_AUDIT/TRUST are off. Keep the failure
				 * visible and continue, matching piano's unverified path. */
				printf("rootvp not authenticated after mounting "
				    "(ps: continuing, autherr=%d)\\n", autherr);'''


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", help="build tree root holding .cache/xnu-work")
    args = parser.parse_args()

    patched = 0
    seen = 0
    for path in pathlib.Path(args.root).rglob("bsd_init.c"):
        if "xnu" not in str(path):
            continue
        text = path.read_text()
        seen += 1
        if PATCHED_MARK in text:
            continue
        if PANIC not in text:
            continue
        path.write_text(text.replace(PANIC, PATCHED, 1))
        patched += 1
        print(f"  {path}: root authentication no longer fatal")

    if not seen:
        print("  !! no bsd_init.c found under the tree root", file=sys.stderr)
        return 1
    if not patched:
        print("  root-auth patch already applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
