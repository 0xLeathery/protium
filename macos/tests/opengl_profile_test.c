/*
 * Asks WGL for OpenGL contexts newer than macOS's own OpenGL gives with the old functions kept:
 * 3.3 in the core profile (what Proton's fullscreen scaling shader needs) and 4.5 in the
 * compatibility profile (what DOOM (2016)'s OpenGL mode asks for).
 *
 *   opengl_profile_test.exe
 *
 * With each context it clears a framebuffer object and reads the colour back, then draws a
 * triangle that covers it with a GLSL 3.30 shader and reads that back. The window is never
 * shown, so no Mac window appears. Prints one line per context, e.g.
 *   profile core 3.3: version "4.6 (Core Profile) Mesa ...", clear 3366cc, triangle cc6633
 * or the step that failed, and "result: N of 2"; exits 0 when both drew rightly.
 *
 * Built for x86_64 or i686 with the mingw compiler: -lopengl32 -lgdi32 -luser32.
 */
#include <windows.h>
#include <GL/gl.h>
#include <stdio.h>

#define WGL_CONTEXT_MAJOR_VERSION_ARB             0x2091
#define WGL_CONTEXT_MINOR_VERSION_ARB             0x2092
#define WGL_CONTEXT_PROFILE_MASK_ARB              0x9126
#define WGL_CONTEXT_CORE_PROFILE_BIT_ARB          0x0001
#define WGL_CONTEXT_COMPATIBILITY_PROFILE_BIT_ARB 0x0002
#define GL_FRAMEBUFFER          0x8D40
#define GL_COLOR_ATTACHMENT0    0x8CE0
#define GL_FRAMEBUFFER_COMPLETE 0x8CD5
#define GL_VERTEX_SHADER        0x8B31
#define GL_FRAGMENT_SHADER      0x8B30
#define GL_COMPILE_STATUS       0x8B81
#define GL_LINK_STATUS          0x8B82
#define GL_RGBA8                0x8058

typedef char GLchar;
static HGLRC (APIENTRY *p_wglCreateContextAttribsARB)(HDC, HGLRC, const int *);
static void (APIENTRY *p_glGenFramebuffers)(GLsizei, GLuint *);
static void (APIENTRY *p_glBindFramebuffer)(GLenum, GLuint);
static void (APIENTRY *p_glFramebufferTexture2D)(GLenum, GLenum, GLenum, GLuint, GLint);
static GLenum (APIENTRY *p_glCheckFramebufferStatus)(GLenum);
static GLuint (APIENTRY *p_glCreateShader)(GLenum);
static void (APIENTRY *p_glShaderSource)(GLuint, GLsizei, const GLchar *const *, const GLint *);
static void (APIENTRY *p_glCompileShader)(GLuint);
static void (APIENTRY *p_glGetShaderiv)(GLuint, GLenum, GLint *);
static GLuint (APIENTRY *p_glCreateProgram)(void);
static void (APIENTRY *p_glAttachShader)(GLuint, GLuint);
static void (APIENTRY *p_glLinkProgram)(GLuint);
static void (APIENTRY *p_glGetProgramiv)(GLuint, GLenum, GLint *);
static void (APIENTRY *p_glUseProgram)(GLuint);
static void (APIENTRY *p_glGenVertexArrays)(GLsizei, GLuint *);
static void (APIENTRY *p_glBindVertexArray)(GLuint);

static int load( void )
{
#define LOAD(name) if (!(p_##name = (void *)wglGetProcAddress( #name ))) { printf( "no %s\n", #name ); return 0; }
    LOAD(glGenFramebuffers) LOAD(glBindFramebuffer) LOAD(glFramebufferTexture2D) LOAD(glCheckFramebufferStatus)
    LOAD(glCreateShader) LOAD(glShaderSource) LOAD(glCompileShader) LOAD(glGetShaderiv) LOAD(glCreateProgram)
    LOAD(glAttachShader) LOAD(glLinkProgram) LOAD(glGetProgramiv) LOAD(glUseProgram) LOAD(glGenVertexArrays)
    LOAD(glBindVertexArray)
#undef LOAD
    return 1;
}

static GLuint shader( GLenum type, const char *text )
{
    GLuint s = p_glCreateShader( type );
    GLint ok = 0;

    p_glShaderSource( s, 1, &text, NULL );
    p_glCompileShader( s );
    p_glGetShaderiv( s, GL_COMPILE_STATUS, &ok );
    return ok ? s : 0;
}

static int draw( void )
{
    static const char *vs = "#version 330\nvoid main() { vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);"
                            " gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); }\n";
    static const char *fs = "#version 330\nout vec4 c; void main() { c = vec4(0.8, 0.4, 0.2, 1.0); }\n";
    GLuint tex, fbo, vao, v, f, prog;
    unsigned char px[4] = { 0 };
    GLint ok = 0;
    int cleared;

    glGenTextures( 1, &tex );
    glBindTexture( GL_TEXTURE_2D, tex );
    glTexImage2D( GL_TEXTURE_2D, 0, GL_RGBA8, 64, 64, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL );
    p_glGenFramebuffers( 1, &fbo );
    p_glBindFramebuffer( GL_FRAMEBUFFER, fbo );
    p_glFramebufferTexture2D( GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0 );
    if (p_glCheckFramebufferStatus( GL_FRAMEBUFFER ) != GL_FRAMEBUFFER_COMPLETE) { printf( ", framebuffer incomplete\n" ); return 0; }
    glViewport( 0, 0, 64, 64 );
    glClearColor( 0.2f, 0.4f, 0.8f, 1.0f );
    glClear( GL_COLOR_BUFFER_BIT );
    glReadPixels( 32, 32, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px );
    printf( ", clear %02x%02x%02x", px[0], px[1], px[2] );
    cleared = px[0] == 0x33 && px[1] == 0x66 && px[2] == 0xcc;

    if (!(v = shader( GL_VERTEX_SHADER, vs )) || !(f = shader( GL_FRAGMENT_SHADER, fs ))) { printf( ", the GLSL 3.30 shader does not compile\n" ); return 0; }
    prog = p_glCreateProgram();
    p_glAttachShader( prog, v );
    p_glAttachShader( prog, f );
    p_glLinkProgram( prog );
    p_glGetProgramiv( prog, GL_LINK_STATUS, &ok );
    if (!ok) { printf( ", the program does not link\n" ); return 0; }
    p_glUseProgram( prog );
    p_glGenVertexArrays( 1, &vao );
    p_glBindVertexArray( vao );
    glDrawArrays( GL_TRIANGLES, 0, 3 );
    glFinish();
    px[0] = px[1] = px[2] = 0;
    glReadPixels( 32, 32, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px );
    printf( ", triangle %02x%02x%02x\n", px[0], px[1], px[2] );
    return cleared && px[0] == 0xcc && px[1] == 0x66 && px[2] == 0x33;
}

static int try( HDC hdc, const char *kind, int profile, int major, int minor )
{
    int attribs[] = { WGL_CONTEXT_MAJOR_VERSION_ARB, major, WGL_CONTEXT_MINOR_VERSION_ARB, minor,
                      WGL_CONTEXT_PROFILE_MASK_ARB, profile, 0 };
    HGLRC context = p_wglCreateContextAttribsARB( hdc, NULL, attribs );
    int good;

    printf( "profile %s %d.%d: ", kind, major, minor );
    if (!context) { printf( "no context, error %#lx\n", GetLastError() ); return 0; }
    if (!wglMakeCurrent( hdc, context )) { printf( "wglMakeCurrent failed, error %lu\n", GetLastError() ); return 0; }
    printf( "version \"%s\"", (const char *)glGetString( GL_VERSION ) );
    good = load() && draw();
    wglMakeCurrent( NULL, NULL );
    wglDeleteContext( context );
    return good;
}

int main( void )
{
    PIXELFORMATDESCRIPTOR pfd = { sizeof(pfd), 1, PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER,
                                  PFD_TYPE_RGBA, 32, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 24, 8 };
    HGLRC first;
    int format, good;
    HWND hwnd;
    HDC hdc;

    setvbuf( stdout, NULL, _IONBF, 0 );
    hwnd = CreateWindowExA( 0, "static", "opengl_profile_test", WS_OVERLAPPEDWINDOW, 0, 0, 64, 64, 0, 0, 0, NULL );
    hdc = GetDC( hwnd );
    if (!(format = ChoosePixelFormat( hdc, &pfd ))) { printf( "ChoosePixelFormat failed, error %lu\n", GetLastError() ); return 1; }
    if (!SetPixelFormat( hdc, format, &pfd )) { printf( "SetPixelFormat %d failed, error %lu\n", format, GetLastError() ); return 1; }
    /* wglCreateContextAttribsARB is only to be had from a context that is current */
    if (!(first = wglCreateContext( hdc )) || !wglMakeCurrent( hdc, first )) { printf( "no first context, error %lu\n", GetLastError() ); return 1; }
    p_wglCreateContextAttribsARB = (void *)wglGetProcAddress( "wglCreateContextAttribsARB" );
    wglMakeCurrent( NULL, NULL );
    wglDeleteContext( first );
    if (!p_wglCreateContextAttribsARB) { printf( "no wglCreateContextAttribsARB\nresult: 0 of 2\n" ); return 1; }

    good = try( hdc, "core", WGL_CONTEXT_CORE_PROFILE_BIT_ARB, 3, 3 );
    good += try( hdc, "compatibility", WGL_CONTEXT_COMPATIBILITY_PROFILE_BIT_ARB, 4, 5 );
    printf( "result: %d of 2\n", good );
    return good == 2 ? 0 : 1;
}
