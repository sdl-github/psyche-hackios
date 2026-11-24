/** @file
  UniXNURun() and logging.

  Copyright (c) 2026, UniXNU contributors. All rights reserved.
  SPDX-License-Identifier: BSD-2-Clause-Patent
**/

#include "Internal.h"

#include <Protocol/SerialIo.h>
#include <Protocol/SimpleFileSystem.h>
#include <Protocol/BlockIo.h>
#include <Guid/FileSystemInfo.h>

#include <Library/FdtLib.h>

STATIC EFI_SERIAL_IO_PROTOCOL  *mSerial;

VOID
UniXNULogInit (
  VOID
  )
{
  if (EFI_ERROR (gBS->LocateProtocol (&gEfiSerialIoProtocolGuid, NULL, (VOID **)&mSerial))) {
    mSerial = NULL;
  }
}

VOID
EFIAPI
UniXNULog (
  IN CONST CHAR8  *Format,
  ...
  )
{
  VA_LIST  Args;
  CHAR8    Line[256];
  UINTN    Prefix;
  UINTN    Size;

  Prefix = AsciiSPrint (Line, sizeof (Line), "UNIXNU: ");
  VA_START (Args, Format);
  AsciiVSPrint (Line + Prefix, sizeof (Line) - Prefix - 2, Format, Args);
  VA_END (Args);
  AsciiStrCatS (Line, sizeof (Line), "\r\n");

  DEBUG ((PcdGet32 (PcdUniXNUDebugLevel), "%a", Line));

  //
  // Bring-up aid: DEBUG() is gated by the platform's PcdDebugPrintErrorLevel,
  // which defaults to DEBUG_ERROR only. Print to ConOut as well so the log is
  // visible on the panel without changing the platform's filter.
  //
  if ((gST != NULL) && (gST->ConOut != NULL)) {
    CHAR16  Wide[256];
    UINTN   Index;

    for (Index = 0; (Index + 1 < ARRAY_SIZE (Wide)) && (Line[Index] != '\0'); Index++) {
      Wide[Index] = (CHAR16)Line[Index];
    }

    Wide[Index] = L'\0';
    gST->ConOut->OutputString (gST->ConOut, Wide);
  }
  if (mSerial != NULL) {
    Size = AsciiStrLen (Line);
    mSerial->Write (mSerial, &Size, Line);
  }
}



STATIC
UINT64
DiagCells (
  IN CONST VOID  *Prop,
  IN INT32       Length
  )
{
  CONST UINT8  *Bytes;
  UINT64       Value;
  INT32        Index;

  if ((Length != 4) && (Length != 8)) {
    return 0;
  }

  Bytes = Prop;
  Value = 0;
  for (Index = 0; Index < Length; Index++) {
    Value = (Value << 8) | Bytes[Index];
  }

  return Value;
}


STATIC CONST EFI_GUID  mDiagEntryArgHobGuid = {
  0xDAEE82E6, 0x8090, 0x4E72, { 0xBF, 0xB9, 0x78, 0xC1, 0x3C, 0xD4, 0xE3, 0x59 }
};

STATIC
VOID
DumpRamdiskStatus (
  VOID
  )
{
  UINTN      Index;
  CHAR16     *Text;
  CHAR8      Ascii[96];
  UINTN      Cell;

  for (Index = 0; Index < gST->NumberOfTableEntries; Index++) {
    if (CompareGuid (&gST->ConfigurationTable[Index].VendorGuid, (EFI_GUID *)&mDiagEntryArgHobGuid)) {
      Text = gST->ConfigurationTable[Index].VendorTable;
      for (Cell = 0; (Cell + 1 < sizeof (Ascii)) && (Text[Cell] != L'\0'); Cell++) {
        Ascii[Cell] = (CHAR8)Text[Cell];
      }

      Ascii[Cell] = '\0';
      UniXNULog ("diag: ramdisk driver: %a", Ascii);
      return;
    }
  }

  UniXNULog ("diag: ramdisk driver reported nothing");
}

STATIC
VOID
DumpInitrd (
  VOID
  )
{
  VOID        *Fdt;
  INT32       Chosen;
  CONST VOID  *StartProp;
  CONST VOID  *EndProp;
  INT32       StartLength;
  INT32       EndLength;

  if (EFI_ERROR (EfiGetSystemConfigurationTable (&gFdtTableGuid, &Fdt)) || (FdtCheckHeader (Fdt) != 0)) {
    UniXNULog ("diag: no firmware device tree");
    return;
  }

  Chosen = FdtPathOffset (Fdt, "/chosen");
  if (Chosen < 0) {
    UniXNULog ("diag: firmware device tree has no /chosen");
    return;
  }

  StartProp = FdtGetProp (Fdt, Chosen, "linux,initrd-start", &StartLength);
  EndProp   = FdtGetProp (Fdt, Chosen, "linux,initrd-end", &EndLength);
  if ((StartProp == NULL) || (EndProp == NULL)) {
    UniXNULog ("diag: /chosen has no initrd");
    return;
  }

  UniXNULog ("diag: initrd 0x%lx-0x%lx", DiagCells (StartProp, StartLength), DiagCells (EndProp, EndLength));
}

STATIC
UINTN
DumpVolumes (
  VOID
  )
{
  EFI_STATUS  Status;
  EFI_HANDLE  *Handles;
  UINTN       Count;
  UINTN       Index;

  UINTN  Found;

  Found   = 0;
  EFI_HANDLE  *Blocks;
  UINTN       BlockCount;

  Blocks     = NULL;
  BlockCount = 0;
  if (!EFI_ERROR (gBS->LocateHandleBuffer (ByProtocol, &gEfiBlockIoProtocolGuid, NULL, &BlockCount, &Blocks))) {
    UniXNULog ("diag: %u block io handle(s)", (UINT32)BlockCount);
    FreePool (Blocks);
  } else {
    UniXNULog ("diag: no block io handle");
  }

  Handles = NULL;
  Count   = 0;
  Status  = gBS->LocateHandleBuffer (ByProtocol, &gEfiSimpleFileSystemProtocolGuid, NULL, &Count, &Handles);
  if (EFI_ERROR (Status)) {
    UniXNULog ("diag: no filesystem handles");
    return 0;
  }

  for (Index = 0; Index < Count; Index++) {
    VOID                    *Text;
    UINTN                   Size;
    EFI_SIMPLE_FILE_SYSTEM_PROTOCOL  *Fs;
    EFI_FILE_PROTOCOL       *Root;
    EFI_FILE_SYSTEM_INFO    *Info;
    UINTN                   InfoSize;
    CHAR8                   LabelAscii[16];
    UINTN                   Cell;

    if (!EFI_ERROR (gBS->HandleProtocol (Handles[Index], &gEfiSimpleFileSystemProtocolGuid, (VOID **)&Fs)) &&
        !EFI_ERROR (Fs->OpenVolume (Fs, &Root)))
    {
      InfoSize = 0;
      if (!EFI_ERROR (Root->GetInfo (Root, &gEfiFileSystemInfoGuid, &InfoSize, NULL))) {
        Info = AllocatePool (InfoSize);
        if ((Info != NULL) && !EFI_ERROR (Root->GetInfo (Root, &gEfiFileSystemInfoGuid, &InfoSize, Info))) {
          for (Cell = 0; (Cell + 1 < sizeof (LabelAscii)) && (Info->VolumeLabel[Cell] != L'\0'); Cell++) {
            LabelAscii[Cell] = (CHAR8)Info->VolumeLabel[Cell];
          }

          LabelAscii[Cell] = '\0';
          UniXNULog ("diag: volume %u label '%a'", (UINT32)Index, LabelAscii);
        }

        if (Info != NULL) {
          FreePool (Info);
        }
      }

      Root->Close (Root);
    }

    Text   = NULL;
    Size   = 0;
    Status = UniXNUReadFile (Handles[Index], (CONST CHAR16 *)PcdGetPtr (PcdUniXNUConfigPath), &Text, &Size);
    if (EFI_ERROR (Status)) {
      UniXNULog ("diag: volume %u has no configuration", (UINT32)Index);
    } else {
      UniXNULog ("diag: volume %u carries the configuration (%u bytes)", (UINT32)Index, (UINT32)Size);
      Found++;
      FreePool (Text);
    }
  }

  FreePool (Handles);
  UniXNULog ("diag: RESULT volumes=%u configured=%u", (UINT32)Count, (UINT32)Found);
  return Found;
}

EFI_STATUS
EFIAPI
UniXNURun (
  IN EFI_HANDLE      ImageHandle,
  IN UNIXNU_HOST  Host
  )
{
  EFI_STATUS       Status;
  UNIXNU_CONFIG        Config;
  UNIXNU_UI            Ui;
  UNIXNU_INJECT_STATS  Stats;
  UINTN            Index;
  BOOLEAN          Countdown;
  UNIXNU_ENTRY         *Entry;
  UNIXNU_ENTRY         BootCopy;

  //
  // A boot manager waits for people; the 5 minute BDS watchdog does not.
  //
  gBS->SetWatchdogTimer (0, 0, 0, NULL);
  UniXNULogInit ();
  UniXNULog (
    "UniXNU %a starting as %a, firmware %s rev 0x%x",
    UNIXNU_VERSION_STRING,
    (Host == UniXNUHostFirmware) ? "firmware boot option" : "application",
    (gST->FirmwareVendor != NULL) ? gST->FirmwareVendor : L"?",
    gST->FirmwareRevision
    );

  //
  // Storage may not be connected yet, whichever way UniXNU was entered. Started
  // from BDS it is because nothing has connected the controllers; started as a
  // DXE driver it is because the ramdisk BlockIo is dispatched before
  // UniXNURamDiskDxe installs it, so without this the initrd volume never gets a
  // SimpleFileSystem and payload discovery reports that no payload exists.
  //
  UniXNUConnectAll ();

  UniXNUConfigLoad (ImageHandle, &Config);
  UniXNULog (
    "config: %u entries, %u drivers, %u dt patches, %u acpi tables, %u slices, %u kits loaded, %u skipped",
    (UINT32)Config.EntryCount,
    (UINT32)Config.DriverCount,
    (UINT32)Config.PatchCount,
    (UINT32)Config.AcpiCount,
    (UINT32)Config.SliceCount,
    (UINT32)Config.KitsLoaded,
    (UINT32)Config.KitsSkipped
    );

  UniXNUPublishSlices (&Config);

  //
  // Drivers before the UI: an injected driver may provide the display or
  // the input device the menu needs.
  //
  ZeroMem (&Stats, sizeof (Stats));
  UniXNUInjectDrivers (ImageHandle, &Config, &Stats);
  UniXNUInjectAcpi (&Config, &Stats);

  //
  // Bring-up aid: with no entries the app exits and the platform resets, which
  // clears the panel before the log can be read. Hold the screen instead.
  //
  if (Config.Volume == NULL) {
    UniXNULog ("diag: ---- self check: the payload volume was not read ----");
    DumpRamdiskStatus ();
    DumpInitrd ();
    DumpVolumes ();
    UniXNULog ("diag: holding the screen for 100 s");
    gBS->Stall (100 * 1000 * 1000);
  }

  UniXNUUiInit (&Config, &Ui);

  UnicodeSPrint (
    Ui.Info,
    sizeof (Ui.Info),
    L"drivers %u loaded / %u failed    kits %u    acpi %u",
    (UINT32)Stats.DriversLoaded,
    (UINT32)Stats.DriversFailed,
    (UINT32)Config.KitsLoaded,
    (UINT32)Stats.AcpiInstalled
    );

  Countdown = TRUE;
  for ( ; ;) {
    Index  = UniXNUMenuRun (&Ui, &Config, Countdown);
    Entry  = &Config.Entries[Index];
    BootCopy = *Entry;
    if (Entry->Confirm != NULL) {
      UINTN  Choice;

      if (!UniXNUMenuConfirm (&Ui, Entry, &Choice)) {
        UniXNULog ("menu: entry %u not confirmed", (UINT32)Index);
        UnicodeSPrint (Ui.Notice, sizeof (Ui.Notice), L"'%s' cancelled", Entry->Title);
        Countdown = FALSE;
        continue;
      }

      if (Entry->ConfirmCount > 0) {
        //
        // The chosen option's arguments follow the entry's own, on a copy: the entry itself stays as configured.
        //
        UINTN  Length = (Entry->Args != NULL ? StrLen (Entry->Args) : 0) + 1 + StrLen (Entry->ConfirmArgs[Choice]) + 1;

        BootCopy.Args = AllocateZeroPool (Length * sizeof (CHAR16));
        if (BootCopy.Args != NULL) {
          UnicodeSPrint (BootCopy.Args, Length * sizeof (CHAR16), L"%s %s", Entry->Args != NULL ? Entry->Args : L"", Entry->ConfirmArgs[Choice]);
        } else {
          BootCopy.Args = Entry->Args;
        }
      }
    }

    if ((Entry->Type == UniXNUEntryAction) && (Entry->Action == UniXNUActionTools)) {
      UniXNUMenuRunTools (&Ui, &Config);
      Countdown = FALSE;
      continue;
    }

    Status = UniXNUBootEntry (ImageHandle, &Config, &BootCopy);
    if ((Entry->Type == UniXNUEntryAction) && (Entry->Action == UniXNUActionExit)) {
      return EFI_SUCCESS;
    }

    //
    // The payload returned or failed: back to the menu, without the
    // countdown so a broken default cannot loop on a machine with input.
    //
    UnicodeSPrint (Ui.Notice, sizeof (Ui.Notice), L"'%s' returned: %r", Entry->Title, Status);
    UniXNULog ("menu: entry %u returned %r", (UINT32)Index, Status);
    gBS->SetWatchdogTimer (0, 0, 0, NULL);
    Countdown = FALSE;
  }
}
