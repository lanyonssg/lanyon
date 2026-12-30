"""Minimal dev HTTP server for the build output directory."""
import functools
import http.server
import os


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, baseurl: str = "", **kwargs) -> None:
        self.baseurl = baseurl
        super().__init__(*args, **kwargs)

    def end_headers(self) -> None:
        # Without this, browsers may reuse a file without asking whether it
        # changed, such as the old theme's /assets/style.css after a switch.
        # Not `no-cache`: that compares modification times, and a copied file
        # keeps its own, which can be older than that of the file it replaced.
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def translate_path(self, path: str) -> str:
        """Serve the site at its baseurl as well as at /, and /about from about.html,
        which is where a page with that uri is written."""
        if self.baseurl and path.startswith(self.baseurl + "/"):
            path = path[len(self.baseurl):]
        found = super().translate_path(path)
        if not os.path.exists(found) and os.path.isfile(found + ".html"):
            return found + ".html"
        return found


def serve_dir(out_dir: str, host: str = "127.0.0.1", port: int = 8000, baseurl: str = "") -> None:
    baseurl = "/" + baseurl.strip("/") if baseurl.strip("/") else ""
    handler = functools.partial(Handler, directory=out_dir, baseurl=baseurl)
    with http.server.ThreadingHTTPServer((host, port), handler) as httpd:
        print(f"serving {out_dir} at http://{host}:{port}{baseurl}/")
        httpd.serve_forever()
