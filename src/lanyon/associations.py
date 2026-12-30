"""What plugins have associated with file types and front matter keys.

A plugin's `register(lanyon)` hook is passed the Associations object:

    def register(lanyon):
        lanyon.file_type(".md", to_html, output=".html")  # a converter
        lanyon.file_type(".md", expand_links)             # an extension
        lanyon.front_matter("permalink", set_url)
        lanyon.prettify_extensions.add(".rst")            # pretty links

lanyon.site is what is in _config.yml, for a plugin that has settings. Pages haven't
been read yet.

File types: handlers are called as handler(content, page, site) after a file's
Liquid is rendered and before its layout is applied, and return the new
content (or None to leave it as-is).

- An extension (no `output`) edits content without changing its type. Any
  number can be registered; they run in plugin load order, always before the
  type's converter, whichever plugin was loaded first.
- A converter (`output=".html"`) turns the content into another type. There is
  one per type: the last one registered wins, so a site can replace a shared
  plugin's Markdown engine from its own _plugins/.

A file is only rendered if it has front matter, even if it has a converter. With
needs_front_matter=False, a converter gets every file of its type.

After a converter, the content is the new type, so that type's handlers run
next: `.md` extensions, `.md` converter, `.html` extensions. The file is
written with the final type's extension.

Front matter: handlers are called as handler(value, page, site) for each page
that has the key, once every page has been read and before the before_build
hook. They change `page` in place. Setting page["uri"] (or "url") moves the page: it is
written to wherever that URL is served from. All handlers for a key run, in
load order.

Pretty links: prettify_extensions is the set of source file types that get them
(see prettify.py), from _config.yml. Add to it or remove from it. Changes are
ignored if the site has turned pretty links off.
"""
from pathlib import PurePath
from typing import Callable, Iterable


class Associations:
    def __init__(self, prettify_extensions: Iterable[str] = (), site: dict | None = None) -> None:
        self.plugin = ""  # name of the plugin being registered, for messages
        self.site = site or {}
        self.prettify_extensions = set(prettify_extensions)
        self._extensions: dict[str, list[tuple[str, Callable]]] = {}
        self._converters: dict[str, tuple[str, Callable, str, bool]] = {}
        self._front_matter: dict[str, list[tuple[str, Callable]]] = {}

    def file_type(
        self, extension: str, handler: Callable, output: str | None = None, needs_front_matter: bool = True,
    ) -> None:
        for value in (extension, output):
            if value is not None and not (isinstance(value, str) and value.startswith(".")):
                raise ValueError(f"file type {value!r} must be an extension like '.md'")
        extension = extension.lower()
        if output is None or output.lower() == extension:
            self._extensions.setdefault(extension, []).append((self.plugin, handler))
            return
        if extension in self._converters:
            print(f"plugin  {self.plugin} replaces {self._converters[extension][0]} for {extension} files")
        self._converters[extension] = (self.plugin, handler, output.lower(), needs_front_matter)

    def front_matter(self, key: str, handler: Callable) -> None:
        self._front_matter.setdefault(key, []).append((self.plugin, handler))

    def _types(self, extension: str) -> list[str]:
        """The types a file goes through, e.g. [".md", ".html"]."""
        types = [extension.lower()]
        while types[-1] in self._converters:
            output = self._converters[types[-1]][2]
            if output in types:
                break  # plugins converting in a circle
            types.append(output)
        return types

    def output_path(self, rel: str) -> str:
        """Where a source file is written by default, relative to builddir."""
        types = self._types(PurePath(rel).suffix)
        return str(PurePath(rel).with_suffix(types[-1])) if len(types) > 1 else rel

    def needs_front_matter(self, rel: str) -> bool:
        """False for a file that is rendered even without front matter."""
        converter = self._converters.get(PurePath(rel).suffix.lower())
        return converter is None or converter[3]

    def becomes_html(self, rel: str) -> bool:
        """True for a file that a plugin converts to HTML, such as Markdown."""
        types = self._types(PurePath(rel).suffix)
        return len(types) > 1 and types[-1] == ".html"

    def convert(self, rel: str, content: str, page: dict, site: dict) -> str:
        types = self._types(PurePath(rel).suffix)
        for i, file_type in enumerate(types):
            handlers = list(self._extensions.get(file_type, []))
            if i + 1 < len(types):
                handlers.append(self._converters[file_type][:2])
            for plugin, handler in handlers:
                try:
                    result = handler(content, page, site)
                except Exception as exc:  # noqa: BLE001 - a broken plugin shouldn't crash the build
                    print(f"WARNING: plugin {plugin} raised on {rel} ({file_type}): {exc}, ignoring")
                    continue
                if result is not None:
                    content = result
        return content

    def apply_front_matter(self, pages: list[dict], site: dict) -> None:
        for key, handlers in self._front_matter.items():
            for page in pages:
                if key not in page:
                    continue
                for plugin, handler in handlers:
                    try:
                        handler(page[key], page, site)
                    except Exception as exc:  # noqa: BLE001 - as above
                        print(f"WARNING: plugin {plugin} raised on {page.get('path')} ({key}): {exc}, ignoring")
