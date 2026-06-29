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
CMD_MODE = 0x13

# sleep timer: minutes -> device code (0 = never)
SLEEP_CODES = {0: 0, 1: 1, 5: 2, 30: 3}

# RGB lighting
MAX_BRIGHTNESS = 5
MAX_SPEED = 5
LIGHTING_MODES = {
    "off": 0x00, "static": 0x01, "single-on": 0x02, "single-off": 0x03,
    "glittering": 0x04, "falling": 0x05, "colourful": 0x06, "breath": 0x07,
    "spectrum": 0x08, "outward": 0x09, "scrolling": 0x0A, "rolling": 0x0B,
    "rotating": 0x0C, "explode": 0x0D, "launch": 0x0E, "ripples": 0x0F,
    "flowing": 0x10, "pulsating": 0x11, "tilt": 0x12, "shuttle": 0x13,
}
DIRECTIONS = {"left": 0, "down": 1, "up": 2, "right": 3}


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


def mode_preamble_packet() -> bytes:
    return control_packet(CMD_MODE, 0x00, 0x01)


def mode_data_packet(mode: int, r: int, g: int, b: int, rainbow: bool,
                     brightness: int, speed: int, direction: int) -> bytes:
    """64-byte RGB lighting payload. byte 0 is the mode value (data, not a report id)."""
    p = bytearray(REPORT_SIZE)
    p[0] = mode & 0xFF
    p[1] = r & 0xFF
    p[2] = g & 0xFF
    p[3] = b & 0xFF
    p[8] = 1 if rainbow else 0
    p[9] = min(brightness, MAX_BRIGHTNESS)
    p[10] = min(speed, MAX_SPEED)
    p[11] = direction & 0xFF
    p[14] = DELIM_LO   # 0x55
    p[15] = DELIM_HI   # 0xAA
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


def save_packet() -> bytes:
    return control_packet(CMD_SAVE, 0x00, 0x00)


def recover(dev: Device) -> None:
    """Clear a dangling/aborted multi-packet transaction.

    An interrupted upload (e.g. an image upload whose data phase failed) can leave
    the screen stuck mid-transaction and stop the clock. Sending FINISH/SAVE/FINISH
    closes the transaction so the device resumes normal display.
    """
    _send(dev, finish_packet())
    _send(dev, save_packet())
    _send(dev, finish_packet())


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


def set_lighting(dev: Device, mode: str, r: int, g: int, b: int, *,
                 rainbow: bool = False, brightness: int = MAX_BRIGHTNESS,
                 speed: int = 3, direction: str = "left") -> None:
    """Set RGB lighting. `mode`/`direction` are names from LIGHTING_MODES/DIRECTIONS.

    The reference maps "off" -> single-on at brightness 0, and "static" -> breath at
    speed 0 (the firmware has no literal off/static mode).
    """
    if mode not in LIGHTING_MODES:
        raise ValueError(f"unknown mode {mode!r}; choose from {sorted(LIGHTING_MODES)}")
    if direction not in DIRECTIONS:
        raise ValueError(f"unknown direction {direction!r}; choose from {sorted(DIRECTIONS)}")

    if mode == "off":
        code, speed, brightness = LIGHTING_MODES["single-on"], 0, 0
    elif mode == "static":
        code, speed = LIGHTING_MODES["breath"], 0
    else:
        code = LIGHTING_MODES[mode]

    data = mode_data_packet(code, r, g, b, rainbow, brightness, speed, DIRECTIONS[direction])
    transaction(dev, mode_preamble_packet(), data)
