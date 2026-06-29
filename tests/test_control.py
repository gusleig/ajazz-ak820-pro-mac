import pytest
from ak820 import control


def test_control_packet_layout():
    p = control.start_packet()
    assert len(p) == 64
    assert p[0] == 0x04 and p[1] == 0x18 and p[2] == 0x00 and p[8] == 0x01
    assert set(p[3:8]) == {0} and set(p[9:]) == {0}


def test_preamble_and_finish_commands():
    assert control.time_preamble_packet()[1] == 0x28
    assert control.finish_packet()[1] == 0xF0
    assert control.sleep_preamble_packet()[1] == 0x17
    assert control.sleep_preamble_packet()[2] == 0x01


def test_time_data_packet_exact_bytes():
    p = control.time_data_packet(2030, 11, 22, 23, 44, 0)
    assert p[0] == 0x00 and p[1] == 0x01 and p[2] == 0x5A
    assert p[3] == 30          # year - 2000
    assert (p[4], p[5], p[6], p[7], p[8]) == (11, 22, 23, 44, 0)
    assert p[10] == 0x04
    assert (p[62], p[63]) == (0xAA, 0x55)


def test_sleep_data_packet_codes():
    assert control.sleep_data_packet(0)[8] == 0
    assert control.sleep_data_packet(1)[8] == 1
    assert control.sleep_data_packet(5)[8] == 2
    assert control.sleep_data_packet(30)[8] == 3
    assert (control.sleep_data_packet(5)[62], control.sleep_data_packet(5)[63]) == (0xAA, 0x55)
    with pytest.raises(ValueError):
        control.sleep_data_packet(7)


class FakeDevice:
    def __init__(self):
        self.sends = []   # list of (payload, report_id)
    def send_feature(self, payload, report_id=0x04):
        self.sends.append((bytes(payload), report_id))
        return 64
    def get_feature(self, report_id, length=64):
        return bytes(65)


def test_sync_clock_sends_full_transaction():
    dev = FakeDevice()
    control.sync_clock(dev, 2026, 6, 29, 18, 2, 23)
    # START -> time preamble -> data -> FINISH, all on report id 0x00
    cmds = [pkt[1] for pkt, _ in dev.sends]
    assert cmds == [0x18, 0x28, 0x01, 0xF0]   # data packet's byte1 is 0x01
    assert all(rid == 0x00 for _, rid in dev.sends)
    # the data packet carries the time
    data_pkt = dev.sends[2][0]
    assert data_pkt[2] == 0x5A and data_pkt[6] == 18 and data_pkt[7] == 2


def test_set_sleep_sends_three_packets_no_finish():
    dev = FakeDevice()
    control.set_sleep(dev, 5)
    cmds = [pkt[1] for pkt, _ in dev.sends]
    assert cmds == [0x18, 0x17, 0x00]   # start, sleep preamble, data (byte1=0); no 0xF0 finish
    assert dev.sends[2][0][8] == 2       # sleep code for 5 minutes


class CliFakeDevice:
    def __init__(self):
        self.sends = []
        self.opened = self.closed = False
    def open(self): self.opened = True
    def close(self): self.closed = True
    def send_feature(self, payload, report_id=0x04): self.sends.append((bytes(payload), report_id))
    def get_feature(self, report_id, length=64): return bytes(65)


def test_cli_sync_clock_explicit_time():
    from ak820 import cli
    dev = CliFakeDevice()
    rc = cli.cmd_sync_clock(when="2026-06-29 18:02:23", finder=lambda: dev)
    assert rc == 0 and dev.closed
    cmds = [pkt[1] for pkt, _ in dev.sends]
    assert cmds == [0x18, 0x28, 0x01, 0xF0]
    assert dev.sends[2][0][6] == 18 and dev.sends[2][0][7] == 2   # hour, minute


def test_cli_set_sleep():
    from ak820 import cli
    dev = CliFakeDevice()
    rc = cli.cmd_set_sleep(minutes=5, finder=lambda: dev)
    assert rc == 0
    assert [pkt[1] for pkt, _ in dev.sends] == [0x18, 0x17, 0x00]


def test_cli_parser_has_new_commands():
    from ak820 import cli
    assert cli.build_parser().parse_args(["sync-clock"]).command == "sync-clock"
    a = cli.build_parser().parse_args(["set-sleep", "30"])
    assert a.command == "set-sleep" and a.minutes == 30


def test_mode_data_packet_exact_bytes():
    p = control.mode_data_packet(0x01, 0xFF, 0x10, 0x20, False, 5, 3, 0)
    assert p[0] == 0x01                      # mode at byte 0
    assert (p[1], p[2], p[3]) == (0xFF, 0x10, 0x20)
    assert p[8] == 0 and p[9] == 5 and p[10] == 3 and p[11] == 0
    assert (p[14], p[15]) == (0x55, 0xAA)    # delimiter LO,HI at 14,15


def test_mode_data_packet_clamps_and_rainbow():
    p = control.mode_data_packet(0x08, 0, 0, 0, True, 99, 99, 3)
    assert p[8] == 1 and p[9] == 5 and p[10] == 5 and p[11] == 3


def test_set_lighting_off_and_static_mapping():
    d1 = FakeDevice(); control.set_lighting(d1, "off", 255, 0, 0)
    data_off = d1.sends[2][0]
    assert data_off[0] == 0x02 and data_off[9] == 0          # single-on, brightness 0

    d2 = FakeDevice(); control.set_lighting(d2, "static", 0, 255, 0, brightness=4)
    data_static = d2.sends[2][0]
    assert data_static[0] == 0x07 and data_static[10] == 0   # breath, speed 0


def test_set_lighting_transaction_sequence():
    dev = FakeDevice()
    control.set_lighting(dev, "spectrum", 1, 2, 3, brightness=5, speed=2)
    assert dev.sends[0][0][1] == 0x18        # START
    assert dev.sends[1][0][1] == 0x13        # mode preamble
    assert dev.sends[2][0][0] == 0x08        # data: spectrum mode at byte 0
    assert dev.sends[3][0][1] == 0xF0        # FINISH
    assert all(rid == 0x00 for _, rid in dev.sends)


def test_set_lighting_rejects_bad_mode():
    import pytest as _pt
    with _pt.raises(ValueError):
        control.set_lighting(FakeDevice(), "disco", 0, 0, 0)


def test_cli_set_rgb():
    from ak820 import cli
    dev = CliFakeDevice()
    rc = cli.cmd_set_rgb("static", (0xFF, 0x00, 0x00), False, 5, 3, "left", finder=lambda: dev)
    assert rc == 0 and dev.closed
    assert dev.sends[2][0][0] == 0x07        # static -> breath
    assert dev.sends[2][0][1] == 0xFF        # red


def test_cli_parser_set_rgb():
    from ak820 import cli
    a = cli.build_parser().parse_args(["set-rgb", "--mode", "spectrum", "--color", "00FF00"])
    assert a.command == "set-rgb" and a.mode == "spectrum" and a.color == (0, 255, 0)


def test_recover_sends_finish_save_finish():
    dev = FakeDevice()
    control.recover(dev)
    cmds = [pkt[1] for pkt, _ in dev.sends]
    assert cmds == [0xF0, 0x02, 0xF0]
    assert all(rid == 0x00 for _, rid in dev.sends)


def test_cli_recover_no_resync():
    from ak820 import cli
    dev = CliFakeDevice()
    rc = cli.cmd_recover(resync=False, finder=lambda: dev)
    assert rc == 0 and dev.closed
    assert [pkt[1] for pkt, _ in dev.sends] == [0xF0, 0x02, 0xF0]   # no clock transaction


def test_cli_recover_with_resync_runs_clock():
    from ak820 import cli
    dev = CliFakeDevice()
    rc = cli.cmd_recover(resync=True, finder=lambda: dev)
    assert rc == 0
    cmds = [pkt[1] for pkt, _ in dev.sends]
    assert cmds[:3] == [0xF0, 0x02, 0xF0]                 # recover
    assert cmds[3:] == [0x18, 0x28, 0x01, 0xF0]           # then sync-clock transaction


def test_cli_parser_recover():
    from ak820 import cli
    a = cli.build_parser().parse_args(["recover"])
    assert a.command == "recover" and a.resync is True
    a2 = cli.build_parser().parse_args(["recover", "--no-resync"])
    assert a2.resync is False
