#!/usr/bin/env python3
"""Write BRK checkpoints into a linked kernel image.

A BRK in kernel text panics with "Break 0x%04X instruction exception from
kernel. Panic (by design)", and the panic screen prints that line, so the
comment names the last checkpoint the boot reached. Only one instruction is
replaced, so a checkpoint has to sit on a single-instruction boundary and the
boot dies there; that is the point.

Usage:
    patch-kernel-brk.py KERNEL VA=COMMENT [VA=COMMENT ...]

VA is a kernel virtual address (for example fffffff0049866e8), COMMENT a
16-bit number. Comments 0xE000-0xEFFF are used by this board.
"""
import struct
import sys

BRK = 0xD4200000

SEGMENTS = []


def load(path):
    global SEGMENTS
    with open(path, 'rb') as handle:
        data = bytearray(handle.read())
    if struct.unpack_from('<I', data, 0)[0] != 0xfeedfacf:
        raise SystemExit(f'{path}: not a 64-bit Mach-O')
    ncmds = struct.unpack_from('<I', data, 16)[0]
    offset = 32
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<II', data, offset)
        if cmd == 0x19:  # LC_SEGMENT_64
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from('<QQQQ', data, offset + 24)
            if filesize:
                SEGMENTS.append((vmaddr, fileoff, filesize))
        offset += size
    return data


def locate(va):
    for vmaddr, fileoff, filesize in SEGMENTS:
        if vmaddr <= va < vmaddr + filesize:
            return fileoff + (va - vmaddr)
    raise SystemExit(f'{va:#x}: not in a file-backed segment')


def main(argv):
    if len(argv) < 3:
        raise SystemExit(__doc__)
    data = load(argv[1])
    for spec in argv[2:]:
        address, _, comment = spec.partition('=')
        va = int(address, 16)
        value = int(comment, 0)
        if not 0 <= value <= 0xffff:
            raise SystemExit(f'{spec}: comment must fit in 16 bits')
        offset = locate(va)
        old = struct.unpack_from('<I', data, offset)[0]
        struct.pack_into('<I', data, offset, BRK | (value << 5))
        print(f'{va:#x}: {old:#010x} -> brk #{value:#06x}')
    with open(argv[1], 'wb') as handle:
        handle.write(data)


if __name__ == '__main__':
    main(sys.argv)
