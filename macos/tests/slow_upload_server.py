#!/usr/bin/env python3
"""The server for sock_upload_test.exe: takes uploads of a known size on 127.0.0.1, reading at a
set rate with one long pause, so that the client's socket buffer fills and its sends come up
short, and answers each with "OK <bytes>".

    slow_upload_server.py <bytes a second> <pause after this many bytes> <seconds of pause> <bytes of an upload>

Prints the port it listens on, then serves until it is ended.

Copyright (C) 2026 Ethan Hurst. GPL-3.0-or-later, see LICENSE.protium.
"""
import socket
import sys
import time

rate, pause_at, pause, want = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]), int(sys.argv[4])
srv = socket.socket()
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("127.0.0.1", 0))
srv.listen(4)
print(srv.getsockname()[1], flush=True)
while True:
    c, _ = srv.accept()
    c.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
    got, paused = 0, False
    while got < want:
        d = c.recv(min(8192, want - got))
        if not d:
            break
        got += len(d)
        if not paused and got >= pause_at:
            paused = True
            time.sleep(pause)
        time.sleep(len(d) / rate)
    try:
        c.sendall(b"OK %d\n" % got)
    except OSError:
        pass
    c.close()
