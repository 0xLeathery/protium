/*
 * How long a request to the wineserver takes while the processor is busy with threads of a
 * higher priority than a thread has by default. The server answers every thread of every
 * program; left at the default priority itself, it is the last to get a core, and whoever asked
 * waits (macos/tests/check-wave5.sh, item 29). The Last of Us Part II building its shaders was
 * the case: a half minute's 61037 requests took its threads 27 s for 0.8 s of the server's work.
 *
 *   server_latency_test.exe [hogs=24] [calls=20000] [priority=1]
 *
 * `hogs` threads count as fast as they can, at THREAD_PRIORITY_ABOVE_NORMAL (priority=1; 2 is
 * THREAD_PRIORITY_HIGHEST, 0 the default). The main thread, at THREAD_PRIORITY_TIME_CRITICAL so
 * that it is not kept from a core itself, sets a waitable timer `calls` times, which is one
 * request to the server each (the request a game makes most), and times every one. One line:
 *
 *   server latency: 20000 requests with 24 busy threads above them: median 21 us, 95% 48 us,
 *   99% 130 us, worst 2.4 ms, 0.6 s in all
 *
 * Exit status 0. Whoever runs it holds two runs against each other: the server at its raised
 * priority and, with WINESERVER_PRIORITY=0 as the server starts, at the default.
 *
 * Built for x86_64 with the mingw compiler.
 *
 * Copyright (C) 2026 Ethan Hurst. GPL-3.0-or-later, see LICENSE.protium.
 */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static volatile LONG stop;

static DWORD WINAPI hog( void *arg )
{
    volatile unsigned long long count = 0;

    SetThreadPriority( GetCurrentThread(), (int)(INT_PTR)arg );
    while (!stop) count++;
    return 0;
}

static int by_value( const void *a, const void *b )
{
    double x = *(const double *)a, y = *(const double *)b;
    return x < y ? -1 : x > y;
}

int main( int argc, char **argv )
{
    int hogs = 24, calls = 20000, priority = 1, i;
    LARGE_INTEGER frequency, before, after, due;
    double *took, total = 0;
    HANDLE timer, *threads;

    for (i = 1; i < argc; i++)
    {
        if (!strncmp( argv[i], "hogs=", 5 )) hogs = atoi( argv[i] + 5 );
        else if (!strncmp( argv[i], "calls=", 6 )) calls = atoi( argv[i] + 6 );
        else if (!strncmp( argv[i], "priority=", 9 )) priority = atoi( argv[i] + 9 );
    }
    if (hogs < 0 || hogs > 256 || calls < 1 || calls > 10000000)
    {
        printf( "usage: server_latency_test.exe [hogs=24] [calls=20000] [priority=1]\n" );
        return 2;
    }
    took = malloc( calls * sizeof(*took) );
    threads = malloc( (hogs + 1) * sizeof(*threads) );
    timer = CreateWaitableTimerA( NULL, TRUE, NULL );
    if (!took || !threads || !timer)
    {
        printf( "server latency: no memory or no timer, error %lu\n", GetLastError() );
        return 2;
    }
    QueryPerformanceFrequency( &frequency );
    SetThreadPriority( GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL );
    for (i = 0; i < hogs; i++)
        threads[i] = CreateThread( NULL, 0, hog, (void *)(INT_PTR)(priority == 2 ? THREAD_PRIORITY_HIGHEST : priority == 1 ?
                                                                  THREAD_PRIORITY_ABOVE_NORMAL : THREAD_PRIORITY_NORMAL), 0, NULL );
    Sleep( 500 );    /* until they all run */

    due.QuadPart = -36000000000LL;    /* an hour from now: it never fires */
    for (i = 0; i < calls; i++)
    {
        QueryPerformanceCounter( &before );
        SetWaitableTimer( timer, &due, 0, NULL, NULL, FALSE );
        QueryPerformanceCounter( &after );
        took[i] = (after.QuadPart - before.QuadPart) * 1e6 / frequency.QuadPart;
        total += took[i];
    }
    stop = 1;
    WaitForMultipleObjects( hogs > 64 ? 64 : hogs, threads, TRUE, 5000 );

    qsort( took, calls, sizeof(*took), by_value );
    printf( "server latency: %d requests with %d busy threads above them: median %.0f us, 95%% %.0f us, 99%% %.0f us, worst %.1f ms, %.1f s in all\n",
            calls, hogs, took[calls / 2], took[calls * 95 / 100], took[calls * 99 / 100], took[calls - 1] / 1000, total / 1e6 );
    fflush( stdout );
    return 0;
}
