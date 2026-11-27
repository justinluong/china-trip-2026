"""Live-reload preview: rebuild on every save and refresh open pages.

    uv run scripts/dev.py              private build on localhost only
    uv run scripts/dev.py --public     sanitised build
    uv run scripts/dev.py --lan        also reachable from a phone on the same wifi

Watches app/, data/ and private/. The dev build has no offline cache, so a
reload always shows the latest save. Test offline behaviour with serve-private.
"""

import argparse
import importlib
import socket
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import build as builder
from build import DIST, ROOT

WATCH = [ROOT / "app", ROOT / "data", ROOT / "private", ROOT / "scripts"]
POLL_SECONDS = 0.3


class State:
    build_id = ""
    changed = threading.Condition()


def snapshot() -> dict[Path, float]:
    return {
        p: p.stat().st_mtime
        for d in WATCH
        if d.exists()
        for p in d.rglob("*")
        if p.is_file() and ".doc-cache" not in p.parts
    }


def rebuild(private: bool) -> None:
    try:
        importlib.reload(builder)  # pick up edits to build.py without a restart
        build_id = builder.build(private=private, dev=True)
    except SystemExit as err:
        print(f"build failed: {err}")
        return
    except (ValueError, KeyError, TypeError, OSError) as err:  # e.g. a half-saved JSON file
        print(f"build failed: {type(err).__name__}: {err}")
        return
    with State.changed:
        State.build_id = build_id
        State.changed.notify_all()


def watch(private: bool) -> None:
    seen = snapshot()
    while True:
        time.sleep(POLL_SECONDS)
        now = snapshot()
        if now != seen:
            seen = now
            rebuild(private)


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path != "/__events":
            super().do_GET()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        sent = State.build_id
        try:
            while True:
                with State.changed:
                    State.changed.wait(timeout=15)
                    current = State.build_id
                if current != sent:
                    sent = current
                    self.wfile.write(b"data: reload\n\n")
                else:
                    self.wfile.write(b": keep-alive\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            return

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return


def lan_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 80))
        return s.getsockname()[0]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--public", action="store_true", help="sanitised build instead of private")
    parser.add_argument("--lan", action="store_true", help="listen on the local network too")
    parser.add_argument("--port", type=int, default=8028)
    args = parser.parse_args()
    private = not args.public

    rebuild(private)
    threading.Thread(target=watch, args=(private,), daemon=True).start()
    host = "0.0.0.0" if args.lan else "127.0.0.1"
    server = ThreadingHTTPServer((host, args.port), partial(Handler, directory=str(DIST / "dev")))
    server.daemon_threads = True
    print(f"serving {'private' if private else 'public'} dev build at http://localhost:{args.port}")
    if args.lan:
        print(f"on your phone, same wifi: http://{lan_ip()}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
