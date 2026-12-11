# Phase A design review

Prototype for MXZ-SM48NLHZ, four SLZ-AF12NL and one SLZ-AF09NL. Two rooms use two cassettes each, one uses a single cassette. Confirm installed model suffixes, indoor board revisions and the contractor’s thermostat/receiver kit.

```text
MHK2 receiver <== primary-domain bypass ==> primary cassette
      ↕ UART A           ↑ route select          ↕ UART B
      +-------------- ESP32-S3 -----------------+
                         ↕ UART C              ↕ SPI
               isolation barrier          W5500 / RJ45 → HA
                         ↕
                secondary cassette (separate power and return)
```

Primary CN105 supplies the receiver and bypass, subject to model-specific electrical limits. A protected branch feeds the ESP32 and Ethernet regulator. Preserve the original receiver harness for direct manual reconnection to the primary. The optional secondary CN105 supplies 5 V and ground for the cassette-facing UART circuitry in its own reference domain. Review Ethernet shield/chassis and USB ground paths separately. Bench programming uses separate isolated bench power with cassette harnesses disconnected until the field programming arrangement is verified.

## Evidence and part candidates

| Item | Evidence | Open decision |
| --- | --- | --- |
| Indoor CN105 | Mitsubishi OCH857A §8-5 identifies CN105 as IT on the indoor control board. [Service manual](https://www.mitsubishitechinfo.ca/sites/default/files/SM_SLZ-AF09_18NL_OCH857A.pdf) | Confirm pin assignment, keying, voltage tolerances, rail capacity and simultaneous receiver/accessory load with Mitsubishi or the contractor. |
| Interposer pin assignment | Both pinned IPC netlists show pin 1 +12 V, pin 2 GND, pin 3 +5 V at J1/J4. Pin 4 is from HP / to thermostat, pin 5 to HP / from thermostat. See [upstream audit](references/UPSTREAM.md). | Applies to upstream board only. Confirm harness view, continuity, logic voltage, idle and framing on exact equipment. Treat 2400 8E1 as a starting point. |
| MHK2 compatibility | Upstream documents receiver support and directions. [mUART thermostat guide](https://muart-group.github.io/user/configuration/thermostat) | Obtain exact receiver model and OEM approval for stock MHK2 use with the installed NL cassette. Handoff link to OEM kit manual returned HTTP 502. |
| ESP32-S3-WROOM-1-N8 | Three UART controllers and USB on GPIO19/20. Preliminary bench allocation TX/RX A=4/5, B=6/7, C=8/9, SPI CS/CLK/MISO/MOSI=10/12/13/11, ETH reset/IRQ=14/15, heartbeat=16. [Espressif module datasheet](https://www.espressif.com/sites/default/files/documentation/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf) | Verify allocation on selected module and compile with UART logging disabled or redirected to USB Serial/JTAG. Review boot states and keep strapping pins clear. |
| WIZ850io | Preferred bench Ethernet candidate. W5500 + RJ45 with magnetics, 3.3 V, interrupt and reset exposed. WIZ-IP55 is a candidate with ESPHome polling mode if IRQ is unavailable. [WIZ850io](https://docs.wiznet.io/Product/ioModule/WIZ850io) · [WIZ-IP55](https://docs.wiznet.io/Product/Modules/Ethernet-Module/wizip55) · [ESPHome Ethernet](https://esphome.io/components/ethernet/) | Verify current maximum, mechanical footprint, assembly, stock and framework build. |
| Secondary isolation | ISO6721 candidate with one channel each way. | Verify idle-high behavior on both powered/unpowered sides, input levels, translators, supply sequencing, protection and 30 ft noise margin. Test with representative cable before committing to single-ended. |

## Power budget and equipment connection gate

The user approved assuming adequate primary CN105 12 V capacity for design. See the [power and bypass circuit draft](hardware/POWER_AND_BYPASS.md) and [editable KiCad draft](hardware/pcb/README.md). Actual rail behavior is an equipment acceptance check.

A CN105-powered ESP is an established approach. mUART documents both using the 5 V rail and bucking the 12 V rail to 3.3 V. Mahtanar provides a CN105 controller with a second port for the MHK2 receiver. Use primary CN105 12 V with a buck regulator as the schematic starting point for the host branch, while retaining independent bypass power. Use the same primary-powered configuration in all rooms, with the secondary port disabled in the single-cassette room. The remaining validation is the combined receiver, ESP32-S3, W5500, bypass and isolation load on the exact indoor boards, including cold-start droop and whether the receiver stays online under a host power fault. This gates connecting the prototype to the cassette. Schematic drafting and isolated bench testing can proceed in parallel. [mUART power guidance](https://muart-group.github.io/user) · [Mahtanar hardware and MHK2 support](https://github.com/tinwer-group/mahtanar)

| Load | Rail / accounting | Evidence required |
| --- | --- | --- |
| Receiver | Primary CN105 rails as used by OEM harness | Continuous and startup current per rail |
| Analog mux, bias, translation and bypass logic | Primary CN105 5 V plus independently regulated bypass 3.3 V | Worst-case current for selected design, including LEDs and partial-power states |
| ESP32-S3 | Switched/protected 3.3 V | Espressif recommends at least 500 mA supply capability. Determine actual peaks with USB, startup and final radio configuration. [Schematic checklist](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32s3/schematic-checklist.html) |
| WIZ850io | Switched/protected 3.3 V | Datasheet lists 141 mA typical normal current. Obtain/design for a maximum and measure link startup and traffic peaks. |
| Secondary isolation | Both domains | Isolator/translation current per side, regulator quiescent current and power losses |
| Conversion and startup | CN105 rail feeding each regulator | Minimum input voltage, worst-case efficiency, current limit, capacitor charging and repeated cold-start behavior |

For each input rail, sum direct loads and converted loads. Use `Pout_max / (Vin_min × efficiency_min) + Iq_max` per converter for steady state and budget startup/inrush separately. Compare each rail and any combined limit with documented OEM capacity. A closed budget is unavailable because neither allowable cassette current nor worst-case total demand is established. Keep equipment connection gated. If capacity cannot be established, evaluate an isolated auxiliary supply with the user.

## Fallback and recovery

| Failure | Expected design behavior and verification |
| --- | --- |
| ESP reset, stall or rail loss | Stop heartbeat. Upstream firmware asserts host routing on an active-low edge and releases it after about four seconds without edges. 2024.5 puts the MSP430 on host 3.3 V and its muxes on primary 5 V. Retain the routing topology as a candidate with a separate bypass supply and defined select state even when the MSP430 rail is absent. |
| Host supply short or brownout | Limit/isolate the host branch so the receiver and mux rails remain usable. Test power-off leakage and select transitions with both sides unpowered separately. Upstream documents a dim 5 V indicator with 3.3 V alone, so partial-power isolation needs explicit verification. |
| Long heartbeat loss | MSP430 increments a counter every timeout and pulses P1.3 after the counter exceeds 15 (approximately 64 seconds). The 2024.5 netlist leaves that pad unconnected. Do not rely on a host reset from that revision. |
| WAN/LAN/HA unavailable | Local tasks continue. Use ESPHome API with reboot timeout disabled and verify an extended cable-out run. Feed heartbeat from fresh healthy primary control plus thermostat-side readiness, independent of networking or follower health. |
| Primary loses power | Board may stop. Secondary is electrically separate and may retain last settings. Characterize actual behavior, then reconcile after primary and follower report fresh state. |
| PCB or mux fault | Restore stock receiver-to-primary harness manually. Validate physical mating and access before installation. |

## Firmware feasibility and bench work

At the pinned mUART revision each climate instance receives one required `uart_heatpump` plus optional `uart_thermostat`, and constructs its own object. The schema validates full-duplex 8E1. This is a credible two-instance/three-bus path, pending dependency resolution and actual compilation. The upstream component processes HA climate calls and forwards thermostat setpoint/mode updates. Trace incoming thermostat commands to an intentional-command hook before integrating the follower. Avoid treating every published climate state as a command. Enhanced MHK mode requires a time component at code generation. Start with it disabled pending offline behavior characterization.

The host-side policy experiment covers command precedence, telemetry separation and follower reconnect. An actual adapter still needs endpoint capability checks, verified packet transactions, timeouts/retries and MHK temperature forwarding. Primary feedback must come from real primary reports. Schedule bench tests for startup and transfer timing, backfeed, 30 ft noise, safe follower retention, and network-independent recovery. KiCad CLI and ESPHome were absent from PATH, and WSL was inaccessible in the Windows execution environment. No ESPHome compile, ERC or physical verification has been performed.
