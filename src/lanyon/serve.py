"""Minimal dev HTTP server for the build output directory."""
import functools
import http.server


class Handler(http.server.SimpleHTTPRequestHandler):
    """Serves the site at its baseurl, as well as at /."""

    def __init__(self, *args, baseurl: str = "", **kwargs) -> None:
        self.baseurl = baseurl
        super().__init__(*args, **kwargs)

    def translate_path(self, path: str) -> str:
        if self.baseurl and path.startswith(self.baseurl + "/"):
            path = path[len(self.baseurl):]
        return super().translate_path(path)


def serve_dir(out_dir: str, host: str = "127.0.0.1", port: int = 8000, baseurl: str = "") -> None:
    baseurl = "/" + baseurl.strip("/") if baseurl.strip("/") else ""
    handler = functools.partial(Handler, directory=out_dir, baseurl=baseurl)
    with http.server.ThreadingHTTPServer((host, port), handler) as httpd:
        print(f"serving {out_dir} at http://{host}:{port}{baseurl}/")
        httpd.serve_forever()
