/*
 * What OpenGL does Mesa's EGL give on this Mac, through Zink on a Vulkan driver? A native
 * program, no Wine and no window: it opens EGL's surfaceless display, asks for contexts of
 * each kind (whatever comes by default, the core profile, the compatibility profile), and with
 * each one it gets it says the version, clears a framebuffer object and reads the colour back,
 * then draws a triangle that covers it with a GLSL 3.30 shader and reads that back.
 *
 * Every OpenGL function is taken from eglGetProcAddress, as Wine's win32u takes them, so the
 * program links libEGL alone.
 *
 * One line per context, "context <kind>: ...", and "RESULT ..." last; exit status 0 when at
 * least one context drew both colours rightly.
 *
 * Copyright (C) 2026 Ethan Hurst. GPL-3.0-or-later, see LICENSE.protium.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <EGL/egl.h>
#include <EGL/eglext.h>

typedef unsigned int GLenum, GLuint, GLbitfield;
typedef int GLint, GLsizei;
typedef float GLfloat;
typedef char GLchar;
typedef unsigned char GLubyte;

#define GL_VENDOR 0x1F00
#define GL_RENDERER 0x1F01
#define GL_VERSION 0x1F02
#define GL_SHADING_LANGUAGE_VERSION 0x8B8C
#define GL_COLOR_BUFFER_BIT 0x4000
#define GL_TEXTURE_2D 0x0DE1
#define GL_RGBA 0x1908
#define GL_RGBA8 0x8058
#define GL_UNSIGNED_BYTE 0x1401
#define GL_FRAMEBUFFER 0x8D40
#define GL_COLOR_ATTACHMENT0 0x8CE0
#define GL_FRAMEBUFFER_COMPLETE 0x8CD5
#define GL_VERTEX_SHADER 0x8B31
#define GL_FRAGMENT_SHADER 0x8B30
#define GL_COMPILE_STATUS 0x8B81
#define GL_LINK_STATUS 0x8B82
#define GL_TRIANGLES 0x0004
#define GL_NO_ERROR 0

static const GLubyte *(*glGetString)(GLenum);
static GLenum (*glGetError)(void);
static void (*glClearColor)(GLfloat, GLfloat, GLfloat, GLfloat);
static void (*glClear)(GLbitfield);
static void (*glViewport)(GLint, GLint, GLsizei, GLsizei);
static void (*glReadPixels)(GLint, GLint, GLsizei, GLsizei, GLenum, GLenum, void *);
static void (*glGenTextures)(GLsizei, GLuint *);
static void (*glBindTexture)(GLenum, GLuint);
static void (*glTexImage2D)(GLenum, GLint, GLint, GLsizei, GLsizei, GLint, GLenum, GLenum, const void *);
static void (*glGenFramebuffers)(GLsizei, GLuint *);
static void (*glBindFramebuffer)(GLenum, GLuint);
static void (*glFramebufferTexture2D)(GLenum, GLenum, GLenum, GLuint, GLint);
static GLenum (*glCheckFramebufferStatus)(GLenum);
static GLuint (*glCreateShader)(GLenum);
static void (*glShaderSource)(GLuint, GLsizei, const GLchar *const *, const GLint *);
static void (*glCompileShader)(GLuint);
static void (*glGetShaderiv)(GLuint, GLenum, GLint *);
static void (*glGetShaderInfoLog)(GLuint, GLsizei, GLsizei *, GLchar *);
static GLuint (*glCreateProgram)(void);
static void (*glAttachShader)(GLuint, GLuint);
static void (*glLinkProgram)(GLuint);
static void (*glGetProgramiv)(GLuint, GLenum, GLint *);
static void (*glUseProgram)(GLuint);
static void (*glGenVertexArrays)(GLsizei, GLuint *);
static void (*glBindVertexArray)(GLuint);
static void (*glDrawArrays)(GLenum, GLint, GLsizei);
static void (*glFinish)(void);

static int load(void)
{
#define LOAD(name) if (!(name = (void *)eglGetProcAddress(#name))) { printf("no %s\n", #name); return 0; }
    LOAD(glGetString) LOAD(glGetError) LOAD(glClearColor) LOAD(glClear) LOAD(glViewport) LOAD(glReadPixels)
    LOAD(glGenTextures) LOAD(glBindTexture) LOAD(glTexImage2D) LOAD(glGenFramebuffers) LOAD(glBindFramebuffer)
    LOAD(glFramebufferTexture2D) LOAD(glCheckFramebufferStatus) LOAD(glCreateShader) LOAD(glShaderSource)
    LOAD(glCompileShader) LOAD(glGetShaderiv) LOAD(glGetShaderInfoLog) LOAD(glCreateProgram) LOAD(glAttachShader)
    LOAD(glLinkProgram) LOAD(glGetProgramiv) LOAD(glUseProgram) LOAD(glGenVertexArrays) LOAD(glBindVertexArray)
    LOAD(glDrawArrays) LOAD(glFinish)
#undef LOAD
    return 1;
}

static GLuint shader(GLenum type, const char *text)
{
    GLuint s = glCreateShader(type);
    GLint ok = 0;
    char log[400] = "";

    glShaderSource(s, 1, &text, NULL);
    glCompileShader(s);
    glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
    if (ok) return s;
    glGetShaderInfoLog(s, sizeof(log) - 1, NULL, log);
    for (char *p = log; *p; p++) if (*p == '\n') *p = ' ';
    printf(" shader: %s;", log);
    return 0;
}

/* The clear, then the triangle of a GLSL 3.30 shader: 1 when both colours came back. */
static int draw(void)
{
    static const char *vs = "#version 330\nvoid main() { vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);"
                            " gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); }\n";
    static const char *fs = "#version 330\nout vec4 c; void main() { c = vec4(0.8, 0.4, 0.2, 1.0); }\n";
    GLuint tex, fbo, vao, v, f, prog;
    GLubyte px[4] = {0};
    GLint ok = 0;
    int cleared;

    glGenTextures(1, &tex);
    glBindTexture(GL_TEXTURE_2D, tex);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 64, 64, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glGenFramebuffers(1, &fbo);
    glBindFramebuffer(GL_FRAMEBUFFER, fbo);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0);
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) { printf(" framebuffer incomplete;"); return 0; }
    glViewport(0, 0, 64, 64);
    glClearColor(0.2f, 0.4f, 0.8f, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT);
    glReadPixels(32, 32, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px);
    printf(" clear %02x%02x%02x;", px[0], px[1], px[2]);
    cleared = px[0] == 0x33 && px[1] == 0x66 && px[2] == 0xcc;

    if (!(v = shader(GL_VERTEX_SHADER, vs)) || !(f = shader(GL_FRAGMENT_SHADER, fs))) return 0;
    prog = glCreateProgram();
    glAttachShader(prog, v);
    glAttachShader(prog, f);
    glLinkProgram(prog);
    glGetProgramiv(prog, GL_LINK_STATUS, &ok);
    if (!ok) { printf(" program does not link;"); return 0; }
    glUseProgram(prog);
    glGenVertexArrays(1, &vao);
    glBindVertexArray(vao);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    glFinish();
    memset(px, 0, sizeof(px));
    glReadPixels(32, 32, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px);
    printf(" triangle %02x%02x%02x; error %#x", px[0], px[1], px[2], glGetError());
    return cleared && px[0] == 0xcc && px[1] == 0x66 && px[2] == 0x33;
}

/* One context: profile 0 is "ask for nothing", else the EGL profile bit with a version. */
static int try(EGLDisplay dpy, EGLConfig config, const char *kind, EGLint profile, int major, int minor)
{
    EGLint attribs[] = {EGL_CONTEXT_MAJOR_VERSION, major, EGL_CONTEXT_MINOR_VERSION, minor,
                        EGL_CONTEXT_OPENGL_PROFILE_MASK, profile, EGL_NONE};
    EGLContext ctx = eglCreateContext(dpy, config, EGL_NO_CONTEXT, profile ? attribs : NULL);
    int good;

    if (ctx == EGL_NO_CONTEXT) return -1;
    if (!eglMakeCurrent(dpy, EGL_NO_SURFACE, EGL_NO_SURFACE, ctx))
    {
        printf("context %s: made, but eglMakeCurrent failed (%#x)\n", kind, eglGetError());
        eglDestroyContext(dpy, ctx);
        return 0;
    }
    if (!load()) return 0;
    if (profile) printf("context %s (asked for %d.%d): ", kind, major, minor);
    else printf("context %s: ", kind);
    printf("%s | GLSL %s | %s | %s;", glGetString(GL_VERSION), glGetString(GL_SHADING_LANGUAGE_VERSION),
           glGetString(GL_RENDERER), glGetString(GL_VENDOR));
    good = draw();
    printf("%s\n", good ? "  OK" : "  WRONG");
    eglMakeCurrent(dpy, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroyContext(dpy, ctx);
    return good;
}

int main(void)
{
    static const int versions[][2] = {{4, 6}, {4, 5}, {4, 3}, {4, 1}, {4, 0}, {3, 3}, {3, 2}, {3, 1}, {3, 0}};
    static const EGLint config_attribs[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_BIT,
                                            EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_NONE};
    EGLDisplay dpy = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, NULL, NULL);
    EGLint major, minor, count = 0;
    EGLConfig config;
    int good = 0, got, i;

    setvbuf(stdout, NULL, _IONBF, 0);
    if (dpy == EGL_NO_DISPLAY) { printf("RESULT no surfaceless display (%#x)\n", eglGetError()); return 1; }
    if (!eglInitialize(dpy, &major, &minor)) { printf("RESULT eglInitialize failed (%#x)\n", eglGetError()); return 1; }
    printf("EGL %d.%d | %s | APIs: %s\n", major, minor, eglQueryString(dpy, EGL_VENDOR), eglQueryString(dpy, EGL_CLIENT_APIS));
    printf("surfaceless contexts: %s\n", strstr(eglQueryString(dpy, EGL_EXTENSIONS), "EGL_KHR_surfaceless_context") ? "yes" : "no");
    if (!eglBindAPI(EGL_OPENGL_API)) { printf("RESULT no desktop OpenGL in this EGL (%#x)\n", eglGetError()); return 1; }
    if (!eglChooseConfig(dpy, config_attribs, &config, 1, &count) || !count) { printf("RESULT no config (%#x)\n", eglGetError()); return 1; }

    if ((got = try(dpy, config, "default", 0, 0, 0)) < 0) printf("context default: none (%#x)\n", eglGetError());
    good += got > 0;
    for (i = 0, got = -1; i < 9 && got < 0; i++)
        got = try(dpy, config, "core", EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT, versions[i][0], versions[i][1]);
    if (got < 0) printf("context core: none from 4.6 down to 3.0\n");
    good += got > 0;
    for (i = 0, got = -1; i < 9 && got < 0; i++)
        got = try(dpy, config, "compatibility", EGL_CONTEXT_OPENGL_COMPATIBILITY_PROFILE_BIT, versions[i][0], versions[i][1]);
    if (got < 0) printf("context compatibility: none from 4.6 down to 3.0\n");
    good += got > 0;

    eglTerminate(dpy);
    printf("RESULT %d of 3 kinds of context drew rightly\n", good);
    return good ? 0 : 1;
}
