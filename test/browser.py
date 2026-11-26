#!/usr/bin/env python3
"""Exercise the packaged frontend in an isolated Chrome profile."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from queue import Queue
from threading import Thread

from browser_runtime import chrome

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / '.release/android-web'


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/checks':
            super().do_GET()
            return
        page = (ROOT / 'test/browser.html').read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def do_POST(self):
        if self.path != '/checks/result':
            self.send_error(404)
            return
        length = int(self.headers['Content-Length'])
        self.server.results.put(json.loads(self.rfile.read(length)))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_):
        pass


def main():
    if not (WEB / 'index.html').is_file():
        raise SystemExit('Run npm --prefix web run build first.')
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=WEB)) as server:
        server.results = Queue()
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with chrome(f'http://127.0.0.1:{server.server_port}/checks'):
                result = server.results.get(timeout=65)
            print(result['report'])
            assert result['status'] == 'passed'
        finally:
            server.shutdown()


if __name__ == '__main__':
    main()
