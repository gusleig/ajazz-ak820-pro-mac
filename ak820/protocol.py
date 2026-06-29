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
