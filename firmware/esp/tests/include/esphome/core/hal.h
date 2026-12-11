#pragma once
#include <cstdint>
#include <cmath>
namespace esphome {
inline uint32_t test_clock;
inline uint32_t millis() { return test_clock; }
namespace setup_priority { constexpr float HARDWARE = 800; }
struct GPIOPin {
  bool level = false;
  void setup() {}
  void digital_write(bool value) { level = value; }
};
struct Component {
  virtual void setup() {}
  virtual void loop() {}
  virtual void on_shutdown() {}
  virtual float get_setup_priority() const { return 0; }
};
}
