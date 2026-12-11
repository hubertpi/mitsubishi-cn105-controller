# ESP32-S3 room firmware

The three factory images in [images](images/) fit the 95 × 54 mm controller with the ESP32-S3-WROOM-1-N8, FR2000 bypass and optional WIZ850io. Use **cn105-single** in the one-cassette room, **cn105-dual-a** in the first two-cassette room and **cn105-dual-b** in the other. The two dual builds have separate network identities. The single build leaves the secondary UART unconfigured.

## First flash

1. Program the FR2000 separately with [muart-failsafe.hex](../muart-failsafe.hex). The ESP image does not program the bypass chip.
2. On the bench, disconnect the HVAC harnesses. Power the ESP branch from a current-limited supply at PRIMARY, pin 1 (+12 V) and pin 2 (GND). USB-C carries programming data. Supply primary pin 3 with its separate +5 V rail when testing the bypass.
3. Connect a USB data cable. Hold BOOT, tap RESET, then release BOOT. With esptool 5 installed, flash the matching **factory** image at address **0x0**. Replace COM5 with the board’s USB port.

   ```sh
   python -m esptool --chip esp32s3 --port COM5 write-flash 0x0 firmware/esp/images/cn105-dual-a.factory.bin
   ```

4. Tap RESET and observe the USB Serial/JTAG log at 115200 baud. A bare board with no receiver should try acquisition and return to bypass. Check the physical MHK2 against the primary in hardware bypass before testing active operation.
5. For Home Assistant, install the WIZ850io with power disconnected and connect Ethernet to your trusted LAN. Add the discovered ESPHome device during the first five minutes after reset. Provision a unique API encryption key for the device during setup. Reset reopens the pairing window on an unprovisioned device. Local control also runs without pairing, DHCP, a WIZ module or a network cable. Hardware verification of these cases is pending. [ESPHome provisioning](https://esphome.io/components/provisioning/)

## How control works

ESPHome 2026.10.2 provides the native CN105 primary climate driver, W5500 Ethernet, USB logging and the Home Assistant API. The room bridge arbitrates the primary UART between the MHK2 and ESPHome. The receiver gets priority at transaction boundaries. Its supported CN105 request families (connect, identify, get, set) pass through with the original payload, including MHK-specific commands. Each accepted reply goes only to the requester, with checksum, type and GET subtype checked. No receiver reply is generated locally. The primary is the source of thermostat feedback.

After a six-second startup dwell, GPIO16 pulses Q101 to request a bounded acquisition from the FR2000. A real matched MHK2/primary transaction establishes the link. Acquisition expires after 12 seconds without a pair. Active operation relinquishes the heartbeat after 12 seconds without a matched primary response, 45 seconds without a matched thermostat transaction, or a loop stall exceeding 3.5 seconds. The FR2000 independently controls the physical mux and takes approximately four seconds from the last heartbeat edge to release it. The ESP waits 60 seconds after failure before another acquisition. The HA link indicator reports the ESP’s observed communication health. There is no physical mux-position readback.

The dual profile initializes a separate session on the isolated UART. It seeds desired settings from a fresh primary report. After that, an acknowledged thermostat or HA settings command authorizes updating its flagged fields from the next actual primary readback. The follower receives changed power, mode, target, fan and vane fields when understood. A follower report confirms convergence. Equipment power/mode/temperature lock flags suppress those writes. Retry intervals back off to 60 seconds. Acknowledged thermostat remote-temperature commands are forwarded separately. After three minutes without a fresh report, the bridge requests internal sensing on a previously accepting follower while the primary path remains healthy. During hardware bypass the secondary can retain its last settings.

The physical MHK2 receives replies to its own requests. Verify on the installed receiver whether and when it displays an HA-originated setpoint change. Support for remote temperature, vane positions and fault/status queries also depends on the cassette. Primary and secondary operating flags reflect their individual reported operation. A numeric error of zero denotes a reported clear state. Missing or stale secondary measurements show unknown. Secondary mode codes are 0 off, 1 heat, 2 dry, 3 cool, 7 fan, and 8 auto. The **Follow room settings** switch pauses secondary writes while keeping diagnostic reads active.

## Build and test

Use standard CPython 3.12 and the pinned ESPHome release. The build downloads ESP-IDF 5.5.6 and its ESP32-S3 compiler. On Windows, set ESPHOME_BUILD_PATH to a short path if the project directory is deeply nested.

```sh
python -m pip install esphome==2026.10.2
esphome compile firmware/esp/single.yaml
esphome compile firmware/esp/dual-a.yaml
esphome compile firmware/esp/dual-b.yaml
```

The factory images contain the bootloader, partitions, initial OTA data and application. The repository images were checked against the ESP-IDF flash map; [SHA256SUMS](images/SHA256SUMS) records the exact downloads. No user-specific API key is compiled in. Builds made at different times can differ in embedded metadata. [ESPHome release source](https://github.com/esphome/esphome/tree/2026.10.2) · [ESP-IDF source](https://github.com/espressif/esp-idf/tree/v5.5.6)

The host test compiles the same bridge that runs on the ESP, using simulated serial buses, a GPIO and clock. From the repository root:

```sh
c++ -std=c++17 -Ifirmware/esp/tests/include -Ifirmware/esp/components/room_bridge firmware/esp/tests/bridge_test.cpp firmware/esp/components/room_bridge/room_bridge.cpp -o bridge-test
./bridge-test
node --test firmware/room-sync.test.mjs
```

Host tests cover corrupt/unrelated replies, response ownership, follower readback, field locks, thermostat writes, missing endpoints, loop stalls and reacquisition dwell. Bench acceptance still requires an actual assembly. First prove direct MHK2 control with ESP RESET held, then release RESET and check that a change reaches the primary with Ethernet disconnected. On a dual board repeat with the secondary, verify both setpoints independently, disconnect the secondary and repeat primary control, then reset the ESP and time the return to hardware bypass. Disconnect equipment power before changing harnesses.
