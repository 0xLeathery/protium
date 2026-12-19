// SPDX-License-Identifier: MIT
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
#include "archive.inc"

static struct kk_metal_archive archive = {
   .capture = PTHREAD_RWLOCK_INITIALIZER, .lock = PTHREAD_MUTEX_INITIALIZER,
   .path = "batch", .interval_ns = 50,
};
static unsigned writes, recorded;
static bool fail;

static bool
mtl_pipeline_serializer_write(void *unused, const char *path)
{
   // A writer must exclude all readers until the serializer returns.
   assert(pthread_rwlock_tryrdlock(&archive.capture) != 0);
   assert(recorded == 2);
   recorded = 0;
   writes++;
   FILE *file = fopen(path, "w");
   assert(file && fclose(file) == 0);
   return !fail;
}

static void *
second_pipeline(void *unused)
{
   assert(pthread_rwlock_trywrlock(&archive.capture) == EBUSY);
   kk_metal_archive_begin(&archive);
   recorded++;
   kk_metal_archive_note_pipeline(&archive, 1);
   return NULL;
}

static void
pair(void)
{
   // The second pipeline completes while the first still owns a read lock.
   kk_metal_archive_begin(&archive);
   pthread_t thread;
   assert(!pthread_create(&thread, NULL, second_pipeline, NULL));
   assert(!pthread_join(thread, NULL));
   assert(recorded == 1 && archive.unwritten == 1);
   recorded++;
   archive.due_ns = 100;
   kk_metal_archive_note_pipeline(&archive, 1);
   assert(!recorded && !archive.unwritten && !archive.writing);
}

int main(void)
{
   alarm(10);
   kk_metal_archive_begin(NULL);
   kk_metal_archive_note_pipeline(NULL, 1);
   kk_metal_archive_end(NULL);
   kk_metal_archive_begin(&archive);
   kk_metal_archive_end(&archive); // Refused pipeline.
   kk_metal_archive_write(&archive, true);
   assert(!writes);
   pair();
   fail = true;
   pair();
   assert(access("batch-1.mtl4a.tmp", F_OK) && access("batch-1.mtl4a", F_OK));
   assert(!access("batch-0.mtl4a", F_OK));
   fail = false;
   pair();
   assert(writes == 3 && !access("batch-2.mtl4a", F_OK));
   assert(!pthread_rwlock_destroy(&archive.capture));
   puts("PASS concurrent pipelines, exclusive flush, failure cleanup and recovery");
}
