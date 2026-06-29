# ak820

macOS configuration tool for the AJAZZ AK820 Pro keyboard (SONiX VID 0x0C45).

Configures over USB-C cable or the 2.4G dongle (Bluetooth config is not supported
by the hardware). Settings persist to onboard memory.

## Setup

    python3 -m venv .venv && source .venv/bin/activate
    pip install -e ".[dev]"

## Usage

    ak820 identify
