// SPDX-License-Identifier: MIT
#include <assert.h>
#include <limits.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "kk_capture_policy.h"

typedef void mtl_pipeline_serializer;
typedef void mtl_archive;
typedef void mtl_compiler;
typedef void mtl_device;
typedef pthread_mutex_t simple_mtx_t;
#define simple_mtx_lock pthread_mutex_lock
#define simple_mtx_unlock pthread_mutex_unlock
#define MIN2(a,b) ((a) < (b) ? (a) : (b))
static int64_t now = 1;
static int64_t os_time_get_nano(void) { return now; }
static bool low, fail, block;
static int primary, serializer, compiler, releases, writes;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t event = PTHREAD_COND_INITIALIZER;
struct kk_metal_archive;
static void kk_metal_archive_set_lookups(struct kk_metal_archive *a, void *c)
{
   assert(a && c == &compiler);
}
static void *mtl_new_pipeline_serializer(void *dev) { return &serializer; }
static void *mtl_new_compiler(void *dev, void *s)
{
   assert(s == &serializer);
   return fail ? NULL : &compiler;
}
static void mtl_release(void *handle)
{
   assert(handle == &serializer || handle == &compiler);
   releases++;
}
static bool mtl_pipeline_serializer_write(void *handle, const char *path)
{
   assert(handle == &serializer);
   pthread_mutex_lock(&lock);
   writes++;
   pthread_cond_signal(&event);
   while (block)
      pthread_cond_wait(&event, &lock);
   pthread_mutex_unlock(&lock);
   FILE *file = fopen(path, "w");
   assert(file && !fclose(file));
   return true;
}
int kk_capture_thermal(void) { return 0; }
static bool permit(struct kk_capture_policy *p) { return !low && !p->paused; }
static bool last_minute_low;
static bool sample_fixture(struct kk_capture_sample *s)
{
   *s = (struct kk_capture_sample){1, 80, last_minute_low ? 1 : 60, 0};
   return true;
}
#define kk_capture_read sample_fixture
#define kk_capture_allowed permit
#include "archive.inc"

static struct kk_adaptive policy;
static struct kk_metal_archive a = {
   .capture = PTHREAD_RWLOCK_INITIALIZER, .lock = PTHREAD_MUTEX_INITIALIZER,
   .path = "adaptive", .interval_ns = 500, .policy = &policy,
   .refresh = kk_capture_refresh,
};

static void submit(bool capture)
{
   now += 1000000000;
   kk_metal_archive_begin(&a);
   assert(kk_metal_archive_compiler(&a, &primary) == (capture ? &compiler : &primary));
   kk_metal_archive_note_pipeline(&a, 1);
}

int main(void)
{
   alarm(10);
   for (int i = 0; i < 50; i++) {
      low = false;
      submit(true);
      assert(a.unwritten == 1);
      low = true;
      submit(false);
      assert(!a.unwritten && !a.alternate && !a.alternate_compiler && !writes);
   }
   assert(releases == 100);
   low = false;
   fail = true;
   submit(false);
   assert(policy.state.paused && releases == 101 && !a.alternate);
   policy.state.paused = fail = false;
   submit(true);
   block = true;
   submit(true);
   pthread_mutex_lock(&lock);
   while (!writes)
      pthread_cond_wait(&event, &lock);
   low = true;
   submit(false);
   assert(a.writing && a.alternate && !a.use_alternate && releases == 101);
   block = false;
   pthread_cond_signal(&event);
   pthread_mutex_unlock(&lock);
   kk_archive_join(&a);
   submit(false);
   assert(releases == 103 && !a.alternate && !a.unwritten);
   assert(!access("adaptive-0.mtl4a", F_OK));
   low = false;
   submit(true);
   low = true;
   kk_metal_archive_write(&a, true);
   assert(writes == 1 && !a.alternate && !a.unwritten && releases == 105);
   assert(access("adaptive-1.mtl4a", F_OK));
   low = false;
   submit(true);
   last_minute_low = true;
   submit(true);
   assert(policy.state.paused && !a.alternate && writes == 1 && releases == 107);
   assert(!pthread_rwlock_destroy(&a.capture));
   puts("PASS 50 adaptive cycles, allocation failure, active write, discard and shutdown");
}
