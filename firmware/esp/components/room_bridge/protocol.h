#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <optional>

namespace esphome::room_bridge {

// Complete CN105 frame, including sync and checksum. The installed MHK2 can
// use commands that the ESP does not interpret; preserve their payloads.
struct Frame {
  std::array<uint8_t, 70> bytes{};
  uint8_t size{};
  uint8_t type() const { return bytes[1]; }
  uint8_t payload_size() const { return bytes[4]; }
  uint8_t &p(unsigned index) { return bytes[5 + index]; }
  uint8_t p(unsigned index) const { return bytes[5 + index]; }
  uint8_t sum() const {
    uint8_t value = 0;
    for (unsigned i = 0; i < size; i++) value += bytes[i];
    return value;
  }
  bool valid() const {
    return size >= 6 && size <= bytes.size() && bytes[0] == 0xfc &&
           bytes[2] == 1 && bytes[3] == 0x30 && size == 6 + payload_size() && sum() == 0xfc;
  }
  void seal() { bytes[size - 1] = 0; bytes[size - 1] = 0xfc - sum(); }
  static Frame create(uint8_t type, uint8_t length, uint8_t command) {
    Frame f;
    f.bytes = {0xfc, type, 1, 0x30, length, command};
    f.size = 6 + length;
    f.seal();
    return f;
  }
  bool answers(const Frame &request) const {
    if (!payload_size() || type() != request.type() + 0x20) return false;
    return request.type() != 0x42 || p(0) == request.p(0);
  }
};

struct Reader {
  Frame frame;
  uint32_t last_byte{};
  uint32_t errors{};
  std::optional<Frame> feed(uint8_t byte, uint32_t now) {
    if (frame.size && now - last_byte > 150) { frame.size = 0; errors++; }
    last_byte = now;
    if (!frame.size && byte != 0xfc) return {};
    frame.bytes[frame.size++] = byte;
    if ((frame.size == 3 && byte != 1) || (frame.size == 4 && byte != 0x30) ||
        (frame.size == 5 && byte > frame.bytes.size() - 6)) {
      errors++;
      frame.size = byte == 0xfc ? 1 : 0;
    } else if (frame.size >= 6 && frame.size == 6 + frame.payload_size()) {
      auto complete = frame;
      frame.size = 0;
      if (complete.valid()) return complete;
      errors++;
    }
    return {};
  }
};

struct Settings {
  uint8_t power, mode, half_degrees, fan, vane, wide;
  bool wide_msb, enhanced_temp;
  uint8_t locks;
  static std::optional<Settings> decode(const Frame &f) {
    if (f.type() != 0x62 || f.payload_size() < 12 || f.p(0) != 2) return {};
    const int mode = f.p(4) & ~0x08;
    const int temperature = f.p(11) ? int(f.p(11)) - 128 :
        2 * (31 - (f.p(5) & 15)) + ((f.p(5) & 0xf0) != 0);
    // Preserve AUTO (8); normalize the i-see flag on heat/dry/cool.
    const int normalized = f.p(4) == 8 ? 8 : mode;
    if (f.p(3) > 1 || temperature < 32 || temperature > 63 ||
        !(normalized == 1 || normalized == 2 || normalized == 3 || normalized == 7 || normalized == 8))
      return {};
    return Settings{f.p(3), uint8_t(normalized), uint8_t(temperature), f.p(6), f.p(7), uint8_t(f.p(10) & 0x7f),
                    bool(f.p(10) & 0x80), f.p(11) != 0, f.p(8)};
  }

  // Only send changed, understood fields. Never forward a cassette reply,
  // status, fault, or compressor operating state as a command.
  std::optional<Frame> difference(const Settings &other, bool respect_locks = true) const {
    Frame result = Frame::create(0x41, 16, 1);
    auto field = [&](unsigned index, uint8_t bit, uint8_t value) {
      result.p(1) |= bit;
      result.p(index) = value;
    };
    const auto locked = respect_locks ? other.locks : 0;
    if (!(locked & 1) && power != other.power) field(3, 1, power);
    if (!(locked & 2) && mode != other.mode) field(4, 2, mode);
    if (!(locked & 4) && half_degrees != other.half_degrees) {
      field(5, 4, (31 - half_degrees / 2) | ((half_degrees % 2) << 4));
      if (other.enhanced_temp) result.p(14) = 128 + half_degrees;
    }
    if (fan != other.fan && fan <= 6 && fan != 4) field(6, 8, fan);
    if (vane != other.vane && (vane <= 5 || vane == 7)) field(7, 16, vane);
    if (wide != other.wide && (wide <= 5 || wide == 8 || wide == 12)) {
      result.p(2) = 1;
      result.p(13) = wide | (other.wide_msb ? 0x80 : 0);
    }
    if (!result.p(1) && !result.p(2)) return {};
    result.seal();
    return result;
  }
};
}  // namespace esphome::room_bridge
