/*
 * Times the ways a game hands vertex data to OpenGL through a buffer object, in a window that is
 * never shown:
 *
 *   opengl_map_bench.exe [ROUNDS [BYTES [WAY]]]     default 2000 rounds of 65536 bytes, every way
 *
 *   subdata     one buffer, glBufferSubData each round
 *   map         one buffer, glMapBuffer(GL_WRITE_ONLY), fill, glUnmapBuffer each round
 *   map-range   one buffer, glMapBufferRange with GL_MAP_INVALIDATE_BUFFER_BIT each round
 *   orphan      one buffer, glBufferData(NULL) then glMapBuffer each round
 *   new         a new buffer each round: glGenBuffers, glBufferData, glMapBuffer, fill,
 *               glUnmapBuffer, glDeleteBuffers
 * Each round ends with a draw of three vertices from the buffer. Prints one line per way,
 *   map-bench new: 2000 rounds of 65536 bytes, 12.3 us a round
 * and "result: ok". A 32-bit program is the case of interest: Wine gives it a copy of a mapping
 * that lies above 4 GB (dlls/opengl32/unix_wgl.c, wow64_map_buffer).
 *
 * Built for x86_64 or i686 with the mingw compiler: -lopengl32 -lgdi32 -luser32.
 */
#include <windows.h>
#include <GL/gl.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define GL_ARRAY_BUFFER                 0x8892
#define GL_STREAM_DRAW                  0x88E0
#define GL_WRITE_ONLY                   0x88B9
#define GL_MAP_WRITE_BIT                0x0002
#define GL_MAP_INVALIDATE_BUFFER_BIT    0x0008

static void (APIENTRY *p_glGenBuffers)(GLsizei, GLuint *);
static void (APIENTRY *p_glDeleteBuffers)(GLsizei, const GLuint *);
static void (APIENTRY *p_glBindBuffer)(GLenum, GLuint);
static void (APIENTRY *p_glBufferData)(GLenum, ptrdiff_t, const void *, GLenum);
static void (APIENTRY *p_glBufferSubData)(GLenum, ptrdiff_t, ptrdiff_t, const void *);
static void *(APIENTRY *p_glMapBuffer)(GLenum, GLenum);
static void *(APIENTRY *p_glMapBufferRange)(GLenum, ptrdiff_t, ptrdiff_t, GLbitfield);
static GLboolean (APIENTRY *p_glUnmapBuffer)(GLenum);

static double now_us( void )
{
    LARGE_INTEGER count, freq;
    QueryPerformanceCounter( &count );
    QueryPerformanceFrequency( &freq );
    return count.QuadPart * 1000000.0 / freq.QuadPart;
}

static void draw( void )
{
    glEnableClientState( GL_VERTEX_ARRAY );
    glVertexPointer( 2, GL_FLOAT, 0, NULL );
    glDrawArrays( GL_TRIANGLES, 0, 3 );
    glDisableClientState( GL_VERTEX_ARRAY );
}

enum way { SUBDATA, MAP, MAP_RANGE, ORPHAN, NEW, WAYS };
static const char *names[WAYS] = { "subdata", "map", "map-range", "orphan", "new" };

static int run( enum way way, int rounds, int bytes, const float *data )
{
    GLuint buffer = 0;
    double start;
    void *ptr;
    int i;

    if (way != NEW)
    {
        p_glGenBuffers( 1, &buffer );
        p_glBindBuffer( GL_ARRAY_BUFFER, buffer );
        p_glBufferData( GL_ARRAY_BUFFER, bytes, NULL, GL_STREAM_DRAW );
    }
    glFinish();
    start = now_us();
    for (i = 0; i < rounds; i++)
    {
        switch (way)
        {
        case SUBDATA:
            p_glBufferSubData( GL_ARRAY_BUFFER, 0, bytes, data );
            break;
        case NEW:
            p_glGenBuffers( 1, &buffer );
            p_glBindBuffer( GL_ARRAY_BUFFER, buffer );
            /* fall through */
        case ORPHAN:
            p_glBufferData( GL_ARRAY_BUFFER, bytes, NULL, GL_STREAM_DRAW );
            /* fall through */
        case MAP:
        case MAP_RANGE:
            if (way == MAP_RANGE) ptr = p_glMapBufferRange( GL_ARRAY_BUFFER, 0, bytes, GL_MAP_WRITE_BIT | GL_MAP_INVALIDATE_BUFFER_BIT );
            else ptr = p_glMapBuffer( GL_ARRAY_BUFFER, GL_WRITE_ONLY );
            if (!ptr) { printf( "map-bench %s: no mapping in round %d, error %#x\n", names[way], i, glGetError() ); return 0; }
            memcpy( ptr, data, bytes );
            p_glUnmapBuffer( GL_ARRAY_BUFFER );
            break;
        default: break;
        }
        draw();
        if (way == NEW) p_glDeleteBuffers( 1, &buffer );
        if (!(i % 100)) glFlush();
    }
    glFinish();
    printf( "map-bench %s: %d rounds of %d bytes, %.1f us a round\n", names[way], rounds, bytes, (now_us() - start) / rounds );
    if (way != NEW) p_glDeleteBuffers( 1, &buffer );
    return 1;
}

int main( int argc, char **argv )
{
    PIXELFORMATDESCRIPTOR pfd = { sizeof(pfd), 1, PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER,
                                  PFD_TYPE_RGBA, 32, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 24, 8 };
    int rounds = argc > 1 ? atoi( argv[1] ) : 2000, bytes = argc > 2 ? atoi( argv[2] ) : 65536;
    int format, way, good = 1;
    HGLRC context;
    float *data;
    HWND hwnd;
    HDC hdc;

    setvbuf( stdout, NULL, _IONBF, 0 );
    if (rounds < 1 || bytes < 64) { printf( "usage: opengl_map_bench.exe [ROUNDS [BYTES [WAY]]]\n" ); return 2; }
    hwnd = CreateWindowExA( 0, "static", "opengl_map_bench", WS_POPUP, 0, 0, 64, 64, 0, 0, 0, NULL );
    hdc = GetDC( hwnd );
    if (!(format = ChoosePixelFormat( hdc, &pfd )) || !SetPixelFormat( hdc, format, &pfd )) { printf( "no pixel format, error %lu\n", GetLastError() ); return 1; }
    if (!(context = wglCreateContext( hdc )) || !wglMakeCurrent( hdc, context )) { printf( "no context, error %lu\n", GetLastError() ); return 1; }
    printf( "map-bench: renderer \"%s\", version \"%s\", %d-bit\n", (const char *)glGetString( GL_RENDERER ),
            (const char *)glGetString( GL_VERSION ), (int)sizeof(void *) * 8 );
#define LOAD(name) if (!(p_##name = (void *)wglGetProcAddress( #name ))) { printf( "no %s\n", #name ); return 1; }
    LOAD(glGenBuffers) LOAD(glDeleteBuffers) LOAD(glBindBuffer) LOAD(glBufferData) LOAD(glBufferSubData)
    LOAD(glMapBuffer) LOAD(glUnmapBuffer)
#undef LOAD
    p_glMapBufferRange = (void *)wglGetProcAddress( "glMapBufferRange" );

    data = calloc( 1, bytes );
    data[2] = data[5] = 1.0f;
    glViewport( 0, 0, 64, 64 );
    for (way = 0; way < WAYS; way++)
    {
        if (argc > 3 && strcmp( argv[3], names[way] )) continue;
        if (way == MAP_RANGE && !p_glMapBufferRange) { printf( "map-bench map-range: no glMapBufferRange\n" ); continue; }
        good &= run( way, rounds, bytes, data );
    }
    printf( "result: %s\n", good ? "ok" : "failed" );
    wglMakeCurrent( NULL, NULL );
    wglDeleteContext( context );
    return good ? 0 : 1;
}
