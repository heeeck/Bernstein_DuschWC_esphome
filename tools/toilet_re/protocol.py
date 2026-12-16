"""Known radio parameters and command codes of the shower-toilet remote.

This module is the single source of truth for everything decoded so far and
can be used to *generate* frames (e.g. for an own nRF24L01+ transmitter).
See ``docs/PROTOCOL.md`` for how each code was derived.

Frame layout (6 bytes, sent as one nRF24 payload)::

    30  FUNC  PARAM  SUM  ff  2d        SUM = (FUNC + PARAM) & 0xFF

Status: codes marked *hypothesis* in the docstrings are not yet confirmed.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

# --------------------------------------------------------------------------
# Radio layer (nRF24L01+ register values written by the remote)
# --------------------------------------------------------------------------

RF_CHANNEL = 60  #: 2400 + 60 = 2460 MHz
#: TX address in on-air order (MSByte first); written LSByte first via SPI.
ADDRESS = bytes.fromhex("0110104334")
ADDRESS_WIDTH = 5
CRC_BYTES = 1
#: RF_SETUP = 0x2E: RF_DR_LOW and RF_DR_HIGH both set (reserved
#: combination, *hypothesis*: 250 kbps), output power 0 dBm.
RF_SETUP = 0x2E
#: Dynamic payload length enabled (FEATURE.EN_DPL, DYNPD pipe 0).
DYNAMIC_PAYLOAD = True
#: The receiver never ACKs; the remote uses ARC=1 and ignores MAX_RT.
AUTO_RETRANSMIT_COUNT = 1

#: Register sequence written before every transmission (register, value).
INIT_SEQUENCE: tuple[tuple[int, bytes], ...] = (
    (0x1C, b"\x01"),  # DYNPD: pipe 0
    (0x1D, b"\x07"),  # FEATURE: EN_DPL | EN_ACK_PAY | EN_DYN_ACK
    (0x00, b"\x0a"),  # CONFIG: PWR_UP, PTX, CRC 1 byte
    (0x01, b"\x01"),  # EN_AA: pipe 0
    (0x02, b"\x01"),  # EN_RXADDR: pipe 0
    (0x03, b"\x03"),  # SETUP_AW: 5 bytes
    (0x04, b"\x01"),  # SETUP_RETR: ARD 250 us, ARC 1
    (0x05, bytes([RF_CHANNEL])),  # RF_CH
    (0x06, bytes([RF_SETUP])),  # RF_SETUP
    (0x10, ADDRESS[::-1]),  # TX_ADDR (LSByte first)
    (0x0A, ADDRESS[::-1]),  # RX_ADDR_P0 (for auto-ack)
)

# --------------------------------------------------------------------------
# Application frame
# --------------------------------------------------------------------------

HEADER = 0x30
TRAILER = b"\xff\x2d"
VALUE_RANGE = range(0, 6)  #: plus/minus values are clamped to 0..5


class Function(IntEnum):
    """Function codes (FUNC byte, or its low nibble for showers/Dryer)."""

    STOP = 0x00
    REAR_WASH = 0x01  #: low nibble; high nibble = water temperature (X)
    LADY_WASH = 0x02  #: low nibble; high nibble = water temperature (X)
    DRYER = 0x04
    STRENGTH = 0x15
    SET_FAN_TEMP = 0x06  #: setting 0, fan (Dryer) temperature 0..5
    SET_WATER_TEMP = 0x16  #: setting 1, water temperature 0..5
    SET_SEAT_TEMP = 0x26  #: setting 2, seat temperature 0..5
    POSITION = 0x36
    SCALE = 0x46
    PERSON = 0x1A
    ODOR_EXTRACTION = 0x4A
    LIGHT = 0x5A


def checksum(func: int, param: int) -> int:
    return (func + param) & 0xFF


def build_frame(func: int, param: int) -> bytes:
    """Assemble a complete 6-byte payload including checksum and trailer."""
    if not (0 <= func <= 0xFF and 0 <= param <= 0xFF):
        raise ValueError("func and param must be bytes")
    return bytes([HEADER, func, param, checksum(func, param)]) + TRAILER


def _nibble(name: str, value: int) -> int:
    if not 0 <= value <= 0x0F:
        raise ValueError(f"{name} must fit into a nibble (0..15), got {value}")
    return value


def _value(value: int) -> int:
    if value not in VALUE_RANGE:
        raise ValueError(f"value must be in 0..5, got {value}")
    return value


# --------------------------------------------------------------------------
# Frame builders, one per button
# --------------------------------------------------------------------------


def stop() -> bytes:
    return build_frame(Function.STOP, 0x00)


def shower(function: Function, water_temp: int, scale: int = 2, position: int = 2) -> bytes:
    """Start a shower (``REAR_WASH`` or ``LADY_WASH``).

    The frame carries the complete setup: ``FUNC = X1/X2``, ``PARAM = YZ``.

    Args:
        water_temp: water temperature 0..5 (X, setting 1).
        scale: Scale value (Y, setting 4).
        position: nozzle position as sent on air (Z, setting 3). The remote
            displays this value + 1, i.e. displayed position 1 is sent as 0.
    """
    if function not in (Function.REAR_WASH, Function.LADY_WASH):
        raise ValueError("function must be REAR_WASH or LADY_WASH")
    func = (_value(water_temp) << 4) | function
    return build_frame(func, (_nibble("scale", scale) << 4)
                       | _nibble("position", position))


def rear_wash(water_temp: int, scale: int = 2, position: int = 2) -> bytes:
    return shower(Function.REAR_WASH, water_temp, scale, position)


def lady_wash(water_temp: int, scale: int = 2, position: int = 2) -> bytes:
    return shower(Function.LADY_WASH, water_temp, scale, position)


def dryer(scale: int = 2, z: int = 3) -> bytes:
    """Start the dryer (``FUNC = 04``, ``PARAM = YZ``).

    Args:
        scale: Dryer's own Scale (Y), confirmed: Dryer → Scale
            (`46 02`) → plus, plus (`46 04`) → Dryer sent `04 43`.
        z: low nibble, always 3 so far. Not the fan temperature (it stayed
            3 after the fan temperature was set to 0) and not a Position
            (Dryer has none); not investigated further - always send 3.
    """
    return build_frame(Function.DRYER, (_nibble("scale", scale) << 4) | _nibble("z", z))


def set_value(setting: int, value: int) -> bytes:
    """plus/minus/Toggle/Position/Scale: set ``setting`` to ``value``.

    Settings are stored per program (rear wash, lady wash, dryer) by the remote; the
    selector buttons send the value of the last started program.
    Settings: 0 = fan temperature, 1 = water temperature, 2 = seat
    temperature (cycled by Toggle in the order 1 → 0 → 2), 3 = Position,
    4 = Scale. plus/minus adjust the selected one (values 0..5;
    for Position the on-air value is the displayed value - 1).
    """
    if setting not in range(5):
        raise ValueError("setting must be 0..4")
    return build_frame((setting << 4) | 0x06, _value(value))


def fan_temperature(value: int) -> bytes:
    return set_value(0, value)


def water_temperature(value: int) -> bytes:
    return set_value(1, value)


def seat_temperature(value: int) -> bytes:
    return set_value(2, value)


def strength(level: int) -> bytes:
    """Strength level 0..3 (the remote cycles 1 → 2 → 3 → 0)."""
    if level not in range(4):
        raise ValueError("level must be 0..3")
    return build_frame(Function.STRENGTH, level)


def position(value: int = 0) -> bytes:
    """Position button: selects setting 3 and sends its current value.

    Only the showers have a position; in the Dryer context it always sends 0.

    plus/minus afterwards send the same code with the new value. The value
    on air is the displayed position - 1 (display 1 = value 0).
    """
    return set_value(3, value)


def scale(value: int = 2) -> bytes:
    """Scale button: selects setting 4 and sends its current value.

    plus/minus afterwards send the same code with the new value (0..5).
    """
    return set_value(4, value)


def person(number: int) -> bytes:
    """User profile: 1 or 2."""
    if number not in (1, 2):
        raise ValueError("person must be 1 or 2")
    return build_frame(Function.PERSON, number - 1)


def odor_extraction(on: bool) -> bytes:
    return build_frame(Function.ODOR_EXTRACTION, int(on))


def light(mode: int) -> bytes:
    """Light mode 1..3 (the remote cycles 1 → 2 → 3 → 1)."""
    if mode not in (1, 2, 3):
        raise ValueError("mode must be 1..3")
    return build_frame(Function.LIGHT, mode)


# --------------------------------------------------------------------------
# Reference table
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class KnownCode:
    button: str
    frame: bytes
    description: str


#: Every distinct frame observed in the captures, with its meaning.
KNOWN_CODES: tuple[KnownCode, ...] = (
    KnownCode("Stop", stop(), "stops a running program (showers, Dryer); keeps settings"),
    KnownCode("Rear wash", rear_wash(3, 1, 2), "water temp 3, Scale 1, Position 2"),
    KnownCode("Rear wash", rear_wash(3), "water temp 3, Scale 2"),
    KnownCode("Rear wash", rear_wash(2), "water temp 2"),
    KnownCode("Rear wash", rear_wash(4), "water temp 4"),
    KnownCode("Rear wash", rear_wash(0), "water temp 0"),
    KnownCode("Rear wash", rear_wash(4, 4, 2), "water temp 4, Scale 4"),
    KnownCode("Rear wash", rear_wash(0, 4, 2), "water temp 0, Scale 4, Position 2"),
    KnownCode("Rear wash", rear_wash(0, 4, 0), "water temp 0, Scale 4, Position 0 (display 1)"),
    KnownCode("Lady wash", lady_wash(3, 1, 2), "water temp 3, Scale 1"),
    KnownCode("Lady wash", lady_wash(0), "water temp 0"),
    KnownCode("Dryer", dryer(), "Dryer Scale 2, Z=3"),
    KnownCode("Dryer", dryer(4), "Dryer Scale 4, Z=3"),
    *(KnownCode("Water temperature (+/-, Toggle)", water_temperature(v), f"{v}") for v in VALUE_RANGE),
    *(KnownCode("Dryer temperature (+/-, Toggle)", fan_temperature(v), f"{v}") for v in VALUE_RANGE),
    KnownCode("Seat temperature (+/-, Toggle)", seat_temperature(3), "3 (other values by pattern)"),
    *(KnownCode("Strength", strength(n), f"level {n}") for n in (1, 2, 3, 0)),
    *(KnownCode("Position / plus/minus", position(v), f"setting 3 = {v} (display {v + 1})")
      for v in range(4)),
    *(KnownCode("Scale / plus/minus", scale(v), f"setting 4 = {v}") for v in range(5)),
    KnownCode("Person1", person(1), ""),
    KnownCode("Person2", person(2), ""),
    KnownCode("Odor extraction", odor_extraction(True), "on"),
    KnownCode("Odor extraction", odor_extraction(False), "off"),
    *(KnownCode("Light", light(m), f"mode {m}") for m in (1, 2, 3)),
)


# --------------------------------------------------------------------------
# Decoding
# --------------------------------------------------------------------------

#: Function codes that are matched as a whole byte.
_EXACT_FUNCTIONS: dict[int, str] = {
    Function.STOP: "stop",
    Function.STRENGTH: "strength",
    Function.SET_FAN_TEMP: "fan_temp",
    Function.SET_WATER_TEMP: "water_temp",
    Function.SET_SEAT_TEMP: "seat_temp",
    Function.POSITION: "position",
    Function.SCALE: "scale",
    Function.PERSON: "person",
    Function.ODOR_EXTRACTION: "odor_extraction",
    Function.LIGHT: "light",
}

#: Functions identified by the low nibble only (high nibble carries a value).
_NIBBLE_FUNCTIONS: dict[int, str] = {
    Function.REAR_WASH: "rear_wash",
    Function.LADY_WASH: "lady_wash",
    Function.DRYER: "dryer",
}


@dataclass(frozen=True)
class Frame:
    """Parsed application frame."""

    function: int
    parameter: int
    checksum_ok: bool

    @classmethod
    def parse(cls, payload: bytes) -> "Frame | None":
        """Parse a payload; returns None if it does not match the layout."""
        if len(payload) != 6 or payload[0] != HEADER or payload[4:] != TRAILER:
            return None
        func, param = payload[1], payload[2]
        return cls(func, param, checksum(func, param) == payload[3])


def identify(payload: bytes) -> str | None:
    """Name the command contained in ``payload`` from the protocol rules.

    Returns a short ASCII name (e.g. ``rear_wash``, ``water_temp``, ``light``),
    ``unknown_XX`` for a valid frame with an unknown function code ``XX``,
    or None if the payload is not a valid frame at all. Note that the
    ``*_temp`` codes are produced by plus, minus and Toggle alike.
    """
    frame = Frame.parse(payload)
    if frame is None or not frame.checksum_ok:
        return None
    if frame.function in _EXACT_FUNCTIONS:
        return _EXACT_FUNCTIONS[frame.function]
    if frame.function & 0x0F in _NIBBLE_FUNCTIONS:
        return _NIBBLE_FUNCTIONS[frame.function & 0x0F]
    return f"unknown_{frame.function:02x}"
