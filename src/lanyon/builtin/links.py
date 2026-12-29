"""Links: relative_url and absolute_url, from `url` and `baseurl` in _config.yml."""
import re
from urllib.parse import quote

from .values import get, is_nil, to_text

HAS_HOST = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|//")
# Everything with a meaning in a URL, and % so that nothing is escaped twice.
URL_CHARS = "%/:?#[]@!$&'()*+,;=~"


def register_filters(env):
    def setting(name: str) -> str:
        # Looked up on each call, since a before_build hook can replace `site`.
        return to_text(env.globals["site"].get(name))

    def relative_url(value):
        """/about.html -> /baseurl/about.html"""
        url = _url(value)
        if is_nil(url) or HAS_HOST.match(str(url)):
            return url
        path = _with_slash(setting("baseurl").strip("/")) + _with_slash(str(url))
        return quote(path, safe=URL_CHARS)

    def absolute_url(value):
        """/about.html -> https://example.com/baseurl/about.html"""
        url = _url(value)
        if is_nil(url) or HAS_HOST.match(str(url)):
            return url
        return setting("url").rstrip("/") + relative_url(url)

    env.filters["relative_url"] = relative_url
    env.filters["absolute_url"] = absolute_url


def _url(value):
    """A page can be passed instead of its URL."""
    return get(value, "url") if isinstance(value, dict) else value


def _with_slash(path: str) -> str:
    return "/" + path if path and not path.startswith("/") else path
