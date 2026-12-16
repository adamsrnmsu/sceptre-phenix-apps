"""The Modbus endpoint XML of a field device, built from its metadata.

The templates keep the register lists. This module writes what comes before
them: the opening tag of a `<modbus-server>` or `<modbus-connection>` with its
endpoint and, for a serial line, the settings from `SerialSettings`. A setting
that metadata leaves out is not written, so stock bennu (which ignores unknown
keys) and ferrofire's own defaults both still work.
"""

import xml.etree.ElementTree as ET
from typing import Any

SERIAL = "modbus-serial"

# SerialSettings field -> the XML key ferrofire reads
_SETTING_KEYS = {
    "baud_rate": "baud",
    "parity": "parity",
    "stop_bits": "stop-bits",
    "framing": "framing",
    "unit_id": "unit-id",
}


def _element(tag: str, text: Any) -> ET.Element:
    elem = ET.Element(tag)
    elem.text = str(text)
    return elem


def _setting_elements(settings: Any) -> list[ET.Element]:
    if settings is None:
        return []
    return [
        _element(key, value)
        for field, key in _SETTING_KEYS.items()
        if (value := getattr(settings, field)) is not None
    ]


def _open_tag(
    tag: str, children: list[ET.Element], indent: str, child_indent: str | None
) -> str:
    """The tag and its children, with no closing tag and no final newline."""

    child_indent = indent + "    " if child_indent is None else child_indent
    lines = [f"{indent}<{tag}>"]
    lines += [child_indent + ET.tostring(c, encoding="unicode") for c in children]
    return "\n".join(lines)


def server_open(
    protocol: Any, ip: str, name: str, indent: str, *, child_indent: str | None = None
) -> str:
    """Opening of the `<modbus-server>` of a field device.

    `protocol` is the device's own protocol entry (a `configs.Protocol`), `ip`
    its address and `name` its hostname.
    """

    serial = protocol.protocol == SERIAL
    children = [
        _element("endpoint", protocol.serial_dev if serial else f"tcp://{ip}:502"),
        _element("event-logging", f"{name}-modbus-tcp-server.log"),
    ]
    if serial:
        children += [_element("ip", ip), *_setting_elements(protocol.settings)]
    return _open_tag("modbus-server", children, indent, child_indent)


def connection_open(
    protocol: Any,
    ip: str,
    device: str | None,
    indent: str,
    *,
    unit_id: int | None = None,
    child_indent: str | None = None,
) -> str:
    """Opening of the `<modbus-connection>` a client or fep uses to poll a server.

    `protocol` is the polled server's protocol entry, whose line settings the
    client shares. `ip` is the server's address and `device` the client's own
    serial device. `unit_id` is only for a TCP connection. A serial connection
    takes its unit-id from the settings.
    """

    if protocol.protocol == SERIAL:
        children = [
            _element("endpoint", device),
            *_setting_elements(protocol.settings),
        ]
    else:
        children = [_element("endpoint", f"tcp://{ip}:502")]
        if unit_id is not None:
            children.append(_element("unit-id", unit_id))
    return _open_tag("modbus-connection", children, indent, child_indent)
