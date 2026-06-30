# USB capture guide — recovering the key-remap protocol

Goal: capture exactly what the **official Windows AJAZZ software** sends over USB when you
remap a single key, so we can decode the per-key byte layout and implement `ak820 remap` on
macOS. (Clock/RGB/sleep are already done; remap is the one feature with no public protocol.)

You don't need to understand the bytes — just follow the steps, then hand the capture back
and I'll decode it.

---

## 1. Where to run it

You need Windows with the keyboard attached **by USB cable** and the official AJAZZ software
installed.

- **Easiest: a real Windows PC.** If you have access to one, use it — no VM/passthrough hassle.
- **Otherwise: a Windows VM on your Mac** with USB passthrough:
  - **VMware Fusion** (free for personal use) or **Parallels** — both support attaching a USB
    device to the VM. Apple Silicon needs a Windows-on-ARM VM; the AJAZZ app is x86 but runs
    under Windows ARM emulation.
  - In the VM, **connect the keyboard to the VM** (VM menu → USB → connect the "AK820"/SONiX
    device). Confirm Windows sees it and the AJAZZ app detects it.

Install the official software (the same `.exe` we started from:
`AJAZZ_AK820 Pro_..._V1.0.0.5.exe`) in Windows and confirm it can change the keyboard
(e.g. change a color) before capturing.

## 2. Install the capture tools (Windows)

1. Install **Wireshark** (https://www.wireshark.org/) — during setup, **check "Install USBPcap"**
   (the USB capture driver). Reboot if it asks.
2. Launch Wireshark. You should see capture interfaces named **`USBPcap1`, `USBPcap2`, …**
   (one per USB root hub).

## 3. Find which USBPcap interface has the keyboard

1. In Wireshark, double-click each `USBPcapN` and watch for traffic when you press keys /
   click in the AJAZZ app. The one that shows activity tied to the keyboard is the one to use.
2. Tip: the device is **VID `0x0c45`** (SONiX). You can confirm in Windows Device Manager →
   the keyboard → Details → Hardware Ids (`VID_0C45&PID_8009`).

## 4. Capture a single-key remap

Do these **one at a time**, and write down exactly what you changed each time:

1. Start capturing on the right `USBPcapN` interface (click the shark-fin / blue start button).
2. In the AJAZZ app, open the **key remap** screen.
3. Remap **ONE** key to **ONE** clearly-named target, then click **Apply/Save**. Suggested:
   - **Capture A:** `Right Ctrl` → `B`
   - **Capture B:** `Caps Lock` → `F1`
   - **Capture C:** restore defaults / reset the remap (if the app has that button)
4. Stop the capture (red square) right after Apply finishes.
5. Save each capture: **File → Save As** → `capture-A.pcapng`, `capture-B.pcapng`, etc.

Doing 2–3 captures with **different keys → different targets** lets me diff them and find
where each key's code lands in the report. Capture C (reset) shows the default table.

> Keep each capture short — just the moment around clicking Apply — so there's little noise.

## 5. Narrow it down in Wireshark (optional but helpful)

Apply this display filter to show only the control writes we care about (HID SET_REPORT):

```
usb.bmRequestType == 0x21 && usb.setup.bRequest == 0x09
```

You should see a burst of packets. The ones we want carry 64-byte payloads beginning with
`04 18` (start), `04 11` or `04 27` (the remap opcode), some data packets, and `04 f0`
(finish) — the same envelope our working features use.

## 6. What to send back to me

Any **one** of these works (in order of preference):

1. **Best — the raw capture files.** Save `capture-A.pcapng` / `-B` / `-C` into this project
   folder (anywhere under `ajazz_ak820pro/`). Tell me the filenames and exactly which
   key→target each one was. I'll parse them directly.
2. **Or — exported hex.** In Wireshark, with the filter applied: select the SET_REPORT
   packets → right-click → **Copy → … as Hex Stream** (or **File → Export Packet Dissections
   → As Plain Text** with "bytes" included), and paste it to me, noting the key→target.
3. **Or — `tshark` one-liner** (if you prefer the command line in Windows), which dumps just
   the outgoing HID report bytes:
   ```
   tshark -r capture-A.pcapng -Y "usb.bmRequestType==0x21 && usb.setup.bRequest==0x09" -T fields -e usb.capdata
   ```
   Paste the output + which key→target it was.

## 6b. Replaying a capture on macOS (`ak820 replay`)

The CLI can **replay** a captured packet sequence directly on macOS via the working
`0xFF13` feature channel — so once you capture the official driver remapping a key, we can
replay those exact bytes and confirm they work *before* decoding the layout. This is already
built and verified (we replayed a known clock-sync trace and the screen changed).

Trace format — one packet per line (file `whatever.jsonl` or `.hex`):

```jsonl
{"data": "04 11 00 ...", "type": "feature", "report_id": 0, "delay_ms": 30}
```
or just hex per line (defaults to a feature report, report id 0):
```
04 11 00 ...
```
`data` is the report **payload** (the 64 bytes after the report-id byte). For a Windows
capture, the buffer's leading `04` is a *data* byte — keep it in `data` and leave
`report_id` at `0` (that's the macOS framing we proved). Comments (`#`) and blank lines are ok.

Run it:
```bash
ak820 replay mytrace.jsonl --dry-run     # print packets, send nothing
ak820 replay mytrace.jsonl               # send them to the keyboard
```

So the capture→replay loop is: capture one remap → convert the SET_FEATURE writes to a
trace file (payload hex per line) → `ak820 replay` → press the key to confirm. Once a replay
remaps a key, those bytes are the spec to decode into `ak820 remap`.

## 7. Then what

From the diffs between captures A/B/C I'll work out:
- the remap opcode and transaction shape (we expect `0x11`/`0x27` + START/FINISH),
- how a key is addressed (by `key_index`? position?) and where its target HID code goes,
- whether it's a full-table upload or per-key.

Then I'll implement `ak820 remap --key <name> --to <name>` (+ `--reset`, `--dry-run`),
add tests against the captured bytes, and we'll verify by physically pressing the remapped
key. Settings persist to onboard memory, so it'll work over Bluetooth afterward.

## Safety notes

- Capturing is **read-only** — Wireshark only observes traffic; it changes nothing.
- The remaps you do in the official Windows app are real (they persist), but you can reset
  them in the app afterward, or with our `ak820 recover` / a factory reset.
