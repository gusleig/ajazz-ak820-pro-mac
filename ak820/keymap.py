from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import xml.etree.ElementTree as ET


@dataclass(frozen=True)
class Key:
    name: str
    usage: int
    key_index: int
    light_index: int
    row: int
    col: int
    fn_disabled: bool


def load_keymap(xml_path: str | Path) -> list[Key]:
    root = ET.parse(Path(xml_path)).getroot()
    keys: list[Key] = []
    for el in root.iter("key"):
        row, col = el.attrib["row_col"].split("#")
        keys.append(
            Key(
                name=el.attrib["name"],
                usage=int(el.attrib["code"], 16),
                key_index=int(el.attrib["key_index"]),
                light_index=int(el.attrib["light_index"]),
                row=int(row),
                col=int(col),
                fn_disabled=el.attrib.get("fnlayer_disable", "0") == "1",
            )
        )
    return keys


def by_name(keys: list[Key]) -> dict[str, Key]:
    return {k.name: k for k in keys}


def by_index(keys: list[Key]) -> dict[int, Key]:
    return {k.key_index: k for k in keys}
