/*
 * Presents Direct3D 9 frames in a window: a device on a window of its own, cleared to a colour
 * and presented a number of times.
 *
 *   d3d9_window_test.exe [frames, default 60]
 *
 * Prints one line, e.g.
 *   d3d9 window: mtld3d 1, device 0, 640x360, presented 60/60
 * and exits 0 when the device was created and every Present() succeeded. check-overlay.sh runs
 * it with Steam's overlay library loaded: the library looks at the layer of a window that is on
 * the screen, so the window here is shown (it takes the focus for a few seconds).
 *
 * Built for x86_64 with the mingw compiler: -ld3d9 -luser32.
 *
 * Copyright (C) 2026 Ethan Hurst. GPL-3.0-or-later, see LICENSE.protium.
 */
#define COBJMACROS
#include <stdio.h>
#include <stdlib.h>
#include <windows.h>
#include <d3d9.h>

#define WIDTH   640
#define HEIGHT  360

static void pump(void)
{
    MSG msg;
    while (PeekMessageA( &msg, 0, 0, 0, PM_REMOVE )) DispatchMessageA( &msg );
}

int main( int argc, char **argv )
{
    int frames = argc > 1 ? atoi( argv[1] ) : 60, presented = 0, i;
    D3DPRESENT_PARAMETERS pp = { 0 };
    IDirect3DDevice9 *device = NULL;
    WNDCLASSA cls = { 0 };
    IDirect3D9 *d3d;
    HRESULT hr;
    HWND hwnd;

    cls.lpfnWndProc = DefWindowProcA;
    cls.hInstance = GetModuleHandleA( NULL );
    cls.hCursor = LoadCursorA( 0, (const char *)IDC_ARROW );
    cls.lpszClassName = "d3d9_window_test";
    RegisterClassA( &cls );
    hwnd = CreateWindowExA( 0, "d3d9_window_test", "d3d9_window_test", WS_POPUP | WS_VISIBLE,
                            160, 160, WIDTH, HEIGHT, 0, 0, cls.hInstance, NULL );
    if (!hwnd)
    {
        printf( "d3d9 window: CreateWindowEx failed, error %lu\n", GetLastError() );
        return 1;
    }
    pump();

    if (!(d3d = Direct3DCreate9( D3D_SDK_VERSION )))
    {
        printf( "d3d9 window: Direct3DCreate9 failed\n" );
        return 1;
    }
    pp.Windowed = TRUE;
    pp.SwapEffect = D3DSWAPEFFECT_DISCARD;
    pp.BackBufferWidth = WIDTH;
    pp.BackBufferHeight = HEIGHT;
    pp.BackBufferFormat = D3DFMT_X8R8G8B8;
    pp.BackBufferCount = 1;
    pp.hDeviceWindow = hwnd;
    pp.PresentationInterval = D3DPRESENT_INTERVAL_ONE;
    hr = IDirect3D9_CreateDevice( d3d, D3DADAPTER_DEFAULT, D3DDEVTYPE_HAL, hwnd,
                                  D3DCREATE_HARDWARE_VERTEXPROCESSING, &pp, &device );
    if (FAILED( hr ))
    {
        printf( "d3d9 window: mtld3d %d, device %08lx\n", GetModuleHandleA( "mtld3d.dll" ) != NULL, (unsigned long)hr );
        return 1;
    }

    for (i = 0; i < frames; i++)
    {
        IDirect3DDevice9_Clear( device, 0, NULL, D3DCLEAR_TARGET, D3DCOLOR_XRGB( 0x33, 0x66, 0xcc ), 1.0f, 0 );
        IDirect3DDevice9_BeginScene( device );
        IDirect3DDevice9_EndScene( device );
        if (SUCCEEDED( IDirect3DDevice9_Present( device, NULL, NULL, NULL, NULL ) )) presented++;
        pump();
    }

    printf( "d3d9 window: mtld3d %d, device 0, %dx%d, presented %d/%d\n",
            GetModuleHandleA( "mtld3d.dll" ) != NULL, WIDTH, HEIGHT, presented, frames );
    fflush( stdout );
    IDirect3DDevice9_Release( device );
    IDirect3D9_Release( d3d );
    DestroyWindow( hwnd );
    return presented == frames ? 0 : 1;
}
