# Upstream audit

The unmodified Git clones are under `references/upstream/`, excluded from the project repository. The full revisions below identify the exact references. Check out any derivative in a separate directory and retain supplier notices and licenses.

| Repository / branch | Commit | Files inspected / status |
| --- | --- | --- |
| [mUART failsafe Olimex UEXT](https://forge.km6g.us/kpfleming/muart-failsafe/src/branch/olimex-uext) | `d558e3e5f77b130df1ba5b4e54a0b8477563af44` | 2024.5 README, IPC netlist, BOM and branch inventory. CERN-OHL-S-2.0. Historical reference baseline. |
| [mUART level-shifting redesign](https://forge.km6g.us/kpfleming/muart-failsafe/src/branch/level-shifting-redesign) | `9b2f7b535f8131ae1007d8aa50a0dac9d0f80609` | 2024.6 work in progress. README still describes 2024.5. Compared KiCad/production file changes, IPC pin nets and BOM. |
| [mUART MSP430 firmware](https://forge.km6g.us/kpfleming/muart-failsafe/src/branch/firmware) | `97b7eb47e0952a292eb9d3f953be07f81fc84c2e` | C, Makefile, checked-in ELF/HEX present. GPL-3.0-only. Binary correspondence and target programming remain unverified. |
| [mUART ESPHome components](https://github.com/muart-group/esphome-components) | `e9e309a7a13af7fd4f6ddd4d4f72e2a84ee91f83` | Climate schema and command paths inspected. No license file or license declaration located in this checkout. Clarify reuse/distribution terms before copying or distributing. The packet library is referenced by the movable `v2` tag and needs its own commit and license audit. |

2024.5 BOM has four SN74LVC2G53 analog multiplexers (C201617), five transistor positions (C78284), and MSP430FR2000IPW16 (C2053192). The 2024.6 BOM removes analog mux and transistor positions and adds SN74LVC2G17 (C10429) and SN74AHCT125 (C36365), retaining the MSP430 part. Both production netlists show the MSP430 supply on host 3.3 V. Both use JST S05B-PASK-2 (C489718) for J1 and J4. Part IDs are historical BOM references. Review schematic symbols, footprints, PCB routing, placement orientation, issue history and available test evidence before deriving hardware.

The MSP430 Makefile targets FR2000 for production and programs its ELF using `mspdebug tilib`; the upstream README identifies Spy-Bi-Wire via J5 and a TI MSP-FET or compatible adapter. The IPC netlist shows J5 pin 1 = 3.3 V, pin 2 = U6 pad 4, pin 3 = U6 pad 3, pin 4 = GND on 2024.5. Verify clock/data nets against the device and schematic before making a fixture. Factory programming is unverified.
