"""Collections: named lists of pages, such as site.posts.

Every page is in exactly one collection, and `site.<name>` lists its pages:

- A page is in the collection named after its top-level folder, if there is
  one: posts/hello.md is a post. The folder's own index (posts/index.html) is
  the exception, since it's normally the page that lists the others.
- `collection: <name>` in front matter overrides the folder.
- Everything else is in `pages`.

`pages` and `posts` always exist; `collections:` in _config.yml adds more.
site.all_pages has every page, whatever its collection.

site.pages and site.all_pages are sorted by filename. The others are sorted
newest first, with undated pages last.
"""
import re
from datetime import date, datetime, timezone
from pathlib import PurePath

PAGES = "pages"
POSTS = "posts"
ALL_PAGES = "all_pages"

FILENAME_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})-")


def collection_names(site: dict) -> list[str]:
    """The built-in collections plus those in _config.yml."""
    configured = site.get("collections") or []
    if not isinstance(configured, list):
        raise ValueError("collections in _config.yml must be a list of names, e.g. `- recipes`")
    names = [PAGES, POSTS]
    for name in configured:
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][\w-]*", name):
            raise ValueError(f"collection name {name!r} must be letters, digits, - and _, starting with a letter")
        if name in site or name in (ALL_PAGES, "data"):
            raise ValueError(f"collection {name!r} has the same name as another setting, so site.{name} would be ambiguous")
        if name not in names:
            names.append(name)
    return names


def folder_collection(rel: str, names: list[str]) -> str:
    path = PurePath(rel)
    folder = path.parts[0] if len(path.parts) > 1 else None
    is_folder_index = len(path.parts) == 2 and path.stem == "index"
    return folder if folder in names and not is_folder_index else PAGES


def filename_date(rel: str) -> date | None:
    """The date in a Jekyll-style filename, e.g. 2026-12-29-hello.md."""
    match = FILENAME_DATE.match(PurePath(rel).name)
    try:
        return date.fromisoformat(match[1]) if match else None
    except ValueError:
        return None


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


def group_pages(pages: list[dict], names: list[str]) -> dict[str, list[dict]]:
    """Split pages, already in site.pages order, into {collection name: pages}."""
    groups = {name: [] for name in names}
    for page in pages:
        if page["collection"] not in names:
            print(f"WARNING: {page.get('path')} is in unknown collection {page['collection']!r}, "
                  f"adding it to {PAGES} (collections: {', '.join(names)})")
            page["collection"] = PAGES
        groups[page["collection"]].append(page)
    for name in names:
        if name != PAGES:
            groups[name].sort(key=_sort_date, reverse=True)  # stable: ties stay in filename order
    return {**groups, ALL_PAGES: pages}
