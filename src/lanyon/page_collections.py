"""Collections: named lists of pages, such as site.posts.

Collections are defined in _config.yml, and `site.<name>` lists the pages in
the collection's directory:

    collections:
      posts:                    # _posts/, since it has no `directory`
        uri: /posts/{{ post.category }}/{{ post.title | snake_case }}
      runbooks:
        directory: Notes/Runbooks
        layout: runbook

- `directory` is relative to srcdir, and is `_<name>` by default. If one
  collection's directory is inside another's, its files are only in the inner
  one.
- `uri` is where pages are written: a Liquid template, given the page as
  `page` (and `post`, in posts), `site` and `data`. Without it, they are
  written to /<name>/<slug>.html.
- Every other key is a default for that front matter key.

A page's own front matter wins over `uri` and the other defaults.

A collection is flat: subfolders of its directory are only for the author's
benefit, and don't affect where a page is written.

Every page is in exactly one collection. Those outside every collection's
directory are in site.pages, and site.all_pages has every page. Both are
sorted by filename. The others are sorted newest first, with undated pages
last.

site.collections lists the collections themselves, in _config.yml order. Each
has a `name`, a `directory` and its `pages`, the same list as site.<name>.
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import PurePath
from urllib.parse import quote, unquote

from liquid import Environment

PAGES = "pages"
POSTS = "posts"
ALL_PAGES = "all_pages"

# site.<name> already means something else.
RESERVED_NAMES = (PAGES, ALL_PAGES, "data", "plugins", "theme")
# Top-level folders that already mean something else ("_remote" is a key in the incremental cache).
RESERVED_DIRECTORIES = ("_data", "_includes", "_layouts", "_plugins", "_remote")

FILENAME_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})-(?=.)")

# Left as they are in a URL path.
URL_SAFE = "/!$&'()*+,;=:@~"


@dataclass(frozen=True)
class Collection:
    name: str
    directory: tuple[str, ...]  # its parts, e.g. ("Notes", "Runbooks")
    uri: str | None = None
    defaults: dict = field(default_factory=dict)  # front matter


def load_collections(site: dict) -> dict[str, Collection]:
    """The collections defined in _config.yml, by name."""
    configured = site.get("collections") or {}
    if isinstance(configured, list):
        configured = {name if isinstance(name, str) else repr(name): None for name in configured}
    if not isinstance(configured, dict):
        raise ValueError("collections in _config.yml must be a mapping of names to settings, or a list of names")
    collections = {}
    for name, settings in configured.items():
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][\w-]*", name):
            raise ValueError(f"collection name {name!r} must be letters, digits, - and _, starting with a letter")
        if name in site or name in RESERVED_NAMES:
            raise ValueError(f"a collection can't be called {name!r}, because that name is already used")
        if settings is not None and not isinstance(settings, dict):
            raise ValueError(f"collection {name!r} must have settings like `uri: ...`, not {settings!r}")
        defaults = {k: v for k, v in (settings or {}).items() if k not in ("directory", "uri", "url", "content")}
        uri = (settings or {}).get("uri", (settings or {}).get("url"))
        if uri is not None and not (isinstance(uri, str) and uri.strip()):
            raise ValueError(f"collection {name!r} has invalid uri {uri!r}")
        directory = _parse_directory(name, (settings or {}).get("directory", f"_{name}"))
        for other in collections.values():
            if other.directory == directory:
                raise ValueError(f"collections {other.name!r} and {name!r} have the same directory")
        collections[name] = Collection(name, directory, uri, defaults)
    return collections


def _parse_directory(name: str, directory: object) -> tuple[str, ...]:
    parts = PurePath(directory).parts if isinstance(directory, str) else ()
    if not parts or ".." in parts or PurePath(directory).is_absolute():
        raise ValueError(f"collection {name!r} has invalid directory {directory!r}: "
                         "it must be a folder in the source directory, e.g. Notes/Recipes")
    if parts[0] in RESERVED_DIRECTORIES:
        raise ValueError(f"collection {name!r} can't use {directory!r}, because {parts[0]}/ has another purpose")
    return parts


def collection_of(rel: str, collections: dict[str, Collection]) -> Collection | None:
    """The collection whose directory a source file is in, or None for site.pages."""
    folders = PurePath(rel).parts[:-1]
    matches = [c for c in collections.values() if folders[:len(c.directory)] == c.directory]
    return max(matches, key=lambda c: len(c.directory), default=None)


def filename_date(rel: str) -> date | None:
    """The date in a Jekyll-style filename, e.g. 2026-12-29-hello.md."""
    match = FILENAME_DATE.match(PurePath(rel).name)
    try:
        return date.fromisoformat(match[1]) if match else None
    except ValueError:
        return None


def undated_name(rel: str) -> str:
    """The filename without its date, if it has one."""
    name = PurePath(rel).name
    return FILENAME_DATE.sub("", name, count=1) if filename_date(rel) else name


def render_uri(env: Environment, collection: Collection, page: dict, site: dict) -> str:
    variables = {"site": site, "page": page}
    if collection.name == POSTS:
        variables["post"] = page
    try:
        uri = env.parse(collection.uri.strip()).render(variables)
    except Exception as exc:  # noqa: BLE001 - whatever a filter raises
        raise ValueError(f"could not use the uri of collection {collection.name!r} for {page['path']}: {exc}") from exc
    # A key the page doesn't have (say, no category) leaves an empty folder: drop it.
    uri = re.sub(r"/{2,}", "/", "/" + uri)
    return quote(unquote(uri), safe=URL_SAFE)


def _sort_date(page: dict) -> datetime:
    """page.date in a form that compares with any other; undated pages are oldest."""
    value = page.get("date")
    if isinstance(value, str):
        # YAML leaves some common forms as text, e.g. `2026-12-29 10:00 -0500`.
        text = re.sub(r"\s*([+-]\d{2}):?(\d{2})$", r"\1:\2", value.strip()) if ":" in value else value.strip()
        try:
            value = datetime.fromisoformat(text)
        except ValueError:
            pass
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if value is not None:
        print(f"WARNING: {page.get('path')} has invalid date {value!r}, sorting it as undated")
    return datetime.min


def group_pages(pages: dict[str, dict], collections: dict[str, Collection]) -> dict[str, list[dict]]:
    """The lists of pages in `site`, given {rel: page} in site.pages order.

    This includes `collections`, which replaces the setting of that name.
    """
    groups = {name: [] for name in (PAGES, *collections)}
    for rel, page in pages.items():
        collection = collection_of(rel, collections)
        groups[collection.name if collection else PAGES].append(page)
    for name in collections:
        groups[name].sort(key=_sort_date, reverse=True)  # stable: ties stay in filename order
    listing = [
        {"name": c.name, "directory": "/".join(c.directory), "pages": groups[c.name]} for c in collections.values()
    ]
    return {**groups, ALL_PAGES: list(pages.values()), "collections": listing}
