"""Replay a captured sequence of HID packets to the keyboard.

Purpose: reproduce the official driver's exact behaviour (e.g. a key remap) from a
USB/API capture *before* we understand the byte layout. Once a replay makes the
desired change, the captured bytes become the spec to decode. See
docs/USB-CAPTURE-GUIDE.md and docs/REMAP-RESEARCH.md.

Trace format — one packet per line, two accepted forms:

  * JSON object:
      {"data": "04 11 00 ...", "type": "feature", "report_id": 0, "delay_ms": 30}
    `data` may be a hex string (spaces/colons/commas ignored) or a list of ints.
    `type` is "feature" (default) or "output"; `report_id`/`delay_ms` optional.

  * Plain hex line:
      04 11 00 ...            (defaults: type=feature, report_id=0x00)

Blank lines and lines starting with '#' are ignored.

Framing note: `data`/payload is the report *payload* (the bytes after the HID
report-id byte). On macOS this keyboard's control reports use report id 0x00, and
the leading 0x04 of a control packet is a *data* byte — so a Windows capture's
`04 18 ...` payload is sent verbatim with report_id 0x00.
"""
from __future__ import annotations
from dataclasses import dataclass
import json
import time


@dataclass(frozen=True)
class Packet:
    payload: bytes
    type: str = "feature"        # "feature" (send_feature) or "output" (write)
    report_id: int = 0x00
    delay_ms: int | None = None  # None -> replay default


def parse_hex(s: str) -> bytes:
    """Parse a hex string with or without separators ('04 11', '04:11', '0411')."""
    cleaned = "".join(c for c in s if c not in " :,\t")
    return bytes.fromhex(cleaned)


def parse_trace(text: str) -> list[Packet]:
    """Parse trace text into a list of Packets (JSON-object lines and/or hex lines)."""
    packets: list[Packet] = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("{"):
            obj = json.loads(line)
            d = obj["data"]
            payload = parse_hex(d) if isinstance(d, str) else bytes(d)
            packets.append(Packet(
                payload=payload,
                type=str(obj.get("type", "feature")),
                report_id=int(obj.get("report_id", 0x00)),
                delay_ms=obj.get("delay_ms"),
            ))
        else:
            packets.append(Packet(payload=parse_hex(line)))
    return packets


def replay(dev, packets: list[Packet], *, default_delay_ms: int = 30,
           handshake: bool = True, dry_run: bool = False, log=print) -> int:
    """Send each packet to `dev`. Returns the number of packets sent.

    `dev` must expose `send_feature(payload, report_id=...)`, `send_output(payload,
    report_id=...)`, and `get_feature(report_id)` (the handshake read).
    """
    sent = 0
    for i, p in enumerate(packets):
        if dry_run:
            log(f"[{i:3d}] {p.type:7s} rid=0x{p.report_id:02x} {p.payload.hex()}")
            continue
        if p.type == "feature":
            dev.send_feature(p.payload, report_id=p.report_id)
        elif p.type == "output":
            dev.send_output(p.payload, report_id=p.report_id)
        else:
            raise ValueError(f"packet {i}: unknown type {p.type!r} (use 'feature' or 'output')")
        if handshake:
            try:
                dev.get_feature(p.report_id)
            except Exception:
                pass
        delay = p.delay_ms if p.delay_ms is not None else default_delay_ms
        time.sleep(delay / 1000.0)
        sent += 1
    return sent
