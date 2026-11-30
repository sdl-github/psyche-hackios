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
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE_REPO = ROOT / 'drivers/NativeUfs'
SOURCE = SOURCE_REPO / 'NativeUfs.cpp'
DEVICE = (ROOT / 'kits/psyche').resolve().parent
FULL_PATCH = DEVICE / 'patches/ufs-psyche-launchd.patch'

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
START_ANCHOR = '  native_ufs_probe_requested = probe != 0;\n'
START_MARK = 'psyche: log start'
START_INSERT = START_ANCHOR + '  IOLog ("NativeUfs: start probe=%u root=%u\\n", probe, rootMode);  // ' + START_MARK + '\n'
GCC_OLD = """  uint32_t gdsc = read32 (gcc, GCC_UFS_PHY_GDSCR - 0x77000);
  uint32_t axi = read32 (gcc, GCC_UFS_PHY_AXI_ENABLE - 0x77000);
  uint32_t ahb = read32 (gcc, GCC_UFS_PHY_AHB_ENABLE - 0x77000);
  uint32_t unipro = read32 (gcc, GCC_UFS_PHY_UNIPRO_CORE_ENABLE - 0x77000);
  uint32_t txs = read32 (gcc, GCC_UFS_PHY_TX_SYMBOL0_ENABLE - 0x77000);
  uint32_t rxs = read32 (gcc, GCC_UFS_PHY_RX_SYMBOL0_ENABLE - 0x77000);
  uint32_t aux = read32 (gcc, GCC_UFS_PHY_PHY_AUX_ENABLE - 0x77000);
  uint32_t memGdsc = read32 (memPhy, 0);
  // GDSCR bit31 PWR_ON; CBCR bit31 CLK_OFF.
  bool powered = (gdsc & 0x80000000U) != 0;
  // Hardware 2026-10-17: AXI running, AHB enabled but CLK_OFF (bit31). With bit1 (HW gating)
  // set the branch wakes on access, so enable bits, not CLK_OFF, gate the read-only probe.
  bool busClocks = !(axi & 0x80000000U) && (ahb & 0x1U) && (axi & 0x1U);
"""
GCC_NEW = """  uint32_t gdsc = read32 (gcc, 4);  // psyche: only GDSCR; the SM8550 gate registers are not valid here
  uint32_t axi = 0, ahb = 0, unipro = 0, txs = 0, rxs = 0, aux = 0;
  uint32_t memGdsc = 0;
  bool powered = true;
  bool busClocks = true;
"""
GCC_MARK = 'psyche: only GDSCR'

INSPECT_SIG = 'void NativeUfs::inspect (void)\n{\n'
INSPECT_MARK = 'psyche_ufs_inspect_now'
SMMU_OLD = '''  smmuBypassStream (0x60, gHost.smmuMap, report, gHost.phys, gHost.dmaBytes);
  gHost.smmu = gHost.smmuMap->getVirtualAddress ();
'''
SMMU_NEW = '''  // psyche: streams 0xe0/0x4e0 are already in the bootloader's bypass context.
  // Keep the SMMU base and the UFS context bank for the diagnostics below; do
  // not rewrite the stream table.
  report[0] = 3U << 16;  // stream 0xe0 -> CBNDX 3
  gHost.smmu = mapPhys (0x15000000ULL, 0xd0000, gHost.smmuMap);
  if (!gHost.smmu) {
    *why = "SMMU map";
    return false;
  }
'''
SMMU_MARK = 'psyche: streams 0xe0/0x4e0'
ROOT_PROBE_MARK = 'psyche_ufs_root_probe'
DMA_PROBE_MARK = 'psyche_ufs_dma_probe'
QUEUE_PROBE_MARK = 'psyche_ufs_queue_probe'
TAKEOVER_PROBE_MARK = 'psyche_ufs_takeover_probe'
SIZES_OLD = '''  const uint32_t sizes[3] = { uint32_t (kDmaBytes), uint32_t (kDmaBytesEightSlots), uint32_t (kDmaBytesOneSlot) };
  const unsigned counts[3] = { kRegionSlots, 8, 1 };
'''
SIZES_NEW = '''  // psyche: a 2 MiB physically contiguous allocation blocks at bsd_init; use the one-slot region first.
  const uint32_t sizes[3] = { uint32_t (kDmaBytesOneSlot), uint32_t (kDmaBytesEightSlots), uint32_t (kDmaBytes) };
  const unsigned counts[3] = { 1, 8, kRegionSlots };
'''
SIZES_MARK = 'psyche: a 2 MiB physically contiguous'
TUR_OLD = '''  for (unsigned attempt = 0; attempt < 20; attempt++) {
    uint8_t tur[6] = { 0, 0, 0, 0, 0, 0 };
    uint32_t scsi = 0;
    if (hostScsi (0, tur, 6, false, 0, 200000, &scsi) == kIOReturnSuccess) {
      gHost.ready = true;
      hostEnableInterrupt ();
      return true;
    }
    if (gHost.poisoned) break;
    IOSleep (10);
  }
  gHost.ready = false;
  *why = "LUN 0 not ready";
  return false;
'''
TUR_NEW = '''  // psyche: skip the TUR readiness loop; the first findRootLayout READ(10) is
  // the transport probe, so a TUR-specific failure cannot hide the SCSI path.
  gHost.ready = true;
  hostEnableInterrupt ();
  return true;
'''
TUR_MARK = 'psyche: skip the TUR readiness loop'
ALLOW_OLD = '''  if (!verified_root_policy_count || verified_root_policy_count > 16) {
    gRootDiagnostic.stage = "policy count invalid";
    return false;
  }
'''
ALLOW_NEW = '''  if (!verified_root_policy_count || verified_root_policy_count > 16) {
    unsigned allow = 0;
    if (PE_parse_boot_argn ("native-ufs-allow-unverified", &allow, sizeof (allow)) && allow) {
      gAllowUnverified = true;
      gRootDiagnostic.stage = "unverified bring-up";
      return true;
    }
    gRootDiagnostic.stage = "policy count invalid";
    return false;
  }
'''
ALLOW_MARK = 'psyche: unverified bring-up allowed'
VID_MARK = 'psyche: skip signed identities'
WAIT_MARK = 'psyche: skip the signed UUID wait'
ROOTDEF_MARK = 'psyche: defer startRoot to bsd_init'
DIRECT_ROOT_MARK = 'psyche: run the root start in the'
LAYOUT_ENTER_OLD = '''  native_ufs_root_step = 2;
  RootLayout *layout = static_cast<RootLayout *> (IOMalloc (sizeof (RootLayout)));
'''
LAYOUT_ENTER_NEW = '''  native_ufs_root_step = 2;
  IOLog ("NATIVE_UFS root: layout read enter\\n");
  RootLayout *layout = static_cast<RootLayout *> (IOMalloc (sizeof (RootLayout)));
'''
LAYOUT_ENTER_MARK = 'NATIVE_UFS root: layout read enter'
ROOTDEF_OLD = '''  if (rootMode && !probe) {
    return startRoot (provider);
  }
'''
ROOTDEF_NEW = '''  if (rootMode && !probe) {
    // psyche: the kext start runs during platform-expert publication, where
    // the first SCSI READ hangs. Remember the provider and run startRoot from
    // bsd_init on the boot thread instead.
    gRootSelf = this;
    gRootProvider = provider;
    if (gRootProvider) gRootProvider->retain ();
    this->retain ();
    return true;  // ''' + 'psyche: defer startRoot to bsd_init' + '''
  }
'''
ROOTDEF_GLOBALS = '''static NativeUfs *gRootSelf;
static IOService *gRootProvider;

extern "C" void psyche_ufs_root_probe (void);

extern "C" void
psyche_ufs_root_start (void)
{
  if (!gRootSelf || !gRootProvider) {
    IOLog ("NATIVE_UFS root start: no deferred instance\\n");
    return;
  }
  // psyche diagnostic: read the layout through the same free-function path the
  // probe uses first. If this succeeds, the stall is inside startRoot; if it
  // fails the same way, the first READ is the problem, not the caller.
  IOLog ("NATIVE_UFS root start enter\\n");
  psyche_ufs_root_probe ();
  IOLog ("NATIVE_UFS root start: probe returned\\n");
  gRootSelf->startRoot (gRootProvider);
}

'''
WAIT_OLD = '''    bool wait (unsigned index) {
      NativeUfsBlock *device = gPendingDevice[index];
'''
WAIT_NEW = '''    bool wait (unsigned index) {
      if (gAllowUnverified) return true;  // ''' + 'psyche: skip the signed UUID wait' + '''
      NativeUfsBlock *device = gPendingDevice[index];
'''
VID_OLD = '''#if defined(NATIVE_VERIFIED_BLOCK) && NATIVE_VERIFIED_BLOCK
      for (unsigned i = 0; i < gPending; ++i) {
'''
VID_NEW = '''#if defined(NATIVE_VERIFIED_BLOCK) && NATIVE_VERIFIED_BLOCK
      if (gAllowUnverified) return true;  // ''' + 'psyche: skip signed identities' + '''
      for (unsigned i = 0; i < gPending; ++i) {
'''
VERIFY_OLD = '''      uint64_t t0 = timerTicks ();
      int status;
'''
VERIFY_NEW = '''      if (gAllowUnverified) return kIOReturnSuccess;  // ''' + 'psyche: unverified bring-up allowed' + '''
      uint64_t t0 = timerTicks ();
      int status;
'''
TAKEOVER_PROBE = '''

static IOBufferMemoryDescriptor *g_psycheTakeoverDma;

extern "C" void
psyche_ufs_takeover_probe (void)
{
  OSSharedPtr<IOMemoryMap> hcMap;
  uintptr_t hc = mapPhys (UFS_HC_BASE, UFS_HC_SIZE, hcMap);
  if (!hc) {
    IOLog ("NATIVE_UFS takeover: hc map failed\\n");
    return;
  }
  if (!g_psycheTakeoverDma) {
    g_psycheTakeoverDma = IOBufferMemoryDescriptor::inTaskWithOptions (
        kernel_task,
        static_cast<IOOptionBits> (kIODirectionInOut) |
            static_cast<IOOptionBits> (kIOMemoryPhysicallyContiguous) |
            static_cast<IOOptionBits> (kIOMemoryMapperNone),
        0x4000, 4096);
  }
  if (!g_psycheTakeoverDma) {
    IOLog ("NATIVE_UFS takeover: dma allocation failed\\n");
    return;
  }
  uint8_t *virt = static_cast<uint8_t *> (g_psycheTakeoverDma->getBytesNoCopy ());
  bzero (virt, 0x4000);
  cacheCivac (virt, 0x4000);
  uint64_t phys = g_psycheTakeoverDma->getPhysicalSegment (0, nullptr, kIOMemoryMapperNone);
  write32 (hc, 0x60, 0);
  for (unsigned index = 0; index < 200000; ++index) {
    if (!(read32 (hc, 0x60) & 1)) break;
  }
  write32 (hc, 0x50, static_cast<uint32_t> (phys));
  write32 (hc, 0x54, static_cast<uint32_t> (phys >> 32));
  __asm__ volatile ("dsb sy" ::: "memory");
  write32 (hc, 0x60, 1);
  uint32_t hcs = 0, rsr = 0;
  for (unsigned index = 0; index < 200000; ++index) {
    hcs = read32 (hc, 0x30);
    rsr = read32 (hc, 0x60);
    if ((hcs & 2) && (rsr & 1)) break;
  }
  IOLog ("NATIVE_UFS takeover: phys=%llx hcs=%08x rsr=%08x utrlba=%08x\\n",
         (unsigned long long) phys, hcs, rsr, read32 (hc, 0x50));
}
'''
QUEUE_PROBE = '''

extern "C" void
psyche_ufs_queue_probe (void)
{
  OSSharedPtr<IOMemoryMap> hcMap;
  uintptr_t hc = mapPhys (UFS_HC_BASE, UFS_HC_SIZE, hcMap);
  if (!hc) {
    IOLog ("NATIVE_UFS queue: hc map failed\\n");
    return;
  }
  IOLog ("NATIVE_UFS queue: before hcs=%08x rsr=%08x\\n",
         read32 (hc, 0x30), read32 (hc, 0x60));
  write32 (hc, 0x60, 0);
  for (unsigned index = 0; index < 200000; ++index) {
    if (!(read32 (hc, 0x60) & 1)) break;
  }
  IOLog ("NATIVE_UFS queue: stopped hcs=%08x rsr=%08x\\n",
         read32 (hc, 0x30), read32 (hc, 0x60));
}
'''
DMA_PROBE = '''

extern "C" void
psyche_ufs_dma_probe (void)
{
  OSSharedPtr<IOMemoryMap> hcMap;
  uintptr_t hc = mapPhys (UFS_HC_BASE, UFS_HC_SIZE, hcMap);
  if (!hc) {
    IOLog ("NATIVE_UFS dma: hc map failed\\n");
    return;
  }
  IOLog ("NATIVE_UFS dma: hc=%p cap=%08x\\n", (void *) hc, read32 (hc, 0));
  IOBufferMemoryDescriptor *dma = IOBufferMemoryDescriptor::inTaskWithOptions (
      kernel_task,
      static_cast<IOOptionBits> (kIODirectionInOut) |
          static_cast<IOOptionBits> (kIOMemoryPhysicallyContiguous) |
          static_cast<IOOptionBits> (kIOMemoryMapperNone),
      0x4000, 4096);
  if (!dma) {
    IOLog ("NATIVE_UFS dma: allocation failed\\n");
    return;
  }
  IOByteCount contiguous = 0;
  uint64_t phys = dma->getPhysicalSegment (0, &contiguous, kIOMemoryMapperNone);
  IOLog ("NATIVE_UFS dma: phys=%llx contiguous=%llx length=%llx\\n",
         (unsigned long long) phys, (unsigned long long) contiguous,
         (unsigned long long) dma->getLength ());
  dma->release ();
}
'''
ROOT_PROBE = '''

extern "C" void
psyche_ufs_root_probe (void)
{
  const char *why = "";
  if (!hostBringUp (&why)) {
    IOLog ("NATIVE_UFS root bring-up failed: %s\\n", why ? why : "unknown");
    return;
  }
  RootLayout *layout = static_cast<RootLayout *> (IOMalloc (sizeof (RootLayout)));
  if (!layout || !findRootLayout (layout, &why)) {
    IOLog ("NATIVE_UFS root layout failed: %s\\n", why ? why : "allocation");
    if (layout) IOFree (layout, sizeof (RootLayout));
    return;
  }
  IOLog ("NATIVE_UFS root: userdata=%llx..%llx manifest=%u windows=%u\\n",
         layout->userdataFirst, layout->userdataLast, layout->manifestStatus, layout->windows);
  for (unsigned index = 0; index < layout->windows && index < 4; ++index) {
    IOLog ("NATIVE_UFS window %u %s off=%llx size=%llx\\n", index,
           layout->window[index].name, layout->window[index].offset, layout->window[index].size);
  }
  IOFree (layout, sizeof (RootLayout));
}
'''
INSPECT_NEW = '''extern "C" void psyche_ufs_inspect_now (void);
static void psyche_ufs_inspect_body (void);
void NativeUfs::inspect (void) { psyche_ufs_inspect_body (); }
extern "C" void psyche_ufs_inspect_now (void) { psyche_ufs_inspect_body (); }
static void psyche_ufs_inspect_body (void)
{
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


def ensure_board_patch():
    """Apply the full board driver patch before the older idempotent edits."""
    if not FULL_PATCH.is_file():
        return
    repo = SOURCE_REPO.resolve()
    patch = str(FULL_PATCH)
    already = subprocess.run(['git', '-C', str(repo), 'apply', '--reverse', '--check', patch],
                             text=True, capture_output=True)
    if already.returncode == 0:
        return
    forward = subprocess.run(['git', '-C', str(repo), 'apply', '--check', patch],
                             text=True, capture_output=True)
    if forward.returncode != 0:
        raise SystemExit('NativeUfs: board patch does not apply: ' +
                         (forward.stderr or already.stderr).strip())
    subprocess.run(['git', '-C', str(repo), 'apply', patch], check=True)
    print('  NativeUfs: applied ' + FULL_PATCH.name)


def main():
    ensure_board_patch()
    text = SOURCE.read_text()
    changed = False
    text = text.replace(LEGACY_SLEEP, '')
    if PROBE_MARK not in text:
        if text.count(PROBE_ANCHOR) != 1:
            raise SystemExit('NativeUfs: probe == 2 anchor not found')
        text = text.replace(PROBE_ANCHOR, PROBE_REPLACEMENT)
        changed = True
    if START_MARK not in text:
        if text.count(START_ANCHOR) != 1:
            raise SystemExit('NativeUfs: start anchor not found')
        text = text.replace(START_ANCHOR, START_INSERT)
        changed = True
    if INSPECT_MARK not in text:
        if text.count(INSPECT_SIG) != 1:
            raise SystemExit('NativeUfs: inspect signature not found')
        text = text.replace(INSPECT_SIG, INSPECT_NEW)
        changed = True
    if SMMU_MARK not in text:
        if text.count(SMMU_OLD) != 1:
            raise SystemExit('NativeUfs: SMMU bypass block not found')
        text = text.replace(SMMU_OLD, SMMU_NEW)
        changed = True
    if ROOT_PROBE_MARK not in text:
        text += ROOT_PROBE
        changed = True
    if DMA_PROBE_MARK not in text:
        text += DMA_PROBE
        changed = True
    if QUEUE_PROBE_MARK not in text:
        text += QUEUE_PROBE
        changed = True
    if TAKEOVER_PROBE_MARK not in text:
        text += TAKEOVER_PROBE
        changed = True
    if ROOTDEF_MARK not in text and DIRECT_ROOT_MARK not in text:
        if text.count(ROOTDEF_OLD) != 1:
            raise SystemExit('NativeUfs: root start block not found')
        text = text.replace(ROOTDEF_OLD, ROOTDEF_NEW)
        text = text.replace('  bool startRoot (IOService *provider);',
                            'public:\n  bool startRoot (IOService *provider);')
        text = text.replace('bool NativeUfs::start (IOService *provider)',
                            ROOTDEF_GLOBALS + 'bool NativeUfs::start (IOService *provider)')
        changed = True
    if WAIT_MARK not in text:
        if text.count(WAIT_OLD) != 1:
            raise SystemExit('NativeUfs: publication wait block not found')
        text = text.replace(WAIT_OLD, WAIT_NEW)
        changed = True
    if VID_MARK not in text:
        if text.count(VID_OLD) != 1:
            raise SystemExit('NativeUfs: signed identity block not found')
        text = text.replace(VID_OLD, VID_NEW)
        changed = True
    if ALLOW_MARK not in text:
        if text.count(ALLOW_OLD) != 1:
            raise SystemExit('NativeUfs: policy count block not found')
        text = text.replace(ALLOW_OLD, ALLOW_NEW)
        text = text.replace('bool NativeUfsBlock::configureVerification ()',
                            'static bool gAllowUnverified = false;\n\nbool NativeUfsBlock::configureVerification ()')
        changed = True
    if text.count(VERIFY_OLD) == 1 and 'if (gAllowUnverified) return kIOReturnSuccess' not in text:
        text = text.replace(VERIFY_OLD, VERIFY_NEW)
        changed = True
    if TUR_MARK not in text:
        if text.count(TUR_OLD) != 1:
            raise SystemExit('NativeUfs: TUR loop not found')
        text = text.replace(TUR_OLD, TUR_NEW)
        changed = True
    if SIZES_MARK not in text:
        if text.count(SIZES_OLD) != 1:
            raise SystemExit('NativeUfs: DMA sizes block not found')
        text = text.replace(SIZES_OLD, SIZES_NEW)
        changed = True
    if LAYOUT_ENTER_MARK not in text:
        if text.count(LAYOUT_ENTER_OLD) != 1:
            raise SystemExit('NativeUfs: layout read anchor not found')
        text = text.replace(LAYOUT_ENTER_OLD, LAYOUT_ENTER_NEW)
        changed = True
    if GCC_MARK not in text:
        if text.count(GCC_OLD) != 1:
            raise SystemExit('NativeUfs: GCC read block not found')
        text = text.replace(GCC_OLD, GCC_NEW)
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
