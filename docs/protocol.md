# AK820 Pro HID Feature-Report Protocol (reverse-engineered)

**Source:** static RE of `extracted/app/DeviceDriver.exe` (rizin 0.8.2), cross-checked vs `extracted/app/layouts/rgb-keyboard.xml`.
**Date:** 2026-06-29
**Binary:** 32-bit PE32 MFC C++ app, SONiX VID 0x0C45, PIDs 0x8009 / 0x800A / 0xFDFD.

---

## Transport envelope

`HidD_SetFeature(handle, buf, 0x41)` — the third argument is **65 bytes** (0x41), not 64.

| Byte | Meaning |
|------|---------|
| 0 | HID report ID = **0x04** (prepended by OS/driver layer before the 64-byte payload) |
| 1 | **Opcode** — identifies the command type |
| 2..63 | Opcode-specific payload (see per-command tables below) |

> **Note on report ID**: The task brief assumed report_id = 0x00. Disassembly of `fcn.0044eed0` showed `mov word [s], 0x1804` — little-endian 16-bit write — meaning `buf[0] = 0x04`, `buf[1] = 0x18`. The report ID byte forwarded to `HidD_SetFeature` is **0x04**.
>
> **Note on Python transport.py**: The current `send_feature` prepends `b"\x00"` (report_id=0). This must be updated to `b"\x04"` once protocol validation is complete.

Inter-report delay: **35 ms** (from `cmd_delaytime=35` in `rgb-keyboard.xml`).

`HidD_GetFeature` is called via a dynamically loaded function pointer (ptr at `0x0059509c`). No direct CALL xrefs were resolved statically; read-back behavior is described per-command below.

### Alternative bulk transport (screen pixel data)

Screen frame pixel data does NOT use HID feature reports. It uses:

```
DeviceIoControl(handle, 0x000B0192, pixelData, dataSize, NULL, 0, &bytesReturned, NULL)
```

IOCTL `0x000B0192` decoded: DeviceType = 0x0B (keyboard), Function = 0x064, Method = 2 (METHOD_OUT_DIRECT), Access = 0.
Implemented in `fcn.004514e0`. See "LCD / screen commands" section.

---

## Transaction structure

Every multi-step transaction follows this pattern:

```
0x18  (begin / handshake)     ← always first
  ... command-specific reports ...
0x02  (commit / finalize)     ← do_readback=1, always penultimate
0xF0  (save to flash)         ← do_readback=0, last; omitted in read-only paths
```

---

## Opcode table

| Opcode | Name | Used in | Notes |
|--------|------|---------|-------|
| 0x02 | Commit / finalize | all transactions | `do_readback=1`; triggers a `HidD_GetFeature` read-back |
| 0x11 | Key layout upload A | `fcn.00418420` | Used when `flag == 0` |
| 0x13 | Data payload begin | multiple features | `buf[8] = 1` always |
| 0x15 | Lighting block data | `fcn.0042d6f0` | `buf[8]` = block counter; `buf[6..7]` = 0x55AA |
| 0x17 | Pre-settings probe | `fcn.00414060` | Purpose unclear; single use in basic-settings sequence |
| 0x18 | Begin / handshake | all transactions | First report of any sequence |
| 0x19 | Lighting profile begin | `fcn.0042d6f0` | |
| 0x00 | Raw settings payload | `fcn.00414060` | `buf[62..63]` = 0x55AA tail |
| 0x23 | Key layout type select | `fcn.0044ba10` | `buf[4]` = 3 (wired) or 9 (wireless?) |
| 0x27 | Key layout upload B | `fcn.00418420` | Used when `flag != 0`; `buf[8]` = 9 |
| 0x28 | LCD / RTC mode | `fcn.00423940` | `buf[8]` = 1 |
| 0x72 | Firmware chunk | `fcn.00422980` | 4096-byte blocks; `buf[2]` = firmware version byte |
| 0x80 | Media key payload | `fcn.0044b900` | See note on report-ID override below |
| 0xF0 | Save to flash | most write paths | `do_readback=0`; last report in transaction |
| 0xF5 | Screen upload begin | `fcn.0042aee0` | `buf[8]` = 3 or 9 depending on mode |

---

## Settings commands

### Basic settings (fcn.00414060)

Transaction: `0x18` → `0x17` → `0x00` (payload) → `0x02` → `0xF0`

**Opcode 0x00 payload layout:**

| Byte(s) | Value |
|---------|-------|
| 0 | 0x04 (report ID) |
| 1 | 0x00 (opcode) |
| 4 | `fn_switch` byte |
| 8 | `key_respondtime` (integer from XML `_wtoi`, units: ms response time tier) |
| 22 | `sleep_time` |
| 37 | `fn_switch` flag (duplicate) |
| 62..63 | 0x55 0xAA (magic tail) |

### Key layout type select (fcn.0044ba10 / 0x23)

| Byte | Value |
|------|-------|
| 0 | 0x04 |
| 1 | 0x23 |
| 4 | 3 = wired; 9 = wireless (tentative) |

---

## RGB / lighting commands

### Lighting profile begin (fcn.0042d6f0, opcode 0x19)

Transaction: `0x18` → `0x19` → `0x15` (×N blocks) → `0x02` → `0xF0`

**Opcode 0x15 block data:**

| Byte(s) | Value |
|---------|-------|
| 0 | 0x04 |
| 1 | 0x15 |
| 6..7 | 0x55 0xAA |
| 8 | Block counter (increments per report) |
| 9..62 | RGB data for this block |

### RGB mode payload (fcn.0042b100, follows opcode 0x13)

> **Lower confidence:** the field offsets below are from `fcn.0042b100`, which was not cross-corroborated against the confirmed call-site list; treat as tentative pending USB capture.

Sent after a `0x13` data-payload-begin report.

| Byte(s) | Value |
|---------|-------|
| 0 | RGB mode byte (loaded from object+0x804) |
| 1 | Color component low byte |
| 2 | Color component high byte |
| 3 | Color component extended byte |
| 8 | R channel parameter |
| 9 | G channel parameter |
| 10 | B channel parameter |
| 14..15 | 0x55 0xAA |

---

## Key remap commands

### Key layout upload (fcn.00418420)

Two sub-opcodes depending on layout type:

- **Opcode 0x11** (`flag == 0`): standard wired key layout upload
- **Opcode 0x27** (`flag != 0`): alternate upload; `buf[8] = 9`

Both use a bulk `memcpy` of an opaque key-map struct. The exact byte-offset-to-key-index mapping within that struct was not resolved by static RE alone (see Open questions).

### Key index mapping (from rgb-keyboard.xml)

The XML defines 81 keys with `key_index` = `light_index`:

| Row | key_index range |
|-----|----------------|
| F-row | 1–13 |
| Number row | 19–31 |
| Q-row | 37–49 |
| A-row | 55–67 |
| Z-row | 73–85 |
| Bottom row | 91–102 |
| Backspace | 103 |
| Nav cluster | 117–121 |

Selected HID usage codes from the XML (`code` attribute):
- Esc = 0x29, Tab = 0x2B, CapsLock = 0x39
- A = 0x04, B = 0x05, ..., Z = 0x1D
- Space = 0x2C, Enter = 0x28, Backspace = 0x2A
- Left Shift = 0xE1, Right Shift = 0xE5, Left Ctrl = 0xE0

The `key_index` values (1–121, non-contiguous per the row gaps above) appear to be the indices used in remap payload buffers. The exact encoding (which buf byte receives which key_index entry) requires USB capture to confirm.

---

## LCD / screen commands

### Screen upload begin (fcn.0042aee0, opcode 0xF5)

| Byte | Value |
|------|-------|
| 0 | 0x04 |
| 1 | 0xF5 |
| 8 | 3 or 9 (mode selector) |

### Pixel data bulk transfer

Screen frame pixel data is sent via `DeviceIoControl`, NOT via `HidD_SetFeature`.

```
DeviceIoControl(
    handle,
    0x000B0192,    // IOCTL
    pixelData,     // input buffer (raw pixel bytes)
    dataSize,      // size of pixelData
    NULL, 0,
    &bytesReturned,
    NULL
)
```

Screen parameters (from xml): 128×128 pixels, GIF header length = 256 bytes, max frames = 140.

### RTC / LCD contrast (fcn.00423940, opcode 0x28 then dynamic)

Transaction: `0x18` → `0x28` → (RTC payload) → `0x02` → `0xF0`

**RTC/contrast payload layout:**

| Byte | Value |
|------|-------|
| 0 | 0x04 |
| 1 | `LCD_contrast_idx + 1` (1-based contrast index) |
| 2 | 0x5A (magic?) |
| 3 | `year - 2000` (e.g. 2026 → 26) |
| 4 | month (1–12) |
| 5 | minutes (0–59) |
| 6 | hours (0–23) |
| 7 | day (1–31) |
| 8 | seconds (0–59) |
| 10 | `year % 100` |
| 62..63 | 0x55 0xAA |

> **Uncertain:** byte 3 (year-2000) and byte 10 (year%100) yield the same value for 2000–2099 and were not confirmed instruction-by-instruction; one may be a different field (e.g. BCD or century). Confirm via USB capture.

---

## Firmware update

### Firmware chunk (fcn.00422980, opcode 0x72)

Firmware is uploaded in 4096-byte blocks.

| Byte | Value |
|------|-------|
| 0 | 0x04 |
| 1 | 0x72 |
| 2 | Firmware version byte |
| 3..63 | Firmware chunk data (first 61 bytes of block) |

Subsequent reports carry continuation data (exact framing not fully resolved).

---

## Media key commands

### Media key payload (fcn.0044b900)

> **Warning:** This report type has an anomalous `buf[0] = 0x80`. It is unclear whether 0x80 is a distinct HID report ID (separate from the standard 0x04) or whether it is the first payload byte of a report still sent with report_id 0x04. USB capture is needed to resolve this.

Tentative layout:

| Byte | Value |
|------|-------|
| 0 | 0x80 (report ID or first payload byte — see warning above) |
| 9 | Media key configuration byte |
| 14..15 | 0x55 0xAA |

---

## Magic constants

| Value | Meaning |
|-------|---------|
| 0x04 | HID report ID used for all standard feature reports |
| 0x55AA | Tail marker at buf[62..63] (many command types) |
| 0x5A | Byte 2 of RTC/contrast payload (purpose unclear) |
| 35 ms | Inter-report delay (`cmd_delaytime` from XML) |
| 0x41 | Buffer size passed to `HidD_SetFeature` (= 65 bytes) |
| 0x000B0192 | `DeviceIoControl` IOCTL for screen pixel bulk transfer |

---

## Community / cross-check

SONiX (VID 0x0C45) controllers are used across many OEM keyboards (Royal Kludge, Epomaker, Redragon, etc.). The transaction pattern (begin → data → commit → save) and the 0x55AA magic tail are consistent with behavior documented by the `keylight-ajazz` and `RkRgb` community projects for related SONiX firmware. No AJAZZ AK820 Pro-specific open-source tooling was found that independently confirms these exact opcodes; USB capture remains the definitive validation path.

---

## Open questions

The following could not be resolved by static RE alone. Each is a candidate for a USB-capture follow-up pass.

1. **Exact key_index → buffer offset mapping in remap reports (0x11 / 0x27):** Both paths do a bulk `memcpy` of an opaque struct. The precise byte position of each key's HID usage code within the 64-byte report is not recoverable without runtime observation.

2. **0x80 media key report disambiguation:** Whether `buf[0] = 0x80` is a second HID report ID or a payload byte within a 0x04 report.

3. **GIF frame framing over DeviceIoControl:** The 256-byte `gif_headlength` header structure and per-frame boundaries within the bulk data stream were not traced in the binary.

4. **Opcode 0x17 semantics:** Single use in the basic-settings sequence, appearing before the 0x00 payload report. Purpose is unknown; it may be a device-state query ("are you ready?").

5. **HidD_GetFeature call sites:** The function pointer at `0x0059509c` had no direct CALL xrefs resolved by `axt`. It may be called through a vtable or indirect dispatch not traced by static analysis. The read-back response format is therefore unknown.

6. **Report ID discrepancy with transport.py:** Current `transport.py` `send_feature()` prepends `b"\x00"` (report_id=0). The binary uses report_id=0x04. This must be reconciled before any command implementation; USB capture can confirm which value the device accepts.

---

## Phase A discovery — macOS runtime findings (2026-06-29)

Live probing of the connected **2.4G dongle (PID 0xFDFD)** on macOS (hidapi 0.15.0)
via the `ak820 probe` toolkit. Concrete, observed results:

### Interface map (VID 0x0C45, PID 0xFDFD)
| Interface | usage_page | Opens on macOS? | Notes |
|-----------|-----------|-----------------|-------|
| if=3 | `0xff60` | yes | **Config interface** (= `MI_03` in `config.xml`). This is the one used. |
| if=4 | `0xff59` | yes | Second vendor interface — candidate **LCD/screen** channel (for the LCD cycle). |
| if=0/1/2 | `0x0001`/`0x000c`/`0x000d`/`0xffff` | **no — "open failed"** | Standard keyboard/consumer/system collections; seized by macOS. |

### Write vs read
- **Writes succeed at the API level**: `send_feature_report` (SET_REPORT feature) on
  if=3 returns the full 65 bytes for report ids `0x04` and `0x00`, and `hid.write`
  (output report) also returns 65. *No confirmation the device acted on them* — there
  is no ACK.
- **No read channel works.** On if=3 and if=4, all of the following return
  `OSError: read error` for every report id tried (`0x00`–`0x09`, `0x11`, `0x27`) and
  every length (1/8/32/64/65): `get_feature_report` (GET_REPORT feature),
  `get_input_report` (GET_REPORT input). Polling `hid.read()` for an async input
  report after a `0x18` begin yielded **nothing** in 600 ms.

### Consequences (resolves Open Question #5; revises method)
- **There is no read-back / snapshot channel on macOS for this device.** The Windows
  app's `HidD_GetFeature`-based read-back (transaction `0x02 do_readback=1`) does not
  reproduce through macOS hidapi/IOKit here.
- The planned **read-back differential** discovery method is therefore **infeasible on
  macOS**. Remaining ways to confirm a remap: (a) **USB capture in a Windows VM** (exact
  bytes + reveals how/whether the app reads back), or (b) **blind write-and-type** —
  send a guessed remap sequence, physically press the key, observe — which needs an
  operator for every trial and likely a flash save (`0xF0`) per trial to take effect.

### Bug found in `transport.select_interface`
- It prefers `usage_page == 0xFF00`, which **does not exist** on this device (real
  vendor pages are `0xff60` / `0xff59`). It currently selects the correct interface
  (if=3) only by the `candidates[0]` fallback. Should be changed to prefer the
  documented config interface explicitly (e.g. usage_page `0xff60` / `MI_03`).

---

## Phase A discovery — DEFINITIVE BLOCKER: macOS cannot open the config interface (2026-06-29)

After the dongle path failed (no read-back; blind no-save remap and lighting writes had
no observable effect — a clear "set solid green" command did nothing), we tested **wired
USB** (PID 0x8009) and found the root cause.

### Evidence
- `config.xml` declares the config interface as **`MI_00`** (interface 0). On the wired
  device, interface 0 is a **keyboard collection** (`usage_page 0x0001`, `usage 0x0006`).
- **macOS refuses to open `MI_00`** (and `MI_01` consumer/system collections):
  every `hid.open_path` on interfaces 0 and 1 returns **`open failed`**. macOS/IOKit
  exclusively matches keyboard/consumer HID devices to its own driver; a userspace
  process (hidapi) cannot open them.
- The only openable interfaces are the auxiliary **vendor** collections
  (wired: `0xff68` if=2, `0xff13` if=3; dongle: `0xff60` if=3, `0xff59` if=4). These are
  **not** the config channel — writes to them produce no effect and reads error.

### Conclusion
**A userspace HID tool on macOS cannot configure this keyboard's keymap/RGB.** The config
commands must reach `MI_00`, which macOS will not grant to userspace — independent of
cable vs dongle, report id, or report layout. This is an OS access barrier, not a
protocol-knowledge gap; USB capture would document the bytes but still could not send
them on macOS.

### Implications for the project
- **Remap / RGB / general config on macOS via hidapi: not achievable.** (Would work on
  **Linux**, where `hidraw` can open the keyboard interface, or on Windows.)
- **LCD screen may still be feasible on macOS**: the screen used a separate channel
  (Windows `DeviceIoControl`, and a distinct vendor interface — dongle `0xff59` / wired
  `0xff13`/`0xff68`), which macOS *can* open. Whether the screen accepts data there is
  untested and is the one remaining macOS-viable avenue worth probing.

---

## CORRECTION (2026-06-29): config IS reachable on macOS via 0xFF13 — earlier blocker was wrong

The "DEFINITIVE BLOCKER" section above is **incorrect** and retained only for history.
Re-testing with the reference C tool **`hidapitester`** (built against brew hidapi) on the
**wired** keyboard (PID 0x8009) showed:

### Per-interface open results on macOS
| Interface | usagePage | Reports (from report descriptor) | macOS open |
|-----------|-----------|----------------------------------|------------|
| if0 | `0x0001` keyboard | — | **could not open** (OS-claimed) |
| if1 | `0x000C`/`0x0001`/`0xFFFF` | — | **could not open** (OS-claimed) |
| if2 | `0xFF68` | 64-byte **Input** + **4096-byte Output** | **opens** (likely firmware/bulk) |
| if3 | `0xFF13` | 64-byte **Input + Output + Feature** | **opens** ✅ |

Report descriptors (verified):
- if2 `0xFF68`: `06 68 FF 09 61 A1 01  09 62 …95 40 75 08 81 02 (64B input)  09 63 …96 00 10 75 08 91 02 (4096B output)  C0`
- if3 `0xFF13`: `06 13 FF 09 01 A1 01  09 02 …81 02 (64B input)  09 03 91 02 (64B output)  0A 00 FF B1 02 (64B feature)  C0`

### The working framing (this is the fix)
- Reports on these vendor interfaces are **unnumbered → report id `0x00`**, length **64**
  (so a 65-byte buffer including the leading report-id byte).
- `hidapitester --open-path <if3> --length 65 --read-feature 0` → **reads 65 bytes** (all
  zero = empty command/response buffer). Lengths other than 65 fail with `data overrun`.
- Our Python failure was using report id **`0x04`** (correct for the Windows MI_00 path, wrong
  here) and/or talking to the dongle's `0xFF60` interface via the `select_interface` fallback.

### Status
- **`0xFF13` (if3) is an openable, readable vendor command/response interface on macOS.**
  GET_FEATURE works (report id 0, 64-byte). This restores a possible read-back channel.
- **Not yet tested:** whether SET_FEATURE/OUTPUT of a config command on `0xFF13` takes effect
  and changes the GET_FEATURE response (the request→response loop). That is the next probe.
- `transport.select_interface` must target `0xFF13` (wired) explicitly with report id `0x00`,
  not the `0xFF00`/`0x04` assumptions.

---

## CONFIRMED: bidirectional config works on macOS via 0xFF13 (request→response loop)

Controlled write test on the **wired** keyboard, interface **if3 `0xFF13`**, report id `0x00`,
65-byte buffer (1 report-id + 64 payload):

```
baseline GET_FEATURE            -> 00 00 00 00 00 ... (all zero)
SET_FEATURE  00 18 00 ...       -> device accepts the write (opcode 0x18 = begin)
GET_FEATURE (read-back)         -> 00 18 00 00 FF 00 00 ... (NON-ZERO)
```

Interpretation:
- The device **processes `SET_FEATURE` commands and returns a response via `GET_FEATURE`** on
  this interface. The read-back **echoes the opcode** (`0x18` at payload offset 1, i.e. buffer
  byte 1) and sets a **status byte `0xFF` at buffer offset 4** (payload offset 3) — likely an
  ACK / "ready" code.
- This is the `do_readback=1` request/response loop seen in the Windows binary, reproduced on
  macOS. **The read-back differential discovery method is viable here.**

### Confirmed working parameters (macOS, wired PID 0x8009)
- Interface: usagePage **`0xFF13`** (wired if3). Report id **`0x00`** (unnumbered). Payload 64 bytes.
- Read: `GET_FEATURE` with a 65-byte buffer. Write: `SET_FEATURE` with `00` + 64-byte payload.
- Tooling proven with `hidapitester`; the Python `transport`/`select_interface` must be updated
  to target `0xFF13` + report id `0x00` (it currently assumes `0xFF00` + `0x04`).

---

## 0xFF13 channel characterization (2026-06-29)

Live tests on wired `0xFF13` (report id 0x00) via the retargeted Python tooling:
- **GET_FEATURE is a loopback/echo, not device state.** Any SET_FEATURE of `00 <opcode> …`
  reads back as `00 <opcode> 00 00 FF …` — byte 4 is always `0xFF`, even for a garbage
  opcode (`0xAB`). The buffer echoes the command and does not expose the keymap or validate
  the opcode. → automated read-back differential discovery is NOT possible via this buffer.
- **Guessed lighting commands produced no visible effect** (0x19+0x15 flooded block; 0x13+mode
  payload). Inconclusive: could be wrong layout, needs `0xF0` save, or 0xFF13 is not the
  effective config channel.

### Net state
- macOS **access is solved**: `0xFF13` opens, accepts writes, returns reads.
- The blocker is now **unknown exact command byte layouts** (remap, RGB). Recovering them needs
  either (a) a deeper static decompile (Ghidra) of the report-builder functions in
  `DeviceDriver.exe` (Mac-only, no extra hardware), or (b) USB capture of the official tool
  (Windows VM). Blind-guessing layouts with only human visual verification is low-yield.

---

## ✅ WORKING: clock sync confirmed on macOS (2026-06-29)

Clock sync **works on macOS** — verified visually (screen changed to a distinctive 23:44 /
11-22, then re-synced to real local time). This proves full end-to-end control on macOS.

Credit: protocol from the community projects gohv/EPOMAKER-Ajazz-AK820-Pro,
TaxMachine/ajazz-keyboard-software-linux, Aiacos/ajazz-control-center (the user pointed us to
them). Aiacos's note — "envelope alone is a silent no-op; writeFeature + readFeature + delays
make it work" — was the missing handshake.

### The critical framing fix (why our earlier guesses were silent no-ops)
The reference projects use raw libusb where `pkt[0]` is the **first DATA byte of an unnumbered
(report-id 0) feature report**, NOT a HID report id. Via hidapi (macOS), you must send HID
**report id `0x00`** followed by the **full 64-byte packet** (so `pkt[0]`'s 0x04/0x00 survives
as data). Our earlier attempts put the opcode at byte 0 and dropped the 0x04 prefix → off-by-one
+ missing byte → device silently ignored them.

### Working packet framing (macOS, wired PID 0x8009, interface 3 / usagePage 0xFF13)
- Each packet is 64 bytes; on the wire send `bytes([0x00]) + packet64` (hidapi prepends report id 0).
- After each send: ~30 ms delay + a `get_feature` read (handshake; on macOS use length 65). ~120 ms after FINISH.
- **Control packet** = `[0]=0x04, [1]=command, [2]=byte2, [8]=byte8`, rest 0:
  - START   = cmd `0x18`, b2 `0x00`, b8 `0x01`
  - FINISH  = cmd `0xF0`, b2 `0x00`, b8 `0x01`
  - SAVE    = cmd `0x02`, b2 `0x00`, b8 `0x00`
  - time preamble = cmd `0x28`, b2 `0x00`, b8 `0x01`
  - sleep preamble = cmd `0x17`, b2 `0x01`, b8 `0x01`
  - mode (RGB) preamble = cmd `0x13`, b2 `0x00`, b8 `0x01`
  - image preamble = cmd `0x72`, b2 `0x02`, b8 `0x09`
- **Time data packet** (binary values): `[0]=0x00, [1]=0x01, [2]=0x5A, [3]=year-2000, [4]=month,
  [5]=day, [6]=hour, [7]=minute, [8]=second, [10]=0x04, [62]=0xAA, [63]=0x55`.
- **Sleep data packet**: `[8]=minutes-code (1/5/30 => 1/2/3), [62]=0xAA, [63]=0x55`.
- Transaction = START → preamble → data → FINISH(0xF0). (Delimiter order is `AA` at 62, `55` at 63.)

This same framing should unlock RGB lighting, sleep timer, LCD, and remap (next).

---

## LCD image upload — needs libusb, not hidapi (macOS, 2026-06-29)

Clock/sleep/RGB work via HID **feature reports** on interface 3 (`0xFF13`). LCD image upload
is different: the reference (EPOMAKER `usb.rs`) sends the 128x128 RGB565 image as **raw
interrupt-OUT transfers on interface 2** (`0xFF68`, EP 0x03) — 9 chunks of 4123 bytes split
into 64-byte packets (27-byte short packet ends each chunk), with START/preamble(`0x72`)/FINISH
as feature reports on interface 3.

**macOS finding:** `hidapi`'s `write()` to the `0xFF68` interface **blocks/hangs** (verified
with a bounded test, both blocking and non-blocking). hidapi cannot perform the interrupt-OUT
bulk writes that libusb does. → LCD upload on macOS requires a **pyusb/libusb** transport
(claim interface 2, `write_interrupt`), a separate path from the hidapi feature-report tool.
Remap, by contrast, uses feature reports on interface 3 and should work via the existing hidapi
transport like clock/RGB.

Image encoding (for the libusb path): 128x128, **RGB565 little-endian** (`(r>>3)<<11 |
(g>>2)<<5 | (b>>3)`), 32768 bytes, split into 9 x 4123-byte chunks padded with `0xFF`.

### LCD upload: blocked on macOS (both transports) — confirmed
Tested both ways on macOS; neither works for the interrupt-OUT data path on interface 2:
- **hidapi `write()`** to `0xFF68` blocks/hangs at every size (64 / 1024 / 4096 bytes).
- **pyusb/libusb** finds the device and sees iface-2 endpoints (`0x03` OUT, `0x84` IN), but
  `claim_interface(2)` / `detach_kernel_driver(2)` fail with **`Errno 13 access denied`** —
  macOS IOKit holds the HID interface and won't release it to userspace without root/kernel
  privileges.

**Conclusion:** LCD image upload is **not achievable on macOS** from a normal userspace tool.
It would require root + libusb device capture, or a DriverKit driver — out of scope for a bare
script. (It works on Linux, where `hidraw`/libusb can claim interface 2.) All feature-report
features — **identify, sync-clock, set-sleep, set-rgb, and remap (next)** — are unaffected,
since they use interface 3's feature reports.

---

## Dongle (2.4 GHz) NOT supported for config — tested (2026-06-30)

Tested the 2.4 GHz dongle (PID `0xFDFD`) with the corrected framing that works wired:
- Dongle config interface is `0xFF60` (if3 / `MI_03`), not `0xFF13`.
- Handshake **send** succeeds, but `get_feature` read-back **errors** (`read error`) — unlike
  wired `0xFF13`, which echoes cleanly.
- A full clock-sync transaction sent over `0xFF60` had **no effect** (screen kept its own
  running time, not the distinctive value sent). Commands are accepted at the API level but
  do not reach the keyboard over RF.

**Conclusion:** configuration works over the **wired USB cable only** (`0xFF13`). The dongle's
RF-forwarding protocol is different and was not cracked; not needed since the cable works.

---

## Key remap analysis (2026-06-30) — harder than the other features

- **No reference project implements remap.** gohv/EPOMAKER and TaxMachine cover lighting,
  sleep, clock, GIF only; Aiacos lists per-key remap as an unbuilt feature. Nothing to port.
- **Binary analysis** (`fcn.00418420`, rizin): remap uses the same transaction envelope
  (`START 0x18 → opcode → ... → FINISH`), opcode **`0x11` wired / `0x27` wireless**
  (`mov 0x11 / mov 0x27 / cmovne`). But it is a **loop that uploads the entire key table**:
  it iterates the app's per-key binding objects (vector at `obj+0x7f8`, count at `obj+0x820`)
  and packs fields (`+0x4`, `+0xd`, `+0x18`, ...) into a ~780-byte (`0x30c`) buffer sent as
  multiple 64-byte reports. Not a simple per-key command.
- **Consequence:** the exact per-key byte layout is not cheaply recoverable. Best paths:
  (a) **USB capture** of a single-key remap in the Windows app (shows exactly which bytes
  change — most reliable for remap), or (b) deep static RE tracing the packing loop
  (time-intensive, uncertain). Verification needs write-and-type (no usable read-back), and a
  wrong full-table write risks scrambling all keys (factory-reset recoverable).
- Clock/RGB/sleep shipped because they are small fixed-layout packets; remap is not.
