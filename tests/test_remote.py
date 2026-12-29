"""Plugins and themes from git repositories. Run: python3 -m unittest discover tests

Uses local repositories over file://, so it needs git but no network.
"""
import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lanyon import remote
from lanyon.site import build_site


class ConfigTest(unittest.TestCase):
    def test_accepts_full_urls(self):
        for url, expected in {
            "https://github.com/lanyonssg/someplugin.git": None,
            "https://git.example.org:8443/a/b/c.git/": "https://git.example.org:8443/a/b/c.git",
            "github.com/lanyonssg/someplugin.git": "https://github.com/lanyonssg/someplugin.git",
            "git@gitlab.com:group/plugin.git": None,
            "ssh://git@example.org/plugin.git": None,
        }.items():
            with self.subTest(url):
                self.assertEqual(remote.normalize_url(url, "theme"), expected or url)

    def test_rejects_anything_else(self):
        for value in (
            "lanyonssg/someplugin", "lanyonssg/someplugin.git", "someplugin", "../plugin.git",
            "https://github.com/lanyonssg/someplugin", "ext::sh -c id .git", "ext::x.git",
            "--upload-pack=x.git", "", 3, {"url": "https://github.com/a/b.git"},
        ):
            with self.subTest(value), self.assertRaisesRegex(ValueError, "full git repository URL"):
                remote.normalize_url(value, "theme")

    def test_plugins_is_a_list_and_theme_is_not(self):
        url = "https://github.com/a/b.git"
        self.assertEqual(remote.plugin_urls({"plugins": [url, url]}), [url])
        self.assertEqual(remote.plugin_urls({"plugins": None}), [])
        self.assertIsNone(remote.theme_url({}))
        with self.assertRaisesRegex(ValueError, "must be a list"):
            remote.plugin_urls({"plugins": url})
        with self.assertRaisesRegex(ValueError, "single"):
            remote.theme_url({"theme": [url]})

    def test_credentials_are_not_shown(self):
        with self.assertRaises(ValueError) as caught:
            remote.normalize_url("https://user:secret@github.com/a/b", "theme")
        self.assertNotIn("secret", str(caught.exception))


class BuildTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.src, self.out = self.tmp / "src", self.tmp / "out"
        env = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.tmp / "cache")})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(remote._fetched.clear)

    def git(self, repo, *args):
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
            check=True, capture_output=True,
        )

    def write(self, root, files):
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def repo(self, name, files):
        """Create or add a commit to a repository; returns its URL."""
        path = self.tmp / "repos" / f"{name}.git"
        if not path.exists():
            path.mkdir(parents=True)
            self.git(path, "init", "-q")
        self.write(path, files)
        self.git(path, "add", "-A")
        self.git(path, "commit", "-q", "-m", "x")
        return f"file://{path}"

    def build(self, new_process=True, **kwargs):
        if new_process:
            remote._fetched.clear()
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            build_site(str(self.src), str(self.out), cache_file=str(self.tmp / "state.json"), **kwargs)
        return log.getvalue()

    def read(self, name):
        return (self.out / name).read_text(encoding="utf-8")

    def test_plugins_run_in_order_then_local_ones(self):
        hook = "def after_render(site, page, rendered, path):\n    return rendered + '{}'\n"
        b = self.repo("b", {"b.py": hook.format("b"), "setup.py": "raise SystemExit(1)"})
        a = self.repo("a", {"a.py": hook.format("a")})
        self.write(self.src, {
            "_config.yml": f"plugins:\n  - {b}\n  - {a}\n",
            "_plugins/local.py": hook.format("L"),
            "index.html": "x",
        })
        self.build()
        self.assertEqual(self.read("index.html"), "xbaL")

    def test_each_plugin_repository_imports_its_own_modules(self):
        plugin = "from .vendor import lib\ndef after_render(site, page, rendered, path):\n    return rendered + lib.V\n"
        urls = [
            self.repo(name, {"plugin.py": plugin, "vendor/lib.py": f"V = '{name}'"})
            for name in ("a.b", "c-d")
        ]
        self.write(self.src, {"_config.yml": f"plugins: {urls}\n", "index.html": "x"})
        self.build()
        self.assertEqual(self.read("index.html"), "xa.bc-d")

    def test_theme_with_site_overrides(self):
        theme = self.repo("theme", {
            "README.md": "about the theme",
            "_layouts/default.html": '{% include "head.html" %}{% include "foot.html" %}{{ content }}',
            "_layouts/post.html": "theme post",
            "_includes/head.html": "theme-head ",
            "_includes/foot.html": "theme-foot ",
            "assets/a.css": "theme {{ site.color }}",
            "assets/b.css": "theme",
        })
        self.write(self.src, {
            "_config.yml": f"theme: {theme}\ncolor: red\n",
            "_includes/foot.html": "site-foot ",
            "_layouts/post.html": "site post",
            "assets/b.css": "site",
            "index.html": "---\nlayout: default\n---\nhi",
            "post.html": "---\nlayout: post\n---\nhi",
        })
        self.build(incremental=True)
        self.assertEqual(self.read("index.html"), "theme-head site-foot hi")
        self.assertEqual(self.read("post.html"), "site post")
        self.assertEqual(self.read("assets/a.css"), "theme red")
        self.assertEqual(self.read("assets/b.css"), "site")
        self.assertFalse((self.out / "README.md").exists())

        # Nothing changed: nothing is rebuilt.
        self.assertIn("0 written", self.build(incremental=True))

        # Removing an override brings the theme's file back.
        (self.src / "assets/b.css").unlink()
        self.build(incremental=True)
        self.assertEqual(self.read("assets/b.css"), "theme")

        # A new theme commit rebuilds pages, but only once refetched.
        self.repo("theme", {"_includes/head.html": "new-head "})
        self.assertIn("0 written", self.build(new_process=False, incremental=True))
        self.build(incremental=True)
        self.assertEqual(self.read("index.html"), "new-head site-foot hi")

        # Dropping the theme removes its assets.
        self.write(self.src, {"_config.yml": "color: red\n"})
        self.build(incremental=True)
        self.assertFalse((self.out / "assets/a.css").exists())

    def test_theme_symlinks_do_not_leak_files(self):
        (self.tmp / "secret").write_text("hunter2")
        path = self.tmp / "repos" / "theme.git" / "assets"
        path.mkdir(parents=True)
        self.git(path.parent, "init", "-q")
        (path / "x.txt").symlink_to(self.tmp / "secret")
        self.write(self.src, {"_config.yml": f"theme: {self.repo('theme', {})}\n"})
        self.build()
        self.assertNotIn("hunter2", self.read("assets/x.txt"))

    def test_unreachable_repository(self):
        url = self.repo("theme", {"assets/a.css": "a"})
        self.write(self.src, {"_config.yml": f"theme: {url}\n"})
        self.build()
        repo = self.tmp / "repos" / "theme.git"
        repo.rename(repo.with_name("gone"))
        self.assertIn("using the cached copy", self.build())

        self.write(self.src, {"_config.yml": f"plugins: ['file://{self.tmp}/nope.git']\n"})
        with self.assertRaisesRegex(RuntimeError, "could not fetch"):
            self.build()

    def test_warns_about_repositories_with_nothing_in_them(self):
        url = self.repo("empty", {"README.md": "x"})
        self.write(self.src, {"_config.yml": f"theme: {url}\nplugins:\n  - {url}\n", "a.txt": "a"})
        log = self.build()
        self.assertIn("theme repository empty has no", log)
        self.assertIn("plugin repository empty has no", log)
        self.assertEqual(self.read("a.txt"), "a")

    def test_damaged_checkout_is_recloned(self):
        url = self.repo("theme", {"assets/a.css": "a"})
        self.write(self.src, {"_config.yml": f"theme: {url}\n"})
        self.build()
        checkout = remote._fetched[url].path
        (checkout / ".git" / "HEAD").unlink()
        self.build()
        self.assertEqual(self.read("assets/a.css"), "a")

    def test_ignores_git_hook_environment(self):
        url = self.repo("theme", {"assets/a.css": "a"})
        self.write(self.src, {"_config.yml": f"theme: {url}\n"})
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.tmp / "elsewhere"), "GIT_INDEX_FILE": "idx"}):
            self.build()
            self.build()
        self.assertEqual(self.read("assets/a.css"), "a")


if __name__ == "__main__":
    unittest.main()
