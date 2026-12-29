"""Page data: the `page` variable, and the `site.pages` list of every page.

Follows Jekyll: a page is a published file with a front matter block (theme
assets included), and `site.pages` is sorted by filename. Each page is its
front matter plus these attributes, which win over front matter keys of the
same name:

    content  the source after the front matter, before rendering
    name     filename, e.g. "about.md"
    path     path relative to srcdir, e.g. "docs/about.md"
    url      where the page is served, e.g. "/docs/about.html"; "/docs/" for
             docs/index.html
    dir      the directory part of url, e.g. "/docs/"

`url` has the extension the file is written with, which a plugin converting
its file type may have changed. A plugin can also set `url`, which moves the
page (see output_path).
"""
import hashlib
from pathlib import Path, PurePath
from urllib.parse import quote, unquote

from .associations import Associations
from .frontmatter import DELIM, parse_front_matter


def page_url(out_rel: str) -> str:
    """The URL that serves a file at out_rel in builddir."""
    path = PurePath(out_rel).as_posix()
    if PurePath(out_rel).name in ("index.html", "index.htm"):
        path = path[:path.rfind("/") + 1]
    return "/" + quote(path, safe="/!$&'()*+,;=:@~")


def output_path(page: dict, default: str) -> str:
    """Where to write a page, relative to builddir: default, unless a plugin changed its url."""
    url = page.get("url")
    if url == page_url(default):
        return default
    path = unquote(str(url)).lstrip("/")
    if path == "" or path.endswith("/"):
        path += "index.html"
    elif not PurePath(path).suffix:
        path += ".html"  # `/about` is served from about.html, as in Jekyll
    if url is None or ".." in PurePath(path).parts:
        print(f"WARNING: {page.get('path')} has invalid url {url!r}, writing it to {default}")
        return default
    return str(PurePath(path))


def url_dir(url: str) -> str:
    return url[:url.rfind("/") + 1]


def make_page(rel: str, url: str, front_matter: dict, body: str) -> dict:
    return {
        **front_matter,
        "content": body,
        "name": PurePath(rel).name,
        "path": PurePath(rel).as_posix(),
        "url": url,
        "dir": url_dir(url),
    }


def read_pages(files: dict[str, Path], associations: Associations) -> dict[str, dict]:
    """Read every file that has front matter; returns {rel: page} in site.pages order."""
    pages = {}
    for rel, path in sorted(files.items(), key=lambda item: (PurePath(item[0]).name, item[0])):
        # Only pages need reading in full, not every image on every build.
        with open(path, "rb") as f:
            if f.read(len(DELIM)) != DELIM.encode():
                continue
        try:
            raw = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        front_matter, body = parse_front_matter(raw)
        if body != raw:  # it had a front matter block, even if an empty one
            pages[rel] = make_page(rel, page_url(associations.output_path(rel)), front_matter, body)
    return pages


def pages_fingerprint(pages: dict[str, dict]) -> str:
    """Hash of everything in site.pages except content.

    Any page may list the others, so incremental builds start over when this
    changes. Content is left out, or every edit would be a full rebuild.
    """
    summary = [{k: v for k, v in page.items() if k != "content"} for page in pages.values()]
    return hashlib.sha256(repr(summary).encode("utf-8", "surrogatepass")).hexdigest()
