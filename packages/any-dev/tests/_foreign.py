"""A process that knows nothing of any_dev, as a docker container or a Vite `--host` would be.

`_foreign.py bind HOST PORT OPTION` tries one bind and prints `bound` or `refused <errno name>`; OPTION is plain, reuseaddr or reuseport.
`_foreign.py listen HOST PORT` listens with SO_REUSEADDR (PORT 0 picks one), prints `ready PORT`, answers `foreign-ok`, ends at stdin EOF.
"""

import errno
import socket
import sys
import threading

mode, host, port = sys.argv[1], sys.argv[2], int(sys.argv[3])
family = socket.AF_INET6 if ":" in host else socket.AF_INET
sock = socket.socket(family, socket.SOCK_STREAM)
if mode == "bind":
    option = sys.argv[4]
    if option == "reuseaddr":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if option == "reuseport":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    try:
        sock.bind((host, port))
    except OSError as exc:
        print("refused", errno.errorcode.get(exc.errno or 0, exc.errno), flush=True)
    else:
        print("bound", flush=True)
else:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    sock.listen(8)

    def _serve() -> None:
        while True:
            conn, _ = sock.accept()
            conn.recv(1024)
            conn.sendall(b"HTTP/1.0 200 OK\r\n\r\nforeign-ok")
            conn.close()

    threading.Thread(target=_serve, daemon=True).start()
    print("ready", sock.getsockname()[1], flush=True)
    sys.stdin.read()
