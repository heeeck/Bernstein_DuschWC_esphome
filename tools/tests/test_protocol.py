"""Tests for the frame builders and the completeness of the code table.

Run with:  python3 -m unittest discover -s tests -v
"""

import unittest
from pathlib import Path

from toilet_re import protocol as p
from toilet_re.capture import LogicCapture
from toilet_re.nrf24 import analyse
from toilet_re.spi import timeline

CAPTURES = Path(__file__).resolve().parent.parent / "captures"


class FrameBuilderTest(unittest.TestCase):
    """Builders must reproduce frames that were observed on the bus."""

    def test_observed_frames(self) -> None:
        cases = {
            p.stop(): "30 00 00 00 ff 2d",
            p.rear_wash(3, 1, 2): "30 31 12 43 ff 2d",
            p.rear_wash(4): "30 41 22 63 ff 2d",
            p.lady_wash(0): "30 02 22 24 ff 2d",
            p.dryer(): "30 04 23 27 ff 2d",
            p.dryer(4): "30 04 43 47 ff 2d",
            p.set_value(1, 5): "30 16 05 1b ff 2d",
            p.set_value(0, 0): "30 06 00 06 ff 2d",
            p.set_value(2, 3): "30 26 03 29 ff 2d",
            p.strength(3): "30 15 03 18 ff 2d",
            p.position(): "30 36 00 36 ff 2d",
            p.scale(): "30 46 02 48 ff 2d",
            p.person(2): "30 1a 01 1b ff 2d",
            p.odor_extraction(True): "30 4a 01 4b ff 2d",
            p.light(2): "30 5a 02 5c ff 2d",
        }
        for frame, expected in cases.items():
            self.assertEqual(frame.hex(" "), expected)

    def test_identify(self) -> None:
        self.assertEqual(p.identify(p.rear_wash(5, 3, 1)), "rear_wash")
        self.assertEqual(p.identify(p.lady_wash(0)), "lady_wash")
        self.assertEqual(p.identify(p.dryer()), "dryer")
        self.assertEqual(p.identify(p.set_value(2, 4)), "seat_temp")
        self.assertEqual(p.identify(p.water_temperature(1)), "water_temp")
        self.assertEqual(p.identify(p.scale(3)), "scale")
        self.assertEqual(p.identify(p.person(1)), "person")
        self.assertEqual(p.identify(p.build_frame(0x77, 0x01)), "unknown_77")
        self.assertIsNone(p.identify(bytes.fromhex("3031124400ff")))  # bad layout
        self.assertIsNone(p.identify(bytes.fromhex("303112 44ff2d".replace(" ", ""))))  # bad sum

    def test_every_known_code_is_identified(self) -> None:
        for code in p.KNOWN_CODES:
            name = p.identify(code.frame)
            self.assertIsNotNone(name, code)
            self.assertFalse(name.startswith("unknown"), code)

    def test_range_checks(self) -> None:
        with self.assertRaises(ValueError):
            p.rear_wash(6)
        with self.assertRaises(ValueError):
            p.set_value(5, 1)
        with self.assertRaises(ValueError):
            p.light(0)


@unittest.skipUnless(CAPTURES.is_dir(), "no captures directory")
class CodeTableCompletenessTest(unittest.TestCase):
    """Every frame ever captured must be listed in KNOWN_CODES."""

    def test_all_captured_frames_are_known(self) -> None:
        known = {code.frame for code in p.KNOWN_CODES}
        unknown: dict[bytes, str] = {}
        for path in sorted(CAPTURES.glob("*.npz")):
            for tx in analyse(timeline(LogicCapture.load(path))).transmissions:
                if tx.payload not in known:
                    unknown.setdefault(tx.payload, path.name)
        self.assertFalse(
            unknown,
            "frames missing in KNOWN_CODES: "
            + ", ".join(f"{f.hex(' ')} ({n})" for f, n in unknown.items()),
        )


if __name__ == "__main__":
    unittest.main()
