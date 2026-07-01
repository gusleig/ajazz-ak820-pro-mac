# Discovery log — how this tool was reverse-engineered

The story behind the code: the path we took, the walls we hit, and the learnings — so the
next person (maybe future you) doesn't re-derive the dead ends. For the byte-level protocol
see [`protocol.md`](protocol.md); for the remaining remap gap see
[`REMAP-RESEARCH.md`](REMAP-RESEARCH.md).

## The arc

1. **Start:** a Windows-only installer (`AJAZZ_AK820 Pro_…_V1.0.0.5.exe`) and a goal — configure
   the keyboard from macOS.
2. **Unpack + static RE:** the installer (Inno Setup) wraps a native MFC app, `DeviceDriver.exe`,
   that drives a **SONiX** keyboard (`VID 0x0C45`) via HID feature reports. `rizin` recovered
   opcodes and the transaction shape (`START 0x18 → … → FINISH 0xF0`), plus the key layout XML.
3. **Foundation:** a small Python package (`ak820/`) using `hidapi` — device enumeration,
   transport, and a read-only `identify`. It talked to the real keyboard on the first try.
4. **The wrong conclusion:** early live testing said writes did nothing and reads errored, and I
   concluded *"macOS structurally can't configure this keyboard"* — the config interface (`MI_00`)
   is OS-locked. **This was wrong**, and it's the most important wrong turn in the log.
5. **The unlock:** `hidapitester` (a suggestion) showed a vendor interface macOS *can* open
   (`0xFF13`), and community projects (gohv, TaxMachine, Aiacos) provided the exact command bytes.
6. **The fix:** one framing detail made everything work (below). Clock sync landed first —
   verified on the screen — then RGB, sleep, recover, and a replay harness.

## Key insight moments

- **The report-id framing fix (the whole ballgame).** The reference projects use raw libusb
  where a control packet's leading `0x04` is a *data* byte of an **unnumbered (report id 0)**
  feature report. Via hidapi you must send **report id `0x00` + the full 64-byte packet**. Every
  earlier attempt put the opcode at byte 0 and dropped the `0x04`, so the device **silently
  ignored** well-formed-looking packets. Off-by-one → total silence.
- **The handshake is required.** After each write, a short delay + a `GET_FEATURE` read; without
  it the command is a silent no-op (Aiacos's note, confirmed here).
- **`0xFF` at byte 4 wasn't noise — it was data.** The battery byte reads `0xFF` = "wired/full."
  We first mistook it for a constant echo marker; it's the real status byte.
- **Reference implementations beat blind guessing.** Weeks of guessing bytes collapsed into an
  afternoon once we read code that already knew the wire format.

## Blockers

| Blocker | Status | Why |
|---|---|---|
| Bluetooth config | ✗ impossible | The vendor control channel isn't exposed in BT mode (the app itself says so). |
| 2.4 GHz dongle config | ✗ doesn't work | Dongle uses a different interface (`0xFF60`); writes don't reach the keyboard over RF. **Wired USB only.** |
| LCD image upload | ✗ blocked on macOS | Image data needs interrupt-OUT on `0xFF68`; hidapi `write()` hangs and libusb can't claim the interface (`access denied`). Works on Linux. |
| Key remap | ⚠ open | The board uses the official full-table `0x11/0x27` format over feature reports; we don't have the byte layout yet. Needs a USB capture → replay. |
| Everything else | ✓ working | Clock, RGB, sleep, recover — feature reports on `0xFF13`. |

## Dead ends we ruled out (so you don't repeat them)

- **Aiacos per-key `0x05`** (`setKeycode` + commit `0x0E`): sent bare and enveloped — **no effect**.
  It's an AK680/AK510-family format; this firmware doesn't honor it. (Their RGB format also
  differs from what actually works here.)
- **The `ak820pro-modder` `0xAA` keymap protocol** (GET_KEY/SET_KEY): our board exposes `0xFF13` +
  `0xFF68` (not their `0xFF67`). On `0xFF13` it only *echoes*; on `0xFF68` writes time out. We even
  **built and ran their own Rust CLI** against the keyboard — its `info` fails with
  `IOHIDDeviceSetReport … I/O Timeout` on `0xFF68`. Same wall, different tool.
- **The "WebHID will save us" hope:** the modder's Tauri app uses Rust hidapi (WKWebView has no
  WebHID), so it's the same transport we already exhausted — not a way around the macOS wall.

## Meta-learnings

- **Verify every write on real hardware** — the screen and RGB gave instant ground truth; a
  "successful" API call means nothing on this device (writes return OK yet do nothing).
- **A silent no-op usually means framing, not logic** — report id, offsets, and delimiters first.
- **macOS locks down HID.** Keyboard/consumer interfaces can't be opened at all; some vendor
  interfaces accept feature reports but hang on output reports. This shaped which features are
  possible (feature-report features work; bulk/output-report features don't).
- **Keep an honest record of wrong conclusions.** The "macOS is blocked" call was committed to the
  docs and then *corrected* in the docs — that trail is more useful than a clean-looking lie.

## Resuming: how to finish key remap

1. On Windows, capture the official app remapping one key (API hook on `HidD_SetFeature`, or
   USBPcap) — see [`USB-CAPTURE-GUIDE.md`](USB-CAPTURE-GUIDE.md). Capture baseline → change → restore.
2. Convert the `SET_FEATURE` writes to a trace file (payload hex per line).
3. `ak820 replay trace.jsonl` on macOS (feature reports on `0xFF13` — the proven channel) and press
   the key to confirm it remapped.
4. Diff baseline vs. change to decode the per-key layout, then implement `ak820 remap`.

The replay harness is built and hardware-verified (we replayed a clock-sync trace and the screen
followed). The only missing input is the capture.
