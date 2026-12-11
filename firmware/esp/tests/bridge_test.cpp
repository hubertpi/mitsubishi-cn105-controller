#include "room_bridge.h"
#include <cassert>
#include <deque>
#include <vector>
#include <iostream>
using namespace esphome;
using namespace esphome::room_bridge;

struct Bus : uart::UARTComponent {
  std::deque<uint8_t> rx;
  std::vector<Frame> tx;
  void inject(const Frame &f) { rx.insert(rx.end(), f.bytes.begin(), f.bytes.begin() + f.size); }
  void write_array(const uint8_t *p, size_t n) override {
    Frame f;
    assert(n <= f.bytes.size());
    std::copy_n(p,n,f.bytes.begin());
    f.size = n;
    assert(f.valid());
    tx.push_back(f);
  }
  size_t available() override { return rx.size(); }
  bool peek_byte(uint8_t *p) override { if (rx.empty()) return false; *p = rx.front(); return true; }
  bool read_array(uint8_t *p, size_t n) override {
    if (rx.size() < n) return false;
    while (n--) { *p++ = rx.front(); rx.pop_front(); }
    return true;
  }
  uart::UARTFlushResult flush() override { return uart::UARTFlushResult::UART_FLUSH_RESULT_ASSUMED_SUCCESS; }
  void load_settings(bool) override {}
  void check_logger_conflict() override {}
};

Frame settings(int degrees) {
  auto f = Frame::create(0x62,16,2);
  f.p(3) = f.p(4) = 1;
  f.p(11) = 128 + degrees * 2;
  f.seal();
  return f;
}

int main() {
  Reader reader;
  auto bad = settings(22);
  bad.p(4) ^= 1;
  for (unsigned i = 0; i < bad.size; i++) assert(!reader.feed(bad.bytes[i], i));
  assert(reader.errors == 1);
  auto room = *Settings::decode(settings(22)), unit = *Settings::decode(settings(19));
  unit.locks = 4;
  assert(!room.difference(unit) && room.difference(unit,false));

  Bus mhk, primary, follower;
  GPIOPin gate;
  RoomBridge bridge;
  bridge.set_receiver(&mhk);
  bridge.set_primary(&primary);
  bridge.set_secondary(&follower);
  bridge.set_heartbeat(&gate);
  bridge.setup();
  auto tick = [&](uint32_t t) { test_clock = t; bridge.loop(); };
  tick(5999);
  assert(!gate.level && !bridge.active());
  tick(6000);
  assert(gate.level);
  // Real thermostat GET; an unrelated response and bad CRC cannot satisfy it.
  auto get = Frame::create(0x42,16,2);
  mhk.inject(get);
  tick(6010);
  assert(primary.tx.size() == 1 && primary.tx.back().bytes == get.bytes);
  primary.inject(bad);
  primary.inject(Frame::create(0x62,16,3));
  tick(6080);
  assert(mhk.tx.empty() && !bridge.active());
  primary.inject(settings(22));
  tick(6100);
  tick(6120);
  assert(bridge.active() && mhk.tx.size() == 1 && !bridge.available());
  assert(!follower.tx.empty() && follower.tx.back().type() == 0x5a);
  follower.inject(Frame::create(0x7a,1,0));
  tick(6150);
  tick(7400);
  assert(follower.tx.back().type() == 0x42 && follower.tx.back().p(0) == 2);
  follower.inject(settings(19));
  tick(7500);
  tick(7800);
  assert(bridge.secondary_online() && !bridge.in_sync());
  auto change = follower.tx.back();
  assert(change.type() == 0x41 && change.p(1) == 4 && change.p(14) == 172);
  follower.inject(Frame::create(0x61,16,0));
  tick(7900);
  assert(!bridge.in_sync()); // An ACK alone is insufficient.
  tick(9200);
  follower.inject(settings(22));
  tick(9300);
  assert(bridge.in_sync());
  // A local poll receives a real reply exclusively on the virtual UART.
  bridge.write_array(get.bytes.data(), get.size);
  tick(9350);
  primary.inject(settings(23));
  tick(9450);
  assert(bridge.available() == get.size && mhk.tx.size() == 1);
  assert(bridge.in_sync()); // An unsolicited target change is not room intent.
  // A confirmed MHK write updates the room target only after primary readback.
  mhk.inject(change);
  tick(9500);
  primary.inject(Frame::create(0x61,16,0));
  tick(9600);
  assert(!bridge.in_sync());
  mhk.inject(get);
  tick(9650);
  primary.inject(settings(23));
  tick(9750);
  assert(!bridge.in_sync());
  auto count = follower.tx.size();
  tick(15000); // Stalled loop must release the lease.
  assert(!gate.level && !bridge.active() && follower.tx.size() == count);
  tick(40000);
  assert(!gate.level);
  tick(75000);
  assert(gate.level && !bridge.active());
  for (unsigned t = 75100; t <= 87100; t += 100) tick(t);
  assert(!bridge.active() && !gate.level); // Missing MHK: bounded acquisition.
  // With the ESP loop running, a missing follower must never release the
  // primary route. Losing the primary itself must stop the heartbeat.
  RoomBridge live;
  Bus r, p, unplugged;
  GPIOPin pin;
  test_clock = 0;
  live.set_receiver(&r); live.set_primary(&p); live.set_secondary(&unplugged);
  live.set_heartbeat(&pin); live.setup();
  size_t handled = 0;
  for (uint32_t t = 0; t < 90000; t += 20) {
    test_clock = t;
    if (t >= 6000 && t % 2000 == 0) r.inject(get);
    if (handled < p.tx.size()) {
      const auto &q = p.tx[handled++];
      if (t < 65000) {
        if (q.p(0) == 2) p.inject(settings(22));
        else p.inject(Frame::create(0x62,16,q.p(0)));
      }
    }
    live.loop();
    if (t > 6500 && t < 65000) assert(live.active() && !live.secondary_online());
  }
  assert(!live.active() && !pin.level && !unplugged.tx.empty() && live.timeouts() > 0);
  std::cout << "CN105 simulated bus tests passed\n";
}
