"""Page data: the `page` variable, and the `site.pages` list of every page.

Follows Jekyll: a page is a published file with a front matter block (theme
assets included), and `site.pages` is sorted by filename. Each page is its
front matter plus these attributes, which win over front matter keys of the
same name:

    content  the source after the front matter, before rendering
    name     filename, e.g. "about.md"
    path     path relative to srcdir, e.g. "docs/about.md"
    url      where the page is served, e.g. "/docs/about.md"; "/docs/" for
             docs/index.html
    dir      the directory part of url, e.g. "/docs/"

Unlike Jekyll, `url` ignores `permalink` and keeps the source file's
extension, since that is where lanyon writes the file.
"""
import hashlib
from pathlib import Path, PurePath
from urllib.parse import quote

from .frontmatter import DELIM, parse_front_matter


def page_url(rel: str) -> str:
    path = PurePath(rel).as_posix()
    if PurePath(rel).name in ("index.html", "index.htm"):
        path = path[:path.rfind("/") + 1]
    return "/" + quote(path, safe="/!$&'()*+,;=:@~")


def make_page(rel: str, front_matter: dict, body: str) -> dict:
    url = page_url(rel)
    return {
        **front_matter,
        "content": body,
        "name": PurePath(rel).name,
        "path": PurePath(rel).as_posix(),
        "url": url,
        "dir": url[:url.rfind("/") + 1],
    }


def read_pages(files: dict[str, Path]) -> dict[str, dict]:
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
            pages[rel] = make_page(rel, front_matter, body)
    return pages


def pages_fingerprint(pages: dict[str, dict]) -> str:
    """Hash of everything in site.pages except content.

    Any page may list the others, so incremental builds start over when this
    changes. Content is left out, or every edit would be a full rebuild.
    """
    summary = [{k: v for k, v in page.items() if k != "content"} for page in pages.values()]
    return hashlib.sha256(repr(summary).encode("utf-8", "surrogatepass")).hexdigest()
