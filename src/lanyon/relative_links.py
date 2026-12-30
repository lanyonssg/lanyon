"""Keeps relative links working in a page that isn't served from its source file's folder.

docs/preview.md can show diagram.png, which is next to it. But the page's
address is /docs/preview/, where a browser would look for
/docs/preview/diagram.png. So once a page has its layout, its relative links are
changed to lead to the same place from its address: ../diagram.png.

A link to another page can use the name of its source file (setup.md), or the
name it would have without pretty links (setup.html). Both become a link to that
page's address.

Links that start with / or a scheme are left alone, and so is everything in
scripts, comments and PHP code.
"""
import posixpath
import re
from html import escape, unescape
from urllib.parse import unquote

from .prettify import SERVER_TYPES

HTML_TYPES = (".html", ".htm", ".xhtml", *SERVER_TYPES)

# Server code can contain quotes and `>`, so it is matched as a unit.
_CODE = r"<[?%](?:(?![?%]>).)*[?%]>"
_QUOTED = rf""""(?:{_CODE}|[^"<]|<(?![?%]))*"|'(?:{_CODE}|[^'<]|<(?![?%]))*'"""
_ATTRS = rf"""(?:{_CODE}|{_QUOTED}|[^"'<>]|<(?![?%]))*"""

# The first alternatives match text that only looks like it contains links.
_TOKEN = re.compile(
    rf"""
      <!--.*?-->
    | <!\[CDATA\[.*?\]\]>
    | <[?%].*?(?:[?%]>|\Z)
    | <(?P<raw>script|style|textarea|title)\b(?P<raw_attrs>{_ATTRS})>(?P<body>.*?)(?=</(?P=raw)\s*>|\Z)
    | <(?P<tag>[a-z][^\s/<>]*)(?P<attrs>{_ATTRS})>
    """,
    re.IGNORECASE | re.DOTALL | re.VERBOSE,
)
_ATTR = re.compile(
    rf"""{_CODE}|(?P<name>[^\s"'<>/=]+)(?P<equals>\s*=\s*)(?P<value>{_QUOTED}|[^\s"'<>]+)""",
    re.DOTALL,
)
_URL_ATTRS = {"href", "src", "poster", "action", "formaction", "cite", "xlink:href"}
_SRCSET_ATTRS = {"srcset", "imagesrcset"}
_SRCSET_URL = re.compile(r"(?:(?<=,)|^)(\s*)([^\s,]\S*[^\s,]|[^\s,])")
_CSS_URL = re.compile(r"""(url\(\s*)(["']?)([^"'()]+)\2(?=\s*\))""", re.IGNORECASE)
_NOT_RELATIVE = re.compile(r"[a-z][a-z0-9+.-]*:|[/\\?#]|\Z", re.IGNORECASE)


def index_addresses(files: dict[str, tuple[str, str, str]]) -> dict[str, str]:
    """{path a link can use: address}.

    files is {source path: (path it is written to, that path without pretty links, address)}.
    """
    known = {}
    # Files that exist come first: other.html is that file, even if other.md could be meant.
    for out, _, address in files.values():
        known.setdefault(out, address)
        if posixpath.basename(out).startswith("index."):
            known.setdefault(posixpath.dirname(out) + "/", address)
    for rel, (_, _, address) in files.items():
        known.setdefault(rel, address)
    for _, plain, address in files.values():
        known.setdefault(plain, address)
    return known


def fix_links(html: str, rel: str, address: str, pretty: bool, known: dict[str, str]) -> str:
    """Change the relative links in a page.

    rel is its source file. pretty means that its address is a pretty link, and
    not one that was set with `uri`.
    """
    def fix(url: str) -> str:
        return _fix(url, rel, address, pretty, known)

    def fix_css(css: str) -> str:
        return _CSS_URL.sub(lambda m: m[1] + m[2] + fix(m[3].strip()) + m[2], css)

    def fix_attr(match: re.Match) -> str:
        name = (match["name"] or "").lower()
        if name not in _URL_ATTRS | _SRCSET_ATTRS | {"style"}:
            return match[0]
        value = match["value"]
        mark = value[0] if value[0] in "\"'" else ""
        old = unescape(value[1:-1] if mark else value)
        if "<?" in old or "<%" in old:  # filled in by the server
            return match[0]
        if name in _SRCSET_ATTRS:
            new = old if "data:" in old else _SRCSET_URL.sub(lambda m: m[1] + fix(m[2]), old)
        else:
            new = fix_css(old) if name == "style" else fix(old.strip())
        if new == old.strip():
            return match[0]
        return f"{match['name']}{match['equals']}{mark}{escape(new)}{mark}"

    def fix_token(match: re.Match) -> str:
        if match["raw"]:
            body = fix_css(match["body"]) if match["raw"].lower() == "style" else match["body"]
            return f"<{match['raw']}{_ATTR.sub(fix_attr, match['raw_attrs'])}>{body}"
        if match["tag"]:
            return f"<{match['tag']}{_ATTR.sub(fix_attr, match['attrs'])}>"
        return match[0]

    if any((m["tag"] or "").lower() == "base" and "href" in m["attrs"].lower() for m in _TOKEN.finditer(html)):
        return html  # the page says itself what its links are relative to
    return _TOKEN.sub(fix_token, html)


def _fix(url: str, rel: str, address: str, pretty: bool, known: dict[str, str]) -> str:
    if _NOT_RELATIVE.match(url):
        return url
    path, rest = re.fullmatch(r"([^?#]*)(.*)", url, re.DOTALL).groups()
    from_source, in_browser = _resolve(rel, path), _resolve(unquote(address).lstrip("/"), path)
    # A page with a `uri` of its own may have links written for that address.
    first, second = (from_source, in_browser) if pretty else (in_browser, from_source)
    target = known.get(first) or known.get(second)
    if target:
        works = (unquote(target).lstrip("/") or "/") == in_browser
        return url if works else _relative(target, address) + rest
    if not pretty or unquote(address) == _folder(rel):
        return url
    # Nothing in the site that we know of, such as a file that is added later.
    return "../" + url.removeprefix("./")


def _folder(rel: str) -> str:
    folder = posixpath.dirname(rel)
    return f"/{folder}/" if folder else "/"


def _resolve(base: str, path: str) -> str:
    """The path that a link in the file or folder at base leads to, without a / in front."""
    joined = posixpath.join(posixpath.dirname(base), unquote(path))
    resolved = posixpath.normpath(joined)
    if resolved == ".":
        return "/"
    is_folder = joined.endswith("/") or posixpath.basename(joined) in (".", "..")
    return resolved + "/" if is_folder else resolved


def _relative(target: str, address: str) -> str:
    folder = posixpath.dirname(address) or "/"
    link = posixpath.relpath(target, folder)
    if target.endswith("/"):
        link += "/"
    return "./" + link if ":" in link.split("/")[0] else link
