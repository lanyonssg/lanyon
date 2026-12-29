"""Collections: named lists of pages, such as site.posts.

Every page is in exactly one collection, and `site.<name>` lists its pages:
everything under _posts/ is in site.posts, and everything outside a
collection's folder is in site.pages. `pages` and `posts` always exist;
`collections:` in _config.yml adds more, each with its own folder (_recipes/).
site.all_pages has every page, whatever its collection.

A collection's folder is flat: subfolders are only for the author's benefit,
and don't affect where a page is written. That is /<name>/<slug>.html, or
what the collection's `uri` setting says:

    collections:
      posts:
        uri: /posts/{{ post.category }}/{{ post.title | snake_case }}

`uri` is a Liquid template, given the page as `page` (and `post`, in posts),
`site` and `data`. A page's own `uri` front matter wins over it.

site.pages and site.all_pages are sorted by filename. The others are sorted
newest first, with undated pages last.
"""
import re
from datetime import date, datetime, timezone
from pathlib import PurePath
from urllib.parse import quote, unquote

from liquid import Environment

PAGES = "pages"
POSTS = "posts"
ALL_PAGES = "all_pages"

# Names whose folder or site.<name> already means something else.
RESERVED = (PAGES, ALL_PAGES, "data", "includes", "layouts", "plugins", "remote", "theme")

FILENAME_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})-(?=.)")

# Left as they are in a URL path.
URL_SAFE = "/!$&'()*+,;=:@~"


def load_collections(site: dict) -> dict[str, str | None]:
    """{name: uri template or None} for posts and the collections in _config.yml."""
    configured = site.get("collections") or {}
    if isinstance(configured, list):
        configured = {name if isinstance(name, str) else repr(name): None for name in configured}
    if not isinstance(configured, dict):
        raise ValueError("collections in _config.yml must be a list of names, or a mapping of names to settings")
    collections = {POSTS: None}
    for name, settings in configured.items():
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][\w-]*", name):
            raise ValueError(f"collection name {name!r} must be letters, digits, - and _, starting with a letter")
        if name in site or name in RESERVED:
            raise ValueError(f"a collection can't be called {name!r}, because that name is already used")
        settings = settings or {}
        if not isinstance(settings, dict) or set(settings) - {"uri"}:
            raise ValueError(f"collection {name!r} has unknown settings {settings!r}, only `uri` is supported")
        uri = settings.get("uri")
        if uri is not None and not (isinstance(uri, str) and uri.strip()):
            raise ValueError(f"collection {name!r} has invalid uri {uri!r}")
        collections[name] = uri
    return collections


def collection_of(rel: str, collections: dict) -> str:
    """The collection a source file belongs to, from its top-level folder."""
    parts = PurePath(rel).parts
    name = parts[0][1:] if len(parts) > 1 and parts[0].startswith("_") else None
    return name if name in collections else PAGES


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


def snake_case(*args) -> str:
    """Liquid filter: "What's New?" -> "whats_new"."""
    text = str(args[-1] if args[-1] is not None else "")  # python-liquid 3 passes a context first
    return re.sub(r"\W+", "_", re.sub(r"['\u2019]", "", text.lower())).strip("_")


def render_uri(env: Environment, collection: str, template: str, page: dict, site: dict) -> str:
    variables = {"site": site, "page": page}
    if collection == POSTS:
        variables["post"] = page
    try:
        uri = env.parse(template.strip()).render(variables)
    except Exception as exc:  # noqa: BLE001 - whatever a filter raises
        raise ValueError(f"could not use the uri setting of collection {collection!r} for {page['path']}: {exc}") from exc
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


def group_pages(pages: dict[str, dict], collections: dict) -> dict[str, list[dict]]:
    """Split {rel: page}, already in site.pages order, into {collection name: pages}."""
    groups = {name: [] for name in (PAGES, *collections)}
    for rel, page in pages.items():
        groups[collection_of(rel, collections)].append(page)
    for name in collections:
        groups[name].sort(key=_sort_date, reverse=True)  # stable: ties stay in filename order
    return {**groups, ALL_PAGES: list(pages.values())}
