"""Page data: the `page` variable, and reading every page in the site.

A page is a published file with a front matter block (theme assets included),
or a file that a plugin converts to HTML, such as Markdown. Every other file is
copied as it is, except that a plugin can convert it to a type other than HTML.
Lanyon generates these attributes for each one:

    name        filename, e.g. "about.md"
    path        path relative to srcdir, e.g. "docs/about.md"
    uri         where the page is served, and so where it is written, from the
                path of the source file: "/docs/about/" for a type that gets
                pretty links (see prettify.py), or else "/docs/about.php"
    url         the same as uri (Jekyll's name for it)
    dir         the directory part of uri, e.g. "/docs/about/"
    collection  see page_collections.py
    date        only if the filename starts with one, e.g. 2026-12-29-hello.md
    slug        only in a collection: the filename without date and extension,
                e.g. "hello"
    title       only in a collection: made from the slug, e.g. "Hello"

Front matter keys of the same name win, and so do the defaults for them that
the page's collection sets in _config.yml, so `uri: /about/` moves the page. The
exception is `content`, which is always the source after the front matter,
before rendering.

If `uri` has an extension, it is the one the file is written with, which a plugin
converting its file type may have changed. A plugin can also set `uri` or `url`, which
moves the page (see sync_uri and output_path).
"""
import copy
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path, PurePath
from urllib.parse import quote, unquote

from liquid import Environment

from .associations import Associations
from .frontmatter import DELIM, parse_front_matter
from .page_collections import PAGES, URL_SAFE, Collection, collection_of, filename_date, render_uri, undated_name
from .prettify import SERVER_TYPES, index_name, pretty_path

# Never get a layout that they don't set themselves.
NO_DEFAULT_LAYOUT = (".css", ".js")


def page_url(out_rel: str) -> str:
    """The URL that serves a file at out_rel in builddir."""
    return "/" + quote(PurePath(out_rel).as_posix(), safe=URL_SAFE)


def output_path(page: dict, default: str, url: str) -> str:
    """Where to write a page, relative to builddir: default, unless its uri isn't url, the one that goes with it.

    An unusable uri is reset to the default one, so links to the page work.
    """
    uri = page["uri"]
    if uri == url:
        return default
    path = unquote(str(uri)).lstrip("/")
    if not isinstance(uri, str) or "://" in uri or uri.startswith("//") or ".." in PurePath(path).parts:
        print(f"WARNING: {page.get('path')} has invalid uri {uri!r}, writing it to {default}")
        page["uri"] = url
        sync_uri(page, uri)
        return default
    if path == "" or path.endswith("/"):
        path += index_name(default)
    elif not re.fullmatch(r"\.[A-Za-z]\w*", PurePath(path).suffix):  # `/lanyon-1.2` has no extension
        suffix = PurePath(default).suffix.lower()
        path += suffix if suffix in SERVER_TYPES else ".html"  # `/about` is served from about.html, as in Jekyll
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


@dataclass
class Sources:
    """What to do with each published file, by source path. A file in neither dict is copied as it is."""
    pages: dict[str, dict]  # sorted by filename
    unlisted: dict[str, dict]  # rendered too, but not in site.pages: page data of e.g. a .scss without front matter
    defaults: dict[str, tuple[str, str]]  # where each page goes unless its uri is changed: (path in builddir, url)


def _default_location(rel: str, associations: Associations, files: dict[str, Path]) -> tuple[str, str]:
    plain = associations.output_path(rel)
    pretty = pretty_path(rel, plain, associations.prettify_extensions, files)
    return (pretty, url_dir(page_url(pretty))) if pretty else (plain, page_url(plain))


def _read(path: Path, needs_front_matter: bool) -> tuple[dict | None, str] | None:
    """(front matter, body), or None for a file to copy as it is."""
    # Only what is rendered needs reading in full, not every image on every build.
    with open(path, "rb") as f:
        if needs_front_matter and f.read(len(DELIM)) != DELIM.encode():
            return None
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None
    front_matter, body = parse_front_matter(raw)
    if body == raw:  # no front matter block, not even an empty one
        return None if needs_front_matter else (None, raw)
    return front_matter, body


def read_pages(
    files: dict[str, Path], associations: Associations, collections: dict[str, Collection], env: Environment,
    site: dict,
) -> Sources:
    """Read every page.

    env and site are for the collections' uri templates.
    """
    sources = Sources({}, {}, {})
    for rel, path in sorted(files.items(), key=lambda item: (PurePath(item[0]).name, item[0])):
        content = _read(path, needs_front_matter=not associations.is_converted(rel))
        if content is None:
            continue
        front_matter, body = content
        out_rel, url = sources.defaults[rel] = _default_location(rel, associations, files)
        if front_matter is None and not associations.becomes_html(rel):
            sources.unlisted[rel] = make_page(rel, url, {}, body)
            continue
        front_matter = front_matter or {}
        collection = collection_of(rel, collections)
        has_own_uri = "uri" in front_matter or "url" in front_matter
        if collection:
            # Copied, so a plugin changing one page's value doesn't change every page's.
            defaults = copy.deepcopy(collection.defaults)
            if PurePath(out_rel).suffix.lower() in NO_DEFAULT_LAYOUT:
                defaults.pop("layout", None)
            front_matter = {**defaults, **front_matter}
        page = make_page(rel, url, front_matter, body)
        page.setdefault("collection", collection.name if collection else PAGES)
        if (day := filename_date(rel)) is not None:
            page.setdefault("date", day)
        if collection:
            slug = PurePath(undated_name(rel)).stem
            page.setdefault("slug", slug)
            if page.get("title") is None:
                page["title"] = " ".join(w[:1].upper() + w[1:] for w in re.split(r"[-_\s]+", slug) if w)
            if collection.uri and not has_own_uri:
                default = page["uri"]
                page["uri"] = render_uri(env, collection, page, site)
                sync_uri(page, default)
        sources.pages[rel] = page
    return sources


def pages_fingerprint(pages: dict[str, dict]) -> str:
    """Hash of every page in the site except its content.

    Any page may list the others, so incremental builds start over when this
    changes. Content is left out, or every edit would be a full rebuild.
    """
    summary = [{k: v for k, v in page.items() if k != "content"} for page in pages.values()]
    return hashlib.sha256(repr(summary).encode("utf-8", "surrogatepass")).hexdigest()
