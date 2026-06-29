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
