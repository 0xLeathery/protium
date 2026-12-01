/*
 * Times many small draws of one kind of primitive, the way an old OpenGL game draws sprites, in
 * a window that is never shown:
 *
 *   opengl_draw_bench.exe [FRAMES [DRAWS [WAY]]]     default 30 frames of 500 draws, every way
 *
 *   triangles   two triangles per draw, glBegin(GL_TRIANGLES)
 *   strip       the same as a GL_TRIANGLE_STRIP
 *   fan         the same as a GL_TRIANGLE_FAN
 *   quads       the same as one GL_QUADS quad
 *   points      four GL_POINTS of size 4
 * Every draw binds the other of two textures first, so that no two draws can be joined. A frame
 * is a clear, DRAWS draws and a swap of the 1280x720 window, with V-Sync off. Prints one line
 * per way,
 *   draw-bench quads: 30 frames of 500 draws, 12.3 ms a frame, 24.6 us a draw
 * and "result: ok". A way that is much slower than "triangles" is one the driver below does not
 * draw directly: it converts each such draw, and may end the render pass to do it.
 *
 * Built for x86_64 or i686 with the mingw compiler: -lopengl32 -lgdi32 -luser32.
 */
#include <windows.h>
#include <GL/gl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static double now_us( void )
{
    LARGE_INTEGER count, freq;
    QueryPerformanceCounter( &count );
    QueryPerformanceFrequency( &freq );
    return count.QuadPart * 1000000.0 / freq.QuadPart;
}

enum way { TRIANGLES, STRIP, FAN, QUADS, DOTS, WAYS };
static const char *names[WAYS] = { "triangles", "strip", "fan", "quads", "points" };

/* a small square at (x, y), corners in the order the primitive wants them */
static void draw( enum way way, float x, float y )
{
    float s = 0.02f;

    switch (way)
    {
    case TRIANGLES:
        glBegin( GL_TRIANGLES );
        glTexCoord2f( 0, 0 ); glVertex2f( x, y );
        glTexCoord2f( 1, 0 ); glVertex2f( x + s, y );
        glTexCoord2f( 1, 1 ); glVertex2f( x + s, y + s );
        glTexCoord2f( 0, 0 ); glVertex2f( x, y );
        glTexCoord2f( 1, 1 ); glVertex2f( x + s, y + s );
        glTexCoord2f( 0, 1 ); glVertex2f( x, y + s );
        glEnd();
        break;
    case STRIP:
        glBegin( GL_TRIANGLE_STRIP );
        glTexCoord2f( 0, 0 ); glVertex2f( x, y );
        glTexCoord2f( 1, 0 ); glVertex2f( x + s, y );
        glTexCoord2f( 0, 1 ); glVertex2f( x, y + s );
        glTexCoord2f( 1, 1 ); glVertex2f( x + s, y + s );
        glEnd();
        break;
    case FAN:
    case QUADS:
        glBegin( way == FAN ? GL_TRIANGLE_FAN : GL_QUADS );
        glTexCoord2f( 0, 0 ); glVertex2f( x, y );
        glTexCoord2f( 1, 0 ); glVertex2f( x + s, y );
        glTexCoord2f( 1, 1 ); glVertex2f( x + s, y + s );
        glTexCoord2f( 0, 1 ); glVertex2f( x, y + s );
        glEnd();
        break;
    case DOTS:
        glBegin( GL_POINTS );
        glTexCoord2f( 0, 0 ); glVertex2f( x, y );
        glTexCoord2f( 1, 0 ); glVertex2f( x + s, y );
        glTexCoord2f( 1, 1 ); glVertex2f( x + s, y + s );
        glTexCoord2f( 0, 1 ); glVertex2f( x, y + s );
        glEnd();
        break;
    default: break;
    }
}

static int run( HDC hdc, enum way way, int frames, int draws, const GLuint *textures )
{
    unsigned char px[4] = { 0 };
    double start = 0, spent;
    int f, i;

    /* one frame before the clock starts: the first draws of a kind build its shaders */
    for (f = -1; f < frames; f++)
    {
        if (!f) { glFinish(); start = now_us(); }
        glClearColor( 0.2f, 0.4f, 0.8f, 1.0f );
        glClear( GL_COLOR_BUFFER_BIT );
        for (i = 0; i < draws; i++)
        {
            glBindTexture( GL_TEXTURE_2D, textures[i & 1] );
            draw( way, -0.9f + 1.8f * (i % 40) / 40.0f, -0.9f + 1.8f * ((i / 40) % 40) / 40.0f );
        }
        /* the first draw's square, white from both textures, before the last frame's swap */
        if (f == frames - 1) glReadPixels( 64 + (way == DOTS ? 0 : 4), 36 + (way == DOTS ? 0 : 3), 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px );
        if (!SwapBuffers( hdc )) { printf( "draw-bench %s: SwapBuffers failed in frame %d, error %lu\n", names[way], f, GetLastError() ); return 0; }
    }
    glFinish();
    spent = now_us() - start;
    printf( "draw-bench %s: %d frames of %d draws, %.1f ms a frame, %.1f us a draw\n", names[way], frames, draws,
            spent / frames / 1000.0, spent / frames / draws );
    if (px[0] != 0xff || px[1] != 0xff || px[2] != 0xff)
    {
        printf( "draw-bench %s: the first square read back %02x%02x%02x, drawn ffffff\n", names[way], px[0], px[1], px[2] );
        return 0;
    }
    return 1;
}

int main( int argc, char **argv )
{
    PIXELFORMATDESCRIPTOR pfd = { sizeof(pfd), 1, PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER,
                                  PFD_TYPE_RGBA, 32, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 24, 8 };
    static const unsigned char white[4 * 4] = { 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255 };
    int frames = argc > 1 ? atoi( argv[1] ) : 30, draws = argc > 2 ? atoi( argv[2] ) : 500;
    BOOL (WINAPI *swap_interval)(int);
    int format, way, i, good = 1;
    GLuint textures[2];
    HGLRC context;
    HWND hwnd;
    HDC hdc;

    setvbuf( stdout, NULL, _IONBF, 0 );
    if (frames < 1 || draws < 1) { printf( "usage: opengl_draw_bench.exe [FRAMES [DRAWS [WAY]]]\n" ); return 2; }
    hwnd = CreateWindowExA( 0, "static", "opengl_draw_bench", WS_POPUP, 0, 0, 1280, 720, 0, 0, 0, NULL );
    hdc = GetDC( hwnd );
    if (!(format = ChoosePixelFormat( hdc, &pfd )) || !SetPixelFormat( hdc, format, &pfd )) { printf( "no pixel format, error %lu\n", GetLastError() ); return 1; }
    if (!(context = wglCreateContext( hdc )) || !wglMakeCurrent( hdc, context )) { printf( "no context, error %lu\n", GetLastError() ); return 1; }
    printf( "draw-bench: renderer \"%s\", version \"%s\", %d-bit\n", (const char *)glGetString( GL_RENDERER ),
            (const char *)glGetString( GL_VERSION ), (int)sizeof(void *) * 8 );
    if ((swap_interval = (void *)wglGetProcAddress( "wglSwapIntervalEXT" ))) swap_interval( 0 );

    glViewport( 0, 0, 1280, 720 );
    glGenTextures( 2, textures );
    for (i = 0; i < 2; i++)
    {
        glBindTexture( GL_TEXTURE_2D, textures[i] );
        glTexParameteri( GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST );
        glTexParameteri( GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST );
        glTexImage2D( GL_TEXTURE_2D, 0, GL_RGBA, 2, 2, 0, GL_RGBA, GL_UNSIGNED_BYTE, white );
    }
    glEnable( GL_TEXTURE_2D );
    glPointSize( 4.0f );
    glColor3f( 1.0f, 1.0f, 1.0f );
    for (way = 0; way < WAYS; way++)
    {
        if (argc > 3 && strcmp( argv[3], names[way] )) continue;
        good &= run( hdc, way, frames, draws, textures );
    }
    printf( "result: %s\n", good ? "ok" : "failed" );
    wglMakeCurrent( NULL, NULL );
    wglDeleteContext( context );
    return good ? 0 : 1;
}
