/*
 * Draws into a window's own buffers through WGL, not into a framebuffer object, and swaps:
 *
 *   opengl_window_test.exe                      the window is never shown
 *   opengl_window_test.exe show SECONDS [N]     the window is shown, without being made the
 *                                               active one, for SECONDS; N is the swap interval
 *                                               (default 1: one frame per refresh of the screen)
 *
 * Hidden, it clears the back buffer to a colour that changes with every frame, reads it back
 * before each of 60 swaps, then makes the window larger and does the same again, reading a
 * pixel that only the larger window has. Shown, it draws for SECONDS: a colour that moves from
 * blue to orange, with a white triangle on it, so that a look or a screenshot says whether
 * frames arrive. Prints one line per part, e.g.
 *   window 64x64: 60 frames, 0 read back wrongly, 12.3 ms a frame
 * and "result: ok" or "result: failed"; exits 0 when every frame read back as it was drawn.
 *
 * Built for x86_64 or i686 with the mingw compiler: -lopengl32 -lgdi32 -luser32.
 */
#include <windows.h>
#include <GL/gl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void pump( void )
{
    MSG msg;
    while (PeekMessageA( &msg, 0, 0, 0, PM_REMOVE )) DispatchMessageA( &msg );
}

static double now_ms( void )
{
    LARGE_INTEGER count, freq;
    QueryPerformanceCounter( &count );
    QueryPerformanceFrequency( &freq );
    return count.QuadPart * 1000.0 / freq.QuadPart;
}

/* frames of one colour each, read back at (x, y) before the swap: the number read back wrongly */
static int frames( HDC hdc, int width, int height, int x, int y, int count )
{
    unsigned char px[4];
    double start = now_ms();
    int i, wrong = 0;

    glViewport( 0, 0, width, height );
    for (i = 0; i < count; i++)
    {
        unsigned char want = 0x33 + (i % 4) * 0x33;     /* 33, 66, 99, cc */
        glClearColor( want / 255.0f, 0.4f, 0.8f, 1.0f );
        glClear( GL_COLOR_BUFFER_BIT );
        memset( px, 0, sizeof(px) );
        glReadPixels( x, y, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px );
        if (px[0] != want || px[1] != 0x66 || px[2] != 0xcc)
        {
            if (!wrong) printf( "window %dx%d: frame %d read back %02x%02x%02x at %d,%d, drawn %02x66cc\n",
                                width, height, i, px[0], px[1], px[2], x, y, want );
            wrong++;
        }
        if (!SwapBuffers( hdc )) { printf( "window %dx%d: SwapBuffers failed at frame %d, error %lu\n", width, height, i, GetLastError() ); return count; }
        pump();
    }
    printf( "window %dx%d: %d frames, %d read back wrongly, %.1f ms a frame\n", width, height, count, wrong,
            (now_ms() - start) / count );
    return wrong;
}

static int shown( HWND hwnd, HDC hdc, double seconds, int interval )
{
    BOOL (WINAPI *swap_interval)(int) = (void *)wglGetProcAddress( "wglSwapIntervalEXT" );
    double start, last, t, worst = 0;
    int count = 0;
    RECT rect;

    if (swap_interval) swap_interval( interval );
    else printf( "shown: no wglSwapIntervalEXT\n" );
    SetWindowPos( hwnd, HWND_TOP, 60, 60, 480, 320, SWP_NOACTIVATE );
    ShowWindow( hwnd, SW_SHOWNOACTIVATE );
    pump();
    start = last = now_ms();
    while ((t = now_ms()) - start < seconds * 1000.0)
    {
        float f = (float)((t - start) / (seconds * 1000.0));
        GetClientRect( hwnd, &rect );
        glViewport( 0, 0, rect.right, rect.bottom );
        glClearColor( 0.2f + 0.6f * f, 0.4f, 0.8f - 0.6f * f, 1.0f );
        glClear( GL_COLOR_BUFFER_BIT );
        glMatrixMode( GL_PROJECTION );
        glLoadIdentity();
        glBegin( GL_TRIANGLES );
        glColor3f( 1.0f, 1.0f, 1.0f );
        glVertex2f( -0.5f, -0.5f );
        glVertex2f( 0.5f, -0.5f );
        glVertex2f( 0.0f, 0.5f );
        glEnd();
        if (!SwapBuffers( hdc )) { printf( "shown: SwapBuffers failed, error %lu\n", GetLastError() ); return 1; }
        pump();
        if (count && now_ms() - last > worst) worst = now_ms() - last;
        last = now_ms();
        count++;
    }
    printf( "shown %ldx%ld for %.1f s, swap interval %d: %d frames, %.1f ms a frame, worst %.1f ms\n",
            rect.right, rect.bottom, seconds, interval, count, (last - start) / (count ? count : 1), worst );
    return count < 2;
}

int main( int argc, char **argv )
{
    PIXELFORMATDESCRIPTOR pfd = { sizeof(pfd), 1, PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER,
                                  PFD_TYPE_RGBA, 32, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 24, 8 };
    HGLRC context;
    int format, wrong;
    RECT rect;
    HWND hwnd;
    HDC hdc;

    setvbuf( stdout, NULL, _IONBF, 0 );
    hwnd = CreateWindowExA( 0, "static", "opengl_window_test", WS_POPUP, 0, 0, 64, 64, 0, 0, 0, NULL );
    hdc = GetDC( hwnd );
    if (!(format = ChoosePixelFormat( hdc, &pfd ))) { printf( "ChoosePixelFormat failed, error %lu\n", GetLastError() ); return 1; }
    if (!SetPixelFormat( hdc, format, &pfd )) { printf( "SetPixelFormat %d failed, error %lu\n", format, GetLastError() ); return 1; }
    if (!(context = wglCreateContext( hdc ))) { printf( "wglCreateContext failed, error %lu\n", GetLastError() ); return 1; }
    if (!wglMakeCurrent( hdc, context )) { printf( "wglMakeCurrent failed, error %lu\n", GetLastError() ); return 1; }
    printf( "window: renderer \"%s\", version \"%s\"\n", (const char *)glGetString( GL_RENDERER ), (const char *)glGetString( GL_VERSION ) );

    if (argc > 2 && !strcmp( argv[1], "show" ))
        wrong = shown( hwnd, hdc, atof( argv[2] ), argc > 3 ? atoi( argv[3] ) : 1 );
    else
    {
        wrong = frames( hdc, 64, 64, 32, 32, 60 );
        /* larger: the pixel read is one the 64x64 window did not have */
        SetWindowPos( hwnd, 0, 0, 0, 200, 120, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE );
        pump();
        GetClientRect( hwnd, &rect );
        wrong += frames( hdc, rect.right, rect.bottom, rect.right - 10, rect.bottom - 10, 60 );
    }
    printf( "result: %s\n", wrong ? "failed" : "ok" );
    wglMakeCurrent( NULL, NULL );
    wglDeleteContext( context );
    return wrong ? 1 : 0;
}
