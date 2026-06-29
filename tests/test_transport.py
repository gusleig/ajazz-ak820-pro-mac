from ak820.transport import select_interface, VENDOR_ID

USB_KEYBOARD_IF = {"vendor_id": VENDOR_ID, "product_id": 0x8009,
                   "usage_page": 0x0001, "interface_number": 1, "path": b"kbd"}
USB_VENDOR_IF = {"vendor_id": VENDOR_ID, "product_id": 0x8009,
                 "usage_page": 0xFF00, "interface_number": 0, "path": b"vendor"}
OTHER = {"vendor_id": 0x1234, "product_id": 0x0001,
         "usage_page": 0xFF00, "interface_number": 0, "path": b"other"}

def test_prefers_vendor_usage_page():
    chosen = select_interface([OTHER, USB_KEYBOARD_IF, USB_VENDOR_IF])
    assert chosen["path"] == b"vendor"

def test_returns_none_when_no_match():
    assert select_interface([OTHER]) is None

def test_falls_back_to_vid_pid_when_usage_page_unknown():
    chosen = select_interface([OTHER, USB_KEYBOARD_IF], usage_page=None)
    assert chosen["path"] == b"kbd"
