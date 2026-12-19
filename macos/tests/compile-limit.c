// SPDX-License-Identifier: GPL-3.0-or-later
// Force all callers to contend before releasing any of the first wave.
#include "kk_compile_gate.h"
#include <assert.h>
#include <stdatomic.h>
#include <unistd.h>

enum { callers = 16, rounds = 16 };
static atomic_uint active, peak;
static dispatch_semaphore_t release;

static void *
compile(void *arg)
{
   for (int round = 0; round < rounds; round++) {
      kk_gate_enter((uintptr_t)arg % 2);
      unsigned n = atomic_fetch_add(&active, 1) + 1;
      unsigned previous = atomic_load(&peak);
      while (n > previous && !atomic_compare_exchange_weak(&peak, &previous, n))
         ;
      if (round == 0)
         dispatch_semaphore_wait(release, DISPATCH_TIME_FOREVER);
      atomic_fetch_sub(&active, 1);
      // Every first job simulates failure. Its permit must still be reusable.
      kk_gate_leave(round != 0);
   }
   return NULL;
}

int
main(int argc, char **argv)
{
   assert(argc == 2);
   alarm(20);
   int setting = atoi(argv[1]);
   unsigned expected = setting > 0 ? setting : callers;
   release = dispatch_semaphore_create(0);
   pthread_t threads[callers];
   for (uintptr_t i = 0; i < callers; i++)
      assert(!pthread_create(&threads[i], NULL, compile, (void *)i));
   do {
      usleep(1000);
      pthread_mutex_lock(&kk_gate.mutex);
      unsigned pending = kk_gate.counts.pending;
      pthread_mutex_unlock(&kk_gate.mutex);
      if (active == expected && pending == callers - expected)
         break;
   } while (true);
   usleep(3000);
   for (unsigned i = 0; i < callers; i++)
      dispatch_semaphore_signal(release);
   for (unsigned i = 0; i < callers; i++)
      assert(!pthread_join(threads[i], NULL));
   assert(active == 0 && peak == expected);
   assert(kk_gate_enabled() == (setting >= 0));
   struct kk_gate_counts c = kk_gate.counts;
   if (setting >= 0) {
      assert(c.started == callers * rounds && c.done == c.started);
      assert(!c.active && !c.pending && c.failures == callers);
      assert(c.peak == expected && c.max_pending >= callers - expected);
      assert(c.waits >= callers - expected && c.wait_ns >= c.longest_ns);
      assert(setting ? c.longest_ns > 0 : c.wait_ns == 0);
   } else {
      assert(!c.started && !c.done);
   }
   kk_gate_report();
   dispatch_release(release);
}
