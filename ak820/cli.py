from __future__ import annotations
import argparse
import datetime
import sys
from ak820.transport import find_device, DEFAULT_REPORT_ID
from ak820 import protocol
from ak820 import probe
from ak820 import control


def cmd_identify(finder=find_device) -> int:
    dev = finder()
    if dev is None:
        print("No AK820 device found. Connect via USB-C cable or 2.4G dongle "
              "(Bluetooth config is not supported).")
        return 1
    try:
        dev.open()
        info = dev.info
        print(f"Manufacturer: {info.get('manufacturer')}")
        print(f"Product:      {info.get('product')}")
        print(f"Serial:       {info.get('serial')}")
    finally:
        dev.close()
    return 0


def _hexp(b: bytes) -> str:
    return b.hex()


def _with_device(finder):
    dev = finder()
    if dev is None:
        print("No AK820 device found. Connect via USB-C cable or 2.4G dongle "
              "(Bluetooth config is not supported).")
    return dev


def _parse_set(token: str) -> tuple[int, int]:
    off_s, val_s = token.split("=", 1)
    return int(off_s, 0), int(val_s, 0)


def cmd_probe_handshake(report_id: int = DEFAULT_REPORT_ID, finder=find_device) -> int:
    dev = _with_device(finder)
    if dev is None:
        return 1
    try:
        dev.open()
        rb = probe.send_and_readback(dev, protocol.assemble(protocol.OP_BEGIN),
                                     read_report_id=report_id, report_id=report_id)
        print(f"sent: {_hexp(rb.sent)}")
        print(f"recv: {_hexp(rb.received)}")
    finally:
        dev.close()
    return 0


def cmd_probe_snapshot(report_id: int, finder=find_device) -> int:
    dev = _with_device(finder)
    if dev is None:
        return 1
    try:
        dev.open()
        print(f"recv: {_hexp(probe.snapshot(dev, report_id))}")
    finally:
        dev.close()
    return 0


def cmd_probe_send(opcode: int, sets: dict[int, int], read_report_id: int,
                   report_id: int = DEFAULT_REPORT_ID, dry_run: bool = False,
                   finder=find_device) -> int:
    payload = protocol.assemble(opcode, sets)
    print(f"payload: {_hexp(payload)}")
    if dry_run:
        print("dry-run: nothing sent")
        return 0
    dev = _with_device(finder)
    if dev is None:
        return 1
    try:
        dev.open()
        rb = probe.send_and_readback(dev, payload, read_report_id=read_report_id,
                                     report_id=report_id)
        print(f"recv: {_hexp(rb.received)}")
        print(f"diff: {probe.diff_bytes(rb.sent, rb.received)}")
    finally:
        dev.close()
    return 0


def cmd_sync_clock(when: str | None = None, finder=find_device) -> int:
    dt = (datetime.datetime.strptime(when, "%Y-%m-%d %H:%M:%S")
          if when else datetime.datetime.now())
    dev = _with_device(finder)
    if dev is None:
        return 1
    try:
        dev.open()
        control.sync_clock(dev, dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second)
        print(f"clock synced to {dt:%Y-%m-%d %H:%M:%S}")
    finally:
        dev.close()
    return 0


def cmd_set_sleep(minutes: int, finder=find_device) -> int:
    dev = _with_device(finder)
    if dev is None:
        return 1
    try:
        dev.open()
        control.set_sleep(dev, minutes)
        print(f"sleep timer set to {'never' if minutes == 0 else f'{minutes} min'}")
    finally:
        dev.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ak820", description="AJAZZ AK820 Pro config tool")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("identify", help="print connected device identity (read-only)")

    sc = sub.add_parser("sync-clock", help="set the keyboard clock (defaults to now)")
    sc.add_argument("--time", dest="when", default=None,
                    help="time as 'YYYY-MM-DD HH:MM:SS' (default: current local time)")
    sl = sub.add_parser("set-sleep", help="set the sleep timer")
    sl.add_argument("minutes", type=int, choices=[0, 1, 5, 30],
                    help="0=never, or 1 / 5 / 30 minutes")

    pp = sub.add_parser("probe", help="developer HID discovery toolkit")
    psub = pp.add_subparsers(dest="probe_cmd", required=True)
    h = psub.add_parser("handshake", help="send 0x18 begin and read back")
    h.add_argument("--report-id", type=lambda x: int(x, 16), default=DEFAULT_REPORT_ID)
    s = psub.add_parser("snapshot", help="read a feature report")
    s.add_argument("--report-id", type=lambda x: int(x, 16), default=DEFAULT_REPORT_ID)
    sd = psub.add_parser("send", help="assemble+send a report, diff the read-back")
    sd.add_argument("--opcode", type=lambda x: int(x, 16), required=True)
    sd.add_argument("--set", dest="sets", action="append", default=[], type=_parse_set)
    sd.add_argument("--read-id", type=lambda x: int(x, 16), default=DEFAULT_REPORT_ID)
    sd.add_argument("--report-id", type=lambda x: int(x, 16), default=DEFAULT_REPORT_ID)
    sd.add_argument("--dry-run", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "identify":
        return cmd_identify()
    if args.command == "sync-clock":
        return cmd_sync_clock(when=args.when)
    if args.command == "set-sleep":
        return cmd_set_sleep(minutes=args.minutes)
    if args.command == "probe":
        if args.probe_cmd == "handshake":
            return cmd_probe_handshake(report_id=args.report_id)
        if args.probe_cmd == "snapshot":
            return cmd_probe_snapshot(report_id=args.report_id)
        if args.probe_cmd == "send":
            return cmd_probe_send(opcode=args.opcode, sets=dict(args.sets),
                                  read_report_id=args.read_id, report_id=args.report_id,
                                  dry_run=args.dry_run)
    return 2


if __name__ == "__main__":
    sys.exit(main())
