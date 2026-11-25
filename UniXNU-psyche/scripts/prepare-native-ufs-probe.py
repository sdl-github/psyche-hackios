#!/usr/bin/env python3
"""Make the NativeUfs probe work on the psyche ADT.

Three board-local changes to the fetched driver, all idempotent:

1. mapPhys() uses ml_io_map instead of IODeviceMemory::withRange. The psyche ADT
   has no io_map entry for the GCC/UFS/SMMU windows, so the descriptor path
   returns 0 or blocks while the personality starts; ml_io_map is the same call
   the board probe already used on these addresses.
2. probe=2 runs on a kernel thread after a short delay, not inline in start(),
   so IOKit matching is never held across the mapping.
3. inspect() logs its register dump instead of panicking on this board: a panic
   resets into fastboot before the values can be read.

Publishing root windows is unchanged and still needs a signed policy bundle.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'drivers/NativeUfs/NativeUfs.cpp'

LEGACY_SLEEP = '\tIOSleep (5000);  // psyche: defer the early platform-expert match\n'
PROBE_ANCHOR = '''  if (probe == 2) {
    inspect ();
  }
'''
PROBE_MARK = 'psyche: inspect on a kernel thread'
PROBE_REPLACEMENT = '''  if (probe == 2) {
    thread_t thread = nullptr;
    if (kernel_thread_start ([](void *argument, wait_result_t) {
        NativeUfs *self = static_cast<NativeUfs *> (argument);
        IOSleep (5000);
        self->inspect ();
      }, this, &thread) != KERN_SUCCESS) {
      return false;
    }
    thread_deallocate (thread);
    return true;  // ''' + PROBE_MARK + '''
  }
'''
PANIC = 'panic ("NATIVE_UFS inspect\\n"'
LOG = 'IOLog ("NATIVE_UFS inspect\\n"'
MAP_ANCHOR = '''static uintptr_t mapPhys (uint64_t phys, uint64_t length, OSSharedPtr<IOMemoryMap> &keep)
{
  IODeviceMemory *memory = IODeviceMemory::withRange (phys, length);
  if (!memory) {
    return 0;
  }
  keep = OSSharedPtr<IOMemoryMap> (memory->map (kIOMapAnywhere | kIOMapInhibitCache), OSNoRetain);
  memory->release ();
  return keep ? static_cast<uintptr_t> (keep->getVirtualAddress ()) : 0;
}
'''
MAP_MARK = 'psyche: map MMIO with ml_io_map'
MAP_REPLACEMENT = '''extern "C" unsigned long ml_io_map (unsigned long, unsigned long);

static uintptr_t mapPhys (uint64_t phys, uint64_t length, OSSharedPtr<IOMemoryMap> &keep)
{
  (void) keep;
  return (uintptr_t) ml_io_map ((unsigned long) phys, (unsigned long) length);  // ''' + MAP_MARK + '''
}
'''


def main():
    text = SOURCE.read_text()
    changed = False
    text = text.replace(LEGACY_SLEEP, '')
    if PROBE_MARK not in text:
        if text.count(PROBE_ANCHOR) != 1:
            raise SystemExit('NativeUfs: probe == 2 anchor not found')
        text = text.replace(PROBE_ANCHOR, PROBE_REPLACEMENT)
        changed = True
    if PANIC in text:
        text = text.replace(PANIC, LOG)
        changed = True
    if MAP_MARK not in text:
        if text.count(MAP_ANCHOR) != 1:
            raise SystemExit('NativeUfs: mapPhys anchor not found')
        text = text.replace(MAP_ANCHOR, MAP_REPLACEMENT)
        changed = True
    if changed:
        SOURCE.write_text(text)
        print('NativeUfs: ml_io_map, deferred probe and logging inspect applied')
    else:
        print('NativeUfs: board probe patch already applied')


if __name__ == '__main__':
    main()
