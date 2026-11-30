/*
 * A large upload the way a program does it that brings its own HTTP and TLS and uses Winsock for
 * nothing but the socket: a non-blocking TCP socket, send() in pieces the size of a TLS record,
 * and select() when send() would block. Rockstar's Social Club library uploads a save game so.
 *
 *   sock_upload_test <port> <bytes> <mode>      (the server: slow_upload_server.py)
 *
 * mode 0: send until WSAEWOULDBLOCK, then select() for writing, a second at a time
 * mode 1: select() for reading, writing and errors before every send
 * mode 2: as 0, with the socket made non-blocking before connect()
 *
 * Wine takes what did not fit into the socket's buffer and sends it in the background (Proton's
 * "Avoid short writes on nonblocking sockets"). That background send's status block was at an
 * address that is not aligned, where arm64 faults on the store-release that writes the status:
 * the thread ended inside ntdll, without a word in the program. Here that shows as no line at
 * all. Prints one line: "done ..." with the server's answer, or "STALL ...".
 *
 * Build: x86_64-w64-mingw32-clang -O2 -o sock_upload_test.exe sock_upload_test.c -lws2_32
 *
 * Copyright (C) 2026 Ethan Hurst. GPL-3.0-or-later, see LICENSE.protium.
 */
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>

int main( int argc, char *argv[] )
{
    WSADATA wsa;
    struct sockaddr_in addr = {0};
    static char buf[16413];
    unsigned long on = 1;
    long long total, sent = 0;
    int mode, n, blocks = 0, selects = 0, empty_selects = 0, partial = 0, snd = 0, len = sizeof(snd);
    DWORD start, last_progress;
    SOCKET s;

    if (argc != 4) return 2;
    total = atoll( argv[2] );
    mode = atoi( argv[3] );
    WSAStartup( MAKEWORD(2, 2), &wsa );
    s = socket( AF_INET, SOCK_STREAM, IPPROTO_TCP );
    addr.sin_family = AF_INET;
    addr.sin_port = htons( atoi( argv[1] ) );
    addr.sin_addr.s_addr = inet_addr( "127.0.0.1" );
    if (mode == 2) ioctlsocket( s, FIONBIO, &on );
    if (connect( s, (struct sockaddr *)&addr, sizeof(addr) ) && WSAGetLastError() != WSAEWOULDBLOCK)
    {
        printf( "connect failed %d\n", WSAGetLastError() );
        return 1;
    }
    if (mode == 2)
    {
        fd_set w, e;
        struct timeval tv = {10, 0};
        FD_ZERO( &w ); FD_SET( s, &w ); FD_ZERO( &e ); FD_SET( s, &e );
        n = select( 0, NULL, &w, &e, &tv );
        if (n <= 0 || !FD_ISSET( s, &w )) { printf( "connect not completed: select %d\n", n ); return 1; }
    }
    else ioctlsocket( s, FIONBIO, &on );
    getsockopt( s, SOL_SOCKET, SO_SNDBUF, (char *)&snd, &len );
    memset( buf, 'u', sizeof(buf) );
    start = last_progress = GetTickCount();

    while (sent < total)
    {
        int want = (total - sent) < (long long)sizeof(buf) ? (int)(total - sent) : (int)sizeof(buf);
        if (mode == 1)
        {
            fd_set r, w, e;
            struct timeval tv = {1, 0};
            FD_ZERO( &r ); FD_SET( s, &r ); FD_ZERO( &w ); FD_SET( s, &w ); FD_ZERO( &e ); FD_SET( s, &e );
            n = select( 0, &r, &w, &e, &tv );
            selects++;
            if (n == SOCKET_ERROR) { printf( "select failed %d at %lld\n", WSAGetLastError(), sent ); return 1; }
            if (!n || !FD_ISSET( s, &w ))
            {
                empty_selects++;
                if (GetTickCount() - last_progress > 20000) goto stall;
                continue;
            }
        }
        n = send( s, buf, want, 0 );
        if (n > 0)
        {
            if (n < want) partial++;
            sent += n;
            last_progress = GetTickCount();
            continue;
        }
        if (WSAGetLastError() != WSAEWOULDBLOCK) { printf( "send failed %d at %lld\n", WSAGetLastError(), sent ); return 1; }
        blocks++;
        if (mode != 1)
        {
            fd_set w, e;
            struct timeval tv = {1, 0};
            FD_ZERO( &w ); FD_SET( s, &w ); FD_ZERO( &e ); FD_SET( s, &e );
            n = select( 0, NULL, &w, &e, &tv );
            selects++;
            if (n == SOCKET_ERROR) { printf( "select failed %d at %lld\n", WSAGetLastError(), sent ); return 1; }
            if (!n) empty_selects++;
        }
        if (GetTickCount() - last_progress > 20000) goto stall;
    }
    {   /* the answer */
        fd_set r;
        struct timeval tv = {20, 0};
        char answer[16] = {0};
        FD_ZERO( &r ); FD_SET( s, &r );
        n = select( 0, &r, NULL, NULL, &tv );
        if (n == 1) n = recv( s, answer, sizeof(answer) - 1, 0 );
        printf( "done mode %d: sent %lld in %.1f s, sndbuf %d, would-block %d, partial %d, selects %d (%d empty), answer %s",
                mode, sent, (GetTickCount() - start) / 1000.0, snd, blocks, partial, selects, empty_selects,
                n > 0 ? answer : "(none)\n" );
    }
    closesocket( s );
    return 0;
stall:
    printf( "STALL mode %d: %lld of %lld sent, nothing for 20 s; sndbuf %d, would-block %d, partial %d, selects %d (%d empty)\n",
            mode, sent, total, snd, blocks, partial, selects, empty_selects );
    return 3;
}
