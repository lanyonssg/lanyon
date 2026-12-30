"""Pretty links: docs/preview.md is written to docs/preview/index.html, and its address is /docs/preview/.

`prettify_extensions` in _config.yml lists the source file types this is done
for. Without it, they are HTML and Markdown:

    prettify_extensions: [html, htm, md, markdown]

An empty list turns it off. A plugin can change the list in its register hook,
through lanyon.prettify_extensions (see associations.py).

Only pages are moved, not files that are copied as they are. These pages keep
the path of their source file:

- Those that aren't written as something a web server shows for a folder. That
  is Markdown, if no plugin converts it.
- Error pages, such as 404.html, as web servers look for them by name.
- One that would need a folder with the same name as another file: install.md
  next to a script called install.
"""
import re
from pathlib import PurePath

SETTING = "prettify_extensions"
DEFAULT_EXTENSIONS = (".html", ".htm", ".md", ".markdown")

# Run by the web server, so writing one as index.html would show its code to visitors.
SERVER_TYPES = (".php", ".phtml", ".shtml", ".asp", ".aspx", ".jsp")

ERROR_PAGE = re.compile(r"[45]\d\d|50x")


def index_name(out_rel: str) -> str:
    """What a page is called in a folder of its own, given where it would be written otherwise."""
    suffix = PurePath(out_rel).suffix.lower()
    return f"index{suffix}" if suffix in SERVER_TYPES or suffix == ".xhtml" else "index.html"


def parse_extension(value: object) -> str:
    """".md", given "md", ".md" or ".MD"."""
    if not isinstance(value, str) or not re.fullmatch(r"\.?\w+", value.strip()):
        raise ValueError(f"{SETTING} has {value!r}, which isn't a file extension like html")
    return "." + value.strip().lstrip(".").lower()


def load_prettify_extensions(site: dict) -> set[str]:
    """The setting in _config.yml."""
    configured = site.get(SETTING, True)
    if configured is True:
        return set(DEFAULT_EXTENSIONS)
    if isinstance(configured, str):
        configured = [configured]
    if configured and not isinstance(configured, list):
        raise ValueError(f"{SETTING} in _config.yml must be a list of file extensions, such as [html, md]")
    return {parse_extension(value) for value in configured or []}


def pretty_path(rel: str, out_rel: str, extensions: set[str], files: dict) -> str | None:
    """Where to write the page made from rel if it gets a pretty link, or None if it doesn't.

    out_rel is where it would be written otherwise. files has the path of every source file.
    """
    source, out = PurePath(rel), PurePath(out_rel)
    if source.suffix.lower() not in extensions or ERROR_PAGE.fullmatch(out.stem):
        return None
    if out.suffix.lower() not in (".html", ".htm", ".xhtml", *SERVER_TYPES):
        return None
    if out.stem == "index":
        return str(out.with_name(index_name(out_rel)))
    folder = out.with_suffix("")
    if str(folder) in files:
        print(f"WARNING: {rel} is written to {out_rel}, because {folder} is a file, so it can't be a folder")
        return None
    return str(folder / index_name(out_rel))
