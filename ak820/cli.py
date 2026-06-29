from __future__ import annotations
import argparse
import sys
from ak820.transport import find_device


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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ak820", description="AJAZZ AK820 Pro config tool")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("identify", help="print connected device identity (read-only)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "identify":
        return cmd_identify()
    return 2


if __name__ == "__main__":
    sys.exit(main())
