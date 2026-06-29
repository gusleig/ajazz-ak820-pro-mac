# AK820 Pro — Key Remap (via live experimentation): Design

**Date:** 2026-06-29
**Branch:** `feat/remap-lcd`
**Status:** Approved (pending spec review)
**Builds on:** the foundation branch (`ak820/` package: `keymap.py`, `transport.py`, `cli.py`) and `docs/protocol.md`.

## 1. Goal

Add key remapping to the `ak820` macOS tool: reassign what a physical key sends.
The exact remap report byte-layout is unknown from static RE (the binary does an
opaque `memcpy`), so this cycle first **discovers** the layout by safe live
experimentation against the real keyboard, then **implements** remap on the
confirmed layout.

LCD is explicitly out of scope here — it gets its own spec/plan cycle next.

## 2. What we already know (from `docs/protocol.md`)

- Transport: 64-byte HID feature reports; the binary uses **report id `0x04`**
  (our current `transport.send_feature` wrongly prepends `0x00` — must be fixed).
  Buffer to `HidD_SetFeature` is 65 bytes (1 report-id + 64 payload).
- Transaction framing: `0x18` (begin) → command reports → `0x02` (commit,
  `do_readback=1`) → `0xF0` (save to flash). `0x55AA` tail marker at `buf[62..63]`.
- Remap opcodes: **`0x11`** (wired layout) / **`0x27`** (wireless; `buf[8]=9`),
  selected by a flag. Inter-report delay 35 ms.
- Keymap (`extracted/app/layouts/rgb-keyboard.xml`, parsed by `keymap.py`):
  81 keys, each with a `key_index` (1..121, non-contiguous) and an HID usage
  `code`. The `key_index` values are believed to index the remap payload.

## 3. Unknowns this cycle must resolve

1. **Report id**: confirm `0x04` (vs `0x00`) is what the device accepts.
2. **Remap payload layout**: which payload byte(s) hold each key's target, how a
   key is addressed (by `key_index`? by row/col? by position?), and the per-entry
   encoding (single HID usage byte? modifier+usage? a 4-byte record?).
3. **Wired vs wireless opcode**: whether `0x11` or `0x27` applies when connected
   via the 2.4G dongle.
4. **Read-back format**: whether `get_feature` returns the current key table
   (enables the differential method).

These resolutions are written back into `docs/protocol.md` as Phase A's deliverable.

## 4. Discovery method (Phase A): read-back differential, typed-key confirmation

Recommended path, with a fallback:

1. **Confirm transport.** Send only `0x18` (begin handshake — the most benign op)
   with report id `0x04`; read back; observe whether the device ACKs. If `0x04`
   yields nothing, retry `0x00`. Record which works. No `0x02`/`0xF0` sent.
2. **Snapshot.** Probe `get_feature` across plausible report ids to find one that
   returns a stable, structured buffer (the current key table). Save raw bytes to
   a backup file. This is the restore point.
3. **Differential discovery.** Write a single hypothesized remap entry (e.g. map
   `CapsLock`→`LCtrl`), read back, and diff against the snapshot to locate which
   bytes changed and how the target/identity are encoded. Iterate over a few keys
   to confirm the addressing scheme (`key_index` vs position) and per-entry size.
   Crucially: **do not send `0xF0` (save) until a read-back confirms the intended
   bytes.**
4. **Typed confirmation (fallback + final proof).** Apply one unambiguous remap,
   have the operator press the key, confirm the emitted character. This is the
   ground-truth backstop if read-back is unavailable or ambiguous.
5. **Restore.** Write the snapshot back; verify the table matches the original.

**Safety invariants (apply to every experimental write):**
- Snapshot exists before any write.
- Every write is followed by a `get_feature` read-back.
- `0xF0` (save-to-flash) is sent only after read-back matches intent.
- Remap is onboard config, not firmware — recoverable via factory reset
  (documented in `docs/protocol.md`). No firmware/bootloader opcodes touched.
- `--dry-run` prints report bytes and sends nothing.

## 5. Components

| File | Responsibility | Depends on |
|---|---|---|
| `ak820/protocol.py` | Transaction primitives: report-id `0x04`, `begin()/commit()/save()` framing, `0x55AA` tail, report assembly; all `dry_run`-aware. Houses the corrected report-id/return-value/`RuntimeError` fixes deferred from the foundation. | `transport` |
| `ak820/probe.py` | Discovery harness: `snapshot()`, `restore()`, `send_and_readback()` with logging, byte-diff helper. Used only during Phase A. | `protocol`, `transport` |
| `ak820/remap.py` | Pure builders: `build_remap_report(keymap, key_name, target_name) -> bytes` and table encode/decode, per the confirmed layout. | `keymap`, `protocol` |
| `ak820/cli.py` | Add `remap` subcommand (`--key/--to`, `--reset`, `--show`, `--dry-run`) and a dev `probe` subcommand. | `remap`, `probe` |

Each report-builder is a pure function (args → bytes), testable without hardware.

## 6. Data flow

`ak820 remap --key Caps --to LCtrl`
→ `cli` resolves names via `keymap`
→ `remap.build_remap_report(...)` produces payload bytes
→ `protocol` wraps with `begin → entry → commit`, prepends report id `0x04`
→ `transport.send_feature(...)` sends; `get_feature` reads back; on match, `protocol.save()` (`0xF0`)
→ report success / on mismatch, abort without saving.

## 7. Error handling

- No device → clear message, exit non-zero (reuse Phase-0 pattern).
- Unknown key/target name → list valid names, exit non-zero.
- Read-back mismatch → abort before save; print expected vs actual bytes.
- Transport/ACK failure during discovery → stop, leave device unsaved, suggest restore.

## 8. Testing

- **Unit (CI):** pure report-builders and table encode/decode asserted against the
  exact bytes documented in Phase A. Name resolution via `keymap`. Diff helper.
- **Manual/flagged (not CI):** the `probe` discovery run and the typed-key
  confirmation, executed against connected hardware; results recorded in the
  Phase A report and `docs/protocol.md`.

## 9. Phasing

- **Phase A — Discovery.** Build the minimal `protocol.py` + `probe.py`, run against
  the keyboard, resolve the four unknowns, update `docs/protocol.md`. Deliverable is
  the confirmed layout (concrete bytes), not shippable remap yet.
- **Phase B — Implementation.** `remap.py` + `remap`/`probe` CLI + unit tests against
  the confirmed layout. Shippable `ak820 remap`.

## 10. Risks / open issues

- Read-back may not expose the table → fall back to typed-key discovery (slower,
  operator-in-the-loop).
- Dongle vs wired may select different opcodes (`0x11`/`0x27`); Phase A tests the
  dongle path (current hardware) and notes the wired case as unverified if no cable
  is used.
- If the layout proves to encode macros/layers in the same struct, this cycle scopes
  to single-key base-layer remaps only; Fn-layer/macro remaps are deferred.
