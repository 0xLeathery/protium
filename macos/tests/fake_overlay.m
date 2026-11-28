/*
 * A stand-in for Valve's overlay library for Mac Steam (gameoverlayrenderer.dylib), for the checks
 * of how Wine's Mac driver loads that library (wine/dlls/winemac.drv/cocoa_main.m): item 28 of
 * macos/tests/check-wave5.sh. With it no Steam is needed, and what the driver did with the
 * library can be read from a file.
 *
 * It has what the driver looks for in the real one: the export IsOverlayEnabled, and an
 * __interpose section that replaces CGAssociateMouseAndMouseCursorPosition,
 * CGWarpMouseCursorPosition and CFRunLoopRunInMode. Each replacement writes a line and calls the
 * function it replaces. The lines go to the file FAKE_OVERLAY_LOG names, appended, one write each:
 *
 *   loaded pid=123 main=1 app=0
 *       as the library is loaded: on the main thread? is there an application object yet?
 *   run_in_mode pid=123 main=1 mode=WineSteamOverlayStart
 *   associate pid=123 connected=0
 *   warp pid=123 x=100 y=200
 *
 * Built natively:
 *   clang -dynamiclib -O1 -Wall -fno-objc-arc -o gameoverlayrenderer.dylib fake_overlay.m -framework AppKit
 *
 * Copyright (C) 2026 Ethan Hurst. GPL-3.0-or-later, see LICENSE.protium.
 */
#import <AppKit/AppKit.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

static void say( const char *fmt, ... )
{
    const char *path = getenv( "FAKE_OVERLAY_LOG" );
    char line[512];
    va_list args;
    int len, fd;

    if (!path) return;
    va_start( args, fmt );
    len = vsnprintf( line, sizeof(line) - 1, fmt, args );
    va_end( args );
    if (len < 0) return;
    if (len > (int)sizeof(line) - 2) len = sizeof(line) - 2;
    line[len++] = '\n';
    if ((fd = open( path, O_WRONLY | O_CREAT | O_APPEND, 0644 )) == -1) return;
    write( fd, line, len );
    close( fd );
}

/* the real library's exports */
bool IsOverlayEnabled(void) { return false; }
bool BOverlayNeedsPresent(void) { return false; }
void SetNotificationPosition( int position ) {}
void ValveHookScreenshots( bool hook ) {}

static CGError fake_associate( boolean_t connected )
{
    say( "associate pid=%d connected=%d", (int)getpid(), (int)connected );
    return CGAssociateMouseAndMouseCursorPosition( connected );
}

static CGError fake_warp( CGPoint point )
{
    say( "warp pid=%d x=%.0f y=%.0f", (int)getpid(), point.x, point.y );
    return CGWarpMouseCursorPosition( point );
}

static SInt32 fake_run_in_mode( CFStringRef mode, CFTimeInterval seconds, Boolean return_after_source_handled )
{
    char name[128] = "?";

    if (mode) CFStringGetCString( mode, name, sizeof(name), kCFStringEncodingUTF8 );
    say( "run_in_mode pid=%d main=%d mode=%s", (int)getpid(), pthread_main_np(), name );
    return CFRunLoopRunInMode( mode, seconds, return_after_source_handled );
}

/* what dyld would do for an injected library: every call of the second goes to the first */
#define REPLACES( replacement, replacee ) \
    __attribute__((used)) static const struct { const void *with, *what; } replaces_##replacee \
    __attribute__((section("__DATA,__interpose"))) = { (const void *)replacement, (const void *)replacee }
REPLACES( fake_associate, CGAssociateMouseAndMouseCursorPosition );
REPLACES( fake_warp, CGWarpMouseCursorPosition );
REPLACES( fake_run_in_mode, CFRunLoopRunInMode );

__attribute__((constructor)) static void loaded(void)
{
    say( "loaded pid=%d main=%d app=%d", (int)getpid(), pthread_main_np(), NSApp != nil );
}
