from ak820.transport import select_interface, VENDOR_ID, CONFIG_USAGE_PAGE

USB_KEYBOARD_IF = {"vendor_id": VENDOR_ID, "product_id": 0x8009,
                   "usage_page": 0x0001, "interface_number": 1, "path": b"kbd"}
# 0xFF13 is the macOS-accessible vendor config interface (Input/Output/Feature)
USB_CONFIG_IF = {"vendor_id": VENDOR_ID, "product_id": 0x8009,
                 "usage_page": CONFIG_USAGE_PAGE, "interface_number": 3, "path": b"config"}
# 0xFF68 is the other openable vendor interface (firmware/bulk: no feature report)
USB_BULK_IF = {"vendor_id": VENDOR_ID, "product_id": 0x8009,
               "usage_page": 0xFF68, "interface_number": 2, "path": b"bulk"}
OTHER = {"vendor_id": 0x1234, "product_id": 0x0001,
         "usage_page": 0xFF13, "interface_number": 0, "path": b"other"}


def test_prefers_config_usage_page():
    chosen = select_interface([OTHER, USB_KEYBOARD_IF, USB_BULK_IF, USB_CONFIG_IF])
    assert chosen["path"] == b"config"


def test_does_not_pick_bulk_over_config():
    # 0xFF68 (bulk) must not win over 0xFF13 (config) even when listed first
    chosen = select_interface([USB_BULK_IF, USB_CONFIG_IF])
    assert chosen["path"] == b"config"


def test_returns_none_when_no_match():
    assert select_interface([OTHER]) is None


def test_falls_back_to_vid_pid_when_usage_page_unknown():
    chosen = select_interface([OTHER, USB_KEYBOARD_IF], usage_page=None)
    assert chosen["path"] == b"kbd"
