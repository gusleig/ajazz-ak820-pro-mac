from ak820.cli import cmd_identify, build_parser


class FakeDevice:
    def __init__(self): self.info = {}; self.closed = False
    def open(self): self.info = {"manufacturer": "SONiX", "product": "AK820", "serial": "0001"}
    def close(self): self.closed = True


def test_identify_success(capsys):
    dev = FakeDevice()
    rc = cmd_identify(finder=lambda: dev)
    out = capsys.readouterr().out
    assert rc == 0
    assert "AK820" in out
    assert dev.closed is True


def test_identify_no_device(capsys):
    rc = cmd_identify(finder=lambda: None)
    assert rc == 1
    assert "No AK820" in capsys.readouterr().out


def test_parser_has_identify():
    args = build_parser().parse_args(["identify"])
    assert args.command == "identify"
