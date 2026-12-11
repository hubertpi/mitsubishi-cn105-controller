#include "room_bridge.h"
#include "esphome/core/log.h"

namespace esphome::room_bridge {

static constexpr const char *TAG = "room_bridge";

void RoomBridge::setup() {
  gate_->setup();
  gate_->digital_write(false);
  phase_time_ = millis();
}

bool RoomBridge::in_sync() const {
  return follow_enabled_ && active() && primary_fresh(millis()) && desired_ && secondary_online() &&
         !desired_->difference(*secondary_state_, false).has_value();
}

float RoomBridge::operating(bool secondary) const {
  if (secondary)
    return secondary_online() && millis() - secondary_operating_time_ < 60000 ? secondary_operating_ : NAN;
  return active() && millis() - primary_operating_time_ < 90000 ? primary_operating_ : NAN;
}

static float error_code(const Frame &f) {
  const uint16_t code = (uint16_t(f.p(4)) << 8) | f.p(5);
  return code == 0x8000 ? f.p(6) : code;
}

void RoomBridge::write_array(const uint8_t *data, size_t len) {
  if (phase_ == Phase::BYPASS || len < 6 || len > Frame{}.bytes.size()) return;
  Frame f;
  std::copy_n(data, len, f.bytes.begin());
  f.size = len;
  if (!f.valid()) return;
  if (f.type() == 0x41 && (!active() || !ha_armed_ || millis() - ha_time_ > 15000)) return;
  local_request_ = f;
  local_queue_time_ = millis();
}

bool RoomBridge::peek_byte(uint8_t *out) {
  if (!available()) return false;
  *out = local_reply_.bytes[local_offset_];
  return true;
}

bool RoomBridge::read_array(uint8_t *out, size_t len) {
  if (available() < len) return false;
  std::copy_n(local_reply_.bytes.data() + local_offset_, len, out);
  local_offset_ += len;
  return true;
}

void RoomBridge::change_phase(Phase next, uint32_t now) {
  phase_ = next;
  phase_time_ = now;
  ESP_LOGI(TAG, "Routing: %s", next == Phase::ACTIVE ? "healthy" :
          next == Phase::ACQUIRE ? "testing primary path" : "releasing to hardware bypass");
  if (next == Phase::ACTIVE) return;
  gate_->digital_write(false);
  pulsing_ = paired_ = ha_armed_ = false;
  primary_tx_.reset();
  secondary_tx_.reset();
  local_request_.reset();
  receiver_request_.reset();
  primary_state_.reset();
  desired_.reset();
  temp_ = error_ = primary_error_ = primary_operating_ = secondary_operating_ = NAN;
  accepted_fields_ = accepted_wide_ = 0;
  secondary_state_.reset();
  secondary_connected_ = false;
  local_reply_.size = local_offset_ = 0;
  receiver_reader_.frame.size = primary_reader_.frame.size = secondary_reader_.frame.size = 0;
  remote_.reset();
  remote_pending_ = false;
  pulse_time_ = now - 1000;
}

void RoomBridge::primary_response(const Frame &f, uint32_t now) {
  if (!primary_tx_ || !f.answers(primary_tx_->request)) return;
  const auto tx = *primary_tx_;
  primary_tx_.reset();
  primary_idle_ = primary_reply_time_ = now;
  if (tx.owner == Owner::RECEIVER) {
    receiver_->write_array(f.bytes.data(), f.size);
    paired_ = true;
    pair_time_ = now;
  } else if (tx.owner == Owner::LOCAL && now - local_queue_time_ < 1950) {
    local_reply_ = f;
    local_offset_ = 0;
  }
  if (f.type() == 0x62 && f.p(0) == 4 && f.payload_size() >= 7) {
    primary_error_ = error_code(f);
    primary_error_time_ = now;
  } else if (f.type() == 0x62 && f.p(0) == 6 && f.payload_size() >= 5) {
    primary_operating_ = f.p(4) != 0;
    primary_operating_time_ = now;
  }
  if (auto settings = Settings::decode(f)) {
    // Seed a new session from the real primary. Within a session only a
    // confirmed settings command can change the corresponding room targets.
    if (!desired_) desired_ = settings;
    if (accepted_fields_ & 1) desired_->power = settings->power;
    if (accepted_fields_ & 2) desired_->mode = settings->mode;
    if (accepted_fields_ & 4) desired_->half_degrees = settings->half_degrees;
    if (accepted_fields_ & 8) desired_->fan = settings->fan;
    if (accepted_fields_ & 16) desired_->vane = settings->vane;
    if (accepted_wide_ & 1) desired_->wide = settings->wide;
    accepted_fields_ = accepted_wide_ = 0;
    primary_state_ = settings;
    primary_time_ = now;
  }
  if (tx.request.type() == 0x41 && f.p(0) == 0) {
    if (tx.request.p(0) == 1 && tx.request.payload_size() >= 3) {
      accepted_fields_ |= tx.request.p(1);
      accepted_wide_ |= tx.request.p(2);
      retry_delay_ = 3000;
      // A real write was accepted. Wait for the primary to report its
      // effective settings before reconciling the follower.
      primary_state_.reset();
    } else if (tx.request.p(0) == 7 && tx.request.payload_size() >= 4) {
      remote_ = tx.request;
      remote_time_ = now;
      remote_pending_ = true;
    }
  }
}

void RoomBridge::schedule_primary(uint32_t now) {
  if (primary_tx_) {
    if (now - primary_tx_->sent < 1350) return;
    primary_tx_.reset();
    timeouts_++;
    primary_idle_ = now;
    quarantine_ = true;
  }
  if (now - primary_idle_ < (quarantine_ ? 400u : 25u)) return;
  quarantine_ = false;
  if (receiver_request_ && now - receiver_queue_time_ > 1500) receiver_request_.reset();
  if (local_request_ && now - local_queue_time_ > 650) local_request_.reset();
  if (!receiver_request_ && receiver_reader_.frame.size && now - receiver_reader_.last_byte < 150) return;
  auto owner = receiver_request_ ? Owner::RECEIVER : Owner::LOCAL;
  auto &request = receiver_request_ ? receiver_request_ : local_request_;
  if (!request) {
    if (active() && now - diagnostic_time_ >= 20000) {
      Frame query = Frame::create(0x42, 16, poll_fault_ ? 4 : 6);
      primary_->write_array(query.bytes.data(), query.size);
      primary_tx_ = Transaction{query, now, Owner::DIAGNOSTIC};
      diagnostic_time_ = now;
      poll_fault_ = !poll_fault_;
    }
    return;
  }
  primary_->write_array(request->bytes.data(), request->size);
  primary_tx_ = Transaction{*request, now, owner};
  if (owner == Owner::LOCAL && request->type() == 0x41) ha_armed_ = false;
  request.reset();
}

void RoomBridge::secondary_response(const Frame &f, uint32_t now) {
  if (!secondary_tx_ || !f.answers(secondary_tx_->request)) return;
  auto request = secondary_tx_->request;
  secondary_tx_.reset();
  secondary_idle_ = now;
  misses_ = 0;
  if (f.type() == 0x7a) {
    secondary_connected_ = true;
    poll_ = 0;
    remote_pending_ = remote_.has_value();
  } else if (auto s = Settings::decode(f)) {
    secondary_state_ = s;
    secondary_time_ = now;
    if (in_sync()) retry_delay_ = 3000;
  } else if (f.type() == 0x62 && f.p(0) == 3 && f.payload_size() >= 7) {
    temp_ = f.p(6) ? (int(f.p(6)) - 128) / 2.0f : f.p(3) + 10;
    temp_time_ = now;
  } else if (f.type() == 0x62 && f.p(0) == 4 && f.payload_size() >= 7) {
    error_ = error_code(f);
    error_time_ = now;
  } else if (f.type() == 0x62 && f.p(0) == 6 && f.payload_size() >= 5) {
    secondary_operating_ = f.p(4) != 0;
    secondary_operating_time_ = now;
  } else if (f.type() == 0x61 && request.p(0) == 7 && f.p(0) == 0) {
    remote_used_ = request.p(1) & 1;
    if (remote_ && request.bytes == remote_->bytes) remote_pending_ = false;
  }
}

void RoomBridge::schedule_secondary(uint32_t now) {
  if (secondary_tx_) {
    if (now - secondary_tx_->sent < 1500) return;
    secondary_tx_.reset();
    secondary_idle_ = now;
    timeouts_++;
    if (++misses_ >= 3) {
      secondary_connected_ = false;
      secondary_state_.reset();
      temp_ = error_ = NAN;
      misses_ = 0;
    }
    return;
  }
  if (now - secondary_idle_ < 250) return;
  Frame f;
  if (!secondary_connected_) {
    if (now - secondary_idle_ < 2000) return;
    f = Frame::create(0x5a, 2, 0xca);
    f.p(1) = 1;
  } else {
    const bool can_write = follow_enabled_ && active() && primary_fresh(now) && desired_ && secondary_online();
    if (remote_ && now - remote_time_ > 180000) {
      remote_.reset();
      remote_pending_ = false;
    }
    if (can_write && now - remote_attempt_ >= 3000 &&
        ((remote_pending_ && remote_) || (remote_used_ && !remote_))) {
      f = remote_ ? *remote_ : Frame::create(0x41, 4, 7);
      remote_attempt_ = now;
    } else if (can_write && now - sync_attempt_ >= retry_delay_ &&
               desired_->difference(*secondary_state_)) {
      f = *desired_->difference(*secondary_state_);
      sync_attempt_ = now;
      retry_delay_ = std::min<uint32_t>(60000, retry_delay_ * 2);
      poll_ = 0;  // Require readback, including after rejection or timeout.
    } else {
      if (now - secondary_idle_ < 1200) return;
      static constexpr uint8_t queries[] = {2, 3, 2, 4, 2, 6};
      f = Frame::create(0x42, 16, queries[poll_++ % 6]);
    }
  }
  f.seal();
  secondary_->write_array(f.bytes.data(), f.size);
  secondary_tx_ = Transaction{f, now, Owner::LOCAL};
}

void RoomBridge::loop() {
  const uint32_t now = millis();
  if (phase_ != Phase::BYPASS && now - pulse_time_ > 3500)
    change_phase(Phase::BYPASS, now);
  // On reboot, leave time for an existing MSP430 lease to expire.
  if (phase_ == Phase::BYPASS && now - phase_time_ >= (first_probe_ ? 6000u : 60000u)) {
    first_probe_ = false;
    change_phase(Phase::ACQUIRE, now);
  }
  if (phase_ == Phase::ACQUIRE && paired_)
    change_phase(Phase::ACTIVE, now);
  if ((phase_ == Phase::ACQUIRE && now - phase_time_ >= 12000) ||
      (active() && (now - pair_time_ >= 45000 || now - primary_reply_time_ >= 12000)))
    change_phase(Phase::BYPASS, now);

  if (phase_ != Phase::BYPASS && now - pulse_time_ >= 1000) {
    gate_->digital_write(true);  // Q101 pulls MSP430 HOST_ACTIVE low.
    pulse_time_ = now;
    pulsing_ = true;
  } else if (pulsing_ && now - pulse_time_ >= 30) {
    gate_->digital_write(false);
    pulsing_ = false;
  }
  auto drain = [&](uart::UARTComponent *bus, Reader &reader, auto handle) {
    uint8_t byte;
    for (unsigned n = 0; bus && n < 96 && bus->available() && bus->read_byte(&byte); n++) {
      if (auto f = reader.feed(byte, now); f && phase_ != Phase::BYPASS) handle(*f);
    }
  };
  drain(receiver_, receiver_reader_, [&](const Frame &f) {
    if (!f.payload_size() || (f.type() != 0x41 && f.type() != 0x42 &&
        f.type() != 0x5a && f.type() != 0x5b)) return;
    if (f.type() == 0x41 && f.p(0) == 1) {
      ha_armed_ = false;
      if (local_request_ && local_request_->type() == 0x41) local_request_.reset();
    }
    if (!receiver_request_) {
      receiver_request_ = f;
      receiver_queue_time_ = now;
    }
  });
  drain(primary_, primary_reader_, [&](const Frame &f) { primary_response(f, now); });
  drain(secondary_, secondary_reader_, [&](const Frame &f) { secondary_response(f, now); });
  if (phase_ != Phase::BYPASS) schedule_primary(now);
  if (secondary_ && active()) schedule_secondary(now);
}
}  // namespace esphome::room_bridge
