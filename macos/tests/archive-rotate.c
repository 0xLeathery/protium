// SPDX-License-Identifier: MIT
// Block the mock writer while the next pipeline uses the other compiler.
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <sys/stat.h>
#include <unistd.h>

typedef void mtl_pipeline_serializer;
typedef void mtl_archive;
typedef void mtl_compiler;
typedef pthread_mutex_t simple_mtx_t;
#define simple_mtx_lock pthread_mutex_lock
#define simple_mtx_unlock pthread_mutex_unlock
#define MIN2(a,b) ((a) < (b) ? (a) : (b))
static int64_t os_time_get_nano(void) { return 100; }
static bool mtl_pipeline_serializer_write(void *, const char *);
static bool refuse;
static int spawn(pthread_t *thread, const pthread_attr_t *attr,
                 void *(*fn)(void *), void *arg)
{
   return refuse ? EAGAIN : pthread_create(thread, attr, fn, arg);
}
#define pthread_create spawn
#include "archive.inc"

static int primary, spare;
static struct kk_metal_archive a = {
   .capture = PTHREAD_RWLOCK_INITIALIZER, .lock = PTHREAD_MUTEX_INITIALIZER,
   .serializer = &primary, .alternate = &spare, .alternate_compiler = &spare,
   .path = "rotated", .interval_ns = 50,
};
static pthread_mutex_t mutex = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t event = PTHREAD_COND_INITIALIZER;
static unsigned writes;
static bool proceed;

static bool
mtl_pipeline_serializer_write(void *serializer, const char *path)
{
   pthread_mutex_lock(&mutex);
   assert(serializer == (writes % 2 ? &spare : &primary));
   writes++;
   pthread_cond_signal(&event);
   while (!proceed)
      pthread_cond_wait(&event, &mutex);
   pthread_mutex_unlock(&mutex);
   FILE *file = fopen(path, "w");
   assert(file && !fclose(file));
   return writes != 2;
}

static void submit(void *expected)
{
   kk_metal_archive_begin(&a);
   assert(kk_metal_archive_compiler(&a, &primary) == expected);
   simple_mtx_lock(&a.lock);
   a.due_ns = 100;
   simple_mtx_unlock(&a.lock);
   kk_metal_archive_note_pipeline(&a, 1);
}

int main(void)
{
   alarm(10);
   assert(kk_metal_archive_compiler(NULL, &primary) == &primary);
   submit(&primary);
   pthread_mutex_lock(&mutex);
   while (!writes)
      pthread_cond_wait(&event, &mutex);
   submit(&spare);
   assert(writes == 1 && a.unwritten == 1);
   proceed = true;
   pthread_cond_signal(&event);
   pthread_mutex_unlock(&mutex);
   kk_archive_join(&a);
   assert(!access("rotated-0.mtl4a", F_OK));
   submit(&spare);
   kk_archive_join(&a);
   assert(a.batch_pipelines == 2 && !a.writing);
   assert(access("rotated-1.mtl4a.tmp", F_OK) && access("rotated-1.mtl4a", F_OK));
   refuse = true;
   submit(&primary);
   assert(!a.joinable && !a.writing && writes == 3);
   assert(!access("rotated-2.mtl4a", F_OK));
   kk_metal_archive_begin(&a);
   kk_metal_archive_note_pipeline(&a, 1);
   kk_metal_archive_write(&a, true);
   assert(!a.unwritten && !a.writing && writes == 4);
   assert(!pthread_rwlock_destroy(&a.capture));
   puts("PASS rotation during blocked write, bounded backlog, failure, inline fallback and final drain");
}
