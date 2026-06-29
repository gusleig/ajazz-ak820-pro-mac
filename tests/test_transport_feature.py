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
