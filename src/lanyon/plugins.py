"""Plugin loading: Python files dynamically imported at build time.

Plugins come from three places, loaded in this order:

1. The ones included with lanyon, which add Liquid functions such as
   snake_case (see lanyon/builtin/).
2. The git repositories listed under `plugins:` in _config.yml, in the order
   listed, after any that those or the theme require in a _config.yml of
   their own (see lanyon/remote.py). Every top-level `.py` file in the
   repository is a plugin, except setup.py and conftest.py.
3. srcdir/_plugins/*.py. These come last, so a site's own plugins get the
   final say over what the shared ones did.

Mirrors discord.py's cog-loading model: lanyon itself never changes - a
single build (and, for the distributed release, a single compiled binary)
loads whatever plugin files it finds on disk at runtime. A plugin is a
plain Python module that defines any of a handful of optional top-level
functions (hooks); lanyon calls whichever ones exist, on every plugin, in
load order (by filename within a directory).

Hooks (all optional - define only the ones you need):

    register(lanyon: Associations) -> None
        Called once, before any page is read. Associate functions with file
        types and front matter keys, or change which file types get pretty
        links - see lanyon/associations.py.

    before_build(site: dict) -> dict | None
        Called once, after _config.yml and all pages are read. Return a dict to replace
        `site` for the rest of the build, or None to leave it as-is.
        site["all_pages"] lists every page (see lanyon/pages.py); changing a
        page here changes how it is rendered.

    register_filters(env: liquid.Environment) -> None
        Called once, before any page is read. Register
        custom filters/tags on `env` directly - see python-liquid's own
        docs (e.g. `env.filters["slugify"] = my_slugify`). A filter is
        called with the value and any arguments, whichever python-liquid
        version lanyon runs on. Custom tags are written differently for
        python-liquid 2 and 3.

    before_render(site: dict, page: dict, body: str, path: Path) -> tuple[dict, str] | None
        Called per file, before Liquid rendering. Return (page, body) to
        override front matter/content for this file, or None to leave
        them as-is. None of the per-file hooks are called for files that
        are copied as they are, which have no front matter.

    before_layout(site: dict, page: dict, content: str, path: Path) -> str | None
        Called per file, once its content is final and before its layout is
        applied: Liquid has run, so includes and data are filled in, and so
        have all the file type handlers, so Markdown is HTML. This is the
        place to use a page's content without the site around it, such as to
        publish it somewhere else. Return a string to override the content,
        or None to leave it as-is. Also called for files without a layout.

    after_render(site: dict, page: dict, rendered: str, path: Path) -> str | None
        Called per file, after Liquid rendering and layout application,
        just before the file is written. Return a string to override the
        output, or None to leave it as-is.

    after_build(site: dict, out_root: Path) -> None
        Called once, after every file is written. Write whatever else you
        want (a sitemap, an RSS feed, ...) directly under out_root - it
        already contains every published page, changed or not.

A plugin can only import the standard library plus whatever lanyon itself
already bundles (python-liquid, PyYAML): the compiled `lanyon` binary has
no `pip` inside it to fetch anything else at runtime. A plugin that needs
another library has to ship a copy in a subdirectory next to itself and
import it relatively (`from .vendor import engine`). A broken plugin
(raises on load, or raises from a hook) is skipped with a warning rather
than failing the whole build - one bad plugin shouldn't take down the
site.

Plugins run with the same permissions as lanyon itself and are not
sandboxed. Only use plugins you trust.
"""
import importlib.util
import inspect
import sys
from pathlib import Path
from types import ModuleType
from typing import Callable

import liquid

from . import builtin
from .associations import Associations
from .config import CONFIG_FILE_NAME
from .prettify import parse_extension
from .remote import Checkout

PLUGINS_DIR_NAME = "_plugins"
PACKAGE = "lanyon_plugin"  # parent package of every plugin module

# Development files a plugin repository may have next to its plugins.
NOT_PLUGINS = ("setup.py", "conftest.py")


def load_plugins(src_root: Path, checkouts: list[Checkout]) -> list[ModuleType]:
    # Python would otherwise write _plugins/__pycache__ into srcdir, which the
    # next incremental build (or watch mode) sees as a plugin change.
    sys.dont_write_bytecode = True

    # Forget the previous build's plugins, so watch mode picks up edits to
    # the modules they import.
    for name in [n for n in sys.modules if n.split(".")[0] == PACKAGE]:
        del sys.modules[name]
    _add_package(PACKAGE, [])

    modules = list(builtin.PLUGINS)
    labels = {PLUGINS_DIR_NAME}
    for checkout in checkouts:
        paths = [p for p in sorted(checkout.path.glob("*.py")) if p.name not in NOT_PLUGINS]
        if not paths and not (checkout.path / CONFIG_FILE_NAME).is_file():
            print(f"WARNING: plugin repository {checkout.name} has no top-level .py files or {CONFIG_FILE_NAME}")
        # Repositories of different owners can have the same name.
        label, n = checkout.name, 2
        while label.replace(".", "_") in labels:
            label, n = f"{checkout.name}-{n}", n + 1
        labels.add(label.replace(".", "_"))
        modules += _load_dir(checkout.path, paths, label)

    plugins_dir = src_root / PLUGINS_DIR_NAME
    modules += _load_dir(plugins_dir, sorted(plugins_dir.glob("*.py")), PLUGINS_DIR_NAME)
    return modules


def _add_package(name: str, path: list[str]) -> None:
    package = ModuleType(name)
    package.__path__ = path
    sys.modules[name] = package


def _load_dir(directory: Path, paths: list[Path], label: str) -> list[ModuleType]:
    # Each directory is its own package, so a plugin can import what it ships
    # with (`from .vendor import engine`) without two plugins' copies of the
    # same library getting mixed up.
    package = f"{PACKAGE}.{label.replace('.', '_')}"
    _add_package(package, [str(directory)])
    modules = []
    for path in paths:
        modules += _load(path, f"{label}/{path.name}", f"{package}.{path.stem}")
    return modules


def _load(path: Path, label: str, module_name: str) -> list[ModuleType]:
    """Import one plugin file; an empty list if it is broken."""
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        print(f"WARNING: could not load plugin {path}, skipping")
        return []
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001 - a broken plugin shouldn't crash the build
        print(f"WARNING: plugin {path} raised on load: {exc}, skipping")
        del sys.modules[module_name]
        return []
    print(f"plugin  {label}")
    return [module]


def _call(plugin: ModuleType, hook_name: str, *args):
    hook = getattr(plugin, hook_name, None)
    if hook is None:
        return None
    try:
        return hook(*args)
    except Exception as exc:  # noqa: BLE001 - a broken hook shouldn't crash the build
        print(f"WARNING: plugin {plugin.__name__} hook {hook_name} raised: {exc}, ignoring")
        return None


def run_register(
    plugins: list[ModuleType], prettify_extensions: set[str] = frozenset(), site: dict | None = None,
) -> Associations:
    """prettify_extensions is the setting in _config.yml, which plugins can change."""
    associations = Associations(prettify_extensions, site)
    for plugin in plugins:
        associations.plugin = plugin.__name__.removeprefix(f"{PACKAGE}.")
        _call(plugin, "register", associations)
    chosen = set()
    for value in associations.prettify_extensions if prettify_extensions else ():
        try:
            chosen.add(parse_extension(value))
        except ValueError as exc:
            print(f"WARNING: a plugin's {exc}, ignoring")
    associations.prettify_extensions = chosen
    return associations


def run_before_build(plugins: list[ModuleType], site: dict) -> dict:
    for plugin in plugins:
        result = _call(plugin, "before_build", site)
        if result is not None:
            site = result
    return site


def run_register_filters(plugins: list[ModuleType], env) -> None:
    before = dict(env.filters)
    for plugin in plugins:
        _call(plugin, "register_filters", env)
    if hasattr(liquid, "FilterContext"):  # python-liquid 3 or later
        for name, func in env.filters.items():
            if func is not before.get(name):
                env.filters[name] = _without_context(func)


def _without_context(func: Callable) -> Callable:
    """Adapt a plugin's filter to python-liquid 3, which passes a context first.

    A filter whose first parameter is named `context`, as in all the built-in
    ones, is written for python-liquid 3 and is left alone.
    """
    try:
        if next(iter(inspect.signature(func).parameters), None) == "context":
            return func
    except (TypeError, ValueError):
        pass  # some C functions have no signature
    return lambda context, *args, **kwargs: func(*args, **kwargs)


def run_before_render(plugins: list[ModuleType], site: dict, page: dict, body: str, path: Path) -> tuple[dict, str]:
    for plugin in plugins:
        result = _call(plugin, "before_render", site, page, body, path)
        if result is not None:
            page, body = result
    return page, body


def run_before_layout(plugins: list[ModuleType], site: dict, page: dict, content: str, path: Path) -> str:
    for plugin in plugins:
        result = _call(plugin, "before_layout", site, page, content, path)
        if result is not None:
            content = result
    return content


def run_after_render(plugins: list[ModuleType], site: dict, page: dict, rendered: str, path: Path) -> str:
    for plugin in plugins:
        result = _call(plugin, "after_render", site, page, rendered, path)
        if result is not None:
            rendered = result
    return rendered


def run_after_build(plugins: list[ModuleType], site: dict, out_root: Path) -> None:
    for plugin in plugins:
        _call(plugin, "after_build", site, out_root)
