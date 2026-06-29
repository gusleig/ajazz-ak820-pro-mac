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
