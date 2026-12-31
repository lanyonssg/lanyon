"""Core build logic: walks srcdir, applies Liquid templating, layouts, includes."""
import hashlib
import json
import shutil
import sys
import tempfile
from functools import lru_cache, partial
from importlib.metadata import version
from pathlib import Path
from typing import Callable

from liquid import Environment
from liquid import FileSystemLoader

from .associations import Associations
from .config import load_site_config
from .data import DATA_DIR_NAME, load_data
from .exclude import load_exclude
from .frontmatter import parse_front_matter
from .page_collections import collection_of, group_pages, load_collections
from .pages import output_path, page_url, pages_fingerprint, read_pages, sync_uri
from .plugins import (
    PLUGINS_DIR_NAME,
    load_plugins,
    run_after_build,
    run_after_render,
    run_before_build,
    run_before_layout,
    run_before_render,
    run_register,
    run_register_filters,
)
from .prettify import SETTING as PRETTIFY_SETTING, load_prettify_extensions
from .relative_links import HTML_TYPES, fix_links, index_addresses
from .remote import fetch_all

LAYOUTS_DIR_NAME = "_layouts"
INCLUDES_DIR_NAME = "_includes"
ASSETS_DIR_NAME = "assets"
CONFIG_FILE_NAME = "_config.yml"

# Incremental-cache keys recording the commit of each plugin/theme repository.
REMOTE_STATE_PREFIX = "_remote"
# ... and the fingerprint of every page.
PAGES_STATE_KEY = "_site.pages"
# ... and the fingerprint of Lanyon itself.
PROGRAM_STATE_KEY = "_lanyon.program"

MAX_LAYOUT_DEPTH = 10

# Used, if it exists, by files converted to HTML that don't set `layout`.
DEFAULT_LAYOUT = "default"


def is_excluded(rel_path: Path) -> bool:
    """Anything under a dir/file starting with `_` or `.` is not published directly.

    This is how _config.yml, _layouts/, _includes/, and any user-defined
    "private" folders (e.g. _drafts/) stay out of the output.
    """
    for part in rel_path.parts:
        if part.startswith("_") or part.startswith("."):
            return True
    return False


def _is_special(rel: str) -> bool:
    """True for what can affect *other* pages: Lanyon itself, config, data, layouts, includes, plugins, theme,
    and the front matter of every page (through site.pages, site.posts and so on).

    A change to any of these invalidates the incremental cache entirely,
    since we don't track which pages depend on which layout/include, and a
    plugin hook can touch anything.
    """
    if rel in (CONFIG_FILE_NAME, PAGES_STATE_KEY, PROGRAM_STATE_KEY):
        return True
    head = rel.split("/", 1)[0]
    return head in (DATA_DIR_NAME, LAYOUTS_DIR_NAME, INCLUDES_DIR_NAME, PLUGINS_DIR_NAME, REMOTE_STATE_PREFIX)


def resolve_layout_path(layouts_dirs: list[Path], layout_name: str, file_type: str) -> Path | None:
    """Find a layout in the first of layouts_dirs that has it (the site's, then the theme's).

    file_type is the extension of the file that the layout is for.
    """
    for layouts_dir in layouts_dirs:
        candidate = layouts_dir / layout_name
        if candidate.exists():
            return candidate
        # Allow `layout: default` to match `_layouts/default.html` etc. A page
        # doesn't get one made for stylesheets or scripts.
        matches = sorted(
            path for path in layouts_dir.glob(f"{layout_name}.*")
            if path.suffix == file_type or path.suffix not in (".css", ".js")
        )
        if matches:
            return min(matches, key=lambda path: (path.suffix != file_type, path.suffix != ".html"))
    return None


def apply_layouts(
    env: Environment, layouts_dirs: list[Path], content: str, layout_name: str, site: dict, page: dict,
    file_type: str,
) -> str:
    depth = 0
    while layout_name and depth < MAX_LAYOUT_DEPTH:
        layout_path = resolve_layout_path(layouts_dirs, layout_name, file_type)
        if layout_path is None:
            print(f"WARNING: layout '{layout_name}' not found in {', '.join(map(str, layouts_dirs))}, skipping")
            break

        raw = layout_path.read_text(encoding="utf-8")
        layout_fm, layout_body = parse_front_matter(raw)

        template = env.parse(layout_body)
        content = template.render({"site": site, "page": page, "layout": layout_fm, "content": content})

        layout_name = layout_fm.get("layout")
        depth += 1

    if depth >= MAX_LAYOUT_DEPTH:
        print(f"WARNING: layout chain exceeded {MAX_LAYOUT_DEPTH} levels, possible cycle - stopped")

    return content


def default_cache_path(src_root: Path, out_root: Path) -> Path:
    """Per-(srcdir, builddir) cache file under the system temp dir.

    The cache only records what's already been written to builddir, so
    losing it (reboot, tmp cleaner, fresh container) just means the next
    incremental build is a full one. Keeping it out of srcdir means srcdir
    can be read-only, and keying on both paths means two sites - or one
    site built into two builddirs - never share a cache.
    """
    key = hashlib.sha256(f"{src_root}\0{out_root}".encode("utf-8")).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / "lanyon" / f"cache-{key}.json"


def resolve_cache_path(src_root: Path, out_root: Path, cache_file: str | None) -> Path:
    return Path(cache_file).resolve() if cache_file else default_cache_path(src_root, out_root)


@lru_cache(maxsize=None)
def program_fingerprint() -> str:
    """Changes when Lanyon is upgraded, as another version can render the same files differently.

    It is made from the program's own files, not __version__, which isn't
    changed for each release.
    """
    digest = hashlib.sha256()
    if getattr(sys, "frozen", False):  # the PyInstaller binary, which includes python-liquid
        files = [Path(sys.executable)]
    else:
        files = sorted(Path(__file__).parent.rglob("*.py"))
        digest.update(version("python-liquid").encode("utf-8"))
    for path in files:
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _load_cache(cache_path: Path) -> dict:
    if not cache_path.exists():
        return {}
    try:
        return json.loads(cache_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _save_cache(cache_path: Path, state: dict) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(state), encoding="utf-8")


def _remove_empty_dirs(directory: Path, out_root: Path) -> None:
    """Remove directory if nothing is left in it, then its parents, up to out_root."""
    while directory != out_root:
        try:
            directory.rmdir()  # fails unless it's empty
        except OSError:
            return
        directory = directory.parent


def _copy_file(path: Path, out_path: Path) -> None:
    """Copy a file as it is, including whether it is executable."""
    try:
        shutil.copy2(path, out_path)
    except PermissionError:  # the last copy is read-only, as its source was
        out_path.unlink()
        shutil.copy2(path, out_path)


def _render_file(
    env: Environment, layouts_dirs: list[Path], site: dict, rel: str, path: Path,
    page: dict, out_path: Path, plugins: list, associations: Associations, fix: Callable[[str], str],
) -> None:
    """Render one file. page is its page data, and fix corrects the relative links in HTML."""
    # A copy, so before_render hooks don't change what later pages see in
    # site.pages depending on build order.
    front_matter, body = dict(page), page.get("content", "")
    front_matter, body = run_before_render(plugins, site, front_matter, body, path)

    try:
        template = env.parse(body)
        rendered = template.render({"site": site, "page": front_matter})
    except Exception as exc:  # noqa: BLE001 - surface template errors, keep building
        print(f"WARNING: template error in {path}: {exc}")
        rendered = body

    rendered = associations.convert(rel, rendered, front_matter, site)
    rendered = run_before_layout(plugins, site, front_matter, rendered, path)

    layout_name = front_matter.get("layout")
    if "layout" not in front_matter and associations.becomes_html(rel):
        # Converted Markdown is only a fragment of a page, so it needs a layout.
        if resolve_layout_path(layouts_dirs, DEFAULT_LAYOUT, out_path.suffix):
            layout_name = DEFAULT_LAYOUT
    if layout_name:
        if layouts_dirs:
            rendered = apply_layouts(env, layouts_dirs, rendered, layout_name, site, front_matter, out_path.suffix)
        else:
            print(f"WARNING: {path} sets layout '{layout_name}' but {LAYOUTS_DIR_NAME}/ does not exist")

    if out_path.suffix.lower() in HTML_TYPES:
        rendered = fix(rendered)

    rendered = run_after_render(plugins, site, front_matter, rendered, path)

    out_path.write_text(rendered, encoding="utf-8")


def build_site(src_dir: str, out_dir: str, incremental: bool = False, cache_file: str | None = None) -> None:
    """Build the site.

    Files with front matter are rendered, and so are those of a type that a
    plugin converts without it. All others are copied as they are.

    With incremental=False (the default), every publishable file is
    written again on every run - this is the original, simplest-possible
    behaviour.

    With incremental=True, lanyon keeps a small cache (by default under the
    system temp dir - see default_cache_path; override with cache_file) of
    each source file's mtime/size. On the next incremental build, only files that
    are new or changed since the cache was written, or missing from the
    output, are re-rendered, and
    files removed from the source tree are removed from the output. A full
    rebuild is forced by an upgrade of lanyon, or any change to `_config.yml`, `_data/`, `_layouts/`,
    `_includes/`, `_plugins/`, a plugin/theme repository, the set of files, or the
    front matter of a page (which site.pages and the other collections expose to every page), since
    lanyon doesn't track which pages depend on which layout/include, and a
    plugin hook can touch anything.

    Plugins: any `.py` file under `srcdir/_plugins/`, or in a repository listed
    under `plugins:` in _config.yml (the site's, or that of a theme or plugin
    it uses), is loaded and its hooks run at the
    appropriate points (see lanyon/plugins.py for the hook API).

    Theme: the repository named by `theme:` in _config.yml provides
    `_layouts/`, `_includes/`, and `assets/`. A file at the same path in
    srcdir overrides the theme's.

    Files that match `exclude:` in _config.yml aren't published (see
    lanyon/exclude.py for the patterns).
    """
    src_root = Path(src_dir).resolve()
    out_root = Path(out_dir).resolve()

    if not src_root.is_dir():
        raise NotADirectoryError(f"Source directory not found: {src_root}")

    out_root.mkdir(parents=True, exist_ok=True)

    cache_path = resolve_cache_path(src_root, out_root, cache_file)

    site = load_site_config(src_root)
    # Validate these settings before fetching anything.
    collections = load_collections(site)
    exclude = load_exclude(site)
    prettify_extensions = load_prettify_extensions(site)
    plugin_checkouts, theme = fetch_all(site)

    all_files = {
        str(p.relative_to(src_root)): p for p in sorted(src_root.rglob("*"))
        if p.is_file() and p.resolve() != cache_path
    }
    if theme:
        for path in sorted((theme.path / ASSETS_DIR_NAME).rglob("*")):
            if path.is_file():
                all_files.setdefault(str(path.relative_to(theme.path)), path)

    published = {rel: path for rel, path in all_files.items() if not is_excluded(Path(rel))}
    # ... and what's in collections, even if their directory starts with _.
    for rel, path in all_files.items():
        collection = collection_of(rel, collections)
        if collection and not is_excluded(Path(*Path(rel).parts[len(collection.directory):])):
            published[rel] = path
    # Only from what's published: excluding *.yaml doesn't affect _config.yml or _data/.
    published = {rel: path for rel, path in published.items() if not any(p.matches(rel) for p in exclude)}
    for collection in collections.values():
        directory = src_root.joinpath(*collection.directory)
        if not directory.is_dir():
            print(f"WARNING: collection {collection.name} is empty, because there is no directory {directory}")

    # Plugins come first: a page's URL depends on what they do to its file type.
    plugins = load_plugins(src_root, plugin_checkouts)
    associations = run_register(plugins, prettify_extensions, site)
    site[PRETTIFY_SETTING] = sorted(associations.prettify_extensions)

    site["data"] = data = load_data(all_files)

    theme_dirs = (LAYOUTS_DIR_NAME, INCLUDES_DIR_NAME, ASSETS_DIR_NAME)
    if theme and not any((theme.path / d).is_dir() for d in theme_dirs):
        print(f"WARNING: theme repository {theme.name} has no {', '.join(theme_dirs)} directory")

    # Searched in order, so the site's own files override the theme's.
    roots = [src_root] + ([theme.path] if theme else [])
    includes_dirs = [d for root in roots if (d := root / INCLUDES_DIR_NAME).is_dir()]
    layouts_dirs = [d for root in roots if (d := root / LAYOUTS_DIR_NAME).is_dir()]

    loader = FileSystemLoader(includes_dirs) if includes_dirs else None
    # Globals, so layouts and includes see them too, and so do the filters that
    # need `site`. Both are set again below, once before_build hooks have run.
    env = Environment(loader=loader, globals={"site": site, "data": data})
    run_register_filters(plugins, env)

    sources = read_pages(published, associations, collections, env, site)
    pages = sources.pages
    fingerprint = pages_fingerprint(pages)  # before any plugin changes them
    all_pages = list(pages.values())
    site.update(group_pages(pages, collections))
    uris = [page["uri"] for page in pages.values()]
    associations.apply_front_matter(all_pages, site)
    for page, uri in zip(pages.values(), uris):
        sync_uri(page, uri)
    uris = [page["uri"] for page in pages.values()]
    site = run_before_build(plugins, site)
    for page, uri in zip(pages.values(), uris):
        sync_uri(page, uri)
    env.globals.update(site=site, data=site.get("data", data))  # a before_build hook can replace them

    # Where each file is written, now that plugins have had their say.
    outputs = {}
    writers = {}
    addresses = {}
    for rel in published:
        out_rel, url = sources.defaults.get(rel, (rel, page_url(rel)))
        if rel in pages:
            out_rel = output_path(pages[rel], out_rel, url)
            url = pages[rel]["uri"]
        addresses[rel] = (out_rel, associations.output_path(rel) if rel in sources.defaults else rel, url)
        if out_rel in writers:
            print(f"WARNING: {writers[out_rel]} and {rel} are both written to {out_rel}")
        outputs[rel] = out_rel
        writers[out_rel] = rel

    new_state = {}
    for rel, path in all_files.items():
        st = path.stat()
        new_state[rel] = [st.st_mtime_ns, st.st_size, outputs.get(rel), st.st_mode]
    for checkout in plugin_checkouts + ([theme] if theme else []):
        new_state[f"{REMOTE_STATE_PREFIX}/{checkout.path.name}"] = checkout.commit
    # Relative links in a page can depend on which files there are, and where.
    locations = repr(sorted(addresses.items())).encode("utf-8", "surrogatepass")
    new_state[PAGES_STATE_KEY] = [fingerprint, hashlib.sha256(locations).hexdigest()]
    new_state[PROGRAM_STATE_KEY] = program_fingerprint()

    old_state = _load_cache(cache_path) if incremental else {}

    full_rebuild = not incremental or not old_state
    if incremental and old_state:
        all_special = {rel for rel in set(old_state) | set(new_state) if _is_special(rel)}
        for rel in all_special:
            if old_state.get(rel) != new_state.get(rel):
                full_rebuild = True
                break

    removed = 0
    # Also for a full rebuild, or switching themes would leave the old theme's
    # assets behind. old_state is empty for a non-incremental build.
    old_outputs = set()
    for rel, state in old_state.items():
        if isinstance(state, list) and len(state) > 2:
            old_outputs.add(state[2])
        elif not is_excluded(Path(rel)):  # caches from before outputs were recorded have only [mtime, size]
            old_outputs.add(rel)
    for out_rel in old_outputs - set(writers) - {None}:
        out_path = out_root / out_rel
        if out_path.is_file():
            out_path.unlink()
            _remove_empty_dirs(out_path.parent, out_root)
            print(f"removed {out_rel}")
            removed += 1

    written = 0
    skipped = 0
    known = index_addresses(addresses)
    for rel, path in published.items():
        out_path = out_root / outputs[rel]
        # is_file: the build folder can be emptied while the cache is kept.
        if not full_rebuild and old_state.get(rel) == new_state.get(rel) and out_path.is_file():
            skipped += 1
            continue

        out_path.parent.mkdir(parents=True, exist_ok=True)
        page = pages.get(rel) or sources.unlisted.get(rel)
        if page is None:
            _copy_file(path, out_path)
        else:
            _, plain, address = addresses[rel]
            pretty = address == sources.defaults[rel][1] and outputs[rel] != plain
            fix = partial(fix_links, rel=rel, address=address, pretty=pretty, known=known)
            _render_file(env, layouts_dirs, site, rel, path, page, out_path, plugins, associations, fix)
        print(("wrote   " if page else "copied  ") + rel + (f" -> {outputs[rel]}" if outputs[rel] != rel else ""))
        written += 1

    if incremental:
        _save_cache(cache_path, new_state)
        print(f"incremental build: {written} written, {skipped} unchanged, {removed} removed"
              + (" (full rebuild - lanyon, config, data, layout, include, plugin, theme, page front matter or set of files changed)" if full_rebuild else ""))

    run_after_build(plugins, site, out_root)
