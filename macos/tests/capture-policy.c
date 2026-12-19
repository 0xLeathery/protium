// SPDX-License-Identifier: MIT
#include "kk_capture_policy.h"
#include <assert.h>
static int reads;
static bool valid = true;
static struct kk_capture_sample healthy = {1, 85, 50, 0};
static struct kk_capture_sample value;
static bool read_test(struct kk_capture_sample *out) {
   reads++;
   *out = value;
   return valid;
}

int main(void) {
   struct kk_capture_policy p = {0};
   uint64_t t = 50000, sleep = 0;
#define STEP() kk_capture_step(&p, t, t + sleep, read_test)
#define NEXT() (t += KK_CAPTURE_POLL_MS, STEP())
   value = healthy;
   assert(STEP());
   for (int i = 0; i < 5000; i++) assert(STEP());
   assert(reads == 1);
   value.level = KK_CAPTURE_LEVEL_LOW;
   assert(!NEXT() && p.paused);
   value = healthy;
   assert(!NEXT() && p.recovery_ms == t);
   value.level = KK_CAPTURE_LEVEL_HIGH - 1;
   assert(!NEXT() && !p.recovery_ms);
   value.level = KK_CAPTURE_LEVEL_HIGH;
   value.headroom_pct = KK_CAPTURE_HEADROOM_HIGH;
   assert(!NEXT() && p.recovery_ms == t);
   const uint64_t recovery_start = t;
   while (t + KK_CAPTURE_POLL_MS < recovery_start + KK_CAPTURE_RECOVERY_MS)
      assert(!NEXT());
   assert(NEXT() && !p.paused && !p.recovery_ms);
   value.headroom_pct = KK_CAPTURE_HEADROOM_LOW + 1;
   value.thermal = 1;
   assert(NEXT());
   value.headroom_pct = KK_CAPTURE_HEADROOM_LOW;
   assert(!NEXT());
   value = healthy;
   assert(!NEXT() && p.recovery_ms == t);
   t += KK_CAPTURE_RECOVERY_MS + KK_CAPTURE_MAX_GAP_MS;
   assert(!STEP() && p.recovery_ms == t);
   valid = false;
   assert(!NEXT() && !p.recovery_ms);
   valid = true;
   assert(!NEXT() && p.recovery_ms == t);
   sleep += 180000;
   assert(!STEP() && !p.recovery_ms && p.paused);
   t -= 100;
   assert(!STEP() && !p.recovery_ms);
   p = (struct kk_capture_policy){0};
   assert(STEP());
   kk_capture_pause(&p);
   assert(!STEP() && !p.recovery_ms);
   assert(!NEXT() && p.recovery_ms);
   kk_capture_pause(&p);
   assert(!p.recovery_ms);
   for (int pressure = 0; pressure <= 4; pressure++) {
      value = healthy;
      value.pressure = pressure;
      p = (struct kk_capture_policy){0};
      assert(STEP() == (pressure == 1));
   }
   value = healthy;
   p = (struct kk_capture_policy){0};
   assert(STEP());
   sleep += 30000;
   assert(!STEP() && p.paused);
   value.thermal = 1;
   assert(!NEXT() && !p.recovery_ms);
   value.thermal = 2;
   p = (struct kk_capture_policy){0};
   assert(!STEP() && p.paused);
   return 0;
}
