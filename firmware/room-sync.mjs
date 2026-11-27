// Host-side policy experiment. Endpoint adapters own validation and serial I/O.
export class RoomSync {
  #desired = {};
  #reports = new Map();
  #commandable;

  constructor({ followerEnabled }) {
    this.#commandable = followerEnabled ? ["primary", "follower"] : ["primary"];
  }

  // Only call for validated, intentional MHK2 or HA changes.
  acceptRoomCommand(settings) {
    Object.assign(this.#desired, settings);
  }

  reportSettings(endpoint, settings) {
    if (this.#commandable.includes(endpoint)) {
      this.#reports.set(endpoint, { ...settings });
    }
  }

  markUnavailable(endpoint) {
    this.#reports.delete(endpoint);
  }

  get primaryFeedback() {
    const report = this.#reports.get("primary");
    return report && { ...report };
  }

  // A real adapter calls this on fresh reports and owns rate limits and ACKs.
  pendingSettings(endpoint) {
    if (!this.#reports.has("primary") || !this.#reports.has(endpoint)) {
      return {};
    }
    const reported = this.#reports.get(endpoint);
    return Object.fromEntries(
      Object.entries(this.#desired).filter(([field, value]) => (
        Object.hasOwn(reported, field) && reported[field] !== value
      )),
    );
  }
}
