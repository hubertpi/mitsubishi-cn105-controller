# Power and bypass circuit draft

One board configuration serves all three rooms. The primary connector powers the host and bypass. The optional secondary connector powers only its own side of the UART link. Leave the secondary connector empty in the single-cassette room and disable the corresponding UART session in firmware.

| Net / circuit | Draft connection and behavior |
| --- | --- |
| `PRI_12V`, `PRI_5V`, `PRI_GND` | Route primary connector pins 1–3 to the corresponding receiver pins per the pinned upstream interposer. The two supplies are distinct nets. Use the upstream pinout for schematic entry and check the mating harness before field use. |
| `HOST_12V` | TPS259620 eFuse from primary 12 V. Bench settings are approximately 420 mA current limit and 9 V rising UVLO. The 22 nF slew capacitor gives about a 6.3 ms nominal ramp to 12 V. [TI datasheet](https://www.ti.com/lit/ds/symlink/tps2596.pdf) |
| `HOST_3V3` | Initial TSR 1-2433 buck module from `HOST_12V`. Supplies the ESP32-S3, WIZ850io and host-side interface. |
| Bypass `+3V3` | AP2112K-3.3 supplies the MSP430 and routing control from primary 5 V, which already supplies the upstream muxes. Test the bypass select state with its regulator unpowered or in brownout. |
| Primary and receiver UARTs | Retain the 2024.5 switched routing as the starting point. With select released, route primary TX to receiver RX and receiver TX to primary RX. With select asserted, route the endpoints to dedicated ESP UARTs. Host-side translators must support partial-power states without loading the fallback path. [TI mux datasheet](https://www.ti.com/product/SN74LVC2G53) |
| `HOST_ACTIVE_N` | Use an open-drain interface with its pull-up on the bypass side. Keep it released through boot, host power failure and reset. Permit pulses only after primary and receiver communication are healthy. Stop pulses on loss of either required path. Observe transfer timing and recovery with simulated UART endpoints. |
| Secondary UART and supply | Secondary CN105 pin 3 provides `SEC_5V` and pin 2 provides `SEC_GND`. They power the cassette-facing half of the ISO7721DWV and the SN74LVC1G126 TX buffer. The buffer's enable divider follows `SEC_5V`. Confirm idle TX levels with each cassette powered off independently. |
| USB-C | Native programming connection. Use a bench supply on the controller with cassette harnesses disconnected. Do not tie USB VBUS to a CN105 supply net. |

## Host branch sizing

Use 0.8 A at 3.3 V as an initial bench load target, including margin over Espressif’s 500 mA supply recommendation and WIZnet’s 141 mA typical current. This target covers the primary cassette's protected host branch. At a nominal 12 V and assumed 85% conversion efficiency, the branch target is about 260 mA before inrush. Budget receiver draw separately.

Measure the host buck load and check whether the eFuse has sufficient headroom at startup. Confirm that its current limit engages before receiver power drops during a fault. The eFuse setting is a bench design value.

## First bench acceptance checks

With cassette harnesses disconnected, supply primary power from a current-limited bench supply. Check the 3.3 V host rail, then test USB Serial/JTAG enumeration and a flash-and-verify cycle with the plug inserted both ways. To enter download mode manually, hold BOOT, tap RESET, then release BOOT. Repeat with Ethernet linked and record any USB enumeration failures or flash errors.

1. With simulated endpoints, measure primary input droop and peak current during cold start, ESP boot and Ethernet link-up.
2. Remove host power and verify routing reverts to direct receiver-to-primary operation. Repeat with stuck-high and stuck-low heartbeat and during ESP reset.
3. Apply a controlled host-branch overload with a current-limited bench supply. Verify the bypass rails and simulated receiver stay powered and routing returns to bypass.
4. Power each domain separately and check for backfeed through UART, reset and heartbeat pins. Check continuity and unintended return paths across the secondary isolation boundary.

The [KiCad draft](pcb/README.md) captures these circuits. Physical verification remains pending.
