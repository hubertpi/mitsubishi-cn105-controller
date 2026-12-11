#pragma once
#include "protocol.h"
#include "esphome/components/uart/uart.h"
#include "esphome/core/hal.h"

namespace esphome::room_bridge {

class RoomBridge : public Component, public uart::UARTComponent {
 public:
  void set_primary(uart::UARTComponent *u) { primary_ = u; }
  void set_receiver(uart::UARTComponent *u) { receiver_ = u; }
  void set_secondary(uart::UARTComponent *u) { secondary_ = u; }
  void set_heartbeat(GPIOPin *p) { gate_ = p; }
  float get_setup_priority() const override { return setup_priority::HARDWARE; }
  void setup() override;
  void loop() override;
  void on_shutdown() override { gate_->digital_write(false); }

  void arm_ha() { ha_time_ = millis(); ha_armed_ = active(); }
  bool active() const { return phase_ == Phase::ACTIVE; }
  bool secondary_online() const { return secondary_state_ && millis() - secondary_time_ < 20000; }
  void enable_follower(bool value) { follow_enabled_ = value; }
  bool in_sync() const;
  float secondary_setpoint() const { return secondary_online() ? secondary_state_->half_degrees / 2.0f : NAN; }
  float operating(bool secondary) const;
  float primary_error() const { return active() && millis() - primary_error_time_ < 90000 ? primary_error_ : NAN; }
  uint32_t errors() const { return receiver_reader_.errors + primary_reader_.errors + secondary_reader_.errors; }
  uint32_t timeouts() const { return timeouts_; }
  float secondary_temp() const { return secondary_online() && millis() - temp_time_ < 60000 ? temp_ : NAN; }
  float secondary_mode() const { return secondary_online() ? (secondary_state_->power ? secondary_state_->mode : 0) : NAN; }
  float secondary_error() const { return secondary_online() && millis() - error_time_ < 60000 ? error_ : NAN; }

  // ESPHome's native climate hub writes complete requests to this virtual UART.
  // Only responses belonging to that hub are readable here.
  void write_array(const uint8_t *data, size_t len) override;
  bool read_array(uint8_t *out, size_t len) override;
  bool peek_byte(uint8_t *out) override;
  size_t available() override { return local_reply_.size - local_offset_; }
  uart::UARTFlushResult flush() override { return uart::UARTFlushResult::UART_FLUSH_RESULT_ASSUMED_SUCCESS; }
  void check_logger_conflict() override {}
  void load_settings(bool) override {}

 private:
  enum class Phase { BYPASS, ACQUIRE, ACTIVE };
  enum class Owner { LOCAL, RECEIVER, DIAGNOSTIC };
  struct Transaction {
    Frame request;
    uint32_t sent;
    Owner owner;
  };
  void change_phase(Phase phase, uint32_t now);
  void primary_response(const Frame &f, uint32_t now);
  void secondary_response(const Frame &f, uint32_t now);
  void schedule_primary(uint32_t now);
  void schedule_secondary(uint32_t now);
  bool primary_fresh(uint32_t now) const { return primary_state_ && now - primary_time_ < 20000; }

  uart::UARTComponent *primary_{}, *receiver_{}, *secondary_{};
  GPIOPin *gate_{};
  Reader receiver_reader_, primary_reader_, secondary_reader_;
  Phase phase_{Phase::BYPASS};
  float primary_error_{NAN}, primary_operating_{NAN}, secondary_operating_{NAN};
  uint32_t primary_error_time_{}, primary_operating_time_{}, secondary_operating_time_{}, diagnostic_time_{};
  bool poll_fault_{true};
  uint32_t ha_time_{}, primary_reply_time_{};
  bool follow_enabled_{true};
  uint8_t accepted_fields_{}, accepted_wide_{};
  std::optional<Settings> desired_;
  bool ha_armed_{}, quarantine_{}, first_probe_{true};
  bool pulsing_{}, paired_{}, secondary_connected_{};
  uint32_t phase_time_{}, pulse_time_{}, pair_time_{}, primary_idle_{}, secondary_idle_{};
  uint32_t local_queue_time_{}, receiver_queue_time_{}, primary_time_{}, secondary_time_{};
  uint32_t sync_attempt_{}, remote_time_{}, remote_attempt_{}, timeouts_{};
  uint32_t temp_time_{}, error_time_{};
  float temp_{NAN}, error_{NAN};
  uint8_t poll_{}, misses_{};
  uint32_t retry_delay_{3000};
  std::optional<Transaction> primary_tx_, secondary_tx_;
  std::optional<Frame> local_request_, receiver_request_, remote_;
  bool remote_pending_{}, remote_used_{};
  Frame local_reply_;
  size_t local_offset_{};
  std::optional<Settings> primary_state_, secondary_state_;
};
}  // namespace esphome::room_bridge
