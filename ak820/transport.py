from __future__ import annotations
import time
import hid

VENDOR_ID = 0x0C45
KNOWN_PIDS = (0x8009, 0x800A, 0xFDFD)
REPORT_SIZE = 64
CMD_DELAY_S = 0.035
# macOS-accessible vendor config interface (wired): usage page 0xFF13 exposes a
# 64-byte Input/Output/Feature collection. Its reports are unnumbered, so the
# report-id byte is 0x00. (0x04 was the Windows MI_00 path, which macOS cannot open.)
CONFIG_USAGE_PAGE = 0xFF13
DEFAULT_REPORT_ID = 0x00


def select_interface(entries: list[dict], usage_page: int | None = CONFIG_USAGE_PAGE) -> dict | None:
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

    def send_output(self, payload: bytes, report_id: int = DEFAULT_REPORT_ID) -> int:
        """Send an HID OUTPUT report (hid_write). Note: on some macOS vendor
        interfaces (e.g. 0xFF68) this can block — feature reports are preferred."""
        if self._h is None:
            raise RuntimeError("device not open")
        body = bytes(payload[:REPORT_SIZE]).ljust(REPORT_SIZE, b"\x00")
        written = self._h.write(bytes([report_id]) + body)
        time.sleep(CMD_DELAY_S)
        return max(0, written - 1)


def find_device() -> Device | None:
    chosen = select_interface(hid.enumerate())
    return Device(chosen["path"]) if chosen else None
