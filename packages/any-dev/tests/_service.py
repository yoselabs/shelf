"""A dev service for the session tests: `--fd N` serves on an inherited socket, `--port N` binds a number, neither is a worker.

GET /healthz answers 200 (503 with --never-ready), /pid the process id, /env the DEV_* variables and PORT as JSON.
--pidfile P writes the pid; --eat MB makes that much memory resident;
--ignore-term ignores SIGTERM; --needs-file F exits 1 when F does not exist (what `before` is for).
It prints one banner line, so a log has something to show.
"""

import argparse
import http.server
import json
import os
import signal
import socket
import sys
from pathlib import Path
from typing import override

parser = argparse.ArgumentParser()
parser.add_argument("--fd", type=int)
parser.add_argument("--port", type=int)
parser.add_argument("--pidfile")
parser.add_argument("--never-ready", action="store_true")
parser.add_argument("--eat", type=int, default=0)
parser.add_argument("--needs-file")
parser.add_argument("--ignore-term", action="store_true")
args = parser.parse_args()

if args.ignore_term:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
print(f"service-banner pid {os.getpid()}", flush=True)
if args.needs_file and not Path(args.needs_file).exists():
    sys.exit("service: the file it needs is missing")
if args.pidfile:
    Path(args.pidfile).write_text(str(os.getpid()), encoding="utf-8")
eaten = bytearray(args.eat * 1024 * 1024)
for index in range(0, len(eaten), 4096):
    eaten[index] = 1  # a calloc'd block is not resident until a page is touched


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body, code = b"", 200
        if self.path == "/healthz" and args.never_ready:
            code = 503
        elif self.path == "/pid":
            body = str(os.getpid()).encode()
        elif self.path == "/env":
            body = json.dumps({k: v for k, v in os.environ.items() if k.startswith("DEV_") or k == "PORT"}).encode()
        self.send_response(code)
        self.end_headers()
        self.wfile.write(body)

    @override
    def log_message(self, format: str, *args: object) -> None:
        pass


if args.fd is None and args.port is None:
    signal.pause()  # a worker: nothing to serve, it runs until it is stopped
    sys.exit(0)
if args.fd is not None:
    listener = socket.socket(fileno=args.fd)
else:
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", args.port))
    listener.listen()
server = http.server.ThreadingHTTPServer(listener.getsockname(), _Handler, bind_and_activate=False)
server.socket.close()
server.socket = listener
server.serve_forever()
