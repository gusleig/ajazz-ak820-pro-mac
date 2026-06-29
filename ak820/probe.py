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
