import pytest
from ak820 import replay
from ak820.replay import Packet


def test_parse_hex_lenient():
    assert replay.parse_hex("04 11 00") == bytes([0x04, 0x11, 0x00])
    assert replay.parse_hex("04:11,00") == bytes([0x04, 0x11, 0x00])
    assert replay.parse_hex("041100") == bytes([0x04, 0x11, 0x00])   # contiguous (e.g. bytes.hex())


def test_parse_trace_hex_lines_and_comments():
    text = "# a comment\n04 18 00\n\n  AA 12 38  \n"
    pkts = replay.parse_trace(text)
    assert len(pkts) == 2
    assert pkts[0] == Packet(payload=bytes([0x04, 0x18, 0x00]))
    assert pkts[1].payload == bytes([0xAA, 0x12, 0x38])
    assert pkts[1].type == "feature" and pkts[1].report_id == 0x00


def test_parse_trace_jsonl():
    text = (
        '{"data": "04 11 05", "type": "feature", "report_id": 0, "delay_ms": 50}\n'
        '{"data": [170, 18, 56], "type": "output"}\n'
    )
    pkts = replay.parse_trace(text)
    assert pkts[0] == Packet(payload=bytes([0x04, 0x11, 0x05]), type="feature",
                             report_id=0, delay_ms=50)
    assert pkts[1] == Packet(payload=bytes([0xAA, 0x12, 0x38]), type="output")


class FakeDevice:
    def __init__(self):
        self.feature_sends = []
        self.output_sends = []
        self.reads = 0
    def send_feature(self, payload, report_id=0x04):
        self.feature_sends.append((bytes(payload), report_id))
    def send_output(self, payload, report_id=0x04):
        self.output_sends.append((bytes(payload), report_id))
    def get_feature(self, report_id, length=64):
        self.reads += 1
        return bytes(65)


def test_replay_feature_and_output_dispatch():
    dev = FakeDevice()
    pkts = [
        Packet(payload=b"\x04\x18", type="feature", report_id=0x00, delay_ms=0),
        Packet(payload=b"\xAA\x12", type="output", report_id=0x00, delay_ms=0),
    ]
    n = replay.replay(dev, pkts, default_delay_ms=0)
    assert n == 2
    assert dev.feature_sends == [(b"\x04\x18", 0x00)]
    assert dev.output_sends == [(b"\xAA\x12", 0x00)]
    assert dev.reads == 2          # handshake read after each


def test_replay_dry_run_sends_nothing():
    dev = FakeDevice()
    lines = []
    pkts = [Packet(payload=b"\x04\x18", delay_ms=0)]
    n = replay.replay(dev, pkts, dry_run=True, log=lines.append)
    assert n == 0
    assert dev.feature_sends == [] and dev.output_sends == []
    assert any("0418" in s for s in lines)


def test_replay_rejects_unknown_type():
    dev = FakeDevice()
    with pytest.raises(ValueError):
        replay.replay(dev, [Packet(payload=b"\x00", type="bogus", delay_ms=0)])


def test_cli_replay_dry_run(tmp_path, capsys):
    from ak820 import cli
    f = tmp_path / "trace.hex"
    f.write_text("04 18 00\n04 f0 00\n")
    rc = cli.cmd_replay(str(f), dry_run=True)
    out = capsys.readouterr().out
    assert rc == 0
    assert "loaded 2 packet(s)" in out
    assert "0418" in out.replace(" ", "")


def test_cli_parser_replay():
    from ak820 import cli
    a = cli.build_parser().parse_args(["replay", "trace.jsonl", "--dry-run", "--delay-ms", "50"])
    assert a.command == "replay" and a.trace == "trace.jsonl"
    assert a.dry_run is True and a.delay_ms == 50 and a.handshake is True
