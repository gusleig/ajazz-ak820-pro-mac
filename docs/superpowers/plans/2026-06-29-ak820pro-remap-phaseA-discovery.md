# AK820 Pro Key Remap — Phase A (Discovery Infrastructure) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the safe, well-tested discovery infrastructure (report assembler, transport fixes, probe primitives, `probe` CLI) and run a hardware discovery session that documents the exact remap report layout + report-id into `docs/protocol.md`.

**Architecture:** A pure `protocol.assemble()` builds 64-byte feature-report payloads; `transport` is corrected to send report-id `0x04` (configurable) and raise instead of assert; `probe` provides snapshot/read-back/diff primitives over a `Device`; a dev `ak820 probe` CLI exposes them. Phase A's terminal deliverable is documented bytes — not a shippable `remap` command (that is Phase B, a separate plan).

**Tech Stack:** Python 3.11+ (venv built with `python3.13`), `hidapi` (`hid`), `pytest`. Branch `feat/remap-lcd`.

## Global Constraints

- Branch: **`feat/remap-lcd`** (foundation is on `master`). Activate venv: `source .venv/bin/activate`.
- Device: VID `0x0C45`, PIDs `0x8009`/`0x800A`/`0xFDFD`; vendor interface usage page `0xFF00`. USB cable or 2.4G dongle only (never Bluetooth).
- Wire format: 65-byte buffer = 1 report-id byte + **64-byte payload**. Report id is **`0x04`** (from static RE; Task 5 confirms empirically). `payload[0]` = opcode. `0x55AA` tail marker appears near the payload end (exact offset confirmed in discovery).
- Inter-report delay **35 ms** (already in `transport.CMD_DELAY_S`).
- Opcodes (from `docs/protocol.md`): begin `0x18`, commit `0x02`, save `0xF0`, remap wired `0x11`, remap wireless `0x27`.
- **Safety:** snapshot before any write; read-back after every write; never send save-to-flash (`0xF0`) until a read-back matches intent; `--dry-run` prints bytes and sends nothing. **No firmware/bootloader opcodes (e.g. `0x72`) anywhere.**
- All report/diff builders are **pure** (args → bytes) and unit-tested without hardware. Hardware steps are manual and never in CI.

---

### Task 1: `protocol.py` assembler + transport fixes

Adds the pure report assembler and corrects the three deferred `transport` issues (report-id `0x04`, `assert`→`RuntimeError`, `send_feature` return value). `identify` (the only shipped command) never calls these paths, so behavior changes are safe.

**Files:**
- Create: `ak820/protocol.py`
- Modify: `ak820/transport.py` (add `DEFAULT_REPORT_ID`; rewrite `Device.send_feature` and `Device.get_feature`)
- Test: `tests/test_protocol.py`, `tests/test_transport_feature.py`

**Interfaces:**
- Consumes: `transport.REPORT_SIZE`.
- Produces:
  - `transport.DEFAULT_REPORT_ID = 0x04`
  - `Device.send_feature(self, payload: bytes, report_id: int = DEFAULT_REPORT_ID) -> int` — pads/truncates payload to `REPORT_SIZE`, prepends `report_id`, sends, sleeps; returns **payload** bytes written (excludes the report-id byte).
  - `Device.get_feature(self, report_id: int, length: int = REPORT_SIZE) -> bytes` — raises `RuntimeError` if not open; returns raw bytes from hidapi (leading report-id byte left intact).
  - `protocol.OP_BEGIN=0x18`, `OP_COMMIT=0x02`, `OP_SAVE=0xF0`, `OP_REMAP_WIRED=0x11`, `OP_REMAP_WIRELESS=0x27`, `TAIL=(0x55,0xAA)`
  - `protocol.assemble(opcode: int, fields: dict[int, int] | None = None) -> bytes` — 64-byte payload, `payload[0]=opcode`, `fields` maps offset→value; raises `ValueError` on out-of-range opcode/offset.
  - `protocol.with_tail(payload: bytes, offset: int) -> bytes` — writes `0x55,0xAA` at `offset, offset+1`.

- [ ] **Step 1: Write the failing tests**

`tests/test_protocol.py`:
```python
import pytest
from ak820 import protocol
from ak820.transport import REPORT_SIZE


def test_assemble_sets_opcode_and_size():
    p = protocol.assemble(protocol.OP_BEGIN)
    assert len(p) == REPORT_SIZE
    assert p[0] == 0x18
    assert set(p[1:]) == {0}


def test_assemble_writes_fields():
    p = protocol.assemble(0x11, {4: 0xAB, 8: 0x09})
    assert p[0] == 0x11
    assert p[4] == 0xAB
    assert p[8] == 0x09


def test_assemble_masks_and_validates():
    assert protocol.assemble(0x11, {4: 0x1FF})[4] == 0xFF
    with pytest.raises(ValueError):
        protocol.assemble(0x100)
    with pytest.raises(ValueError):
        protocol.assemble(0x11, {64: 1})


def test_with_tail():
    p = protocol.with_tail(protocol.assemble(0x11), 62)
    assert (p[62], p[63]) == (0x55, 0xAA)
    assert len(p) == REPORT_SIZE
```

`tests/test_transport_feature.py`:
```python
import pytest
from ak820.transport import Device, DEFAULT_REPORT_ID, REPORT_SIZE


class FakeHid:
    def __init__(self):
        self.sent = None
        self.feature_resp = [DEFAULT_REPORT_ID] + [0] * REPORT_SIZE
    def send_feature_report(self, data):
        self.sent = bytes(data)
        return len(data)
    def get_feature_report(self, report_id, length):
        return list(self.feature_resp[:length])


def _open_device():
    d = Device(b"fake")
    d._h = FakeHid()  # bypass real open
    return d


def test_send_feature_prepends_report_id_and_pads():
    d = _open_device()
    n = d.send_feature(b"\x18", report_id=0x04)
    assert d._h.sent[0] == 0x04
    assert len(d._h.sent) == REPORT_SIZE + 1
    assert d._h.sent[1] == 0x18
    assert n == REPORT_SIZE  # payload bytes, excludes report-id


def test_send_feature_truncates_overlong_payload():
    d = _open_device()
    d.send_feature(b"\xAA" * 100)
    assert len(d._h.sent) == REPORT_SIZE + 1


def test_feature_calls_raise_when_closed():
    d = Device(b"fake")
    with pytest.raises(RuntimeError):
        d.send_feature(b"\x18")
    with pytest.raises(RuntimeError):
        d.get_feature(0x04)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_protocol.py tests/test_transport_feature.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'ak820.protocol'` and `AttributeError`/`ImportError` for `DEFAULT_REPORT_ID`.

- [ ] **Step 3: Modify `ak820/transport.py`**

Add after line 8 (`CMD_DELAY_S = 0.035`):
```python
DEFAULT_REPORT_ID = 0x04
```
Replace the `send_feature` and `get_feature` methods (current lines 44–53) with:
```python
    def send_feature(self, payload: bytes, report_id: int = DEFAULT_REPORT_ID) -> int:
        if self._h is None:
            raise RuntimeError("device not open")
        body = bytes(payload[:REPORT_SIZE]).ljust(REPORT_SIZE, b"\x00")
        written = self._h.send_feature_report(bytes([report_id]) + body)
        time.sleep(CMD_DELAY_S)
        return max(0, written - 1)

    def get_feature(self, report_id: int, length: int = REPORT_SIZE) -> bytes:
        if self._h is None:
            raise RuntimeError("device not open")
        return bytes(self._h.get_feature_report(report_id, length + 1))
```

- [ ] **Step 4: Create `ak820/protocol.py`**

```python
from __future__ import annotations
from ak820.transport import REPORT_SIZE

OP_BEGIN = 0x18
OP_COMMIT = 0x02
OP_SAVE = 0xF0
OP_REMAP_WIRED = 0x11
OP_REMAP_WIRELESS = 0x27
TAIL = (0x55, 0xAA)


def assemble(opcode: int, fields: dict[int, int] | None = None) -> bytes:
    """Build a 64-byte feature-report payload: payload[0]=opcode, plus any
    offset->value pairs from `fields`. The report-id byte is prepended later
    by Device.send_feature, so payload[0] is what the device sees as buf[1]."""
    if not 0 <= opcode <= 0xFF:
        raise ValueError(f"opcode out of range: {opcode}")
    buf = bytearray(REPORT_SIZE)
    buf[0] = opcode
    for off, val in (fields or {}).items():
        if not 0 <= off < REPORT_SIZE:
            raise ValueError(f"field offset out of range: {off}")
        buf[off] = val & 0xFF
    return bytes(buf)


def with_tail(payload: bytes, offset: int) -> bytes:
    """Return a copy of `payload` with the 0x55AA marker at offset, offset+1."""
    buf = bytearray(payload)
    buf[offset], buf[offset + 1] = TAIL
    return bytes(buf)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_protocol.py tests/test_transport_feature.py -v`
Expected: PASS (7 passed).

- [ ] **Step 6: Run full suite (no regressions)**

Run: `pytest -q`
Expected: all pass (foundation's 10 + 7 new = 17).

- [ ] **Step 7: Commit**

```bash
git add ak820/protocol.py ak820/transport.py tests/test_protocol.py tests/test_transport_feature.py
git commit -m "feat: report assembler + report-id 0x04 transport fixes"
```

---

### Task 2: `probe.py` discovery primitives

Pure/fake-testable primitives the discovery session drives: byte diff, snapshot (read), and send-then-readback.

**Files:**
- Create: `ak820/probe.py`
- Test: `tests/test_probe.py`

**Interfaces:**
- Consumes: `transport.Device`, `transport.DEFAULT_REPORT_ID`, `transport.REPORT_SIZE`.
- Produces:
  - `@dataclass(frozen=True) class Readback: sent: bytes; received: bytes`
  - `diff_bytes(a: bytes, b: bytes) -> list[tuple[int, int, int]]` — `(offset, a_val, b_val)` for each differing position, comparing up to `max(len(a), len(b))` with missing bytes treated as `0`.
  - `snapshot(dev: Device, report_id: int, length: int = REPORT_SIZE) -> bytes` — `dev.get_feature(report_id, length)`.
  - `send_and_readback(dev: Device, payload: bytes, read_report_id: int, *, report_id: int = DEFAULT_REPORT_ID) -> Readback` — sends payload, reads back `read_report_id`, returns both.

- [ ] **Step 1: Write the failing tests**

`tests/test_probe.py`:
```python
from ak820 import probe
from ak820.transport import REPORT_SIZE


class FakeDevice:
    def __init__(self, resp):
        self._resp = bytes(resp)
        self.sent = []
    def send_feature(self, payload, report_id=0x04):
        self.sent.append((bytes(payload), report_id))
        return REPORT_SIZE
    def get_feature(self, report_id, length=REPORT_SIZE):
        return self._resp


def test_diff_bytes_reports_changes():
    a = bytes([1, 2, 3, 4])
    b = bytes([1, 9, 3, 8])
    assert probe.diff_bytes(a, b) == [(1, 2, 9), (3, 4, 8)]


def test_diff_bytes_handles_length_mismatch():
    assert probe.diff_bytes(b"\x01", b"\x01\x05") == [(1, 0, 5)]


def test_snapshot_reads_report():
    dev = FakeDevice([7] * 4)
    assert probe.snapshot(dev, 0x04) == bytes([7] * 4)


def test_send_and_readback_records_and_returns():
    dev = FakeDevice([0xAB] * 4)
    rb = probe.send_and_readback(dev, b"\x11\x02", read_report_id=0x04, report_id=0x04)
    assert dev.sent == [(b"\x11\x02", 0x04)]
    assert rb.sent == b"\x11\x02"
    assert rb.received == bytes([0xAB] * 4)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_probe.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'ak820.probe'`.

- [ ] **Step 3: Create `ak820/probe.py`**

```python
from __future__ import annotations
from dataclasses import dataclass
from ak820.transport import Device, DEFAULT_REPORT_ID, REPORT_SIZE


@dataclass(frozen=True)
class Readback:
    sent: bytes
    received: bytes


def diff_bytes(a: bytes, b: bytes) -> list[tuple[int, int, int]]:
    out: list[tuple[int, int, int]] = []
    for i in range(max(len(a), len(b))):
        av = a[i] if i < len(a) else 0
        bv = b[i] if i < len(b) else 0
        if av != bv:
            out.append((i, av, bv))
    return out


def snapshot(dev: Device, report_id: int, length: int = REPORT_SIZE) -> bytes:
    return dev.get_feature(report_id, length)


def send_and_readback(dev: Device, payload: bytes, read_report_id: int,
                      *, report_id: int = DEFAULT_REPORT_ID) -> Readback:
    dev.send_feature(payload, report_id=report_id)
    received = dev.get_feature(read_report_id)
    return Readback(sent=bytes(payload), received=received)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_probe.py -v`
Expected: PASS (4 passed).

- [ ] **Step 5: Commit**

```bash
git add ak820/probe.py tests/test_probe.py
git commit -m "feat: probe discovery primitives (diff, snapshot, readback)"
```

---

### Task 3: `probe` CLI subcommand (dev discovery toolkit)

Exposes the primitives for the manual discovery session. Each handler takes an injectable `finder` (like `cmd_identify`) so it is testable with a fake device. Hex in/out for human-driven probing. `--dry-run` on `send` prints the assembled bytes and sends nothing.

**Files:**
- Modify: `ak820/cli.py` (add handlers + `probe` subparser group; extend `main`)
- Test: `tests/test_cli_probe.py`

**Interfaces:**
- Consumes: `protocol.assemble`, `probe.snapshot`/`send_and_readback`/`diff_bytes`, `transport.find_device`, `transport.DEFAULT_REPORT_ID`.
- Produces (in `ak820/cli.py`):
  - `cmd_probe_handshake(report_id: int = DEFAULT_REPORT_ID, finder=find_device) -> int` — sends `assemble(OP_BEGIN)`, reads back same id, prints `sent`/`recv` hex; returns 0, or 1 if no device.
  - `cmd_probe_snapshot(report_id: int, finder=find_device) -> int` — prints read-back hex; returns 0/1.
  - `cmd_probe_send(opcode: int, sets: dict[int, int], read_report_id: int, report_id: int = DEFAULT_REPORT_ID, dry_run: bool = False, finder=find_device) -> int` — assembles, prints the payload hex; if `dry_run`, sends nothing and returns 0; else sends + reads back, prints `recv` hex and the `diff_bytes(sent, recv)`; returns 0/1.
  - `build_parser` extended with a `probe` subparser exposing `handshake|snapshot|send`, parsing `--report-id`/`--read-id` (hex via `lambda x: int(x, 16)`) and repeatable `--set OFF=VAL` (decimal/hex). `main` dispatches them.

- [ ] **Step 1: Write the failing tests**

`tests/test_cli_probe.py`:
```python
from ak820 import cli


class FakeDevice:
    def __init__(self, resp=b"\x04" + b"\x00" * 64):
        self.resp = resp
        self.opened = False
        self.closed = False
        self.sent = []
    def open(self): self.opened = True
    def close(self): self.closed = True
    def send_feature(self, payload, report_id=0x04): self.sent.append(bytes(payload))
    def get_feature(self, report_id, length=64): return self.resp


def test_handshake_sends_begin_and_prints(capsys):
    dev = FakeDevice()
    rc = cmd = cli.cmd_probe_handshake(report_id=0x04, finder=lambda: dev)
    out = capsys.readouterr().out.lower()
    assert rc == 0
    assert dev.sent and dev.sent[0][0] == 0x18  # OP_BEGIN
    assert "sent" in out and "recv" in out
    assert dev.closed is True


def test_probe_no_device_returns_1(capsys):
    rc = cli.cmd_probe_snapshot(report_id=0x04, finder=lambda: None)
    assert rc == 1
    assert "no ak820" in capsys.readouterr().out.lower()


def test_send_dry_run_does_not_send(capsys):
    dev = FakeDevice()
    rc = cli.cmd_probe_send(opcode=0x11, sets={4: 0xAB}, read_report_id=0x04,
                            dry_run=True, finder=lambda: dev)
    out = capsys.readouterr().out.lower()
    assert rc == 0
    assert dev.sent == []           # nothing sent in dry-run
    assert "11" in out and "ab" in out  # payload hex printed


def test_send_live_reports_diff(capsys):
    dev = FakeDevice(resp=bytes([0x99]) + bytes(63))
    rc = cli.cmd_probe_send(opcode=0x11, sets={}, read_report_id=0x04,
                            dry_run=False, finder=lambda: dev)
    assert rc == 0
    assert dev.sent and dev.sent[0][0] == 0x11
    assert "diff" in capsys.readouterr().out.lower()


def test_parser_probe_send_parses_sets():
    args = cli.build_parser().parse_args(
        ["probe", "send", "--opcode", "0x11", "--set", "4=0xAB", "--read-id", "0x04"])
    assert args.command == "probe" and args.probe_cmd == "send"
    # --set is repeatable; args.sets is a list of (offset, value) tuples
    assert args.opcode == 0x11 and dict(args.sets) == {4: 0xAB} and args.read_id == 0x04
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_cli_probe.py -v`
Expected: FAIL — `AttributeError: module 'ak820.cli' has no attribute 'cmd_probe_handshake'`.

- [ ] **Step 3: Implement in `ak820/cli.py`**

Add these imports near the top (after the existing `from ak820.transport import find_device`):
```python
from ak820.transport import DEFAULT_REPORT_ID
from ak820 import protocol
from ak820 import probe
```
Add a small helper and the handlers (place above `build_parser`):
```python
def _hexp(b: bytes) -> str:
    return b.hex()


def _with_device(finder):
    dev = finder()
    if dev is None:
        print("No AK820 device found. Connect via USB-C cable or 2.4G dongle "
              "(Bluetooth config is not supported).")
    return dev


def _parse_set(token: str) -> tuple[int, int]:
    off_s, val_s = token.split("=", 1)
    return int(off_s, 0), int(val_s, 0)


def cmd_probe_handshake(report_id: int = DEFAULT_REPORT_ID, finder=find_device) -> int:
    dev = _with_device(finder)
    if dev is None:
        return 1
    try:
        dev.open()
        rb = probe.send_and_readback(dev, protocol.assemble(protocol.OP_BEGIN),
                                     read_report_id=report_id, report_id=report_id)
        print(f"sent: {_hexp(rb.sent)}")
        print(f"recv: {_hexp(rb.received)}")
    finally:
        dev.close()
    return 0


def cmd_probe_snapshot(report_id: int, finder=find_device) -> int:
    dev = _with_device(finder)
    if dev is None:
        return 1
    try:
        dev.open()
        print(f"recv: {_hexp(probe.snapshot(dev, report_id))}")
    finally:
        dev.close()
    return 0


def cmd_probe_send(opcode: int, sets: dict[int, int], read_report_id: int,
                   report_id: int = DEFAULT_REPORT_ID, dry_run: bool = False,
                   finder=find_device) -> int:
    payload = protocol.assemble(opcode, sets)
    print(f"payload: {_hexp(payload)}")
    if dry_run:
        print("dry-run: nothing sent")
        return 0
    dev = _with_device(finder)
    if dev is None:
        return 1
    try:
        dev.open()
        rb = probe.send_and_readback(dev, payload, read_report_id=read_report_id,
                                     report_id=report_id)
        print(f"recv: {_hexp(rb.received)}")
        print(f"diff: {probe.diff_bytes(rb.sent, rb.received)}")
    finally:
        dev.close()
    return 0
```
Extend `build_parser` (after the `identify` subparser is added) with:
```python
    pp = sub.add_parser("probe", help="developer HID discovery toolkit")
    psub = pp.add_subparsers(dest="probe_cmd", required=True)
    h = psub.add_parser("handshake", help="send 0x18 begin and read back")
    h.add_argument("--report-id", type=lambda x: int(x, 16), default=DEFAULT_REPORT_ID)
    s = psub.add_parser("snapshot", help="read a feature report")
    s.add_argument("--report-id", type=lambda x: int(x, 16), default=DEFAULT_REPORT_ID)
    sd = psub.add_parser("send", help="assemble+send a report, diff the read-back")
    sd.add_argument("--opcode", type=lambda x: int(x, 16), required=True)
    sd.add_argument("--set", dest="sets", action="append", default=[], type=_parse_set)
    sd.add_argument("--read-id", type=lambda x: int(x, 16), default=DEFAULT_REPORT_ID)
    sd.add_argument("--report-id", type=lambda x: int(x, 16), default=DEFAULT_REPORT_ID)
    sd.add_argument("--dry-run", action="store_true")
```
Note: `--set` is repeatable with `type=_parse_set`, so `args.sets` is a `list[tuple[int,int]]`. `main` converts it with `dict(args.sets)` before calling `cmd_probe_send` (whose `sets` parameter is a dict). The parser test compares `dict(args.sets)`.
Extend `main` dispatch:
```python
    if args.command == "probe":
        if args.probe_cmd == "handshake":
            return cmd_probe_handshake(report_id=args.report_id)
        if args.probe_cmd == "snapshot":
            return cmd_probe_snapshot(report_id=args.report_id)
        if args.probe_cmd == "send":
            return cmd_probe_send(opcode=args.opcode, sets=dict(args.sets),
                                  read_report_id=args.read_id, report_id=args.report_id,
                                  dry_run=args.dry_run)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_cli_probe.py -v`
Expected: PASS (5 passed).

- [ ] **Step 5: Full suite + smoke the CLI help**

Run: `pytest -q && ak820 probe --help && ak820 probe send --opcode 0x11 --set 4=0xAB --dry-run`
Expected: all tests pass; help lists `handshake|snapshot|send`; the dry-run prints a `payload:` hex line starting `11...ab...` and "dry-run: nothing sent", sending nothing.

- [ ] **Step 6: Commit**

```bash
git add ak820/cli.py tests/test_cli_probe.py
git commit -m "feat: ak820 probe dev CLI (handshake/snapshot/send)"
```

---

### Task 4: Hardware discovery run → document remap layout

Manual/hardware research task. Drive the `probe` CLI against the connected keyboard to resolve the four Phase-A unknowns and record concrete bytes in `docs/protocol.md`. No application code changes. "Tests" are verifiable hardware checkpoints. **Obey every safety invariant in Global Constraints.**

**Files:**
- Modify: `docs/protocol.md` (replace the relevant "Open questions" with confirmed findings; add a "Key remap — confirmed layout" section)
- Reference: `extracted/app/layouts/rgb-keyboard.xml`, `docs/protocol.md`

**Interfaces:**
- Consumes: the `ak820 probe` CLI; a connected keyboard (USB cable or 2.4G dongle).
- Produces: documented report-id, remap opcode (`0x11` vs `0x27`), the remap entry encoding (which payload offset addresses a key, whether by `key_index`, the per-entry stride, and how a target HID usage is encoded), the tail offset, and whether `get_feature` exposes the table.

- [ ] **Step 1: Confirm a device is connected**

Run: `ak820 identify`
Expected: prints the product (e.g. `2.4G Dongle`) — proves the link before probing. If "No AK820 device found", connect the dongle/cable and retry.

- [ ] **Step 2: Confirm report-id + handshake**

Run: `ak820 probe handshake --report-id 0x04`
Expected: a `recv:` line of 65 hex bytes (non-error). If `recv` is empty/errors, retry `--report-id 0x00`. Record which report-id the device answers on. This resolves unknown #1.

- [ ] **Step 3: Find a readable table (snapshot)**

Try a small set of report-ids to find one returning a stable, structured buffer:
```bash
for rid in 0x04 0x02 0x11 0x27; do echo "== $rid =="; ak820 probe snapshot --report-id $rid; done
```
Save the most structured response as the baseline (copy the hex into `docs/protocol.md` working notes). Re-run one of them twice to confirm it is stable (identical across reads). Records whether read-back exposes state (unknown #4).

- [ ] **Step 4: Differential single-key probe (dry-run first)**

Pick a safe, unambiguous key from `rgb-keyboard.xml` (e.g. `CapsLock`, `key_index=53`, usage `0x39`) and a distinct target (e.g. Left Ctrl usage `0xE0`). First **dry-run** to inspect the bytes, choosing a hypothesized offset for the key entry (start: opcode `0x11`, write the target usage at an offset derived from `key_index`):
```bash
ak820 probe send --opcode 0x11 --set 8=0x39 --set 9=0xE0 --dry-run
```
Expected: prints the assembled payload; sends nothing. Adjust `--set` offsets per your hypothesis. (No state change yet.)

- [ ] **Step 5: Live differential write + read-back diff**

Remove `--dry-run` to send the same report and read back the table report-id from Step 3:
```bash
ak820 probe send --opcode 0x11 --set 8=0x39 --set 9=0xE0 --read-id <table_rid>
```
Expected: a `diff:` line listing which bytes changed in the read-back. Iterate offsets/encoding across 2–3 keys until the diff consistently shows your target landing at a predictable, `key_index`-derived position. **Do NOT send `0xF0` (save) during discovery.** Record the confirmed encoding: addressing scheme, per-entry stride, target byte position, and the opcode that worked (`0x11`/`0x27`).

- [ ] **Step 6: Typed-key confirmation (ground truth)**

Apply one clear remap via a confirmed sequence (begin → entry → commit, still no save), then physically press the key and confirm the emitted character matches the target. This proves the layout end-to-end. Record the result.

- [ ] **Step 7: Restore**

Re-write the Step-3 baseline bytes (or remap the test key back to its original usage) and read back to confirm the table matches the original. Confirm normal typing is restored.

- [ ] **Step 8: Document findings in `docs/protocol.md`**

Update the "Open questions" entries (#1 report-id, #2 key_index→offset, #3 wired/wireless opcode, #5 GetFeature read-back) to "Resolved" with the concrete bytes, and add a **"Key remap — confirmed layout"** section: report-id, opcode, addressing (offset = f(key_index)), per-entry stride, target encoding, tail offset, and the exact begin/commit/(save) framing observed. Anything still unresolved stays under "Open questions" naming the specific unknown. **No invented values** — only what the diffs/typed test confirmed.

- [ ] **Step 9: Commit**

```bash
git add docs/protocol.md
git commit -m "docs: confirmed key remap report layout (Phase A discovery)"
```

---

## Follow-on (Phase B — separate plan, written after Task 4)

With the layout confirmed in `docs/protocol.md`:
- `ak820/remap.py` — `build_remap_report(keymap, key_name, target_name) -> bytes` + table encode/decode on the confirmed layout.
- `ak820 remap` CLI (`--key/--to`, `--reset`, `--show`, `--dry-run`) with snapshot/read-back-verify/save flow.
- Unit tests asserting exact remap bytes (now known). Then LCD gets its own spec→plan cycle.
