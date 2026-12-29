"""Page data: the `page` variable, and reading every page in the site.

A page is a published file with a front matter block (theme assets included).
Lanyon generates these attributes for each one:

    name        filename, e.g. "about.md"
    path        path relative to srcdir, e.g. "docs/about.md"
    uri         where the page is served, and so where it is written, e.g.
                "/docs/about.html"; "/docs/" for docs/index.html
    url         the same as uri (Jekyll's name for it)
    dir         the directory part of uri, e.g. "/docs/"
    collection  see page_collections.py
    date        only if the filename starts with one, e.g. 2026-12-29-hello.md

Front matter keys of the same name win, so `uri: /about/` moves the page. The
exception is `content`, which is always the source after the front matter,
before rendering.

`uri` has the extension the file is written with, which a plugin converting
its file type may have changed. A plugin can also set `uri` or `url`, which
moves the page (see sync_uri and output_path).
"""
import hashlib
from pathlib import Path, PurePath
from urllib.parse import quote, unquote

from .associations import Associations
from .page_collections import filename_date, folder_collection
from .frontmatter import DELIM, parse_front_matter


def page_url(out_rel: str) -> str:
    """The URL that serves a file at out_rel in builddir."""
    path = PurePath(out_rel).as_posix()
    if PurePath(out_rel).name in ("index.html", "index.htm"):
        path = path[:path.rfind("/") + 1]
    return "/" + quote(path, safe="/!$&'()*+,;=:@~")


def output_path(page: dict, default: str) -> str:
    """Where to write a page, relative to builddir: default, unless its uri was changed.

    An unusable uri is reset to the default one, so links to the page work.
    """
    uri = page["uri"]
    if uri == page_url(default):
        return default
    path = unquote(str(uri)).lstrip("/")
    if not isinstance(uri, str) or "://" in uri or uri.startswith("//") or ".." in PurePath(path).parts:
        print(f"WARNING: {page.get('path')} has invalid uri {uri!r}, writing it to {default}")
        page["uri"] = page_url(default)
        sync_uri(page, uri)
        return default
    if path == "" or path.endswith("/"):
        path += "index.html"
    elif not PurePath(path).suffix:
        path += ".html"  # `/about` is served from about.html, as in Jekyll
    return str(PurePath(path))


def url_dir(url: str) -> str:
    return url[:url.rfind("/") + 1]


def sync_uri(page: dict, before: object) -> None:
    """Make uri, url and dir agree after a plugin may have changed one; before is the old uri."""
    uri = next((page[k] for k in ("uri", "url") if k in page and page[k] != before), before)
    if page.get("dir") == url_dir(str(before)):  # not set by front matter or a plugin
        page["dir"] = url_dir(str(uri))
    page["uri"] = page["url"] = uri


def make_page(rel: str, url: str, front_matter: dict, body: str) -> dict:
    uri = front_matter.get("uri", front_matter.get("url", url))
    if isinstance(uri, str) and "://" not in uri and not uri.startswith("/"):
        uri = "/" + uri
    return {
        "name": PurePath(rel).name,
        "path": PurePath(rel).as_posix(),
        "dir": url_dir(str(uri)),
        **front_matter,
        "uri": uri,
        "url": uri,
        "content": body,
    }


def read_pages(files: dict[str, Path], associations: Associations, collections: list[str]) -> dict[str, dict]:
    """Read every file that has front matter; returns {rel: page} sorted by filename."""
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
            page = make_page(rel, page_url(associations.output_path(rel)), front_matter, body)
            page.setdefault("collection", folder_collection(rel, collections))
            if (day := filename_date(rel)) is not None:
                page.setdefault("date", day)
            pages[rel] = page
    return pages


def pages_fingerprint(pages: dict[str, dict]) -> str:
    """Hash of every page in the site except its content.

    Any page may list the others, so incremental builds start over when this
    changes. Content is left out, or every edit would be a full rebuild.
    """
    summary = [{k: v for k, v in page.items() if k != "content"} for page in pages.values()]
    return hashlib.sha256(repr(summary).encode("utf-8", "surrogatepass")).hexdigest()
