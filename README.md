# Bernstein DuschWC – ESPHome / Home Assistant integration

Control a **Bernstein shower toilet (DuschWC Pro / Premium)** from
[Home Assistant](https://www.home-assistant.io/) with an ESP32 and a
€2 nRF24L01+ radio module. No modification of the toilet is required: the ESP32
simply transmits the same radio frames as the original remote control, on
**2460 MHz** (2.4 GHz ISM band, nRF24 channel 60).

The radio protocol was reverse-engineered by sniffing the SPI bus between the
remote's microcontroller and its radio module with the internal logic analyzer
(MSO digital channels) of a Rohde & Schwarz RTB2004 oscilloscope. It is fully documented in
**[docs/PROTOCOL.md](docs/PROTOCOL.md)**, including a table of all binary
codes, so you can also control the toilet without Home Assistant (Arduino,
Raspberry Pi, …).

> Deutsch: ESPHome-Firmware, mit der sich das Bernstein Dusch-WC (Pro/Premium)
> per ESP32 + nRF24L01+ aus Home Assistant steuern lässt. Das komplette
> Funkprotokoll inkl. aller Codes steht in [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Features

| Home Assistant entity | Function |
|---|---|
| Buttons **Rear wash**, **Lady wash**, **Dryer** | start the program with its stored settings |
| Button **Stop** | stop the running program |
| Buttons **Person 1 / Person 2** | select user profile |
| Numbers **Water temperature**, **Scale**, **Position** (per program) | water temperature, intensity scale, nozzle position |
| Numbers **Dryer temperature**, **Seat temperature** | dryer and seat temperature |
| Selects **Strength** (0–3), **Light** (1–3) | strength, night light mode |
| Switch **Odor extraction** | odor extraction on/off |
| Action `esphome.toilet_send_raw(function, parameter)` | send any frame, for experiments |

Settings are stored on the ESP32 and restored after a reboot. Changing a
setting of the running program is applied immediately, just like plus/minus
on the remote.

**Limitations:** the link is one-way – the toilet never answers, so Home
Assistant shows the last *sent* state, not the toilet's actual state. If you
also use the original remote, the two can get out of sync.

## Hardware

* ESP32 dev board (tested: ESP32-WROOM-32D)
* nRF24L01+ module (tested: AS01-ML01S, the same module the remote uses)
* 10 µF capacitor across VCC/GND directly at the radio module (recommended)

| nRF24L01+ | ESP32 |
|---|---|
| VCC  | 3V3 |
| GND  | GND |
| SCK  | GPIO18 |
| MOSI | GPIO23 |
| MISO | GPIO19 |
| CSN  | GPIO5 |
| CE   | GPIO4 |
| IRQ  | GPIO16 (optional) |

## Installation

```bash
git clone https://github.com/heeeck/Bernstein_DuschWC_esphome.git
cd Bernstein_DuschWC_esphome/esphome
cp secrets.yaml.example secrets.yaml      # fill in Wi-Fi, API key, OTA password
pip install esphome
esphome run toilet.yaml                 # first flash via USB, later OTA
```

The device is then auto-discovered by Home Assistant (ESPHome integration).

You can also use the component from your own ESPHome configuration without
cloning:

```yaml
external_components:
  - source: github://heeeck/Bernstein_DuschWC_esphome@main
    components: [toilet_remote]
```

See [esphome/toilet.yaml](esphome/toilet.yaml) for the complete entity
configuration.

## Protocol in a nutshell

* nRF24L01+, channel 60 (2460 MHz), 5-byte address `01:10:10:43:34`,
  1-byte CRC, dynamic payload length
* Every button press sends one 6-byte frame:
  `30 FUNC PARAM SUM ff 2d` with `SUM = (FUNC + PARAM) & 0xFF`
* Example: light mode 2 = `30 5a 02 5c ff 2d`

Details and all codes: [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Repository layout

| Path | Content |
|---|---|
| [`esphome/`](esphome) | ESPHome configuration and the `toilet_remote` external component |
| [`docs/PROTOCOL.md`](docs/PROTOCOL.md) | radio protocol and complete code table |
| [`tools/`](tools) | Python reverse-engineering toolkit (SPI/nRF24 decoder, capture via the RTB2004's internal logic analyzer) and raw captures |

## Compatibility

Developed and tested on a single Bernstein DuschWC. It is unknown whether the
radio address differs between units. If the toilet does not react, capture
your own remote (see [tools/README.md](tools/README.md)) and compare the
address. Reports for other models are welcome – please open an issue.

## Contributing

Issues and pull requests are welcome. Please write commit messages
following [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<optional scope>): <description>
```

Common types: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`.
Examples:

```
feat(esphome): add seat temperature select
fix(tools): handle captures without IRQ edges
docs: add codes for DuschWC Premium
```

## Disclaimer

This is an independent hobby project and is not affiliated with or endorsed by
Bernstein. All product names are trademarks of their respective owners. Use
at your own risk.

## License

[MIT](LICENSE)
