/*
 * Checks, on this Mac's copy of Valve's overlay library for Mac Steam (gameoverlayrenderer.dylib),
 * what Protium's loading of it rests on. Steam injects that library into a native game as the
 * game starts. Protium's Wine loads it itself (wine/dlls/winemac.drv/cocoa_main.m), which is later
 * than an injection, so the library then lacks what only an injection gets: the C functions dyld
 * replaces for it. Valve can change the library with any Steam client update: run this again
 * after one.
 *
 *   overlay_probe [late] [noannounce] [game=<app id>] [steam=<app id>] [picture=<prefix>] [open]
 *                 [metal4=<way>] [format=<name>] [<library>]
 *
 *     late            make the application object before the library is loaded: the order that
 *                     must not happen, to show what it costs
 *     noannounce      leave out the call of the library's CFRunLoopRunInMode replacement
 *     game=<app id>   say which game this is, as Steam does for a game it starts (SteamGameId
 *                     and the like); without it the library is loaded with no game named
 *     steam=<app id>  the same, and look for ten seconds whether the running Steam starts its
 *                     overlay program (gameoverlayui) for this process
 *     picture=<prefix> with steam=: frames of 1280x720 on a grey ground, and what the library drew
 *                     over them saved as <prefix>-notice.png (four seconds after Steam's program
 *                     came), and with "open" also <prefix>-open.png and <prefix>-closed.png. The
 *                     overlay shows the account's own pages: the pictures are not for passing on
 *     open            with steam=: open the overlay as a player does, with Shift+Tab, here as key
 *                     events put into this program's own queue; say how many of three W key
 *                     presses reach the program before, while it is open, and after it is closed
 *                     again. The library shows the pointer while its overlay is open, which
 *                     would show it over a running game, so this is left out while one runs
 *     format=<name>   the pixel format of the layer the frames go to: bgra8 (the default),
 *                     bgra8srgb, rgb10a2 (what a Direct3D game's 10-bit swap chain gets from
 *                     DXMT; Call of Duty: WWII has one), bgr10a2 or rgba16f. The pictures show
 *                     whether the library draws rightly into it
 *     metal4=<way>    with steam= and open: while the overlay is open, 60 frames whose picture is
 *                     made the way our Vulkan driver makes one, with a Metal 4 queue, each in
 *                     another colour, and shown in one of these ways:
 *                       direct          the drawable's own present, as the driver does today
 *                                       (which the library does not hook)
 *                       buffer          a Metal 3 command buffer's presentDrawable: and commit,
 *                                       which the library hooks, committed after the Metal 4 work
 *                       event           the same, and the Metal 3 buffer first waits for an
 *                                       event that the Metal 4 queue signals after the work
 *                       buffer-inverted, event-inverted
 *                                       the same two with the Metal 3 buffer committed BEFORE
 *                                       the Metal 4 work: without the event the overlay should
 *                                       then be painted over, with it not
 *                     Every frame is read back and counted as: the overlay over this frame's
 *                     picture; the overlay over an older picture; or no overlay
 *     <library>       default: ~/Library/Application Support/Steam/Steam.AppBundle/Steam/
 *                     Contents/MacOS/gameoverlayrenderer.dylib
 *
 * It needs no Wine and no game, and it shows no window. One line per fact, as
 *   overlay probe: PASS NSApplication's init is hooked when the library loads
 * with FAIL for a fact that does not hold, and "note" for what is only reported. The library's own
 * log of the run follows (overlay probe: valve: ...). Exit status 1 when a fact failed; 0
 * otherwise, also when the library is not there (overlay probe: SKIP ...).
 *
 * Built natively:
 *   clang -O1 -Wall -fno-objc-arc -o overlay_probe overlay_probe.m \
 *       -framework AppKit -framework Metal -framework QuartzCore -framework ImageIO
 *
 * Copyright (C) 2026 Ethan Hurst. GPL-3.0-or-later, see LICENSE.protium.
 */
#import <AppKit/AppKit.h>
#import <Metal/Metal.h>
#import <QuartzCore/QuartzCore.h>
#import <ImageIO/ImageIO.h>
#import <objc/runtime.h>
#import <objc/message.h>
#include <dlfcn.h>
#include <math.h>
#include <mach-o/getsect.h>
#include <mach-o/loader.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

/* one entry of a library's __interpose section: dyld has every call of the second go to the first */
struct replaced { const void *replacement, *replacee; };

/* a method the library may hook, and the code it ran before the library was loaded. Valve puts
 * some hooks in its own code and some in small blocks outside any library, so "the code is no
 * longer what it was" is the only test that fits both. */
struct watched
{
    Class cls;
    SEL sel;
    int class_method;
    IMP before;
};
enum
{
    APP_INIT, APP_NEXT_EVENT, CURSOR_HIDE, CURSOR_UNHIDE, CURSOR_POP, CURSOR_SET, CURSOR_PUSH, EVENT_LOCATION, EVENT_BUTTONS,
    LAYER_NEXT, BUFFER_PRESENT, BUFFER_PRESENT_AFTER, BUFFER_PRESENT_AT, BUFFER_COMMIT, BUFFER_SCHEDULED,
    DRAWABLE_PRESENT, DRAWABLE_PRESENT_AFTER, QUEUE4_COMMIT, WATCHED
};
static struct watched watched[WATCHED];
static const char *watched_name[WATCHED] =
{
    "NSApplication's init", "NSApplication's fetch of the next event", "NSCursor's hide", "NSCursor's unhide", "NSCursor's pop",
    "a cursor's set", "a cursor's push", "NSEvent's mouseLocation", "NSEvent's pressedMouseButtons",
    "a layer's nextDrawable", "a command buffer's presentDrawable:", "a command buffer's presentDrawable:afterMinimumDuration:",
    "a command buffer's presentDrawable:atTime:", "a command buffer's commit", "a command buffer's addScheduledHandler:",
    "a drawable's present", "a drawable's presentAfterMinimumDuration:", "a Metal 4 queue's commit:count:options:"
};

static int failures;

static void say( int ok, const char *fmt, ... )
{
    va_list args;

    if (!ok) failures++;
    printf( "overlay probe: %s ", ok ? "PASS" : "FAIL" );
    va_start( args, fmt );
    vprintf( fmt, args );
    va_end( args );
    printf( "\n" );
    fflush( stdout );
}

static void note( const char *fmt, ... )
{
    va_list args;

    printf( "overlay probe: note " );
    va_start( args, fmt );
    vprintf( fmt, args );
    va_end( args );
    printf( "\n" );
    fflush( stdout );
}

static double now_ms(void)
{
    return clock_gettime_nsec_np( CLOCK_UPTIME_RAW ) / 1e6;
}

static IMP code_of( const struct watched *w )
{
    Method method = !w->cls ? NULL : w->class_method ? class_getClassMethod( w->cls, w->sel ) : class_getInstanceMethod( w->cls, w->sel );
    return method ? method_getImplementation( method ) : NULL;
}

static void watch( int which, Class cls, const char *selector, int class_method )
{
    watched[which].cls = cls;
    watched[which].sel = sel_registerName( selector );
    watched[which].class_method = class_method;
    watched[which].before = code_of( &watched[which] );
}

/* does the method run other code than before the library was loaded? */
static int hooked( int which )
{
    return watched[which].before && code_of( &watched[which] ) != watched[which].before;
}

static int hooked_from( int first, int last )
{
    int i, count = 0;
    for (i = first; i <= last; i++) count += hooked( i );
    return count;
}

/* whether gameoverlayui runs for this process, as "pgrep -fl" shows it */
static int overlay_ui_for( pid_t pid )
{
    char line[1024], want[64];
    FILE *list = popen( "/usr/bin/pgrep -fl gameoverlayui", "r" );
    int found = 0;

    if (!list) return 0;
    snprintf( want, sizeof(want), "-pid %d ", (int)pid );
    while (fgets( line, sizeof(line), list )) if (strstr( line, want )) found = 1;
    pclose( list );
    return found;
}

/* a frame as a Direct3D layer on Metal shows one: a pass into the drawable, the present on the
 * command buffer, the commit */
static int frame_shown( id<MTLCommandQueue> queue, CAMetalLayer *layer, int paced, id<CAMetalDrawable> *shown )
{
    id<CAMetalDrawable> drawable = [layer nextDrawable];
    MTLRenderPassDescriptor *pass;
    id<MTLCommandBuffer> buffer;

    if (shown) *shown = drawable;
    if (!drawable) return 0;
    pass = [MTLRenderPassDescriptor renderPassDescriptor];
    pass.colorAttachments[0].texture = drawable.texture;
    pass.colorAttachments[0].loadAction = MTLLoadActionClear;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    pass.colorAttachments[0].clearColor = MTLClearColorMake( 0.25, 0.25, 0.25, 1 );
    buffer = [queue commandBuffer];
    [[buffer renderCommandEncoderWithDescriptor:pass] endEncoding];
    if (paced) [buffer presentDrawable:drawable afterMinimumDuration:1.0 / 120];
    else [buffer presentDrawable:drawable];
    [buffer commit];
    [buffer waitUntilCompleted];
    if (buffer.status != MTLCommandBufferStatusCompleted)
    {
        note( "a frame's command buffer ended with status %d (%s)", (int)buffer.status,
              buffer.error ? [[buffer.error localizedDescription] UTF8String] : "no error text" );
        return 0;
    }
    return 1;
}

static int frame( id<MTLCommandQueue> queue, CAMetalLayer *layer, int paced )
{
    return frame_shown( queue, layer, paced, NULL );
}

static float half_to_float( uint16_t half )
{
    int exponent = (half >> 10) & 0x1f, mantissa = half & 0x3ff;
    float value;

    if (!exponent) value = ldexpf( mantissa, -24 );
    else if (exponent == 31) value = mantissa ? 0 : 65504;
    else value = ldexpf( mantissa | 0x400, exponent - 25 );
    return (half & 0x8000) ? -value : value;
}

static uint8_t to_byte( float value )
{
    return value <= 0 ? 0 : value >= 1 ? 255 : (uint8_t)(value * 255 + 0.5f);
}

/* what is in a texture now, as a PNG file: its red, green and blue brought to 8 bits each */
static int save_picture( id<MTLDevice> device, id<MTLCommandQueue> queue, id<MTLTexture> texture, const char *path )
{
    MTLPixelFormat format = texture.pixelFormat;
    NSUInteger width = texture.width, height = texture.height, size = format == MTLPixelFormatRGBA16Float ? 8 : 4;
    NSUInteger pitch = width * size, x, y;
    id<MTLBuffer> bytes = [[device newBufferWithLength:pitch * height options:MTLResourceStorageModeShared] autorelease];
    id<MTLCommandBuffer> buffer = [queue commandBuffer];
    id<MTLBlitCommandEncoder> blit = [buffer blitCommandEncoder];
    CGColorSpaceRef space;
    CGContextRef context;
    CGImageRef image;
    CGImageDestinationRef file;
    CFURLRef url;
    uint8_t *rgbx;
    int ok = 0;

    [blit copyFromTexture:texture sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake( 0, 0, 0 )
               sourceSize:MTLSizeMake( width, height, 1 ) toBuffer:bytes destinationOffset:0
               destinationBytesPerRow:pitch destinationBytesPerImage:pitch * height];
    [blit endEncoding];
    [buffer commit];
    [buffer waitUntilCompleted];
    if (buffer.status != MTLCommandBufferStatusCompleted) return 0;

    if (!(rgbx = malloc( width * height * 4 ))) return 0;
    for (y = 0; y < height; y++)
    {
        for (x = 0; x < width; x++)
        {
            const uint8_t *in = (const uint8_t *)[bytes contents] + y * pitch + x * size;
            uint8_t *out = rgbx + (y * width + x) * 4;
            uint32_t word;

            memcpy( &word, in, 4 );
            if (format == MTLPixelFormatRGBA16Float)
            {
                uint16_t half[3];
                memcpy( half, in, 6 );
                out[0] = to_byte( half_to_float( half[0] ) );
                out[1] = to_byte( half_to_float( half[1] ) );
                out[2] = to_byte( half_to_float( half[2] ) );
            }
            else if (format == MTLPixelFormatRGB10A2Unorm)
            {
                out[0] = (word & 0x3ff) >> 2;
                out[1] = ((word >> 10) & 0x3ff) >> 2;
                out[2] = ((word >> 20) & 0x3ff) >> 2;
            }
            else if (format == MTLPixelFormatBGR10A2Unorm)
            {
                out[2] = (word & 0x3ff) >> 2;
                out[1] = ((word >> 10) & 0x3ff) >> 2;
                out[0] = ((word >> 20) & 0x3ff) >> 2;
            }
            else    /* blue, green, red, unused */
            {
                out[0] = in[2];
                out[1] = in[1];
                out[2] = in[0];
            }
            out[3] = 255;
        }
    }
    space = CGColorSpaceCreateDeviceRGB();
    context = CGBitmapContextCreate( rgbx, width, height, 8, width * 4, space, kCGImageAlphaNoneSkipLast | kCGBitmapByteOrderDefault );
    image = context ? CGBitmapContextCreateImage( context ) : NULL;
    url = CFURLCreateFromFileSystemRepresentation( NULL, (const UInt8 *)path, strlen( path ), false );
    file = url ? CGImageDestinationCreateWithURL( url, CFSTR("public.png"), 1, NULL ) : NULL;
    if (image && file)
    {
        CGImageDestinationAddImage( file, image, NULL );
        ok = CGImageDestinationFinalize( file );
    }
    if (file) CFRelease( file );
    if (url) CFRelease( url );
    if (image) CGImageRelease( image );
    if (context) CGContextRelease( context );
    CGColorSpaceRelease( space );
    free( rgbx );
    return ok;
}

/* a key event in this program's own queue, where the library takes a game's events */
static void post_key( unsigned short code, NSString *characters, NSString *plain, NSEventModifierFlags flags, int down )
{
    [NSApp postEvent:[NSEvent keyEventWithType:down ? NSEventTypeKeyDown : NSEventTypeKeyUp location:NSZeroPoint
                                 modifierFlags:flags timestamp:[[NSProcessInfo processInfo] systemUptime]
                                  windowNumber:0 context:nil characters:characters
                   charactersIgnoringModifiers:plain isARepeat:NO keyCode:code]
             atStart:NO];
}

/* Shift+Tab, which opens and closes the overlay unless the player chose other keys */
static void post_shift_tab(void)
{
    [NSApp postEvent:[NSEvent keyEventWithType:NSEventTypeFlagsChanged location:NSZeroPoint modifierFlags:NSEventModifierFlagShift
                                     timestamp:[[NSProcessInfo processInfo] systemUptime] windowNumber:0 context:nil
                                    characters:@"" charactersIgnoringModifiers:@"" isARepeat:NO keyCode:56]
             atStart:NO];
    post_key( 48, @"\031", @"\t", NSEventModifierFlagShift, 1 );
    post_key( 48, @"\031", @"\t", NSEventModifierFlagShift, 0 );
    [NSApp postEvent:[NSEvent keyEventWithType:NSEventTypeFlagsChanged location:NSZeroPoint modifierFlags:0
                                     timestamp:[[NSProcessInfo processInfo] systemUptime] windowNumber:0 context:nil
                                    characters:@"" charactersIgnoringModifiers:@"" isARepeat:NO keyCode:56]
             atStart:NO];
}

/* Takes what waits for the application the way -[NSApplication run] does, with the call the
 * library hooks, and counts the presses of W that come through: the library keeps a game's keys
 * to itself while its overlay is open. */
static int take_events(void)
{
    NSEvent *event;
    int through = 0;

    while ((event = [NSApp nextEventMatchingMask:NSEventMaskAny untilDate:nil inMode:NSDefaultRunLoopMode dequeue:YES]))
        if (event.type == NSEventTypeKeyDown && event.keyCode == 13) through++;
    return through;
}

/* frames for a while, as a game goes on showing them, and its events taken; the last drawable in *shown */
static int frames_for( double seconds, id<MTLCommandQueue> queue, CAMetalLayer *layer, id<CAMetalDrawable> *shown )
{
    double end = now_ms() + seconds * 1000;
    int through = 0;

    while (now_ms() < end)
    {
        @autoreleasepool
        {
            id<CAMetalDrawable> drawable = nil;
            frame_shown( queue, layer, 1, &drawable );
            if (shown && drawable)
            {
                [*shown release];
                *shown = [drawable retain];
            }
            through += take_events();
            CFRunLoopRunInMode( kCFRunLoopDefaultMode, 0.03, false );
        }
    }
    return through;
}

/* three presses of W, and how many of them the program then gets */
static int three_keys( id<MTLCommandQueue> queue, CAMetalLayer *layer )
{
    int i;

    for (i = 0; i < 3; i++)
    {
        post_key( 13, @"w", @"w", 0, 1 );
        post_key( 13, @"w", @"w", 0, 0 );
    }
    return frames_for( 0.5, queue, layer, NULL );
}

enum { DIRECT, BUFFER, EVENT, BUFFER_INVERTED, EVENT_INVERTED };

/* three colours a frame's picture can have: the channel that leads tells which frame's it is */
static const double colours[3][3] = { { 0.6, 0.1, 0.1 }, { 0.1, 0.6, 0.1 }, { 0.1, 0.1, 0.6 } };

/* A frame whose picture a Metal 4 queue makes, as our Vulkan driver does (one pass that fills the
 * drawable with the frame's colour), shown in one of the ways above. Then, once the Metal 4 work
 * is done, the drawable is read: 0 when the overlay is over this frame's picture, 1 when it is
 * over another frame's, 2 when there is no overlay in it, 3 when the frame could not be made. */
static int frame4( id<MTLDevice> device, id<MTLCommandQueue> queue, id<MTL4CommandQueue> queue4, id<MTLSharedEvent> event,
                   uint64_t number, CAMetalLayer *layer, int way )
{
    const double *colour = colours[number % 3];
    id<CAMetalDrawable> drawable = [layer nextDrawable];
    id<MTL4CommandAllocator> allocator = [[device newCommandAllocator] autorelease];
    id<MTL4CommandBuffer> buffer4 = [[device newCommandBuffer] autorelease];
    MTL4RenderPassDescriptor *pass = [[MTL4RenderPassDescriptor new] autorelease];
    id<MTLCommandBuffer> buffer = nil, reader;
    id<MTLBlitCommandEncoder> blit;
    id<MTLBuffer> bytes;
    NSUInteger width, height, pitch, x, y, plain = 0, count = 0;
    double sum[3] = { 0, 0, 0 };
    const uint8_t *pixel;
    int lead;

    if (!drawable || !allocator || !buffer4) return 3;
    width = drawable.texture.width;
    height = drawable.texture.height;
    pitch = width * 4;
    pass.colorAttachments[0].texture = drawable.texture;
    pass.colorAttachments[0].loadAction = MTLLoadActionClear;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    pass.colorAttachments[0].clearColor = MTLClearColorMake( colour[0], colour[1], colour[2], 1 );
    [buffer4 beginCommandBufferWithAllocator:allocator];
    [[buffer4 renderCommandEncoderWithDescriptor:pass] endEncoding];
    [buffer4 useResidencySet:layer.residencySet];
    [buffer4 endCommandBuffer];

    if (way != DIRECT)
    {
        buffer = [queue commandBuffer];
        if (way == EVENT || way == EVENT_INVERTED) [buffer encodeWaitForEvent:event value:number];
        [buffer presentDrawable:drawable];
        if (way == BUFFER_INVERTED || way == EVENT_INVERTED) [buffer commit];    /* the wrong way round, on purpose */
    }
    [queue4 waitForDrawable:drawable];
    [queue4 commit:&buffer4 count:1];
    [queue4 signalEvent:event value:number];
    if (way == DIRECT || way == BUFFER || way == EVENT) [queue4 signalDrawable:drawable];
    if (way == DIRECT) [drawable present];
    if (way == BUFFER || way == EVENT) [buffer commit];
    if (buffer) [buffer waitUntilCompleted];

    /* read it once both have done their work */
    bytes = [[device newBufferWithLength:pitch * height options:MTLResourceStorageModeShared] autorelease];
    reader = [queue commandBuffer];
    [reader encodeWaitForEvent:event value:number];
    blit = [reader blitCommandEncoder];
    [blit copyFromTexture:drawable.texture sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake( 0, 0, 0 )
               sourceSize:MTLSizeMake( width, height, 1 ) toBuffer:bytes destinationOffset:0
               destinationBytesPerRow:pitch destinationBytesPerImage:pitch * height];
    [blit endEncoding];
    [reader commit];
    [reader waitUntilCompleted];
    if (reader.status != MTLCommandBufferStatusCompleted || (buffer && buffer.status != MTLCommandBufferStatusCompleted)) return 3;

    /* every eighth pixel each way: how many are the frame's plain colour */
    for (y = 0; y < height; y += 8)
    {
        for (x = 0; x < width; x += 8)
        {
            pixel = (const uint8_t *)[bytes contents] + y * pitch + x * 4;      /* blue, green, red */
            count++;
            if (abs( pixel[2] - (int)(colour[0] * 255 + 0.5) ) <= 2 && abs( pixel[1] - (int)(colour[1] * 255 + 0.5) ) <= 2 &&
                abs( pixel[0] - (int)(colour[2] * 255 + 0.5) ) <= 2) plain++;
        }
    }
    if (plain * 100 >= count * 98) return 2;
    /* Which frame's picture is under the overlay: a patch right of the middle, where the open
     * overlay has no panel and only darkens the game's picture, so the leading channel is still
     * that of the picture's colour. */
    for (y = height / 2 - 8; y < height / 2 + 8; y++)
    {
        for (x = width * 25 / 32 - 8; x < width * 25 / 32 + 8; x++)
        {
            pixel = (const uint8_t *)[bytes contents] + y * pitch + x * 4;
            sum[0] += pixel[2];
            sum[1] += pixel[1];
            sum[2] += pixel[0];
        }
    }
    lead = sum[0] > sum[1] && sum[0] > sum[2] ? 0 : sum[1] > sum[0] && sum[1] > sum[2] ? 1 : sum[2] > sum[0] && sum[2] > sum[1] ? 2 : -1;
    return lead == (int)(number % 3) ? 0 : 1;
}

/* Is a game of Steam's running through Protium? The launch script with an app id: the pattern is
 * written so that it does not match a command line that merely holds this text. */
static int game_running(void)
{
    return system( "/usr/bin/pgrep -f 'steamplay-ru[n]\\.sh [0-9]' >/dev/null 2>&1" ) == 0;
}

int main( int argc, char **argv )
{
    static const char *exports[] = { "IsOverlayEnabled", "BOverlayNeedsPresent", "SetNotificationPosition", "ValveHookScreenshots" };
    const void *associate = NULL, *warp = NULL, *run_in_mode = NULL, *valve_base = NULL;
    const struct replaced *table;
    char path[1024], valve_log[64], line[1024];
    static const char *ways[] = { "direct", "buffer", "event", "buffer-inverted", "event-inverted" };
    static const struct { const char *name; MTLPixelFormat format; } formats[] =
    {
        { "bgra8", MTLPixelFormatBGRA8Unorm }, { "bgra8srgb", MTLPixelFormatBGRA8Unorm_sRGB }, { "rgb10a2", MTLPixelFormatRGB10A2Unorm },
        { "bgr10a2", MTLPixelFormatBGR10A2Unorm }, { "rgba16f", MTLPixelFormatRGBA16Float }
    };
    MTLPixelFormat layer_format = MTLPixelFormatBGRA8Unorm;
    const char *steam = NULL, *game = NULL, *picture = NULL;
    int late = 0, announce = 1, open_it = 0, way = -1, i, frames = 0, one_time = 0, saw_frame = 0;
    unsigned long size = 0, count;
    struct stat st;
    Dl_info info;
    void *handle;
    double start, took;
    FILE *file;

    snprintf( path, sizeof(path), "%s/Library/Application Support/Steam/Steam.AppBundle/Steam/Contents/MacOS/gameoverlayrenderer.dylib",
              getenv( "HOME" ) ? getenv( "HOME" ) : "" );
    for (i = 1; i < argc; i++)
    {
        if (!strcmp( argv[i], "late" )) late = 1;
        else if (!strcmp( argv[i], "noannounce" )) announce = 0;
        else if (!strncmp( argv[i], "steam=", 6 )) game = steam = argv[i] + 6;
        else if (!strncmp( argv[i], "game=", 5 )) game = argv[i] + 5;
        else if (!strncmp( argv[i], "picture=", 8 )) picture = argv[i] + 8;
        else if (!strcmp( argv[i], "open" )) open_it = 1;
        else if (!strncmp( argv[i], "format=", 7 ))
        {
            int f;
            for (f = 4; f >= 0 && strcmp( argv[i] + 7, formats[f].name ); f--) ;
            if (f < 0)
            {
                printf( "overlay probe: format= takes bgra8, bgra8srgb, rgb10a2, bgr10a2 or rgba16f\n" );
                return 2;
            }
            layer_format = formats[f].format;
        }
        else if (!strncmp( argv[i], "metal4=", 7 ))
        {
            for (way = 4; way >= 0 && strcmp( argv[i] + 7, ways[way] ); way--) ;
            if (way < 0)
            {
                printf( "overlay probe: metal4= takes direct, buffer, event, buffer-inverted or event-inverted\n" );
                return 2;
            }
        }
        else snprintf( path, sizeof(path), "%s", argv[i] );
    }
    if (stat( path, &st ))
    {
        printf( "overlay probe: SKIP no library at %s\n", path );
        return 0;
    }
    strftime( line, sizeof(line), "%Y-%m-%d", localtime( &st.st_mtime ) );
    note( "the library: %lld bytes, of %s; game %s%s%s", (long long)st.st_size, line, game ? game : "not named",
          late ? "; order: application object first" : "", announce ? "" : "; no announce call" );

    /* a game Steam starts has these; without them the library has no game to belong to */
    if (game)
    {
        setenv( "SteamGameId", game, 1 );
        setenv( "SteamOverlayGameId", game, 1 );
        setenv( "SteamAppId", game, 1 );
    }
    else
    {
        unsetenv( "SteamGameId" );
        unsetenv( "SteamOverlayGameId" );
        unsetenv( "SteamAppId" );
    }
    setenv( "STEAM_OVERLAY_LOGGING", "1", 1 );
    setenv( "STEAM_OVERLAY_LOGGING_FLUSH", "1", 1 );

    @autoreleasepool
    {
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        id<MTLCommandQueue> queue = [device newCommandQueue];
        id<MTLCommandBuffer> buffer = [queue commandBuffer];
        CAMetalLayer *layer = [CAMetalLayer layer];
        id<CAMetalDrawable> drawable;
        SEL metal4 = NSSelectorFromString( @"newMTL4CommandQueue" );

        layer.device = device;
        layer.pixelFormat = layer_format;
        layer.framebufferOnly = picture ? NO : YES;     /* a picture is read back out of the drawable */
        layer.drawableSize = picture ? CGSizeMake( 1280, 720 ) : CGSizeMake( 256, 256 );
        drawable = [layer nextDrawable];
        if (!drawable) note( "a layer in no window gave no drawable: the frames below show nothing" );

        /* the code of every method of interest, before the library is there */
        watch( APP_INIT, [NSApplication class], "init", 0 );
        watch( APP_NEXT_EVENT, [NSApplication class], "nextEventMatchingMask:untilDate:inMode:dequeue:", 0 );
        watch( CURSOR_HIDE, [NSCursor class], "hide", 1 );
        watch( CURSOR_UNHIDE, [NSCursor class], "unhide", 1 );
        watch( CURSOR_POP, [NSCursor class], "pop", 1 );
        watch( CURSOR_SET, [NSCursor class], "set", 0 );
        watch( CURSOR_PUSH, [NSCursor class], "push", 0 );
        watch( EVENT_LOCATION, [NSEvent class], "mouseLocation", 1 );
        watch( EVENT_BUTTONS, [NSEvent class], "pressedMouseButtons", 1 );
        watch( LAYER_NEXT, [CAMetalLayer class], "nextDrawable", 0 );
        watch( BUFFER_PRESENT, object_getClass( buffer ), "presentDrawable:", 0 );
        watch( BUFFER_PRESENT_AFTER, object_getClass( buffer ), "presentDrawable:afterMinimumDuration:", 0 );
        watch( BUFFER_PRESENT_AT, object_getClass( buffer ), "presentDrawable:atTime:", 0 );
        watch( BUFFER_COMMIT, object_getClass( buffer ), "commit", 0 );
        watch( BUFFER_SCHEDULED, object_getClass( buffer ), "addScheduledHandler:", 0 );
        if (drawable)
        {
            watch( DRAWABLE_PRESENT, object_getClass( drawable ), "present", 0 );
            watch( DRAWABLE_PRESENT_AFTER, object_getClass( drawable ), "presentAfterMinimumDuration:", 0 );
            [drawable present];
        }
        if ([device respondsToSelector:metal4])
            watch( QUEUE4_COMMIT, object_getClass( ((id (*)( id, SEL ))objc_msgSend)( device, metal4 ) ), "commit:count:options:", 0 );
        else note( "no Metal 4 on this device" );
        [buffer commit];

        if (late) [NSApplication sharedApplication];

        start = now_ms();
        handle = dlopen( path, RTLD_NOW | RTLD_GLOBAL );
        took = now_ms() - start;
        say( handle != NULL, "the library loads (%.0f ms)%s%s", took, handle ? "" : ": ", handle ? "" : dlerror() );
        if (!handle) return 1;
        for (i = 0; i < 4; i++)
        {
            void *symbol = dlsym( handle, exports[i] );
            say( symbol != NULL, "it exports %s", exports[i] );
            if (symbol && !valve_base && dladdr( symbol, &info )) valve_base = info.dli_fbase;
        }
        if (!valve_base) return 1;

        /* the table of what an injection would have replaced, and the three entries Wine's Mac
         * driver has to call itself */
        table = (const struct replaced *)getsectiondata( valve_base, "__DATA", "__interpose", &size );
        if (!table) table = (const struct replaced *)getsectiondata( valve_base, "__DATA_CONST", "__interpose", &size );
        count = table ? size / sizeof(*table) : 0;
        say( count > 0, "its table of replaced C functions is found (%lu entries)", count );
        for (i = 0; i < count; i++)
        {
            if (table[i].replacee == (const void *)CGAssociateMouseAndMouseCursorPosition) associate = table[i].replacement;
            else if (table[i].replacee == (const void *)CGWarpMouseCursorPosition) warp = table[i].replacement;
            else if (table[i].replacee == (const void *)CFRunLoopRunInMode) run_in_mode = table[i].replacement;
        }
        say( associate != NULL, "the table replaces CGAssociateMouseAndMouseCursorPosition" );
        say( warp != NULL, "the table replaces CGWarpMouseCursorPosition" );
        say( run_in_mode != NULL, "the table replaces CFRunLoopRunInMode" );

        /* what the load itself hooks */
        for (i = APP_INIT; i <= EVENT_BUTTONS; i++) say( hooked( i ), "%s is hooked when the library loads", watched_name[i] );

        /* the Metal hooks come with the application object, and only then */
        if (!late)
        {
            say( !hooked_from( LAYER_NEXT, BUFFER_SCHEDULED ), "no Metal call is hooked before the application object is made" );
            start = now_ms();
            [NSApplication sharedApplication];
            note( "making the application object with the library loaded took %.0f ms", now_ms() - start );
            for (i = LAYER_NEXT; i <= BUFFER_SCHEDULED; i++)
                say( hooked( i ), "%s is hooked once the application object is made", watched_name[i] );
        }
        [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];

        /* what our Vulkan driver shows a frame with */
        if (watched[DRAWABLE_PRESENT].before)
            say( !hooked( DRAWABLE_PRESENT ) && !hooked( DRAWABLE_PRESENT_AFTER ),
                 "a drawable's own present is not hooked (how our Vulkan driver shows a frame)" );
        if (watched[QUEUE4_COMMIT].before)
            say( !hooked( QUEUE4_COMMIT ), "a Metal 4 queue's commit is not hooked (what our Vulkan driver commits with)" );

        /* the library's start-up, which a native game sets off the first time it runs a run loop */
        if (run_in_mode && announce)
        {
            SInt32 result;

            start = now_ms();
            result = ((SInt32 (*)( CFStringRef, CFTimeInterval, Boolean ))run_in_mode)( CFSTR("ProtiumOverlayProbe"), 0, false );
            took = now_ms() - start;
            say( took < 500, "its CFRunLoopRunInMode replacement returns at once from a mode with nothing in it (%.1f ms, result %d)", took, (int)result );
        }

        /* frames as a Direct3D layer shows them */
        for (i = 0; i < 2; i++) frames += frame( queue, layer, i );
        note( "%d of 2 frames were committed; IsOverlayEnabled says %d, BOverlayNeedsPresent says %d", frames,
              (int)((bool (*)(void))dlsym( handle, "IsOverlayEnabled" ))(),
              (int)((bool (*)(void))dlsym( handle, "BOverlayNeedsPresent" ))() );
        if (late)
            say( !hooked_from( LAYER_NEXT, BUFFER_SCHEDULED ),
                 "with the application object made first, no Metal call is ever hooked (so nothing would be drawn)" );

        if (steam)
        {
            int started = 0;

            for (i = 0; i < 20 && !started; i++)
            {
                frame( queue, layer, 1 );
                CFRunLoopRunInMode( kCFRunLoopDefaultMode, 0.5, false );
                started = overlay_ui_for( getpid() );
            }
            note( "steam: gameoverlayui %s for this process (pid %d, game %s) within %.1f s",
                  started ? "was started" : "was NOT started", (int)getpid(), steam, i * 0.5 );
            if (started)
            {
                id<CAMetalDrawable> shown = nil;
                char file[1100];
                int before, during, after;

                /* let it show what it then does: its notice comes up in these seconds */
                frames_for( picture ? 4 : 3, queue, layer, &shown );
                note( "steam: some seconds later IsOverlayEnabled says %d, BOverlayNeedsPresent says %d",
                      (int)((bool (*)(void))dlsym( handle, "IsOverlayEnabled" ))(),
                      (int)((bool (*)(void))dlsym( handle, "BOverlayNeedsPresent" ))() );
                if (picture && shown)
                {
                    snprintf( file, sizeof(file), "%s-notice.png", picture );
                    note( "steam: picture of a frame with the library's drawing %s: %s", save_picture( device, queue, shown.texture, file ) ? "saved" : "NOT saved", file );
                }
                if (open_it && game_running()) note( "steam: a game is running, so the overlay is not opened (the pointer would show over the game)" );
                else if (open_it)
                {
                    before = three_keys( queue, layer );
                    post_shift_tab();
                    frames_for( 3, queue, layer, &shown );
                    if (picture && shown)
                    {
                        snprintf( file, sizeof(file), "%s-open.png", picture );
                        note( "steam: picture after Shift+Tab %s: %s", save_picture( device, queue, shown.texture, file ) ? "saved" : "NOT saved", file );
                    }
                    during = three_keys( queue, layer );
                    if (way >= 0)
                    {
                        id<MTL4CommandQueue> queue4 = [[device newMTL4CommandQueue] autorelease];
                        id<MTLSharedEvent> event = [[device newSharedEvent] autorelease];
                        int result[4] = { 0, 0, 0, 0 };
                        uint64_t number;

                        for (number = 1; number <= 60; number++)
                        {
                            @autoreleasepool
                            {
                                result[frame4( device, queue, queue4, event, number, layer, way )]++;
                                take_events();
                            }
                        }
                        note( "metal4 %s: of 60 frames made with a Metal 4 queue, %d have the overlay over their own picture, "
                              "%d over an older picture, %d have no overlay, %d could not be made",
                              ways[way], result[0], result[1], result[2], result[3] );
                        frames_for( 0.5, queue, layer, &shown );
                    }
                    post_shift_tab();
                    frames_for( 2, queue, layer, &shown );
                    after = three_keys( queue, layer );
                    if (picture && shown)
                    {
                        snprintf( file, sizeof(file), "%s-closed.png", picture );
                        note( "steam: picture after Shift+Tab again %s: %s", save_picture( device, queue, shown.texture, file ) ? "saved" : "NOT saved", file );
                    }
                    note( "steam: of three presses of W the program got %d before Shift+Tab, %d after it (overlay open), %d after Shift+Tab again",
                          before, during, after );
                }
                [shown release];
            }
        }
    }

    /* what the library wrote about the run, and the two things in it that only it can say */
    snprintf( valve_log, sizeof(valve_log), "/tmp/gameoverlayrenderer.%d.log", (int)getpid() );
    if ((file = fopen( valve_log, "r" )))
    {
        for (i = 0; fgets( line, sizeof(line), file ); )
        {
            const char *text = strstr( line, " - " );

            /* not its list of the modules in the process, one tabbed path a line */
            if (text && text[3] == '\t') continue;
            line[strcspn( line, "\r\n" )] = 0;
            if (strstr( line, "One-time initialization" )) one_time = 1;
            if (strstr( line, "ValveGetScreenSize" )) saw_frame = 1;
            if (i++ < 60) printf( "overlay probe: valve: %s\n", text ? text + 3 : line );
        }
        fclose( file );
        unlink( valve_log );
        if (announce) say( one_time, "the run-loop call set off the library's one-time start-up (its log says so)" );
        else say( !one_time, "without the run-loop call the library's one-time start-up does not happen" );
        if (!late && frames) say( saw_frame, "the library's present hook saw the frames (its log has their size)" );
    }
    else say( 0, "the library wrote its log (%s)", valve_log );
    printf( "overlay probe: %s\n", failures ? "FAILED" : "all facts hold" );
    return failures ? 1 : 0;
}
