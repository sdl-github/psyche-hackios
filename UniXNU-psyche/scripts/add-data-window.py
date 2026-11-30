#!/usr/bin/env python3
"""Append a packed Data seed as a third SHNGROOT window of a userdata root image.

The owner Data path in this repository uses NativeRamBlock. Linking that driver
breaks the early UFS contiguous allocation on this kernel, so the bring-up
keeps the seed as a normal UFS window instead: unpack the DBRDISK1 image to its
128 MiB raw APFS container, append it 1 MiB aligned after the last window, and
extend the manifest (version 1, at most 4 windows). The UFS root driver then
publishes it like OS and SystemOS, and /private/var mounts the APFS volume.

usage:
  add-data-window.py userdata-root.img psyche-data.dbr userdata-root-data.img

SPDX-License-Identifier: BSD-2-Clause-Patent
"""
import argparse
import hashlib
import struct
import sys
from pathlib import Path

MIB = 1 << 20
PAGE = 4096
ENTRY = 128


def unpack(dbr: Path, destination: Path):
    blob = dbr.read_bytes()
    if len(blob) < 32:
        raise SystemExit('seed is too small')
    magic, version, page, logical, count = struct.unpack_from('<8sIIQQ', blob, 0)
    if magic != b'DBRDISK1' or version != 1 or page != PAGE or logical % PAGE or not count:
        raise SystemExit('not a DBRDISK1 packed seed')
    cursor = 32 + 16 * count
    extents = []
    end = 0
    for index in range(count):
        offset, length = struct.unpack_from('<QQ', blob, 32 + 16 * index)
        if not length or offset < end or offset % PAGE or length % PAGE or offset + length > logical:
            raise SystemExit('invalid seed extent')
        if cursor + length > len(blob):
            raise SystemExit('seed extent exceeds the file')
        extents.append((offset, blob[cursor:cursor + length]))
        cursor += length
        end = offset + length
    if cursor != len(blob):
        raise SystemExit('trailing seed bytes')
    with destination.open('wb') as out:
        out.truncate(logical)
        for offset, data in extents:
            out.seek(offset)
            out.write(data)
    return logical, hashlib.sha256(destination.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('image', type=Path, help='existing userdata-root.img')
    parser.add_argument('seed', type=Path, help='packed Data seed (.dbr)')
    parser.add_argument('output', type=Path, help='new image to write')
    parser.add_argument('--name', default='Data')
    args = parser.parse_args()

    if args.output.exists():
        parser.error('refuse to overwrite an existing image')
    args.output.parent.mkdir(parents=True, exist_ok=True)

    apfs = args.output.with_suffix('.data.apfs')
    logical, data_sha = unpack(args.seed, apfs)
    print(f'data image: {logical} bytes, sha256 {data_sha}')

    header = bytearray(args.image.open('rb').read(PAGE))
    magic, version, count, image_bytes = struct.unpack_from('<8sIIQ', header, 0)
    if magic != b'SHNGROOT' or version != 1 or not 1 <= count <= 3:
        raise SystemExit('not a version-1 SHNGROOT manifest')
    if hashlib.sha256(bytes(header[:4064])).digest() != bytes(header[4064:4096]):
        raise SystemExit('manifest digest mismatch')
    entries = []
    for index in range(count):
        row = header[24 + ENTRY * index:24 + ENTRY * (index + 1)]
        name, offset, size, block, flags = struct.unpack_from('<32sQQII', row, 0)
        # {name[32], offset, size, block, flags, sha256[32], reserved[40]}
        label = name.rstrip(b'\0').decode()
        digest = bytes(row[56:88])
        if not any(digest):
            raise SystemExit(f'window {label!r} has no sha256 in the manifest')
        entries.append((label, offset, size, block, flags, digest))

    offset = (image_bytes + MIB - 1) // MIB * MIB
    total = offset + logical

    with args.output.open('wb') as out:
        with args.image.open('rb') as source:
            while True:
                chunk = source.read(64 * MIB)
                if not chunk:
                    break
                out.write(chunk)
        out.truncate(offset)
        out.seek(offset)
        with apfs.open('rb') as data:
            while True:
                chunk = data.read(64 * MIB)
                if not chunk:
                    break
                out.write(chunk)
        out.truncate(total)
        entries.append((args.name, offset, logical, 512, 1, bytes.fromhex(data_sha)))
        if len(entries) > 4:
            raise SystemExit('the manifest holds at most 4 windows')
        manifest = bytearray(PAGE)
        manifest[0:8] = b'SHNGROOT'
        struct.pack_into('<IIQ', manifest, 8, 1, len(entries), total)
        for index, (name, start, size, block, flags, digest) in enumerate(entries):
            struct.pack_into('<32sQQII32s40s', manifest, 24 + ENTRY * index,
                             name.encode(), start, size, block, flags, digest, bytes(40))
        manifest[4064:4096] = hashlib.sha256(bytes(manifest[:4064])).digest()
        out.seek(0)
        out.write(manifest)
    apfs.unlink()
    print(f'windows: {[entry[0] for entry in entries]}')
    print(f'image: {args.output} ({total} bytes), Data at {offset:#x}')
    print('flash it with: fastboot flash userdata ' + str(args.output))


if __name__ == '__main__':
    sys.exit(main())
