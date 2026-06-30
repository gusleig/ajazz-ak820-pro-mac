# Key remap — research summary (open problem)

Everything except **key remapping** works on macOS (clock, RGB, sleep, recover). This
documents exactly what remap needs, what we tried, and where to look — so the remaining
gap can be researched efficiently.

## The device

- **AJAZZ AK820 Pro** (ANSI), SONiX MCU (reported as **Sonix SN32F299** by Aiacos), same
  command family as the **AK980 Pro** / AK680 / AK510.
- USB IDs: **VID `0x0C45`**, **PID `0x8009`** (wired). Configuration works over the **wired
  USB cable only** (Bluetooth and the 2.4 GHz dongle don't expose the control channel on macOS).
- **Not** a VIA/QMK keyboard — it uses AJAZZ's proprietary HID protocol.

## The transport is SOLVED (this is the important part)

We can fully drive the keyboard from macOS on the **control interface 3 / usage page `0xFF13`**
using HID **feature reports** with this framing:

- Wire buffer = HID **report id `0x00`** + a **64-byte packet**.
- Control packets: `packet[0]=0x04`, `packet[1]=command`, params follow.
- After each send: ~30 ms delay + a `GET_FEATURE` read (handshake — required, else silent no-op).
- Most config is wrapped in a transaction: **`START 0x18` → preamble → data → `FINISH 0xF0`**.

This exact method is **confirmed working** for clock sync (`0x28`), RGB (`0x13` + mode data),
sleep (`0x17`), and battery query (`0x20/0x01`). So remap is *only* a question of the right
**command bytes** — the channel itself is proven.

## What remap needs — two candidate protocols

### A) Per-key command `0x05` (Aiacos AK680/AK510 family) — TRIED, did NOT work
From `Aiacos/ajazz-control-center` (`proprietary_protocol.hpp`):
```
setKeycode: [0x04, 0x05, layer, row, col, keycode_hi, keycode_lo]   (keycode = HID usage, big-endian)
commit:     [0x04, 0x0E, ...]                                       (CmdCommitEeprom)
```
- We sent this for **Right Ctrl (row 5, col 14) → B (0x05)**, both **bare** and wrapped in
  `START/FINISH`, as feature reports on `0xFF13`. **No effect** — Right Ctrl still acts as Ctrl.
- Why it likely fails: Aiacos's backend is the **AK680/AK510 family format, explicitly
  "not field-confirmed"** on this board — and we already know their **RGB** format (`0x08`/`0x09`)
  is *different* from what actually works on the AK820 Pro (the `0x13`-based gohv/TaxMachine
  format). So the `0x05` per-key command is probably **not implemented in AK820 Pro firmware**.

### B) Full key-table upload `0x11`/`0x27` (official AJAZZ Windows app) — NOT yet decoded
From disassembling the official `DeviceDriver.exe` (`fcn.00418420`, rizin):
- Opcode **`0x11`** wired / **`0x27`** wireless, inside the `START 0x18 → … → FINISH` envelope.
- It is **not per-key** — it's a loop that uploads the **entire key table** (~780-byte / `0x30c`
  buffer, sent as multiple 64-byte reports), packing fields out of the app's per-key binding objects.
- We could **not cheaply extract** the exact per-key byte offsets from static RE (the packing loop
  is large and indirect). This is the format the AK820 Pro actually uses.

## What we've tried (all on the confirmed `0xFF13` feature-report channel)

| Attempt | Result |
|---|---|
| `0x05` per-key (Ctrl_R→B), bare | no effect |
| `0x05` per-key, wrapped in `START`/`commit 0x0E`/`FINISH` | no effect |

(Verification is by physically pressing the key — there's no usable read-back of the keymap.)

## The open question

**What exact bytes does the AK820 Pro accept to remap a key?** Almost certainly the
full-table `0x11`/`0x27` format. We need either its per-key byte layout, or any confirmed
per-key command this firmware honors.

## Most reliable way to get it: USB capture

Capture the **official Windows app** remapping a single key and diff the bytes. A guide is in
[`USB-CAPTURE-GUIDE.md`](USB-CAPTURE-GUIDE.md). Capturing **2–3 single-key remaps**
(different keys → different targets) + a reset lets the offsets be decoded by diffing.

## Research leads / search terms

- "AJAZZ AK820 Pro key remap / keymap HID protocol", "0c45:8009 remap capture"
- "SONiX SN32F299 HID keymap command", "Sonix keyboard 0x11 keymap report"
- AJAZZ family captures for **AK680 / AK820 (non-Pro) / AK980 Pro** remap — the table format may match
- Projects checked (none implement remap): `gohv/EPOMAKER-Ajazz-AK820-Pro`,
  `TaxMachine/ajazz-keyboard-software-linux`, `Aiacos/ajazz-control-center`
  (lists per-key remap as an **unbuilt** feature), `KyleBoyer/TFTTimeSync` (clock only)
- Whether the keyboard has any **VIA/Vial**-style alternate mode (unlikely, but would make remap trivial)

## If a layout is found

Implement `ak820 remap --key <name> --to <name>` (+ `--reset`, `--dry-run`) using the existing
`0xFF13` feature-report transport and the `row/col` + HID `code` already parsed from
`extracted/app/layouts/rgb-keyboard.xml` by `ak820/keymap.py`. Verify by typing.

---

## Update (2026-06-30): tried wsclx/ak820pro-modder's keymap protocol — no response on our device via hidapi

The modder uses a **different command family** ("online-driver"): an `0xAA`-magic frame
(`[0xAA, cmd, size, addr_lo, addr_hi, 0, last, 0, payload…]`), report id 0, with
**GET_KEY=18 / SET_KEY=34**, reading the **128×4-byte (512 B) table** in 56-byte chunks via
**output reports out + input reports back** (response magic `0x55`). Slot for an ordinary key =
`[2, 0, hid_usage, 0]` (so "type B" = `02 00 05 00`, as expected).

**Tested exhaustively on our wired AK820 Pro via Python hidapi — GET_KEY never responds:**
- Our device exposes usage pages `0xFF13` + `0xFF68` (NOT `0xFF67` like the modder's device —
  different firmware revision).
- `0xFF13` (if3): output-write of the GET_KEY frame does not block, but **no input report ever
  comes back** (tried 1.5 s waits, after COMMUNICATION_START, cross-interface). A feature read
  only **echoes** the frame (`00 aa 12 38 ff…`) — the same generic echo the clock command gives;
  the device does not process `0xAA` here.
- `0xFF68` (if2): **output writes block/hang** on macOS (same wall as LCD).
- Aiacos per-key `0x05` (tried earlier): no effect.

**Why the modder works elsewhere but not for us here:** its keymap path relies on
**output+input reports** on a control interface (`0xFF67`) our firmware doesn't expose; on our
interfaces, the feature channel (`0xFF13`) only echoes the `0xAA` frame and the output channel
(`0xFF68`) blocks under macOS hidapi. This is the same macOS output-report limitation that
blocks LCD.

### Net conclusion for remap on our device
- The **`0xAA` online-driver keymap protocol does not respond** on this keyboard via Python
  hidapi on macOS.
- The path most likely to work on **our** device is the **official app's `0x11`/`0x27`
  full-table remap sent as FEATURE reports on `0xFF13`** — the *same channel* that already
  works for clock/RGB/sleep. We only lack the table byte-layout → **USB capture of the official
  app remapping one key** remains the reliable way to get it.
- Alternatively, a **WebHID** approach (Chrome/Tauri, as the modder uses) may reach the
  output/input keymap channel where Python hidapi cannot — worth trying the modder app itself
  on macOS, or a WebHID page, if avoiding a Windows capture is preferred.

---

## Update (2026-06-30 #2): runbook's output-report path tested — definitively negative

Per `ak820_pro_macos_remap_runbook.md` Step 2 (try `0xAA` keymap as **OUTPUT reports**, not
feature reports), tested rigorously on the wired board:
- **No `0xFF67`** interface exists (usage pages are `0x1, 0xc, 0xFF13, 0xFF68, 0xFFFF`).
- `0xAA` commands as **output reports on `0xFF13`** — `GET_DEVICE_INFO (0x10)`, `GET_KEY (0x12)`,
  `GET_FN_KEY (0x16)`, `GET_GAME_MODE (0x11)` — **all return no input report** (writes don't
  block; the device simply never replies with a `0x55` frame).

**Conclusion:** the online-driver `0xAA` protocol is **not implemented on this firmware** over
any macOS-accessible interface. Runbook decision-tree steps 1–2 are exhausted (negative).
Next per the runbook: **(Step 5) run `ak820pro-modder` directly** to see if the purpose-built
app can read the keymap on this board/firmware on macOS — if it can, copy its exact transport;
if it can't, the firmware differs and the only path is **(Step 6) capture the official Windows
driver** (prefer API hooks on `HidD_SetFeature`, baseline/change/restore) and **replay** the
`0x11`/`0x27` feature-report sequence on `0xFF13` (the channel proven for clock/RGB).

---

## Update (2026-06-30 #3): built & ran ak820pro-modder's CLI on this board — same macOS wall

Installed Rust, built `ak820pro-modder`'s `ak820-cli` (v0.7.0-beta) from source, ran it
against the wired keyboard on macOS:
- `ak820 list` → sees our 9 interfaces (`0xFF13`, `0xFF68`, …); **no `0xFF67`** (their docs'
  control endpoint).
- `ak820 probe` → opens **interface 2 / `0xFF68`** as the control interface, reports
  "Connected: true" (open only — no I/O yet).
- `ak820 info` (reads firmware/battery/profile via the `0xAA` protocol) →
  **`Error: IOHIDDeviceSetReport failed: (0xE00002D6) I/O Timeout`** writing to `0xFF68`.

**Conclusion:** the modder tool **cannot talk to this keyboard either** — its control protocol
writes to `0xFF68`, which **times out at the macOS IOKit layer** on our board (the same wall our
Python `write()` hit). It uses Rust hidapi (the GUI shares this backend), so the GUI fails the
same way. It works on devices whose control interface is reachable (firmware 1.07 exposes a
working endpoint); our firmware does not. This **closes the "run the modder" avenue**.

Net: the only remaining remap path on this board is the official app's `0x11`/`0x27` full-table
remap over **FEATURE reports on `0xFF13`** (the channel that works for clock/RGB) → **USB capture
→ `ak820 replay` → decode**. The replay harness is built and verified.
