"""Serial settings for modbus-serial: metadata, the XML they produce, and the
two bugs fixed alongside them (the dropped `modbus-serial` block, and a client
reading the server's serial device)."""

import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import pytest
from box import Box

from phenix_apps.apps.sceptre import modbus, validation
from phenix_apps.apps.sceptre.metadata import SceptreMetadataParser, SerialSettings
from phenix_apps.apps.sceptre.tests.conftest import host, topo_node
from phenix_apps.apps.sceptre.tests.test_sceptre_golden import INPUT_FILE, _run_stage
from phenix_apps.common import error
from phenix_apps.common.metadata import validate_metadata

RTU = {"type": "shunt", "name": "shunt-3"}
RTU_SERIAL = {
    "baud-rate": 19200,
    "parity": "even",
    "stop-bits": 2,
    "framing": "rtu",
    "unit-id": 3,
}


def parse(**extra):
    return SceptreMetadataParser(
        Box(
            {
                "infrastructure": "power-transmission",
                "provider": "provider-1",
                "modbus-serial": [RTU],
                **extra,
            }
        ),
        "rtu-3",
    )


# --- metadata ---------------------------------------------------------------


def test_modbus_serial_block_is_kept_by_the_parser():
    """The bug: `modbus-serial` was missing from the parser's protocol list."""

    assert parse().devices_by_protocol == {"modbus-serial": [RTU]}


def test_no_serial_block_means_no_settings():
    assert parse().serial_by_protocol == {}


def test_settings_parse_with_their_metadata_names():
    settings = parse(serial={"modbus-serial": RTU_SERIAL}).serial_by_protocol[
        "modbus-serial"
    ]

    assert (
        settings.baud_rate,
        settings.parity,
        settings.stop_bits,
        settings.framing,
        settings.unit_id,
    ) == (19200, "even", 2, "rtu", 3)


def test_every_setting_is_optional():
    settings = parse(serial={"modbus-serial": {}}).serial_by_protocol["modbus-serial"]

    assert settings.framing is None
    assert settings.unit_id is None


@pytest.mark.parametrize(
    ("serial", "error_text"),
    [
        ({"modbus-serial": {"framing": "rtu"}}, "framing 'rtu' needs unit-id"),
        (
            {"modbus-serial": {"framing": "rtu", "unit-id": 0}},
            "unit-id: Input should be greater than or equal to 1",
        ),
        (
            {"modbus-serial": {"unit-id": 248}},
            "unit-id: Input should be less than or equal to 247",
        ),
        ({"modbus-serial": {"framing": "ascii"}}, "framing: Input should be 'mbap'"),
        ({"modbus-serial": {"parity": "mark"}}, "parity: Input should be 'none'"),
        ({"modbus-serial": {"stop-bits": 3}}, "stop-bits: Input should be 1 or 2"),
        (
            {"modbus-serial": {"baud-rate": "9600"}},
            "baud-rate: Input should be a valid integer",
        ),
        ({"modbus-serial": {"baud-rate": 0}}, "baud-rate: Input should be greater"),
        ({"dnp3-serial": {"baud-rate": 9600}}, "serial.dnp3-serial: no serial"),
    ],
)
def test_bad_settings_name_the_host_and_the_field(serial, error_text):
    with pytest.raises(error.AppError, match="rtu-3") as ex:
        parse(serial=serial)

    assert error_text in str(ex.value)


def test_settings_for_a_protocol_with_no_devices_are_an_error():
    with pytest.raises(error.AppError, match="has no modbus-serial devices"):
        SceptreMetadataParser(
            Box(
                {
                    "infrastructure": "power-transmission",
                    "provider": "p",
                    "modbus": [RTU],
                    "serial": {"modbus-serial": {"baud-rate": 9600}},
                }
            ),
            "rtu-3",
        )


def test_a_misspelled_setting_is_a_warning_with_a_hint():
    _, warnings = validate_metadata(SerialSettings, {"baudrate": 9600}, "rtu-3")

    assert warnings == [
        "baudrate: unknown key, ignored. Fix: remove it (did you mean 'baud-rate'?)"
    ]


# --- the XML builder ---------------------------------------------------------


def protocol(name, device=None, settings=None):
    return SimpleNamespace(protocol=name, serial_dev=device, settings=settings)


def test_tcp_server_opening():
    assert modbus.server_open(protocol("modbus"), "10.0.0.5", "rtu-2", "  ") == (
        "  <modbus-server>\n"
        "      <endpoint>tcp://10.0.0.5:502</endpoint>\n"
        "      <event-logging>rtu-2-modbus-tcp-server.log</event-logging>"
    )


def test_serial_server_without_settings_writes_only_what_it_had_before():
    xml = modbus.server_open(
        protocol("modbus-serial", "/dev/ttyS0"), "10.0.0.5", "r", ""
    )

    assert xml.splitlines()[1:] == [
        "    <endpoint>/dev/ttyS0</endpoint>",
        "    <event-logging>r-modbus-tcp-server.log</event-logging>",
        "    <ip>10.0.0.5</ip>",
    ]


def test_serial_server_writes_the_settings_it_was_given():
    settings = SerialSettings(**RTU_SERIAL)
    xml = modbus.server_open(
        protocol("modbus-serial", "/dev/ttyS0", settings), "10.0.0.5", "r", ""
    )

    assert xml.splitlines()[4:] == [
        "    <baud>19200</baud>",
        "    <parity>even</parity>",
        "    <stop-bits>2</stop-bits>",
        "    <framing>rtu</framing>",
        "    <unit-id>3</unit-id>",
    ]


def test_tcp_connection_has_a_unit_id_only_when_asked():
    assert "unit-id" in modbus.connection_open(
        protocol("modbus"), "10.0.0.5", None, "", unit_id=1
    )
    assert "unit-id" not in modbus.connection_open(
        protocol("modbus"), "10.0.0.5", None, ""
    )


def test_serial_mbap_connection_has_no_unit_id():
    settings = SerialSettings(**{"baud-rate": 9600, "framing": "mbap"})
    xml = modbus.connection_open(
        protocol("modbus-serial", "/dev/rtu", settings), "10.0.0.5", "/dev/cli", ""
    )

    assert xml.splitlines() == [
        "<modbus-connection>",
        "    <endpoint>/dev/cli</endpoint>",
        "    <baud>9600</baud>",
        "    <framing>mbap</framing>",
    ]


def test_serial_rtu_connection_takes_the_unit_id_from_the_settings():
    xml = modbus.connection_open(
        protocol("modbus-serial", "/dev/rtu", SerialSettings(**RTU_SERIAL)),
        "10.0.0.5",
        "/dev/cli",
        "",
        unit_id=1,
    )

    assert xml.count("<unit-id>") == 1
    assert "<unit-id>3</unit-id>" in xml


# --- rendered configs --------------------------------------------------------


def render(monkeypatch, tmp_path, serial=None):
    """Run both stages on the golden input, with rtu-3 (modbus-serial) polled by
    client-1 and fep-1, each with a serial interface of its own. client-1 also
    polls rtu-1 (dnp3) and rtu-2 (modbus over TCP)."""

    exp = Box.from_yaml(INPUT_FILE.read_text())
    if serial is not None:
        host(exp, "rtu-3").metadata["serial"] = {"modbus-serial": serial}
    host(exp, "client-1").metadata.connected_rtus = ["rtu-1", "rtu-2", "rtu-3"]
    host(exp, "fep-1").metadata.connected_rtus = ["rtu-2", "rtu-3"]
    for name, device in (("client-1", "/dev/ttyCLI"), ("fep-1", "/dev/ttyFEP")):
        topo_node(exp, name).network.interfaces.append(
            Box(name="IF9", type="serial", vlan="serial", device=device, address="")
        )

    base = tmp_path / "exp"
    out = _run_stage(monkeypatch, exp.to_yaml(), "configure", base)
    _run_stage(monkeypatch, out, "pre-start", base)

    def config(hostname):
        return ET.fromstring((base / "sceptre" / hostname / "config.xml").read_text())

    return config


def serial_connection(root):
    """The one connection that opens a device, not a tcp:// endpoint."""

    (conn,) = [
        c for c in root.iter("modbus-connection") if c.findtext("endpoint")[0] == "/"
    ]
    return conn


def test_server_client_and_fep_agree_on_the_line(monkeypatch, tmp_path):
    config = render(monkeypatch, tmp_path, RTU_SERIAL)

    server = config("rtu-3").find(".//modbus-server")
    assert server.findtext("endpoint") == "/dev/ttyS0"
    line = {
        "baud": "19200",
        "parity": "even",
        "stop-bits": "2",
        "framing": "rtu",
        "unit-id": "3",
    }
    assert {k: server.findtext(k) for k in line} == line

    for hostname in ("client-1", "fep-1"):
        conn = serial_connection(config(hostname))
        assert {k: conn.findtext(k) for k in line} == line, hostname


def test_client_uses_its_own_serial_device_not_the_servers(monkeypatch, tmp_path):
    """The bug: the client template read the server config's serial_dev."""

    config = render(monkeypatch, tmp_path, RTU_SERIAL)

    client = serial_connection(config("client-1"))
    assert client.findtext("endpoint") == "/dev/ttyCLI"
    fep = serial_connection(config("fep-1"))
    assert fep.findtext("endpoint") == "/dev/ttyFEP"


def test_a_serial_connection_is_closed(monkeypatch, tmp_path):
    """fd_client.mako left a modbus-serial connection without its end tag."""

    config = render(monkeypatch, tmp_path, RTU_SERIAL)

    conn = serial_connection(config("client-1"))
    assert conn.find("holding-register") is not None or conn.find("coil") is not None
    # the end tag closes it, so the next element is not nested in it
    assert conn.find("modbus-connection") is None


def test_client_config_is_well_formed_xml(monkeypatch, tmp_path):
    """fd_client.mako closed <modbus-client> with </modbus-tcp-client>."""

    root = render(monkeypatch, tmp_path, RTU_SERIAL)("client-1")

    assert root.find(".//modbus-tcp-client") is None


def test_client_has_one_block_per_protocol_family(monkeypatch, tmp_path):
    """A TCP and a serial server of one protocol share one client block. Two
    blocks bound the same command port, and the second bind failed."""

    comms = render(monkeypatch, tmp_path, RTU_SERIAL)("client-1").find(".//comms")

    assert [c.tag for c in comms] == ["dnp3-client", "modbus-client"]
    conns = comms.find("modbus-client").iter("modbus-connection")
    endpoints = [c.findtext("endpoint") for c in conns]
    assert endpoints == ["tcp://10.2.0.21:502", "/dev/ttyCLI"]


def test_client_blocks_have_their_own_command_ports(monkeypatch, tmp_path):
    comms = render(monkeypatch, tmp_path, RTU_SERIAL)("client-1").find(".//comms")

    ports = [c.findtext("command-interface") for c in comms]
    assert ports == ["tcp://10.1.0.31:1330", "tcp://10.1.0.31:1331"]


def test_every_protocol_family_gets_its_own_command_port():
    """iec60870-5-104 used 1330, the dnp3 port."""

    from mako.template import Template

    servers = [
        SimpleNamespace(
            name=f"rtu-{i}",
            ipaddr=f"10.0.0.{i}",
            counter=i,
            protocols=[SimpleNamespace(protocol=p, devices=[], settings=None)],
        )
        for i, p in enumerate(["dnp3", "modbus", "bacnet", "iec60870-5-104"], 1)
    ]
    template = Path(modbus.__file__).parent / "templates" / "fd_client.mako"
    text = Template(filename=str(template)).render(
        server_configs=servers, client_serial={}, command_endpoint="10.9.9.9", name="c"
    )

    comms = ET.fromstring(text).find(".//comms")
    ports = {c.tag: c.findtext("command-interface") for c in comms}
    assert ports == {
        "bacnet-client": "tcp://10.9.9.9:1332",
        "dnp3-client": "tcp://10.9.9.9:1330",
        "iec60870-5-104-client": "tcp://10.9.9.9:1333",
        "modbus-client": "tcp://10.9.9.9:1331",
    }


def test_without_settings_the_serial_config_has_no_serial_keys(monkeypatch, tmp_path):
    config = render(monkeypatch, tmp_path)

    server = config("rtu-3").find(".//modbus-server")
    assert [c.tag for c in server][:3] == ["endpoint", "event-logging", "ip"]
    conn = serial_connection(config("client-1"))
    assert conn.findtext("endpoint") == "/dev/ttyCLI"
    assert conn.find("baud") is None
    assert conn.find("framing") is None
    assert conn.find("unit-id") is None


def test_tcp_modbus_is_unchanged_by_serial_settings(monkeypatch, tmp_path):
    config = render(monkeypatch, tmp_path, RTU_SERIAL)

    conn = next(
        c
        for c in config("fep-1").iter("modbus-connection")
        if c.findtext("endpoint").startswith("tcp://")
    )
    assert conn.find("baud") is None
    assert conn.find("unit-id") is None


def test_a_client_with_too_few_serial_interfaces_is_an_error(monkeypatch, tmp_path):
    exp = Box.from_yaml(INPUT_FILE.read_text())
    host(exp, "client-1").metadata.connected_rtus = ["rtu-3"]

    base = tmp_path / "exp"
    out = _run_stage(monkeypatch, exp.to_yaml(), "configure", base)
    with pytest.raises(error.AppError, match="too few serial interfaces"):
        _run_stage(monkeypatch, out, "pre-start", base)


# --- validation ----------------------------------------------------------------


def test_validation_flags_bad_settings_as_fatal(scenario):
    app = scenario(
        lambda e: host(e, "rtu-3").metadata.__setitem__(
            "serial", {"modbus-serial": {"framing": "rtu"}}
        )
    )

    (problem,) = [p for p in validation.validate(app) if p.hostname == "rtu-3"]
    assert problem.fatal
    assert "framing 'rtu' needs unit-id" in problem.message


def test_validation_accepts_good_settings(scenario):
    app = scenario(
        lambda e: host(e, "rtu-3").metadata.__setitem__(
            "serial", {"modbus-serial": RTU_SERIAL}
        )
    )

    assert validation.validate(app) == []


def test_readme_example_parses():
    from phenix_apps.testing.readme import readme_yaml

    (example,) = readme_yaml(Path(__file__).parents[1] / "README.md", "Serial settings")
    md = Box(example["metadata"])

    parsed = SceptreMetadataParser(md, "rtu-3")
    assert parsed.serial_by_protocol["modbus-serial"].framing == "rtu"
