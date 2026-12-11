# Mitsubishi CN105 standalone room controller

Prototype for one MHK2 per room, with one or two Mitsubishi SLZ-AF NL cassettes. The thermostat runs locally. Ethernet carries optional Home Assistant supervision.

- [Design review](DESIGN_REVIEW.md)
- [Two-layer KiCad draft](hardware/pcb/README.md)
- [Upstream audit and revision pins](references/UPSTREAM.md)
- Run the host-side synchronization experiment with `node --test firmware/room-sync.test.mjs`.

Keep prototype electronics off the equipment until the model-specific CN105 electrical and power limits have been resolved.

## Prototype files

- [ESP32-S3 factory images](firmware/esp/images/) and [flashing, pairing and bench checks](firmware/esp/README.md). Use one unique image per room.
- [FR2000 bypass HEX](firmware/muart-failsafe.hex) and [matching upstream source, ELF and license](firmware/fr2000/).
- [PCBWay and JLCPCB fabrication/assembly package](hardware/pcb/review/CN105-JLCPCB-and-PCBWay.zip) and [first-article photos and U6 orientation correction](hardware/pcb/review/first-article/).
- [Original project brief](references/PROJECT_HANDOFF.txt).

The ESP builds and simulated routing tests pass. Actual thermostat, cassette, Ethernet and hardware bypass operation still require the first powered prototype.
