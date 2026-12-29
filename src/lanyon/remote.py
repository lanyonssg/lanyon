"""Remote plugins and themes: git repositories named by URL in _config.yml.

    plugins:
      - https://github.com/lanyonssg/someplugin.git
    theme: https://github.com/lanyonssg/sometheme.git

No host is assumed, so shorthand like `lanyonssg/someplugin` is an error.
A URL without a scheme (`github.com/lanyonssg/someplugin.git`) means https.

A plugin or theme repository can have a _config.yml of its own, with the same
`plugins:` list, to require other plugins. See fetch_all for how they are
ordered. Nothing else in that file is used.

Each repository is shallow-cloned from its default branch into the user's
cache dir, using the `git` found on PATH (and so whatever credentials it is
already set up with). It is fetched once per lanyon process: every one-shot
build picks up new commits, but watch mode doesn't hit the network on every
rebuild.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .config import CONFIG_FILE_NAME, load_site_config

# An allowlist, because git also has transports that run arbitrary commands
# (`ext::sh -c ...`).
_SCHEME_URL = re.compile(r"(?:https?|ssh|git)://[^/\s]+/\S+|file:///\S+")
_SCP_URL = re.compile(r"[\w.-]+@[A-Za-z0-9][\w.-]*:\S+")  # git@host:owner/repo.git
_BARE_URL = re.compile(r"(?:localhost|[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)(?::\d+)?/\S+")

# Set when lanyon is run from a git hook; they would point our git commands
# at the repository being committed to instead of at the checkout.
_REPO_ENV_VARS = (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
    "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX",
)


@dataclass(frozen=True)
class Checkout:
    name: str  # repository name, e.g. "someplugin"
    path: Path
    commit: str


# Repositories already brought up to date by this process, by URL.
_fetched: dict[str, Checkout] = {}


def _redact(text: str) -> str:
    """Drop `user:token@` from any URLs in text, so it is safe to log."""
    return re.sub(r"://[^/\s@]+@", "://", text)


def normalize_url(value: object, key: str, source: str = CONFIG_FILE_NAME) -> str:
    """Validate a repository URL from the config, adding https:// if it has no scheme.

    source is the config file it came from, for the error message.
    """
    if isinstance(value, str):
        url = value.strip().rstrip("/")
        if url.endswith(".git"):
            if _SCHEME_URL.fullmatch(url) or _SCP_URL.fullmatch(url):
                return url
            if _BARE_URL.fullmatch(url):
                return f"https://{url}"
    raise ValueError(
        f"{source}: {key}: {_redact(repr(value))} is not a full git repository URL "
        "(expected something like https://github.com/lanyonssg/someplugin.git)"
    )


def _same_repository(url: str) -> str:
    """A key that is equal for the https, ssh and git@ URLs of one repository."""
    if "://" in url:
        scheme, rest = url.split("://", 1)
        host, _, path = rest.partition("/")
        host = host.rpartition("@")[2]
        host = host.removesuffix({"https": ":443", "http": ":80", "ssh": ":22", "git": ":9418"}.get(scheme, ":"))
    else:
        host, _, path = url.rpartition("@")[2].partition(":")
    return f"{host.lower()}/{path.lstrip('/')}"


def plugin_urls(config: dict, source: str = CONFIG_FILE_NAME) -> list[str]:
    value = config.get("plugins")
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{source}: plugins must be a list of git repository URLs")
    return list(dict.fromkeys(normalize_url(item, "plugins", source) for item in value))


def theme_url(config: dict) -> str | None:
    value = config.get("theme")
    if value is None:
        return None
    if isinstance(value, list):
        raise ValueError("_config.yml: theme must be a single git repository URL, not a list")
    return normalize_url(value, "theme")


def cache_root() -> Path:
    """Where checkouts live: $XDG_CACHE_HOME/lanyon/repos, or ~/.cache/lanyon/repos.

    Unlike the incremental cache this isn't under the shared system temp
    dir: plugin code is executed from here, so other users must not be able
    to plant files in it.
    """
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return Path(base).resolve() / "lanyon" / "repos"


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _REPO_ENV_VARS}
    # Fail on a private repository without credentials, rather than hang.
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    # The PyInstaller binary points these at its own bundled libraries,
    # which can break system programs. It keeps the original in *_ORIG.
    for var in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        original = env.pop(f"{var}_ORIG", None)
        if original is not None:
            env[var] = original
        elif hasattr(sys, "_MEIPASS"):
            env.pop(var, None)
    return env


def _git(*args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args], env=_git_env(), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, errors="replace",
        )
    except FileNotFoundError:
        raise RuntimeError("git is not installed, but is needed for plugins/theme in _config.yml") from None
    if result.returncode != 0:
        raise RuntimeError(_redact(result.stderr.strip()) or f"git exited with status {result.returncode}")
    return result.stdout.strip()


def _git_in(path: Path, *args: str) -> str:
    # Explicit paths rather than `-C path`, so that a damaged checkout can't
    # make git walk up and act on some repository in a parent directory.
    return _git(f"--git-dir={path / '.git'}", f"--work-tree={path}", *args)


def _clone(url: str, path: Path) -> None:
    """Clone via a temp dir, so an interrupted clone never looks complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".clone-") as tmp:
        clone = Path(tmp) / "repo"
        # core.symlinks=false checks links out as plain text files, so a
        # theme can't publish files from elsewhere on this machine.
        _git("clone", "--quiet", "--depth=1", "--config", "core.symlinks=false", "--", url, str(clone))
        # Fails for an empty repository, which would be no use as a checkout.
        _git_in(clone, "rev-parse", "--verify", "HEAD")
        if path.exists():
            shutil.rmtree(path)
        clone.rename(path)


def _update(path: Path) -> None:
    _git_in(path, "fetch", "--quiet", "--depth=1", "origin", "HEAD")
    _git_in(path, "reset", "--quiet", "--hard", "FETCH_HEAD")


def fetch(url: str) -> Checkout:
    """Return an up-to-date checkout of url.

    If the remote can't be reached, an earlier checkout is used with a
    warning. Without one this raises: publishing a site that is missing its
    theme or a plugin would be worse than not publishing it.
    """
    if url in _fetched:
        return _fetched[url]

    name = re.split(r"[/:]", url)[-1].removesuffix(".git")
    path = cache_root() / f"{name}-{hashlib.sha256(url.encode('utf-8')).hexdigest()[:16]}"

    try:
        commit = _git_in(path, "rev-parse", "--verify", "HEAD") if path.exists() else None
    except RuntimeError:
        commit = None  # damaged checkout: clone it again

    if commit is None:
        try:
            _clone(url, path)
        except RuntimeError as exc:
            raise RuntimeError(f"could not fetch {_redact(url)}: {exc}") from None
    else:
        try:
            _update(path)
        except RuntimeError as exc:
            print(f"WARNING: could not update {_redact(url)}: {exc}, using the cached copy")

    commit = _git_in(path, "rev-parse", "--verify", "HEAD")
    print(f"fetched {_redact(url)} ({commit[:7]})")
    _fetched[url] = Checkout(name, path, commit)
    return _fetched[url]


def _required_urls(checkout: Checkout) -> list[str]:
    source = f"{CONFIG_FILE_NAME} in {checkout.name}"
    try:
        config = load_site_config(checkout.path)
    except Exception as exc:  # noqa: BLE001 - say which repository is broken
        raise ValueError(f"{source}: {exc}") from None
    return plugin_urls(config, source)


def fetch_all(config: dict) -> tuple[list[Checkout], Checkout | None]:
    """Fetch the site's plugins and theme, and every plugin those require.

    Returns the plugins in load order, and the theme. What loads last wins
    (the converter for a file type, a filter's name), so repositories closer to
    the site load later: first the plugins required by required plugins, then
    those the theme and the site's plugins require, then the site's own list.
    A list's order is kept within each of those steps.

    A repository that is listed more than once loads once, for the listing
    closest to the site, whose URL is the one used. That also ends the search
    when plugins require each other.
    """
    urls, theme_repo = plugin_urls(config), theme_url(config)  # validate both before fetching
    theme = None
    seen = set()
    levels = []
    wanted = [(url, None) for url in urls]
    while wanted or not levels:
        level = []
        for url, parent in wanted:
            key = _same_repository(url)
            if key in seen:
                continue
            seen.add(key)
            try:
                level.append(fetch(url))
            except RuntimeError as exc:
                if parent is None:
                    raise
                raise RuntimeError(f"{exc} (required by {parent})") from None
            if parent is not None:
                print(f"plugin repository {level[-1].name} is required by {parent}")
        parents = list(level)
        if not levels and theme_repo:
            theme = fetch(theme_repo)
            parents.insert(0, theme)
        levels.append(level)
        wanted = [(url, parent.name) for parent in parents for url in _required_urls(parent)]
    return [checkout for level in reversed(levels) for checkout in level], theme
