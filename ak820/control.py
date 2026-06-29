"""AK820 Pro vendor control protocol: clock sync and sleep timer.

The byte-level protocol was reverse-engineered by these community projects:
  - gohv/EPOMAKER-Ajazz-AK820-Pro
  - TaxMachine/ajazz-keyboard-software-linux
  - Aiacos/ajazz-control-center  (the "writeFeature + readFeature + delays" handshake note)

macOS framing note: the reference projects use raw libusb where a packet's byte 0
(0x04 for control packets, 0x00 for data packets) is the first DATA byte of an
*unnumbered* (report-id 0) feature report. Via hidapi we therefore send HID report
id 0x00 followed by the full 64-byte packet, so byte 0 survives as data. After every
send we do a short delay and a get_feature read (the handshake that makes the device
act on the command). Verified working on macOS (wired, interface 3 / usagePage 0xFF13).
"""
from __future__ import annotations
from ak820.transport import Device, REPORT_SIZE

WIRE_REPORT_ID = 0x00          # HID report id on the wire (reports are unnumbered)
CONTROL_LEAD = 0x04            # byte 0 of control packets (data, not a report id)
DELIM_HI = 0xAA               # byte 62
DELIM_LO = 0x55               # byte 63

# command codes (byte 1 of control packets)
CMD_START = 0x18
CMD_FINISH = 0xF0
CMD_SAVE = 0x02
CMD_TIME = 0x28
CMD_SLEEP = 0x17

# sleep timer: minutes -> device code (0 = never)
SLEEP_CODES = {0: 0, 1: 1, 5: 2, 30: 3}


def control_packet(command: int, byte2: int, byte8: int) -> bytes:
    """A 64-byte control packet: [0]=0x04, [1]=command, [2]=byte2, [8]=byte8."""
    p = bytearray(REPORT_SIZE)
    p[0] = CONTROL_LEAD
    p[1] = command
    p[2] = byte2
    p[8] = byte8
    return bytes(p)


def start_packet() -> bytes:
    return control_packet(CMD_START, 0x00, 0x01)


def finish_packet() -> bytes:
    return control_packet(CMD_FINISH, 0x00, 0x01)


def time_preamble_packet() -> bytes:
    return control_packet(CMD_TIME, 0x00, 0x01)


def sleep_preamble_packet() -> bytes:
    return control_packet(CMD_SLEEP, 0x01, 0x01)


def time_data_packet(year: int, month: int, day: int,
                     hour: int, minute: int, second: int) -> bytes:
    """64-byte time payload (binary values, not BCD)."""
    p = bytearray(REPORT_SIZE)
    p[0] = 0x00
    p[1] = 0x01
    p[2] = 0x5A
    p[3] = (year - 2000) & 0xFF
    p[4] = month
    p[5] = day
    p[6] = hour
    p[7] = minute
    p[8] = second
    p[10] = 0x04
    p[62] = DELIM_HI
    p[63] = DELIM_LO
    return bytes(p)


def sleep_data_packet(minutes: int) -> bytes:
    """64-byte sleep-timer payload. `minutes` must be one of 0 (never), 1, 5, 30."""
    if minutes not in SLEEP_CODES:
        raise ValueError(f"sleep minutes must be one of {sorted(SLEEP_CODES)}; got {minutes}")
    p = bytearray(REPORT_SIZE)
    p[8] = SLEEP_CODES[minutes]
    p[62] = DELIM_HI
    p[63] = DELIM_LO
    return bytes(p)


def _send(dev: Device, packet: bytes) -> None:
    """Send one 64-byte packet (report id 0x00) then do the handshake read."""
    dev.send_feature(packet, report_id=WIRE_REPORT_ID)   # send_feature already settles ~35ms
    try:
        dev.get_feature(WIRE_REPORT_ID)                  # handshake read; result/errors ignored
    except Exception:
        pass


def transaction(dev: Device, preamble: bytes, data: bytes) -> None:
    """START -> preamble -> data -> FINISH(0xF0)."""
    _send(dev, start_packet())
    _send(dev, preamble)
    _send(dev, data)
    _send(dev, finish_packet())


def sync_clock(dev: Device, year: int, month: int, day: int,
               hour: int, minute: int, second: int) -> None:
    transaction(dev, time_preamble_packet(),
                time_data_packet(year, month, day, hour, minute, second))


def set_sleep(dev: Device, minutes: int) -> None:
    """Set the sleep timer (START -> preamble -> data, no FINISH per the reference)."""
    _send(dev, start_packet())
    _send(dev, sleep_preamble_packet())
    _send(dev, sleep_data_packet(minutes))
