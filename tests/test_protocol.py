import pytest
from ak820 import protocol
from ak820.transport import REPORT_SIZE


def test_assemble_sets_opcode_and_size():
    p = protocol.assemble(protocol.OP_BEGIN)
    assert len(p) == REPORT_SIZE
    assert p[0] == 0x18
    assert set(p[1:]) == {0}


def test_assemble_writes_fields():
    p = protocol.assemble(0x11, {4: 0xAB, 8: 0x09})
    assert p[0] == 0x11
    assert p[4] == 0xAB
    assert p[8] == 0x09


def test_assemble_masks_and_validates():
    assert protocol.assemble(0x11, {4: 0x1FF})[4] == 0xFF
    with pytest.raises(ValueError):
        protocol.assemble(0x100)
    with pytest.raises(ValueError):
        protocol.assemble(0x11, {64: 1})


def test_with_tail():
    p = protocol.with_tail(protocol.assemble(0x11), 62)
    assert (p[62], p[63]) == (0x55, 0xAA)
    assert len(p) == REPORT_SIZE
