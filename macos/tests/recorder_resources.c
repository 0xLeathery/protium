/* External resource sampling for the matched control protocol in MATRIX.md. */
#include <errno.h>
#include <limits.h>
#include <libproc.h>
#include <mach/mach_time.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

#define PERIOD_NS 250000000ULL

struct target {
    pid_t pid;
    uint64_t started, user, system;
};

static int positive(const char *arg)
{
    if (!*arg || strspn(arg, "0123456789") != strlen(arg)) return 0;
    errno = 0;
    long n = strtol(arg, NULL, 10);
    return !errno && n > 0 && n <= INT_MAX ? (int)n : 0;
}

static int incomplete(void)
{
    fputs("Resource window incomplete. Check process identity, access and sampling delays.\n", stderr);
    return 1;
}

int main(int argc, char **argv)
{
    int seconds = argc > 1 ? positive(argv[1]) : 0;
    if (!seconds || seconds > 3600 || argc < 3) {
        fputs("Usage: recorder-resources SECONDS(1-3600) PID [PID ...]\n", stderr);
        return 2;
    }

    struct target *targets = calloc(argc - 2, sizeof(*targets));
    if (!targets) return incomplete();
    for (int i = 0; i < argc - 2; i++) {
        pid_t pid = positive(argv[i + 2]);
        if (!pid || pid == getpid()) return incomplete();
        for (int j = 0; j < i; j++)
            if (targets[j].pid == pid) return incomplete();
        targets[i].pid = pid;
    }

    mach_timebase_info_data_t base;
    if (mach_timebase_info(&base) != KERN_SUCCESS || !base.denom) return incomplete();
    double cpu_ticks = 0;
    uint64_t peak = 0, max_delay = 0;
    unsigned intervals = seconds * (1000000000ULL / PERIOD_NS);
    uint64_t start = clock_gettime_nsec_np(CLOCK_MONOTONIC);
    for (unsigned step = 0; step <= intervals; step++) {
        uint64_t due = start + step * PERIOD_NS;
        uint64_t now;
        while ((now = clock_gettime_nsec_np(CLOCK_MONOTONIC)) < due) {
            struct timespec wait = {0, (long)(due - now)};
            if (nanosleep(&wait, NULL) && errno != EINTR) return incomplete();
        }

        uint64_t resident = 0;
        for (int i = 0; i < argc - 2; i++) {
            struct target *t = &targets[i];
            struct rusage_info_v0 r = {0};
            if (proc_pid_rusage(t->pid, RUSAGE_INFO_V0, (rusage_info_t *)&r) ||
                !r.ri_proc_start_abstime || r.ri_proc_exit_abstime || !r.ri_resident_size ||
                (step && t->started != r.ri_proc_start_abstime) ||
                r.ri_user_time < t->user || r.ri_system_time < t->system)
                return incomplete();
            if (step) {
                cpu_ticks += r.ri_user_time - t->user;
                cpu_ticks += r.ri_system_time - t->system;
            }
            t->started = r.ri_proc_start_abstime;
            t->user = r.ri_user_time;
            t->system = r.ri_system_time;
            resident += r.ri_resident_size;
        }
        if (resident > peak) peak = resident;
        uint64_t delay = clock_gettime_nsec_np(CLOCK_MONOTONIC) - due;
        if (delay >= PERIOD_NS) return incomplete();
        if (delay > max_delay) max_delay = delay;
    }
    free(targets);
    printf("{\"start_monotonic_ns\":%llu,\"seconds\":%d,\"samples\":%u,\"max_delay_ms\":%.3f,"
           "\"cpu_seconds\":%.9f,\"peak_memory_mb\":%.6f}\n",
           (unsigned long long)start, seconds, intervals + 1, max_delay / 1e6,
           cpu_ticks * base.numer / base.denom / 1e9, peak / 1e6);
    return 0;
}
