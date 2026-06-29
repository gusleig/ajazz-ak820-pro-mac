# AJAZZ AK820 Pro — macOS Configuration Tool: Design

**Date:** 2026-06-29
**Status:** Approved (pending spec review)

## 1. Goal

Build a "bare" macOS configuration tool for the AJAZZ AK820 Pro (ANSI) keyboard,
replacing the Windows-only official tool (`DeviceDriver.exe`). Target features:
**key remapping, RGB lighting, and the 0.85" LCD screen**.

## 2. Findings from the Windows installer

Source: `AJAZZ_AK820 Pro_三模_0.85英寸彩屏_RGB_V1.0.0.5.exe`
(Inno Setup installer → extracted to `extracted/app/`).

| Item | Finding |
|---|---|
| App type | Native **MFC C++** (`DeviceDriver.exe`, 1.72 MiB) + `mfc140u.dll` |
| Chip vendor | **SONiX** — USB `VID 0x0C45` |
| Config transport | USB (`PID 8009`/`800A`, interface `MI_00`) **or** 2.4G dongle (`PID FDFD`, `MI_03`) |
| Protocol | 64-byte vendor **HID feature reports** via `HidD_SetFeature` / `HidD_GetFeature` |
| Assets already extracted | `config.xml` (device/VID/PID table), `layouts/rgb-keyboard.xml` (full keymap: `key_index`, `light_index`, HID codes, 6×22 grid), `language/*.lan` (feature labels) |
| Screen specs | 128×128, `gif_headlength=256`, `gif_maxframes=140`, `gif_count=1` |
| Light specs | `default_mode=11`, `brightness_max=5`, `speed_max=5` |

### Hard constraint: no Bluetooth configuration

The official app does **not** support configuration over Bluetooth. Confirmed by the
app's own English string (`language/1033.lan`, id 62):

> "keyboard settings are not supported in Bluetooth mode for now. Please use the USB
> or 2.4 GHz connection for the keyboard setting."

In BT mode the keyboard exposes only the standard HID keyboard interface — the vendor
report channel (`MI_00`/`MI_03`) is absent. **Decision:** the tool configures over a
USB-C cable or the 2.4G dongle. Settings persist to onboard memory, so the keyboard can
then be used normally over Bluetooth.

## 3. Deliverables

- **(A) Protocol spec** (`docs/protocol.md`) — reverse-engineered 64-byte report formats.
- **(B) macOS tool** — Python + `hidapi`, sends those reports.

B is built incrementally as A reveals each command.

## 4. Reverse-engineering method (static)

1. Install **rizin/radare2** (`brew install rizin`; lightweight, scriptable, has a decompiler).
   Open `DeviceDriver.exe`. (Ghidra remains a fallback if deeper decompilation is needed.)
2. **Anchor on `HidD_SetFeature` / `HidD_GetFeature`** call sites — every report is built
   immediately before these. Decompile outward.
3. For each feature recover: **report ID, opcode, sub-index/offset, payload encoding, checksum**.
4. Cross-reference with `rgb-keyboard.xml` (`key_index`/`light_index`) to decode index ordering
   for remap and per-key RGB.
5. Quick community cross-check on SONiX `0x0C45` keyboards to validate findings (secondary).
6. Record everything in `docs/protocol.md`.

## 5. macOS tool architecture

Library: **`hidapi`** (cross-platform analog of the Windows `HidD_*` calls; uses macOS
IOHIDManager). Language: **Python** (`hid` binding) for an easy-to-iterate script.

Modules — each with one clear job:

| Module | Responsibility | Depends on |
|---|---|---|
| `transport.py` | Find/open device (VID `0x0C45`, PID `8009`/`800A`/`FDFD`, correct usage page); send/recv feature reports | `hidapi` |
| `keymap.py` | Parse `rgb-keyboard.xml` → `key_index ↔ HID code` tables | layout XML |
| `rgb.py` | Build RGB reports per spec | `transport`, protocol spec |
| `remap.py` | Build key-remap reports (incl. Fn layer) | `transport`, `keymap`, spec |
| `lcd.py` | Encode/upload 128×128 image/GIF to the screen | `transport`, spec |
| `ak820.py` | CLI: `rgb`, `remap`, `lcd` subcommands | all above |

Each module is testable in isolation: report-builders are pure functions
(args → bytes) verifiable against captured/known-good reports without hardware.

## 6. Build order (de-risk first, hardest last)

- **Phase 0 — Transport + read-only.** Open device; read firmware/battery/identity via
  `GetFeature`. Proves communication before any write. Safe.
- **Phase 1 — RGB** (simplest write): mode, color, brightness, speed.
- **Phase 2 — Key remapping** (incl. Fn layer).
- **Phase 3 — LCD screen** (hardest: 128×128, ≤140 frames, header encoding).

## 7. Safety

- Hardware persists state → **read-back verification** (`GetFeature` after each write).
- Phase 0 is strictly read-only.
- **No firmware-flash / bootloader commands** are touched.

## 8. Open questions / risks

- Whether the vendor HID interface is reachable on macOS over the 2.4G dongle the same way
  as wired USB (usage page / interface enumeration may differ). Phase 0 resolves this.
- LCD image encoding is the highest-uncertainty piece; may need its own RE sub-pass.
- Static RE of MFC C++ is slower than traffic capture; if it stalls, fallback is USB
  capture in a Windows VM (not currently available).
