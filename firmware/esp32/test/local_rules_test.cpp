// Host test for src/local_rules.h:
//   g++ -std=c++17 -Isrc test/local_rules_test.cpp -o /tmp/lr && /tmp/lr
#include <cassert>
#include <cmath>
#include <cstdio>

#include "local_rules.h"

static const uint32_t MIN = 60000UL;

int main() {
  LocalLimits lim{70.0f, 12.0f, NAN, 90};
  LocalState s;
  uint32_t t = 1000;
  // 5-minute samples at 80 % RH: warning exactly after 12 hours, and "started" reported once.
  int started = 0;
  for (int i = 0; i <= 12 * 12; i++, t += 5 * MIN) started += s.update(lim, 25, 80, t);
  assert(s.humidity && started == 1);
  // Humidity drops: warning clears.
  s.update(lim, 25, 60, t);
  assert(!s.humidity);

  // A gap longer than 90 minutes restarts the count (same as the server rule).
  LocalState g;
  t = 1000;
  for (int i = 0; i < 12 * 6; i++, t += 5 * MIN) g.update(lim, 25, 80, t);  // 6 h
  t += 120 * MIN;                                                         // 2 h without data
  for (int i = 0; i < 12 * 7; i++, t += 5 * MIN) g.update(lim, 25, 80, t);  // 7 h more
  assert(!g.humidity);

  // Exactly at the threshold is not "above".
  LocalState e;
  t = 1000;
  for (int i = 0; i <= 12 * 13; i++, t += 5 * MIN) e.update(lim, 25, 70, t);
  assert(!e.humidity);

  // Uptime counter wrap-around (49.7 days) keeps durations right.
  LocalState w;
  t = 0xFFFFFFFFUL - 30 * MIN;
  for (int i = 0; i <= 12 * 12; i++, t += 5 * MIN) w.update(lim, 25, 85, t);
  assert(w.humidity);

  // Temperature limit (optional) and sensor failure.
  LocalLimits withTemp{70.0f, 12.0f, 35.0f, 90};
  LocalState tt;
  assert(tt.update(withTemp, 36.5f, 50, 1000) && tt.temperature);
  assert(!tt.update(withTemp, NAN, NAN, 2000) && tt.sensor);
  LocalState none;
  none.update(lim, 50.0f, 50, 1000);
  assert(!none.temperature);  // no limit configured

  std::puts("local_rules: all checks passed");
  return 0;
}
