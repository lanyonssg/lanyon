"""The `exclude` list in _config.yml: files and directories to leave out of the site.

    exclude:
      - AGENT.md        # any file or directory with this name, in any folder
      - "*.yaml"        # any name that matches, in any folder
      - ./AGENT.md      # only the one at the top of srcdir
      - docs/drafts     # only this one, as the pattern contains a /
      - "docs/**/*.txt" # ** is any number of folders

A pattern that matches a directory excludes everything in it. With a / at the
end, a pattern only matches directories.
"""
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import PurePath


@dataclass(frozen=True)
class Pattern:
    parts: tuple[str, ...]
    directory_only: bool = False

    def matches(self, rel: str) -> bool:
        """Whether this excludes the file at rel, or a directory it's in."""
        path = PurePath(rel).parts
        ends = range(1, len(path) if self.directory_only else len(path) + 1)
        return any(_match(self.parts, path[:end]) for end in ends)


def _match(pattern: tuple[str, ...], path: tuple[str, ...]) -> bool:
    if not pattern:
        return not path
    if pattern[0] == "**":
        return _match(pattern[1:], path) or (bool(path) and _match(pattern, path[1:]))
    return bool(path) and fnmatchcase(path[0], pattern[0]) and _match(pattern[1:], path[1:])


def load_exclude(site: dict) -> list[Pattern]:
    """The patterns in _config.yml."""
    configured = site.get("exclude") or []
    if isinstance(configured, str):
        configured = [configured]
    if not isinstance(configured, list):
        raise ValueError("exclude in _config.yml must be a list of files, directories or patterns")
    return [_parse(text) for text in configured]


def _parse(text: object) -> Pattern:
    parts = tuple(p for p in text.strip().split("/") if p not in ("", ".")) if isinstance(text, str) else ()
    if not parts or ".." in parts:
        raise ValueError(f"exclude in _config.yml has invalid pattern {text!r}: "
                         "it must be a name or a path in the source directory, e.g. AGENT.md, \"*.yaml\" or ./notes")
    text = text.strip()
    if "/" not in text.rstrip("/"):  # just a name, so it can be in any folder
        parts = ("**", *parts)
    return Pattern(parts, directory_only=text.endswith("/"))
