# AK820 Pro macOS Config — Foundation & Protocol Discovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the foundation of a macOS Python tool for the AJAZZ AK820 Pro — keymap parsing, HID transport, read-only device identification — and produce a reverse-engineered protocol document that unblocks the RGB/remap/LCD feature plans.

**Architecture:** A small Python package (`ak820/`) talks to the keyboard's SONiX vendor HID interface via `hidapi`. Pure data/logic modules (keymap parser, report helpers) are unit-tested without hardware; transport and identification have a thin hardware smoke path. A parallel static-RE task uses rizin/radare2 on `DeviceDriver.exe` to document the 64-byte feature-report formats into `docs/protocol.md`.

**Tech Stack:** Python 3.11+, `hidapi` (the `hid` PyPI binding), `pytest`, rizin/radare2 (RE), macOS IOHIDManager (via hidapi).

## Global Constraints

- Target OS: **macOS** (Apple Silicon). Python **3.11+**.
- Device: VID **`0x0C45`**, PID **`0x8009`** or **`0x800A`** (USB), **`0xFDFD`** (2.4G dongle). Config interface = USB `MI_00` / dongle `MI_03`.
- Transport: **USB cable or 2.4G dongle only** — never assume Bluetooth works for config.
- Reports: vendor **HID feature reports**, 64-byte payload. Inter-report delay **35 ms** (`cmd_delaytime` from layout).
- **No firmware-flash / bootloader commands** anywhere in this project.
- Source assets live in `extracted/app/` (already unpacked). Layout: `extracted/app/layouts/rgb-keyboard.xml`.
- All report-builder functions are **pure** (`args -> bytes`) and unit-tested independently of hardware.

---

### Task 1: Project scaffold

**Files:**
- Create: `pyproject.toml`
- Create: `ak820/__init__.py`
- Create: `tests/__init__.py`
- Create: `.gitignore`
- Create: `README.md`

**Interfaces:**
- Consumes: nothing.
- Produces: an installable package `ak820` with `pytest` runnable; venv at `.venv`.

- [ ] **Step 1: Create `pyproject.toml`**

```toml
[project]
name = "ak820"
version = "0.1.0"
description = "macOS configuration tool for the AJAZZ AK820 Pro keyboard"
requires-python = ">=3.11"
dependencies = ["hidapi>=0.14"]

[project.optional-dependencies]
dev = ["pytest>=8.0"]

[project.scripts]
ak820 = "ak820.cli:main"

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.pytest.ini_options]
testpaths = ["tests"]
```

- [ ] **Step 2: Create package and test init files**

`ak820/__init__.py`:
```python
__version__ = "0.1.0"
```
`tests/__init__.py`: (empty file)

- [ ] **Step 3: Create `.gitignore`**

```
.venv/
__pycache__/
*.pyc
*.egg-info/
.pytest_cache/
```

- [ ] **Step 4: Create `README.md`**

```markdown
# ak820

macOS configuration tool for the AJAZZ AK820 Pro keyboard (SONiX VID 0x0C45).

Configures over USB-C cable or the 2.4G dongle (Bluetooth config is not supported
by the hardware). Settings persist to onboard memory.

## Setup

    python3 -m venv .venv && source .venv/bin/activate
    pip install -e ".[dev]"

## Usage

    ak820 identify
```

- [ ] **Step 5: Create venv and install**

Run:
```bash
cd /Users/gustavoleig/code/ajazz_ak820pro
python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
```
Expected: `Successfully installed ak820 hidapi ... pytest ...` (hidapi builds against macOS frameworks; if it fails, `brew install hidapi` then retry).

- [ ] **Step 6: Verify pytest runs (no tests yet)**

Run: `source .venv/bin/activate && pytest`
Expected: `no tests ran` (exit 5) — confirms pytest is wired up.

- [ ] **Step 7: Commit**

```bash
git init && git add -A && git commit -m "chore: scaffold ak820 package"
```
(If `git init` was already run, omit it.)

---

### Task 2: Keymap parser

Parses `extracted/app/layouts/rgb-keyboard.xml` into lookup tables. Pure logic, no hardware. This is the canonical source for `key_index` ↔ HID-usage-code mapping used by remap and per-key RGB later.

**Files:**
- Create: `ak820/keymap.py`
- Test: `tests/test_keymap.py`
- Reference (read-only): `extracted/app/layouts/rgb-keyboard.xml`

**Interfaces:**
- Consumes: the layout XML path.
- Produces:
  - `@dataclass(frozen=True) class Key: name: str; usage: int; key_index: int; light_index: int; row: int; col: int; fn_disabled: bool`
  - `def load_keymap(xml_path: str | Path) -> list[Key]` — returns all keys in document order.
  - `def by_name(keys: list[Key]) -> dict[str, Key]`
  - `def by_index(keys: list[Key]) -> dict[int, Key]` (keyed on `key_index`)

- [ ] **Step 1: Write the failing test**

`tests/test_keymap.py`:
```python
from pathlib import Path
from ak820.keymap import load_keymap, by_name, by_index, Key

XML = Path(__file__).resolve().parents[1] / "extracted/app/layouts/rgb-keyboard.xml"

def test_loads_all_keys():
    keys = load_keymap(XML)
    assert len(keys) == 81

def test_esc_key_fields():
    k = by_name(load_keymap(XML))["Esc"]
    assert k.usage == 0x29
    assert k.key_index == 1
    assert k.light_index == 1
    assert k.row == 0 and k.col == 0
    assert k.fn_disabled is True

def test_fn_key_parsed():
    k = by_name(load_keymap(XML))["Fn"]
    assert k.usage == 0xAF
    assert k.key_index == 96

def test_index_lookup_non_contiguous():
    idx = by_index(load_keymap(XML))
    # key_index is non-contiguous; 97 is absent, 98 (Ctrl_R) present
    assert 97 not in idx
    assert idx[98].name == "Ctrl_R"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_keymap.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ak820.keymap'`

- [ ] **Step 3: Write the implementation**

`ak820/keymap.py`:
```python
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import xml.etree.ElementTree as ET


@dataclass(frozen=True)
class Key:
    name: str
    usage: int
    key_index: int
    light_index: int
    row: int
    col: int
    fn_disabled: bool


def load_keymap(xml_path: str | Path) -> list[Key]:
    root = ET.parse(Path(xml_path)).getroot()
    keys: list[Key] = []
    for el in root.iter("key"):
        row, col = el.attrib["row_col"].split("#")
        keys.append(
            Key(
                name=el.attrib["name"],
                usage=int(el.attrib["code"], 16),
                key_index=int(el.attrib["key_index"]),
                light_index=int(el.attrib["light_index"]),
                row=int(row),
                col=int(col),
                fn_disabled=el.attrib.get("fnlayer_disable", "0") == "1",
            )
        )
    return keys


def by_name(keys: list[Key]) -> dict[str, Key]:
    return {k.name: k for k in keys}


def by_index(keys: list[Key]) -> dict[int, Key]:
    return {k.key_index: k for k in keys}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_keymap.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add ak820/keymap.py tests/test_keymap.py && git commit -m "feat: keymap parser from layout XML"
```

---

### Task 3: HID transport

Thin wrapper over `hidapi` to find/open the vendor interface and send/recv 64-byte feature reports. The device-selection logic (choosing the right candidate among enumerated interfaces) is pure and unit-tested with fake enumeration data; actual open/IO has a hardware smoke test that skips when no device is present.

**Files:**
- Create: `ak820/transport.py`
- Test: `tests/test_transport.py`

**Interfaces:**
- Consumes: `hid` (PyPI `hidapi`).
- Produces:
  - `VENDOR_ID = 0x0C45`
  - `KNOWN_PIDS = (0x8009, 0x800A, 0xFDFD)`
  - `REPORT_SIZE = 64`
  - `CMD_DELAY_S = 0.035`
  - `def select_interface(entries: list[dict], usage_page: int | None = 0xFF00) -> dict | None` — pure; given `hid.enumerate()`-shaped dicts, pick the vendor config interface (matching VID, a known PID, and `usage_page` when present; falls back to the first matching VID+PID entry).
  - `class Device:` with `open(self)`, `close(self)`, `send_feature(self, payload: bytes) -> int`, `get_feature(self, report_id: int, length: int = REPORT_SIZE) -> bytes`, and `info: dict` (manufacturer/product/serial). `send_feature` left-pads/truncates `payload` to `REPORT_SIZE` and prepends report id 0x00, then sleeps `CMD_DELAY_S`.
  - `def find_device() -> Device | None`

- [ ] **Step 1: Write the failing test (pure selection logic)**

`tests/test_transport.py`:
```python
from ak820.transport import select_interface, VENDOR_ID

USB_KEYBOARD_IF = {"vendor_id": VENDOR_ID, "product_id": 0x8009,
                   "usage_page": 0x0001, "interface_number": 1, "path": b"kbd"}
USB_VENDOR_IF = {"vendor_id": VENDOR_ID, "product_id": 0x8009,
                 "usage_page": 0xFF00, "interface_number": 0, "path": b"vendor"}
OTHER = {"vendor_id": 0x1234, "product_id": 0x0001,
         "usage_page": 0xFF00, "interface_number": 0, "path": b"other"}

def test_prefers_vendor_usage_page():
    chosen = select_interface([OTHER, USB_KEYBOARD_IF, USB_VENDOR_IF])
    assert chosen["path"] == b"vendor"

def test_returns_none_when_no_match():
    assert select_interface([OTHER]) is None

def test_falls_back_to_vid_pid_when_usage_page_unknown():
    chosen = select_interface([OTHER, USB_KEYBOARD_IF], usage_page=None)
    assert chosen["path"] == b"kbd"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_transport.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ak820.transport'`

- [ ] **Step 3: Write the implementation**

`ak820/transport.py`:
```python
from __future__ import annotations
import time
import hid

VENDOR_ID = 0x0C45
KNOWN_PIDS = (0x8009, 0x800A, 0xFDFD)
REPORT_SIZE = 64
CMD_DELAY_S = 0.035


def select_interface(entries: list[dict], usage_page: int | None = 0xFF00) -> dict | None:
    candidates = [e for e in entries
                  if e.get("vendor_id") == VENDOR_ID and e.get("product_id") in KNOWN_PIDS]
    if not candidates:
        return None
    if usage_page is not None:
        for e in candidates:
            if e.get("usage_page") == usage_page:
                return e
    return candidates[0]


class Device:
    def __init__(self, path: bytes):
        self._path = path
        self._h: hid.device | None = None
        self.info: dict = {}

    def open(self) -> None:
        h = hid.device()
        h.open_path(self._path)
        self._h = h
        self.info = {
            "manufacturer": h.get_manufacturer_string(),
            "product": h.get_product_string(),
            "serial": h.get_serial_number_string(),
        }

    def close(self) -> None:
        if self._h is not None:
            self._h.close()
            self._h = None

    def send_feature(self, payload: bytes) -> int:
        assert self._h is not None, "device not open"
        body = bytes(payload[:REPORT_SIZE]).ljust(REPORT_SIZE, b"\x00")
        n = self._h.send_feature_report(b"\x00" + body)
        time.sleep(CMD_DELAY_S)
        return n

    def get_feature(self, report_id: int, length: int = REPORT_SIZE) -> bytes:
        assert self._h is not None, "device not open"
        return bytes(self._h.get_feature_report(report_id, length + 1))


def find_device() -> Device | None:
    chosen = select_interface(hid.enumerate())
    return Device(chosen["path"]) if chosen else None
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_transport.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Hardware smoke check (manual, optional)**

With the keyboard connected by USB-C, run:
```bash
source .venv/bin/activate && python -c "from ak820.transport import find_device; d=find_device(); print('found' if d else 'NOT FOUND')"
```
Expected with device present: `found`. With nothing connected: `NOT FOUND`. (Not a blocker for commit — it documents the manual check.)

- [ ] **Step 6: Commit**

```bash
git add ak820/transport.py tests/test_transport.py && git commit -m "feat: hidapi transport + interface selection"
```

---

### Task 4: CLI with read-only `identify` command (Phase 0 deliverable)

Wires transport into a CLI. `identify` enumerates and prints device identity strings — strictly read-only, the safe Phase 0 milestone that proves end-to-end communication.

**Files:**
- Create: `ak820/cli.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `find_device`, `Device` from `ak820.transport`; `load_keymap`, `by_name` from `ak820.keymap`.
- Produces:
  - `def build_parser() -> argparse.ArgumentParser`
  - `def cmd_identify(finder=find_device) -> int` — prints info, returns 0 on success, 1 if no device. `finder` is injectable for testing.
  - `def main(argv: list[str] | None = None) -> int`

- [ ] **Step 1: Write the failing test (inject a fake finder)**

`tests/test_cli.py`:
```python
from ak820.cli import cmd_identify, build_parser


class FakeDevice:
    def __init__(self): self.info = {}; self.closed = False
    def open(self): self.info = {"manufacturer": "SONiX", "product": "AK820", "serial": "0001"}
    def close(self): self.closed = True


def test_identify_success(capsys):
    dev = FakeDevice()
    rc = cmd_identify(finder=lambda: dev)
    out = capsys.readouterr().out
    assert rc == 0
    assert "AK820" in out
    assert dev.closed is True


def test_identify_no_device(capsys):
    rc = cmd_identify(finder=lambda: None)
    assert rc == 1
    assert "No AK820" in capsys.readouterr().out


def test_parser_has_identify():
    args = build_parser().parse_args(["identify"])
    assert args.command == "identify"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_cli.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ak820.cli'`

- [ ] **Step 3: Write the implementation**

`ak820/cli.py`:
```python
from __future__ import annotations
import argparse
import sys
from ak820.transport import find_device


def cmd_identify(finder=find_device) -> int:
    dev = finder()
    if dev is None:
        print("No AK820 device found. Connect via USB-C cable or 2.4G dongle "
              "(Bluetooth config is not supported).")
        return 1
    try:
        dev.open()
        info = dev.info
        print(f"Manufacturer: {info.get('manufacturer')}")
        print(f"Product:      {info.get('product')}")
        print(f"Serial:       {info.get('serial')}")
    finally:
        dev.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ak820", description="AJAZZ AK820 Pro config tool")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("identify", help="print connected device identity (read-only)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "identify":
        return cmd_identify()
    return 2


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_cli.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Full suite + entry point check**

Run: `pytest && ak820 identify`
Expected: all tests pass; `ak820 identify` prints either device identity (if connected) or the "No AK820 device found" message (exit 1).

- [ ] **Step 6: Commit**

```bash
git add ak820/cli.py tests/test_cli.py && git commit -m "feat: CLI with read-only identify command"
```

---

### Task 5: Protocol discovery with rizin/radare2

Static RE of `DeviceDriver.exe` to document the 64-byte feature-report formats. Deliverable is a written `docs/protocol.md` — this unblocks the follow-on RGB/remap/LCD plans. No application code changes; "tests" here are verifiable RE checkpoints.

**Files:**
- Create: `docs/protocol.md`
- Reference (read-only): `extracted/app/DeviceDriver.exe`, `extracted/app/layouts/rgb-keyboard.xml`

**Interfaces:**
- Consumes: the extracted Windows binary.
- Produces: `docs/protocol.md` documenting, per feature, the report id, opcode byte(s), sub-index/offset layout, payload encoding, and checksum (if any).

- [ ] **Step 1: Install rizin**

Run: `brew install rizin`
Expected: `rizin` on PATH (`rizin -v` prints a version).

- [ ] **Step 2: Confirm the HID API anchors exist**

Run:
```bash
rizin -q -c 'ii~Hid' /Users/gustavoleig/code/ajazz_ak820pro/extracted/app/DeviceDriver.exe
```
Expected: imports include `HidD_SetFeature` and `HidD_GetFeature` (seen earlier via `strings`). These are the anchors.

- [ ] **Step 3: Find cross-references to the setters**

Run:
```bash
rizin -q -c 'aa; axt @ sym.imp.HidD_SetFeature; axt @ sym.imp.HidD_GetFeature' \
  /Users/gustavoleig/code/ajazz_ak820pro/extracted/app/DeviceDriver.exe
```
Expected: a list of call-site addresses. Record them — each is where a report buffer is filled before the call.

- [ ] **Step 4: Decompile each call site and capture the buffer-fill pattern**

For each address `ADDR` from Step 3:
```bash
rizin -q -c 'aa; s ADDR; pdf' /Users/gustavoleig/code/ajazz_ak820pro/extracted/app/DeviceDriver.exe
```
For each, note in `docs/protocol.md`: the constant written to byte 0 (report id), byte 1 (opcode), any index byte, payload bytes, and any loop computing a checksum/sum. Group call sites by feature (RGB, remap, screen) using nearby string references (`pdf` shows referenced strings, and `.lan` labels from Task findings help).

- [ ] **Step 5: Cross-check indices against the keymap**

Confirm that index bytes seen in remap/RGB report builders correspond to the `key_index`/`light_index` ranges from `rgb-keyboard.xml` (1..121, 81 keys). Document the mapping (e.g. "byte N = key_index, value = target HID usage").

- [ ] **Step 6: (Secondary) community cross-check**

Search for existing SONiX `0x0C45` / AJAZZ open-source tooling to validate the opcode/checksum scheme found. Note agreements/discrepancies in `docs/protocol.md`. Do not block on this; static findings are primary.

- [ ] **Step 7: Write `docs/protocol.md`**

Structure:
```markdown
# AK820 Pro HID Feature-Report Protocol (reverse-engineered)

Transport: 64-byte HID feature reports, report id 0x00, 35 ms inter-report delay.
Source: static RE of DeviceDriver.exe (rizin), cross-checked vs layout XML.

## Report envelope
| Byte | Meaning |
|------|---------|
| 0    | report id (0x00) |
| 1    | opcode |
| ...  | (fill from findings) |
| 63   | checksum (if any) |

## RGB commands
(opcode, params, examples — fill from Step 4)

## Key remap commands
(opcode, index encoding vs key_index, examples — fill from Steps 4–5)

## LCD / screen commands
(opcode, framing, 128x128 / 256-byte header / ≤140 frames — fill from Step 4)

## Open questions
(anything unresolved by static RE — candidates for a USB-capture pass)
```
Every section must contain concrete bytes recovered in Steps 4–5, not placeholders. Sections that static RE could not resolve go under **Open questions** with the specific unknown stated.

- [ ] **Step 8: Commit**

```bash
git add docs/protocol.md && git commit -m "docs: reverse-engineered HID protocol (foundation pass)"
```

---

## Follow-on plans (out of scope here, one spec→plan cycle each)

Once `docs/protocol.md` documents each feature's report format:
1. **RGB** — `ak820/rgb.py` + `rgb` CLI subcommand.
2. **Key remapping** — `ak820/remap.py` + `remap` CLI subcommand (uses `keymap.py`).
3. **LCD screen** — `ak820/lcd.py` + `lcd` CLI subcommand (highest uncertainty; may need a USB-capture RE sub-pass).
