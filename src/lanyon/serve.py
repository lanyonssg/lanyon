"""Minimal dev HTTP server for the build output directory."""
import functools
import http.server
import os


class Handler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path: str) -> str:
        """Serve /about from about.html, which is where a page with that uri is written."""
        found = super().translate_path(path)
        if not os.path.exists(found) and os.path.isfile(found + ".html"):
            return found + ".html"
        return found


def serve_dir(out_dir: str, host: str = "127.0.0.1", port: int = 8000) -> None:
    handler = functools.partial(Handler, directory=out_dir)
    with http.server.ThreadingHTTPServer((host, port), handler) as httpd:
        print(f"serving {out_dir} at http://{host}:{port}/")
        httpd.serve_forever()
