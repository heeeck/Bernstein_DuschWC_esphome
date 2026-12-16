# toilet_re – reverse-engineering toolkit

The tools used to work out the radio protocol. The remote's radio module
(AS01-ML01S V4.0, nRF24L01+ compatible) was probed on its SPI bus with the
**internal logic analyzer of a Rohde & Schwarz RTB2004** oscilloscope (its
MSO digital channels D0–D7) – no separate logic analyzer was used.
`toilet_re` controls the scope via SCPI, decodes SPI in software and interprets the nRF24L01
traffic down to the application frames.

You only need this if you want to verify or extend the protocol – the
[raw captures](captures) are included, so the offline commands work without
any hardware.

## Wiring (remote → RTB2004 digital channels)

| Logic channel | nRF24L01 pin | Notes |
|---|---|---|
| D0 | CE   | |
| D1 | CSN  | trigger source (falling edge) |
| D2 | SCK  | bit-banged, ~35 kHz |
| D3 | MOSI | |
| D4 | MISO | |
| D5 | IRQ  | active low |

The scope is reached over LAN (raw SCPI, port 5025). Set its address with
`--host` or the `RTB2004_HOST` environment variable. It accepts only **one**
SCPI connection at a time.

## Installation

Python ≥ 3.10 and NumPy are required.

```bash
cd tools
pip install -e .          # or run directly with python3 -m toilet_re
```

## Usage

All commands are run from `tools/`; captures go to `captures/`.

```bash
# Offline analysis of the included captures
python3 -m toilet_re decode captures/dryer_*.npz -v -c   # full SPI/nRF24 log + radio config
python3 -m toilet_re summary                             # payloads per button
python3 -m toilet_re sequences                           # free-mode sequences in order
python3 -m toilet_re codes                               # table of all known command codes

# Capturing (needs the scope)
export RTB2004_HOST=xxx
python3 -m toilet_re session                    # guided capture of every button (6 presses each)
python3 -m toilet_re session plus minus         # only selected buttons
python3 -m toilet_re capture light --count 3    # single button
python3 -m toilet_re free                       # context button, then plus/minus labelled +/- after each press
```

If an acquisition hangs although the remote was pressed, hit **Enter**: the
acquisition is stopped and whatever is in memory is read out.

Tests (no extra dependencies besides NumPy):

```bash
python3 -m unittest discover -s tests -v
```

To compare the ESP32 transmitter bit by bit with the original remote, set
`data_rate: 200kHz` in `toilet.yaml`, attach the probes to the ESP's radio
module and use `capture` / `decode -v -c` as usual.

## Package layout

| Module | Purpose |
|---|---|
| `toilet_re/scope.py`    | SCPI client for the RTB2004 logic analyzer (setup, arm, wait, download) |
| `toilet_re/capture.py`  | raw sample container, wiring definition, `.npz` persistence |
| `toilet_re/spi.py`      | software SPI decoder (mode 0) and CE/IRQ edge extraction |
| `toilet_re/nrf24.py`    | nRF24L01 command/register interpreter, shadow registers, TX extraction |
| `toilet_re/protocol.py` | radio parameters, command codes, frame builders and rule-based identification |
| `toilet_re/cli.py`      | command line front end |

## RTB2004 pitfalls (FW 02.400)

These are handled in `scope.py`:

* **Roll mode** at ≥ 50 ms/div caps the record length at ~125 kSa → disabled.
* **`SING` acquires `ACQ:NSIN:COUN` waveforms** (factory default 16) before
  it counts as complete → forced to 1.
* `ACQ:STAT?` reads `STOP` both while armed and after some acquisitions;
  completion is detected via the WTRIG bit (bit 3) of `STAT:OPER:COND?`.
* Downloading 10 MSa takes several seconds, long enough to miss the next
  press; 1 MSa over 120 ms (≈ 8 MSa/s) is ample for the 35 kHz SPI clock.
* `LOG1:DATA?` with `FORM UINT,8` returns one byte per sample, bit *n* = D*n*.
