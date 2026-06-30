from pathlib import Path
import pytest
from ak820.keymap import load_keymap, by_name, by_index, Key

XML = Path(__file__).resolve().parents[1] / "extracted/app/layouts/rgb-keyboard.xml"

# The layout XML is extracted from the proprietary AJAZZ installer (gitignored, not
# redistributed). These tests run when it's present locally; on a fresh clone they skip.
pytestmark = pytest.mark.skipif(
    not XML.exists(),
    reason="layout XML not present (run the extraction step; see docs/protocol.md)",
)

def test_loads_all_keys():
    keys = load_keymap(XML)
    assert len(keys) == 81

def test_esc_key_fields():
    k = by_name(load_keymap(XML))["Esc"]
    assert k.usage == 0x29
    assert k.key_index == 1
    assert k.light_index == 1
    assert k.row == 0 and k.col == 0
    assert k.fn_disabled is True

def test_fn_key_parsed():
    k = by_name(load_keymap(XML))["Fn"]
    assert k.usage == 0xAF
    assert k.key_index == 96

def test_index_lookup_non_contiguous():
    idx = by_index(load_keymap(XML))
    # key_index is non-contiguous; 97 is absent, 98 (Ctrl_R) present
    assert 97 not in idx
    assert idx[98].name == "Ctrl_R"
