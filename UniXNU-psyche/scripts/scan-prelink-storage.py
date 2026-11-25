#!/usr/bin/env python3
"""Measure the original IOStorageFamily IOBlockStorageDevice dispatch.

Reads the prelinked 21H461 kernel (kernel.macho + kernel.json), checks the
class vtable, metaclass, protected constructor and destructors against
scripts/data/storage-prelink-bindings.json, maps the seven inherited methods
through the compiled NativeUfs object's vtable relocations, and can
rewrite scripts/data/native-storage-original-bindings.S from the image.

The kext's __DATA holds zero-initialised OSMetaClass objects; the class name is
therefore not a reliable anchor. The pinned vtable is checked structurally:
16 zero bytes, 190 slots, slot 7 returns the metaclass, the constructor stores
vtable+16, and slot 0 minus four branches to the base destructor.
"""
import argparse
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / 'UniXNU/kits/XnuPrelink'))
import native_prelink as np

DATA = ROOT / 'scripts/data'
RECORD = DATA / 'storage-prelink-bindings.json'
SLOTS = 190


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    kernel_dir = ROOT.parent / 'UniXNU/out/psyche/ipados-17.7.11-21H461/psyche'
    parser.add_argument('--kernel', type=Path, default=kernel_dir / 'kernel/kernel.macho')
    parser.add_argument('--plan', type=Path, default=kernel_dir / 'kernel/kernel.json')
    parser.add_argument('--driver', type=Path,
                        default=kernel_dir / 'tree/build/sheng-ufs/NativeUfs.o')
    parser.add_argument('--write', action='store_true', help='rewrite native-storage-original-bindings.S')
    args = parser.parse_args()

    record = json.loads(RECORD.read_text())
    kernel = args.kernel.read_bytes()
    plan = json.loads(args.plan.read_text())
    if plan['original_sha256'] != record['kernelcache_sha256']:
        raise SystemExit('kernel plan is not the pinned kernelcache')

    modules = {}
    for extent in plan['extents']:
        modules.setdefault(extent['module'], {})[extent['segment']] = (extent['va'], extent['size'])
    ext = modules[record['module']]

    def va_to_off(va):
        for c in plan['coalesced_segments']:
            if c['va'] <= va < c['va'] + c['filesize']:
                return c['fileoff'] + (va - c['va'])
        raise SystemExit(f'VA not backed: {va:#x}')

    def q(va):
        return struct.unpack_from('<Q', kernel, va_to_off(va))[0]

    def u32(va):
        return struct.unpack_from('<I', kernel, va_to_off(va))[0]

    vtable = int(record['vtable'], 16)
    meta = int(record['metaclass'], 16)
    if kernel[va_to_off(vtable):va_to_off(vtable) + 16] != bytes(16):
        raise SystemExit('vtable prefix is not the two zero words')
    pointers = [q(vtable + 16 + i * 8) for i in range(SLOTS)]
    if not all(pointers):
        raise SystemExit('vtable has an empty slot')
    if pointers[7] != int(record['constructor'], 16) + 0x2c:
        # slot 7 is getMetaClass and sits 0x2c after the protected constructor
        raise SystemExit('slot 7 is not the metaclass getter after the pinned constructor')
    getter = pointers[7]
    a, add, ret = struct.unpack('<3I', kernel[va_to_off(getter):va_to_off(getter) + 12])
    if a & 0x9f00001f != 0x90000000 or add & 0xffc003ff != 0x91000000 or ret != 0xd65f03c0:
        raise SystemExit('slot 7 is not an adrp/add/ret metaclass getter')
    imm = ((a >> 5 & 0x7ffff) << 2) | (a >> 29 & 3)
    if imm & 0x100000:
        imm -= 0x200000
    if (getter & ~4095) + imm * 4096 + (add >> 10 & 4095) != meta:
        raise SystemExit('slot 7 does not return the pinned metaclass')

    text_va, text_size = ext['__TEXT_EXEC']
    text_hi = text_va + text_size
    ctors = []
    for va in range(text_va, text_hi - 32, 4):
        w = struct.unpack_from('<8I', kernel, va_to_off(va))
        if (w[:2] != (0xa9bf7bfd, 0x910003fd) or w[2] & 0xfc000000 != 0x94000000 or
                w[3] & 0x9f00001f != 0x90000008 or w[4] & 0xffc003ff != 0x91000108 or
                w[5:] != (0xf9000008, 0xa8c17bfd, 0xd65f03c0)):
            continue
        imm = ((w[3] >> 5 & 0x7ffff) << 2) | (w[3] >> 29 & 3)
        if imm & 0x100000:
            imm -= 0x200000
        stored = ((va + 12) & ~4095) + imm * 4096 + (w[4] >> 10 & 4095)
        if stored == vtable + 16:
            ctors.append(va)
    if ctors != [int(record['constructor'], 16)]:
        raise SystemExit(f'constructor scan differs: {[hex(c) for c in ctors]}')
    if pointers[0] - 4 != int(record['destructor_d2'], 16):
        raise SystemExit('D2 is not slot 0 minus four')
    branch = u32(int(record['destructor_d2'], 16))
    if branch & 0xfc000000 != 0x14000000:
        raise SystemExit('D2 is not a branch to the base destructor')

    # The compiled subclass names the inherited slots; use them instead of a
    # positional list so a changed virtual declaration is noticed.
    obj = args.driver.read_bytes()
    image = np.macho(obj)
    symcmd = next(at for cmd, at, size in image['commands'] if cmd == 2)
    symoff, count, stroff, _ = struct.unpack_from('<4I', obj, symcmd + 8)
    symbols = []
    for index in range(count):
        strx, kind, _, _, value = struct.unpack_from('<IBBHQ', obj, symoff + index * 16)
        name = obj[stroff + strx:obj.index(b'\0', stroff + strx)].decode()
        symbols.append((name, value, kind))
    own = next(value for name, value, kind in symbols if name == '__ZTV14NativeUfsBlock')
    relocations = {}
    for segment in image['segments']:
        for section in segment['sections']:
            if section['va'] <= own < section['va'] + section['size']:
                ro, rc = struct.unpack_from('<II', obj, section['command_offset'] + 56)
                for index in range(rc):
                    address, word = struct.unpack_from('<II', obj, ro + index * 8)
                    if word >> 27 & 1 and word >> 28 == 0 and word >> 25 & 3 == 3:
                        relocations[section['va'] + address] = symbols[word & 0xffffff][0]
    by_symbol = {name: slot for slot in range(SLOTS)
                 if (name := relocations.get(own + 16 + slot * 8))}

    lines = []
    for name, entry in record['methods'].items():
        slot = by_symbol.get(entry['symbol'])
        if slot != entry['slot']:
            raise SystemExit(f'{name}: compiled slot {slot} != recorded {entry["slot"]}')
        address = pointers[slot]
        if address != int(entry['address'], 16):
            raise SystemExit(f'{name}: vtable target {address:#x} != {entry["address"]}')
        lines.append(entry['symbol'])
    if by_symbol.get('__ZNK20IOBlockStorageDevice11getPropertyEPK8OSSymbol') is None:
        raise SystemExit('driver object no longer imports the original class')

    print(f'PASS: {record["class"]} vtable {record["vtable"]}, metaclass {record["metaclass"]}, '
          f'ctor {record["constructor"]}, {len(record["methods"])} inherited methods')
    print(f'      kernelcache {record["kernelcache_sha256"]}; driver {args.driver.name}')

    if args.write:
        out = DATA / 'native-storage-original-bindings.S'
        body = ['/* Generated by scan-prelink-storage.py from the pinned 21H461 kernel. */', '']
        for symbol, value in (
                ('__ZTV20IOBlockStorageDevice', record['vtable']),
                ('__ZN20IOBlockStorageDevice10gMetaClassE', record['metaclass']),
                ('__ZN20IOBlockStorageDeviceC2EPK11OSMetaClass', record['constructor']),
                ('__ZN20IOBlockStorageDeviceD2Ev', record['destructor_d2'])):
            body += [f'.globl {symbol}', f'.set {symbol}, {value}', '']
        for entry in record['methods'].values():
            body += [f'.globl {entry["symbol"]}', f'.set {entry["symbol"]}, {entry["address"]}', '']
        out.write_text('\n'.join(body))
        print(f'      wrote {out}')


if __name__ == '__main__':
    main()
