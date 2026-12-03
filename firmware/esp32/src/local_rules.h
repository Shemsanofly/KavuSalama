// Local humidity / temperature warning used while the cloud cannot be reached.
// Plain C++ (no Arduino) so it can be unit-tested on a computer: see test/local_rules_test.cpp.
#pragma once
#include <cmath>
#include <cstdint>

struct LocalLimits {
  float rhPct;        // humidity threshold (%)
  float rhHours;      // continuous hours above the threshold before warning
  float tMaxC;        // NAN = no temperature limit
  uint16_t gapMin;    // a gap between readings longer than this restarts the count
};

struct LocalState {
  uint32_t rhHighSinceMs = 0;  // 0 = humidity not above the threshold
  uint32_t lastRhSampleMs = 0;
  bool humidity = false;
  bool temperature = false;
  bool sensor = false;

  bool any() const { return humidity || temperature || sensor; }

  /** Add one sample (times from uptime, wrap-safe). Returns true when a warning just started. */
  bool update(const LocalLimits& lim, float tempC, float rhPct, uint32_t nowMs) {
    const bool was = humidity || temperature;
    sensor = std::isnan(tempC) || std::isnan(rhPct);
    if (!std::isnan(rhPct)) {
      if (lastRhSampleMs && nowMs - lastRhSampleMs > lim.gapMin * 60000UL) rhHighSinceMs = 0;
      lastRhSampleMs = nowMs ? nowMs : 1;
      if (rhPct > lim.rhPct) {
        if (!rhHighSinceMs) rhHighSinceMs = nowMs ? nowMs : 1;
      } else {
        rhHighSinceMs = 0;
      }
    }
    humidity = rhHighSinceMs && (nowMs - rhHighSinceMs) >= (uint32_t)(lim.rhHours * 3600000.0f);
    temperature = !std::isnan(lim.tMaxC) && !std::isnan(tempC) && tempC > lim.tMaxC;
    return !was && (humidity || temperature);
  }
};
