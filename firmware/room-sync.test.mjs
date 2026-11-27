import assert from "node:assert/strict";
import test from "node:test";
import { RoomSync } from "./room-sync.mjs";

test("local intent synchronizes both endpoints while feedback comes from primary", () => {
  const room = new RoomSync({ followerEnabled: true });
  room.reportSettings("primary", { mode: "heat", setpoint: 19 });
  room.reportSettings("follower", { mode: "off", setpoint: 18 });
  room.acceptRoomCommand({ mode: "heat", setpoint: 21 });
  assert.deepEqual(room.pendingSettings("primary"), { setpoint: 21 });
  assert.deepEqual(room.pendingSettings("follower"), { mode: "heat", setpoint: 21 });
  assert.deepEqual(room.primaryFeedback, { mode: "heat", setpoint: 19 });
  room.reportSettings("follower", { mode: "heat", setpoint: 21 });
  assert.deepEqual(room.pendingSettings("follower"), {});
  assert.equal(room.primaryFeedback.setpoint, 19);
});

test("reconnect uses latest intent and waits for fresh primary and follower reports", () => {
  const room = new RoomSync({ followerEnabled: true });
  room.reportSettings("primary", { setpoint: 20 });
  room.reportSettings("follower", { setpoint: 20 });
  room.acceptRoomCommand({ setpoint: 22 });
  room.markUnavailable("follower");
  room.acceptRoomCommand({ setpoint: 23 });
  assert.deepEqual(room.pendingSettings("follower"), {});
  room.markUnavailable("primary");
  room.reportSettings("follower", { setpoint: 22 });
  assert.equal(room.primaryFeedback, undefined);
  assert.deepEqual(room.pendingSettings("follower"), {});
  room.reportSettings("primary", { setpoint: 23 });
  assert.deepEqual(room.pendingSettings("follower"), { setpoint: 23 });
});

test("single-cassette mode ignores follower and excludes absent settings", () => {
  const room = new RoomSync({ followerEnabled: false });
  room.acceptRoomCommand({ setpoint: 23, vane: "swing" });
  room.reportSettings("primary", { setpoint: 21 });
  room.reportSettings("follower", { setpoint: 21 });
  assert.deepEqual(room.pendingSettings("primary"), { setpoint: 23 });
  assert.deepEqual(room.pendingSettings("follower"), {});
});
