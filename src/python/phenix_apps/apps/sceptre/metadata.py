"""The sceptre metadata vocabulary: simulators, infrastructures, device lists."""

import copy
from enum import StrEnum
from typing import Any, ClassVar, Final, Literal

from box import Box
from pydantic import ConfigDict, Field, PositiveInt, model_validator

from phenix_apps.common import error
from phenix_apps.common.logger import logger
from phenix_apps.common.metadata import MetadataBlock, parse_metadata

# Where a provider publishes state by default: UDP multicast, with the "*"
# replaced by the device's own mgmt address when it binds.
DEFAULT_PUBLISH_ENDPOINT: Final[str] = "udp://*;239.0.0.1:40000"

# The port a provider answers state queries on.
PROVIDER_PORT: Final[int] = 5555


def server_endpoint(ip: str) -> str:
    """Where a field device reaches its provider."""

    return f"tcp://{ip}:{PROVIDER_PORT}"


# The four field types a device exposes registers for, in generation order.
FIELD_TYPES: Final[tuple[str, ...]] = (
    "analog-read",
    "analog-read-write",
    "binary-read",
    "binary-read-write",
)

# What a device entry under a protocol key may carry: its identity, plus
# per-device register overrides that replace the infrastructure's defaults.
DEVICE_KEYS: Final[tuple[str, ...]] = ("type", "name", *FIELD_TYPES)


class Simulator(StrEnum):
    """Simulator names, as written in metadata.simulator.

    Case matters: the value reaches config.ini as `solver`, which bennu and the
    phenix schemas match on.
    """

    POWER_WORLD = "PowerWorld"
    POWER_WORLD_HELICS = "PowerWorldHelics"
    POWER_WORLD_DYNAMICS = "PowerWorldDynamics"
    PYPOWER = "PyPower"
    SIMULINK = "Simulink"
    GENERIC_PYTHON = "GenericPython"
    SPEEDGOAT = "Speedgoat"
    FERROFIRE = "Ferrofire"
    HELICS = "Helics"
    OPALRT = "OPALRT"
    RTDS = "RTDS"
    SIREN = "Siren"

    @classmethod
    def parse(cls, value: str) -> "Simulator | None":
        """Case-insensitive lookup for validation; None if unknown."""

        return next((s for s in cls if s.lower() == (value or "").lower()), None)


class Infrastructure(StrEnum):
    """Infrastructures, as written in metadata.infrastructure."""

    BATCH_PROCESS = "batch-process"
    BATTERY = "battery"
    FUEL = "fuel"
    GENERIC = "generic"
    HVAC = "hvac"
    OPALRT = "opalrt"
    POWER_DISTRIBUTION = "power-distribution"
    POWER_TRANSMISSION = "power-transmission"
    RTDS = "rtds"
    WATERWAY = "waterway"


# Serial protocols that take line settings under the `serial` metadata key.
SERIAL_SETTINGS_PROTOCOLS: Final[tuple[str, ...]] = ("modbus-serial",)


class SerialSettings(MetadataBlock):
    """`serial.<protocol>` host metadata: the line settings of a serial server
    and of every client that polls it.

    A key left out is not written to the config, so ferrofire keeps its own
    default (9600 baud, no parity, one stop bit, `mbap` framing). The key names
    match the ot-sim app where both apps have the setting.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    baud_rate: PositiveInt | None = Field(None, alias="baud-rate")
    parity: Literal["none", "even", "odd"] | None = None
    stop_bits: Literal[1, 2] | None = Field(None, alias="stop-bits")
    framing: Literal["mbap", "rtu"] | None = None
    unit_id: int | None = Field(None, alias="unit-id", ge=1, le=247)

    @model_validator(mode="after")
    def _rtu_needs_a_unit_id(self) -> "SerialSettings":
        if self.framing == "rtu" and self.unit_id is None:
            raise ValueError("framing 'rtu' needs unit-id (1 to 247)")
        return self


def parse_serial_settings(
    metadata: Any, protocols: Any, hostname: str
) -> dict[str, SerialSettings]:
    """The `serial` block of a host's metadata, validated.

    `protocols` holds the protocol keys the host declares devices for.
    Raises ValueError, naming the host and the field, for a bad value, a
    protocol without line settings, or settings for a protocol with no devices.
    """

    parsed = {}
    for key, settings in (metadata.get("serial") or {}).items():
        if key not in SERIAL_SETTINGS_PROTOCOLS:
            raise ValueError(
                f"host '{hostname}': serial.{key}: no serial settings for this protocol; "
                "supported: " + ", ".join(SERIAL_SETTINGS_PROTOCOLS)
            )
        if key not in protocols:
            raise ValueError(
                f"host '{hostname}': serial.{key} is set but the host has no "
                f"{key} devices"
            )
        parsed[key] = parse_metadata(
            SerialSettings, settings, hostname, f"sceptre serial.{key} on host"
        )
    return parsed


class SceptreMetadataParser:
    """Pulls the per-protocol device lists out of a field device's metadata.

    ``dnp3: [{type: bus, name: bus-1}, ...]`` becomes devices_by_protocol, which
    the configs package turns into registers. Line settings for the serial
    protocols come out as serial_by_protocol.
    """

    protocols: ClassVar[list[str]] = [
        "bacnet",
        "dnp3",
        "dnp3-serial",
        "modbus",
        "modbus-serial",
        "iec60870-5-104",
    ]

    def __init__(self, metadata: Box, hostname: str = "?") -> None:
        """Parse one host's metadata.

        AppError if infrastructure or provider is missing, or the serial
        settings are invalid.
        """

        try:
            self.infrastructure_name = metadata.infrastructure
            self.provider_name = metadata.provider
            self.devices_by_protocol = {}

            for protocol in self.protocols:
                if protocol in metadata:
                    # Keys outside DEVICE_KEYS are dropped rather than passed on
                    # as stray create_device kwargs; validation reports them.
                    self.devices_by_protocol[protocol] = [
                        {k: v for k, v in device.items() if k in DEVICE_KEYS}
                        for device in copy.deepcopy(metadata[protocol])
                    ]

            self.serial_by_protocol = parse_serial_settings(
                metadata, self.devices_by_protocol, hostname
            )
        except Exception as e:
            msg = f"Failed when parsing metadata.\nError: {e}"
            logger.error(msg)
            raise error.AppError(msg) from None
