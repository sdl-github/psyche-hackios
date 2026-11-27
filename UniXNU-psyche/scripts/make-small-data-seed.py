#!/usr/bin/env python3
"""Build a small first-install APFS Data seed for psyche (macOS only).

The upstream scripts/make-data-seed.py enforces --gib >= 3. In RAM the
NativeRamBlock driver hashes the seed at start; on this class of hardware a
512 MiB seed already resets at setconf, while 128 MiB works. The /private/var
skeleton from the IPSW OS volume is only a few hundred KiB, so a 128 MiB APFS
container is enough for bring-up.

This script runs on macOS (hdiutil), for example in .github/workflows/data-seed.yml.
It prints the new APFS volume UUID; pass that as data-uuid=<UUID> to the kernel.

usage:
  make-small-data-seed.py OS_MOUNT OUTPUT --mib 128 --build 21H461 [--skip-setup]

SPDX-License-Identifier: BSD-2-Clause-Patent
"""
import argparse
import hashlib
import json
import os
import plistlib
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

PAGE = 4096
ZERO = bytes(1024**2)
MAX_INPUT = 256 * 1024**2


def merge(mount, home, name, values):
    path = mount / home / 'Library/Preferences' / (name + '.plist')
    path.parent.mkdir(parents=True, exist_ok=True)
    content = plistlib.loads(path.read_bytes()) if path.is_file() else {}
    content.update(values)
    path.write_bytes(plistlib.dumps(content, fmt=plistlib.FMT_BINARY))
    path.chmod(0o644)


def pack(source, destination):
    """Lossless zero-page packing for the loader's DBRDISK1 RAM-disk format."""
    logical = source.stat().st_size
    if not 0 < logical <= MAX_INPUT or logical % PAGE:
        raise SystemExit('seed image must be page aligned and at most 256 MiB')
    extents = []
    total = 32
    with source.open('rb') as stream:
        for base in range(0, logical, len(ZERO)):
            stream.seek(base)
            chunk = stream.read(min(len(ZERO), logical - base))
            for at in range(0, len(chunk), PAGE):
                page = chunk[at:at + PAGE]
                if not any(page):
                    continue
                offset = base + at
                if extents and extents[-1][0] + len(extents[-1][1]) == offset:
                    extents[-1][1].extend(page)
                else:
                    extents.append((offset, bytearray(page)))
                    total += 16
                total += PAGE
                if total > MAX_INPUT or len(extents) > 65536:
                    raise SystemExit('nonzero seed content exceeds the packed format bound')
    with destination.open('xb') as output:
        output.write(struct.pack('<8sIIQQ', b'DBRDISK1', 1, PAGE, logical, len(extents)))
        for offset, data in extents:
            output.write(struct.pack('<QQ', offset, len(data)))
        for _, data in extents:
            output.write(data)
    return {'bytes': logical, 'encoded_bytes': destination.stat().st_size,
            'encoded_sha256': hashlib.sha256(destination.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('os_mount', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--mib', type=int, default=128)
    parser.add_argument('--build', required=True)
    parser.add_argument('--skip-setup', action='store_true')
    args = parser.parse_args()

    source = args.os_mount / 'private/var'
    if not (args.os_mount / 'sbin/launchd').is_file() or not source.is_dir():
        parser.error('not an IPSW OS volume mount')
    if not 32 <= args.mib <= 256:
        parser.error('--mib must be in 32..256 (the packed format holds at most 256 MiB)')
    if args.output.exists():
        parser.error('refuse to overwrite an existing seed')

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='psyche-data-', dir=args.output.parent) as td:
        work = Path(td)
        raw = work / 'seed.cdr'
        subprocess.run(['hdiutil', 'create', '-size', f'{args.mib}m', '-layout', 'NONE',
                        '-fs', 'APFS', '-volname', 'Data', '-type', 'UDTO', raw], check=True)
        mount = work / 'mount'
        mount.mkdir()
        attached = plistlib.loads(subprocess.check_output(
            ['hdiutil', 'attach', '-nobrowse', '-owners', 'off', '-mountpoint', mount, '-plist', raw]))
        device = attached['system-entities'][0]['dev-entry']
        try:
            volume_uuid = plistlib.loads(subprocess.check_output(
                ['diskutil', 'info', '-plist', str(mount)])).get('VolumeUUID', '')
            for current, dirs, files in os.walk(source, followlinks=False):
                dirs[:] = [name for name in dirs if name != 'staged_system_apps']
                dest = mount / Path(current).relative_to(source)
                dest.mkdir(exist_ok=True)
                dest.chmod(stat.S_IMODE(Path(current).stat().st_mode))
                for name in list(dirs) + files:
                    src, dst = Path(current) / name, dest / name
                    if src.is_symlink():
                        dst.symlink_to(os.readlink(src))
                        if name in dirs:
                            dirs.remove(name)
                    elif src.is_file():
                        shutil.copy2(src, dst)
            for name in ('keybags', 'mobile/tmp', 'tmp', 'run', 'containers/Bundle',
                         'containers/Data/System', 'containers/Shared/SystemGroup', 'containers/Temp'):
                (mount / name).mkdir(parents=True, exist_ok=True)
            (mount / 'tmp').chmod(0o1777)
            if args.skip_setup:
                merge(mount, 'mobile', 'com.apple.purplebuddy', dict(
                    SetupDone=True, SetupFinishedAllSteps=True, SetupVersion=11, daemonizeNeedsToRun=False))
                merge(mount, 'mobile', 'com.apple.purplebuddy.notbackedup', {name: False for name in (
                    'ShouldRunDiagnosticsMiniBuddy', 'ShouldRunHSA2MiniBuddy', 'ShouldRunKeychainSyncMiniBuddy',
                    'ShouldRunMesaMiniBuddy', 'ShouldRunPaymentMiniBuddy', 'ShouldRunStandardMiniBuddy',
                    'SilentICDPUpgrade')})
                merge(mount, 'mobile', 'com.apple.managedconfiguration.notbackedup',
                      dict(LockdownActivationIndicatesCloudConfigurationAvailable=False))
            for home in ('root', 'mobile'):
                for name in ('backboardd', '.GlobalPreferences'):
                    merge(mount, home, name, dict(
                        CAEnableDeepFramebuffer=False, CAEnableFramebufferCompression=False,
                        CAEnableIOSurfaceCompression=False))
        finally:
            subprocess.run(['hdiutil', 'detach', device], check=True)

        report = pack(raw, args.output)
        report.update({'first_install': True, 'mib': args.mib, 'build': args.build,
                       'skip_setup': args.skip_setup, 'volume_uuid': volume_uuid,
                       'output': str(args.output)})
        sidecar = args.output.with_suffix('.json')
        sidecar.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2))


if __name__ == '__main__':
    sys.exit(main())
