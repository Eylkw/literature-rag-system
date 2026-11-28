import http.server
import socketserver
from pathlib import Path


class ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


class NoCacheRequestHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    handler = lambda *args, **kwargs: NoCacheRequestHandler(
        *args, directory=str(root), **kwargs
    )
    with ReusableTCPServer(("0.0.0.0", 3202), handler) as httpd:
        print("PageIndex frontend running on http://0.0.0.0:3202")
        httpd.serve_forever()
