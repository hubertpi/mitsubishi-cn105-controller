# Mitsubishi CN105 standalone room controller

Prototype for one MHK2 per room, with one or two Mitsubishi SLZ-AF NL cassettes. The thermostat runs locally. Ethernet carries optional Home Assistant supervision.

- [Design review](DESIGN_REVIEW.md)
- [Two-layer KiCad draft](hardware/pcb/README.md)
- [Upstream audit and revision pins](references/UPSTREAM.md)
- Run the host-side synchronization experiment with `node --test firmware/room-sync.test.mjs`.

Keep prototype electronics off the equipment until the model-specific CN105 electrical and power limits have been resolved.
