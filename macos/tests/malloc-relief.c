// SPDX-License-Identifier: GPL-3.0-or-later
#include <assert.h>
#include <malloc/malloc.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static bool native;
static unsigned calls;
static uint64_t now = 1;
static size_t reported;

static uint64_t trial_clock(clockid_t id)
{
    assert(id == CLOCK_UPTIME_RAW);
    return native ? clock_gettime_nsec_np(id) : now;
}

static size_t trial_relief(malloc_zone_t *zone, size_t goal);

#define clock_gettime_nsec_np trial_clock
#define malloc_zone_pressure_relief trial_relief
#include "kk_malloc_relief.h"
#undef malloc_zone_pressure_relief
#undef clock_gettime_nsec_np

static void complete(unsigned n)
{
    while (n--)
        kk_relief_after_pipeline();
}

static void *concurrent(void *unused)
{
    (void)unused;
    complete(16);
    return NULL;
}

static size_t trial_relief(malloc_zone_t *zone, size_t goal)
{
    assert(zone && zone == malloc_default_zone());
    assert(goal == 16u * 1024u * 1024u);
    calls++;
    if (native) {
        reported = malloc_zone_pressure_relief(zone, goal);
        return reported;
    }
    if (calls == 1) {
        // Another caller must finish even while the allocator is busy.
        pthread_t worker;
        assert(!pthread_create(&worker, NULL, concurrent, NULL));
        assert(!pthread_join(worker, NULL));
        assert(calls == 1);
    }
    now += 2000;
    return calls == 1 ? 23456789 : calls == 2 ? 0 : 777;
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    alarm(10);
    if (!strcmp(argv[1], "off")) {
        complete(100);
        assert(!calls);
        return 0;
    }
    native = !strcmp(argv[1], "native");
    complete(15);
    assert(!calls);
    complete(1);
    assert(calls == 1);
    if (native) {
        printf("%zu\n", reported);
        return 0;
    }
    now += 4999999999ull;
    complete(1);
    assert(calls == 1);
    now++;
    complete(1);
    assert(calls == 2);
    now += 5000000000ull;
    complete(15);
    assert(calls == 2);
    complete(1);
    assert(calls == 3);
}
