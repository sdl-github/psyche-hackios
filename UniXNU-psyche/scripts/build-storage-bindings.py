#!/usr/bin/env python3
"""Bind NativeUfs to the prelinked IOStorageFamily class and archive the UFS driver.

Runs from the assembled tree after the NativeUfs component recipe:

  build/sheng-ufs/NativeUfs.o
  scripts/data/native-storage-original-bindings.S   (measured from the pinned kernelcache)
  scripts/data/verified-root-empty.cpp              (empty policy table + no-op observer)
    -> build/sheng-ufs/libShengUfs.a

The assembly file is checked against storage-prelink-bindings.json before
anything is built, so a typo cannot silently bind the driver to the wrong
original method.
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from kernel_target import TRIPLE

DATA = ROOT / 'scripts/data'
OUT = ROOT / 'build/sheng-ufs'
BINDINGS = DATA / 'native-storage-original-bindings.S'
STUBS = DATA / 'verified-root-empty.cpp'
RECORD = DATA / 'storage-prelink-bindings.json'


def run(command):
    subprocess.run(command, check=True)


def expected_symbols():
    record = json.loads(RECORD.read_text())
    symbols = {
        '__ZTV20IOBlockStorageDevice': record['vtable'],
        '__ZN20IOBlockStorageDevice10gMetaClassE': record['metaclass'],
        '__ZN20IOBlockStorageDeviceC2EPK11OSMetaClass': record['constructor'],
        '__ZN20IOBlockStorageDeviceD2Ev': record['destructor_d2'],
    }
    for entry in record['methods'].values():
        symbols[entry['symbol']] = entry['address']
    return record, {name: int(value, 16) for name, value in symbols.items()}


def check_bindings():
    record, expected = expected_symbols()
    text = BINDINGS.read_text()
    actual = {}
    for symbol, value in re.findall(r'^\.set\s+(\S+)\s*,\s*(0x[0-9a-fA-F]+)\s*$', text, re.M):
        actual[symbol] = int(value, 16)
    if actual != expected:
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))
        wrong = {name: (hex(actual[name]), hex(expected[name])) for name in set(actual) & set(expected)
                 if actual[name] != expected[name]}
        raise SystemExit(f'storage bindings do not match the record: missing={missing} extra={extra} wrong={wrong}')
    if record['kernelcache_sha256'] != 'f18b4df865405f2a287b84977d7aca745e056d656d9fc9df1662970ce2969de7':
        raise SystemExit('storage bindings were measured against an unexpected kernelcache')
    return record, actual


def main():
    record, symbols = check_bindings()
    driver = OUT / 'NativeUfs.o'
    if not driver.is_file():
        raise SystemExit(f'missing {driver}; the NativeUfs component recipe did not run')
    bindings_obj = OUT / 'native-storage-original-bindings.o'
    stubs_obj = OUT / 'verified-root-empty.o'
    run(['xcrun', 'clang', '-target', TRIPLE, '-Wno-incompatible-sysroot',
         '-c', str(BINDINGS), '-o', str(bindings_obj)])
    run(['xcrun', 'clang', '-target', TRIPLE, '-std=c++17', '-ffreestanding', '-nostdinc',
         '-fno-exceptions', '-fno-rtti', '-fno-builtin',
         '-c', str(STUBS), '-o', str(stubs_obj)])
    archive = OUT / 'libShengUfs.a'
    archive.unlink(missing_ok=True)
    run(['xcrun', 'ar', 'rcs', str(archive), str(driver), str(bindings_obj), str(stubs_obj)])
    print('PASS: NativeUfs bound to IOStorageFamily vtable {} ({} symbols); '
          'empty root-policy table disables verification'.format(record['vtable'], len(symbols)))
    print('      archive {} sha256 {}'.format(archive, hashlib.sha256(archive.read_bytes()).hexdigest()))


if __name__ == '__main__':
    main()
