import http.server
import os
import socket
import sys
from typing import override

mode, fd = sys.argv[1], int(sys.argv[2])


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"holder-ok")

    @override
    def log_message(self, format: str, *args: object) -> None:
        pass


def _open_above_stdio() -> list[int]:
    found = []
    for number in range(3, 256):
        try:
            os.fstat(number)
        except OSError:
            continue
        found.append(number)
    return found


if mode == "fds":
    print(_open_above_stdio(), flush=True)
else:
    listener = socket.socket(fileno=fd)
    server = http.server.HTTPServer(listener.getsockname(), _Handler, bind_and_activate=False)
    server.socket.close()
    server.socket = listener
    server.serve_forever()
