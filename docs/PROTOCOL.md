# Radio protocol of the Bernstein DuschWC remote control

Everything below comes from SPI captures of the remote's nRF24L01+ module
(AS01-ML01S V4.0), taken between the remote's MCU and its radio module with
the built-in logic analyzer (MSO digital channels) of a Rohde & Schwarz RTB2004
oscilloscope - no separate logic analyzer was used. The raw captures are in [`tools/captures/`](../tools/captures)
and can be re-decoded with the `toilet_re` tool (see [tools/README.md](../tools/README.md)).
Statements marked *hypothesis* are not confirmed yet.

## Button names

The remote is labelled in German. This documentation and the ESPHome
entities use English names:

| English (this project) | German label on the remote |
|---|---|
| Rear wash | Po-Dusche |
| Lady wash | Ladydusche |
| Dryer | Föhn |
| Stop | Stop |
| Strength | Stärke |
| Scale | Skalierung |
| Position | Position |
| Toggle (water / dryer / seat temperature) | Toggle (Wasser- / Föhn- / Sitztemperatur) |
| Person 1 / 2 | Person 1 / 2 |
| Odor extraction | Absaugung |
| Light | Licht |

## 1. Radio layer (nRF24L01+ configuration)

The remote's MCU re-initialises the radio on every button press with exactly
the same register sequence:

| Register | Value | Meaning |
|---|---|---|
| `DYNPD`      | `0x01` | dynamic payload length on pipe 0 |
| `FEATURE`    | `0x07` | EN_DPL, EN_ACK_PAY, EN_DYN_ACK |
| `CONFIG`     | `0x0A` | PWR_UP, PTX, CRC enabled, **1-byte CRC**, all IRQs unmasked |
| `EN_AA`      | `0x01` | auto-ack on pipe 0 |
| `EN_RXADDR`  | `0x01` | pipe 0 enabled (for the ACK) |
| `SETUP_AW`   | `0x03` | 5-byte addresses |
| `SETUP_RETR` | `0x01` | ARD 250 µs, **1 retransmit** |
| `RF_CH`      | `0x3C` | **channel 60 = 2460 MHz** |
| `RF_SETUP`   | `0x2E` | RF_DR_LOW **and** RF_DR_HIGH set (reserved combination, *hypothesis:* behaves as 250 kbps), 0 dBm |
| `TX_ADDR`    | `34 43 10 10 01` (LSB first) | address **`01:10:10:43:34`** |
| `RX_ADDR_P0` | same as TX_ADDR | needed to receive the auto-ack |

> **Note:** Only one unit was analysed. It is not known whether the address is
> the same for every toilet or paired per device. If the ESPHome transmitter
> does nothing on your toilet, capture your own remote and compare `TX_ADDR`.

Since dynamic payload length is enabled, the on-air packet uses the
Enhanced ShockBurst format with a 9-bit packet control field.

### Transmission sequence per button press

1. Clear STATUS, write FEATURE/DYNPD and read them back.
2. Write the register block above, `FLUSH_RX`, `FLUSH_TX`, clear STATUS.
3. `W_TX_PAYLOAD` with the 6-byte frame, pulse CE high (~1 ms).
4. Wait for IRQ, read STATUS: in **all** captures `MAX_RT` is set, i.e. the
   toilet never sends an ACK. The remote ignores this.
5. The init block is repeated once (without payload) and the radio is put
   into power-down (`CONFIG = 0x00`). Total duration ≈ 40 ms.
6. About 30 s after the last press the MCU writes `CONFIG = 0x00` once
   more (a lone SPI transfer without any transmission).

Consequence: the link is **open loop**. The remote keeps all state itself
(e.g. the light mode counter) and sends absolute target values.

## 2. Application frame

Every press sends exactly one 6-byte payload:

```
byte  0     1         2          3          4    5
      30    FUNC      PARAM      SUM        ff   2d
      |     |         |          |          `----`-- constant trailer
      |     |         |          `-- (FUNC + PARAM) & 0xFF
      |     |         `------------- parameter / value
      |     `----------------------- function code
      `----------------------------- constant header
```

The checksum holds for every captured frame.

## 3. Function codes

| Button | Frame (FUNC PARAM) | Notes |
|---|---|---|
| Stop        | `00 00` | stops a running program (rear/lady wash, dryer); stored settings are kept |
| Rear wash   | `X1 YZ` | see 3.1 |
| Lady wash  | `X2 YZ` | see 3.1 |
| Dryer        | `04 YZ` | see 3.2 |
| Strength      | `15 0N` | the first press after any other button sends 1, consecutive presses cycle 1 → 2 → 3 → 0 → 1 … |
| Toggle      | `T6 VV` | cycles water temp (`16`) → fan temp (`06`) → seat temp (`26`), VV = current value |
| plus/minus  | `T6 VV` | sets the currently selected setting to the absolute value VV |
| Position    | `36 VV` | selects setting 3 (nozzle position) and sends its value; on-air value = displayed position − 1 |
| Scale  | `46 VV` | selects setting 4 and sends its value (0..5) |
| Person 1    | `1a 00` | |
| Person 2    | `1a 01` | |
| Odor extraction   | `4a 0N` | N toggles 1/0 (on/off) |
| Light       | `5a 0M` | M = light mode, cycles 1 → 2 → 3 → 1 |

### 3.1 Shower frames `X1 YZ` / `X2 YZ`

The low nibble of FUNC selects the shower (1 = rear wash, 2 = lady wash). A shower start
carries its complete setup; plus/minus additionally send the new absolute
value while the shower is running.

* **X = water temperature** (setting T1), range **0..5**, clamped at both
  ends. Each shower keeps its **own** value. plus/minus always send `16 VV`,
  regardless of the active shower. Cross-check (`cross_check_*`):

  | Press | Frame | Water temp |
  |---|---|---|
  | Rear wash | `41 22` | 4 |
  | plus      | `16 05` | 5 |
  | plus      | `16 05` | 5 (clamped) |
  | minus ×3  | `16 04`, `16 03`, `16 02` | 4, 3, 2 |
  | Rear wash | `21 22` | 2 ✓ |

* **Y = Scale** (setting 4, `46 VV`). Not affected by Strength. After
  Scale was raised, the next Rear wash frame changed from `41 22` to
  `41 42` (`y_check_*`).
* **Z = Position** (setting 3, `36 VV`). Position `36 02` → minus → `36 01`,
  `36 00`, `36 00` (clamped) → Rear wash `01 40` (Z = 0). The value on air
  is the **displayed position − 1**: position "1" on the remote is sent as 0.
* **Stop does not reset** any of these values.

### 3.2 Dryer frame `04 YZ`

* **Y = Dryer's own Scale**: Dryer `04 23` → Scale `46 02` (Dryer's
  value, while Rear wash was at 4) → plus `46 03`, `46 04` → Dryer `04 43`.
* **Z = 3** in all captures, independent of the fan temperature. The
  transmitter therefore always sends Z = 3.
* Dryer has no position: in the Dryer context Position always sends `36 00`.

### 3.3 Settings family `T6 VV`

Toggle, plus/minus, Position and Scale all use function codes with low
nibble 6. The high nibble T selects the setting, PARAM carries its absolute
value. plus/minus adjust the default setting of the active program (showers:
T1, Dryer: T0); Toggle cycles which setting plus/minus act on (T1 → T0 → T2).

| Setting | Set command | Meaning | Appears in start frame |
|---|---|---|---|
| T0 | `06 VV` | dryer (fan) temperature 0..5 | — |
| T1 | `16 VV` | water temperature 0..5 | shower frames, X |
| T2 | `26 VV` | seat temperature 0..5 | — |
| T3 | `36 VV` | position (on air = display − 1) | shower frames, Z |
| T4 | `46 VV` | Scale | shower and Dryer frames, Y |

## 4. Settings are stored per program

The remote keeps Scale, temperatures and position separately for
Rear wash, Lady wash and Dryer. A selector button (Scale, Position,
Toggle) sends the value belonging to the last started program, plus/minus
change that program's value, and the program's start frame carries it.
The ESPHome component mirrors exactly this state model.

## 5. Open questions

* Maximum of Position and Scale (observed up to 3 and 4).
* Whether the reserved `RF_SETUP` data-rate combination really runs at
  250 kbps (verify with an SDR or a second nRF24 receiver).
* Why the toilet never ACKs (possibly auto-ack disabled on the receiver).
* Whether `TX_ADDR` differs between units.

## 6. Complete code table

Generated from `tools/toilet_re/protocol.py` (`python3 -m toilet_re codes`);
the unit test `tools/tests/test_protocol.py` verifies that every frame ever
captured is listed here.

| Button | Payload | Description |
|---|---|---|
| Stop | `30 00 00 00 ff 2d` | stops a running program (showers, Dryer); keeps settings |
| Rear wash | `30 31 12 43 ff 2d` | water temp 3, Scale 1, Position 2 |
| Rear wash | `30 31 22 53 ff 2d` | water temp 3, Scale 2 |
| Rear wash | `30 21 22 43 ff 2d` | water temp 2 |
| Rear wash | `30 41 22 63 ff 2d` | water temp 4 |
| Rear wash | `30 01 22 23 ff 2d` | water temp 0 |
| Rear wash | `30 41 42 83 ff 2d` | water temp 4, Scale 4 |
| Rear wash | `30 01 42 43 ff 2d` | water temp 0, Scale 4, Position 2 |
| Rear wash | `30 01 40 41 ff 2d` | water temp 0, Scale 4, Position 0 (display 1) |
| Lady wash | `30 32 12 44 ff 2d` | water temp 3, Scale 1 |
| Lady wash | `30 02 22 24 ff 2d` | water temp 0 |
| Dryer | `30 04 23 27 ff 2d` | Dryer Scale 2, Z=3 |
| Dryer | `30 04 43 47 ff 2d` | Dryer Scale 4, Z=3 |
| Water temperature (+/-, Toggle) | `30 16 00 16 ff 2d` | 0 |
| Water temperature (+/-, Toggle) | `30 16 01 17 ff 2d` | 1 |
| Water temperature (+/-, Toggle) | `30 16 02 18 ff 2d` | 2 |
| Water temperature (+/-, Toggle) | `30 16 03 19 ff 2d` | 3 |
| Water temperature (+/-, Toggle) | `30 16 04 1a ff 2d` | 4 |
| Water temperature (+/-, Toggle) | `30 16 05 1b ff 2d` | 5 |
| Dryer temperature (+/-, Toggle) | `30 06 00 06 ff 2d` | 0 |
| Dryer temperature (+/-, Toggle) | `30 06 01 07 ff 2d` | 1 |
| Dryer temperature (+/-, Toggle) | `30 06 02 08 ff 2d` | 2 |
| Dryer temperature (+/-, Toggle) | `30 06 03 09 ff 2d` | 3 |
| Dryer temperature (+/-, Toggle) | `30 06 04 0a ff 2d` | 4 |
| Dryer temperature (+/-, Toggle) | `30 06 05 0b ff 2d` | 5 |
| Seat temperature (+/-, Toggle) | `30 26 03 29 ff 2d` | 3 (other values by pattern) |
| Strength | `30 15 01 16 ff 2d` | level 1 |
| Strength | `30 15 02 17 ff 2d` | level 2 |
| Strength | `30 15 03 18 ff 2d` | level 3 |
| Strength | `30 15 00 15 ff 2d` | level 0 |
| Position / plus/minus | `30 36 00 36 ff 2d` | setting 3 = 0 (display 1) |
| Position / plus/minus | `30 36 01 37 ff 2d` | setting 3 = 1 (display 2) |
| Position / plus/minus | `30 36 02 38 ff 2d` | setting 3 = 2 (display 3) |
| Position / plus/minus | `30 36 03 39 ff 2d` | setting 3 = 3 (display 4) |
| Scale / plus/minus | `30 46 00 46 ff 2d` | setting 4 = 0 |
| Scale / plus/minus | `30 46 01 47 ff 2d` | setting 4 = 1 |
| Scale / plus/minus | `30 46 02 48 ff 2d` | setting 4 = 2 |
| Scale / plus/minus | `30 46 03 49 ff 2d` | setting 4 = 3 |
| Scale / plus/minus | `30 46 04 4a ff 2d` | setting 4 = 4 |
| Person1 | `30 1a 00 1a ff 2d` |  |
| Person2 | `30 1a 01 1b ff 2d` |  |
| Odor extraction | `30 4a 01 4b ff 2d` | on |
| Odor extraction | `30 4a 00 4a ff 2d` | off |
| Light | `30 5a 01 5b ff 2d` | mode 1 |
| Light | `30 5a 02 5c ff 2d` | mode 2 |
| Light | `30 5a 03 5d ff 2d` | mode 3 |

To build any other frame: `30 FUNC PARAM (FUNC+PARAM)&0xFF ff 2d`, e.g. seat
temperature 5 = `30 26 05 2b ff 2d`.
