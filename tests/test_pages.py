"""site.pages. Run: python3 -m unittest discover tests"""
import contextlib
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lanyon.pages import page_url
from lanyon.site import build_site

LIST = "---\ntitle: Home\n---\n{% for p in site.pages %}{{ p.title }}={{ p.url }};{% endfor %}"


class SiteTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.src, self.out = self.tmp / "src", self.tmp / "out"

    def write(self, files):
        for name, text in files.items():
            path = self.src / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text if isinstance(text, bytes) else text.encode())

    def build(self, **kwargs):
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            build_site(str(self.src), str(self.out), cache_file=str(self.tmp / "state.json"), **kwargs)
        return log.getvalue()

    def read(self, name):
        return (self.out / name).read_text(encoding="utf-8")


class PagesTest(SiteTest):
    def test_urls(self):
        for rel, url in {
            "index.html": "/index.html", "docs/index.html": "/docs/index.html", "docs/a b#?é.md": "/docs/a%20b%23%3F%C3%A9.md",
            "myindex.html": "/myindex.html", "index.md": "/index.md", "a/index.htm": "/a/index.htm",
        }.items():
            self.assertEqual(page_url(rel), url)

    def test_lists_published_files_with_front_matter_by_filename(self):
        self.write({
            "index.html": LIST,
            "z/about.html": "---\ntitle: About\n---\n",
            "empty.txt": "---\n---\n",
            "plain.html": "no front matter",
            "rule.txt": "--- not front matter",
            "image.png": b"---\n\xff\xfe\n---\n",
            "_drafts/d.html": "---\ntitle: Draft\n---\n",
            "_layouts/default.html": "---\ntitle: Layout\n---\n",
        })
        self.build()
        self.assertEqual(self.read("index.html"), "About=/z/about/;=/empty.txt;Home=/;")

    def test_page_attributes(self):
        show = "{{ page.name }} {{ page.path }} {{ page.uri }} {{ page.url }} {{ page.dir }}"
        self.write({
            "d/a.html": f"---\ntitle: A\n---\n{show}",
            "d/index.html": f"---\n---\n{show}",
            "d/a.txt": f"---\n---\n{show}",
            "d/set.html": f"---\nname: Bob\npath: p\ndir: d\ncontent: ignored\n---\n{show}",
        })
        self.build()
        self.assertEqual(self.read("d/a/index.html"), "a.html d/a.html /d/a/ /d/a/ /d/a/")
        self.assertEqual(self.read("d/index.html"), "index.html d/index.html /d/ /d/ /d/")
        self.assertEqual(self.read("d/a.txt"), "a.txt d/a.txt /d/a.txt /d/a.txt /d/")
        self.assertEqual(self.read("d/set/index.html"), "Bob p /d/set/ /d/set/ d")

    def test_front_matter_moves_a_page(self):
        show = "---\n{{ page.uri }} {{ page.url }} {{ page.dir }}"
        self.write({
            "a.html": f"---\nuri: /about/\n{show}",
            "b.html": f"---\nurl: team/us\n{show}",
            "c.html": f"---\nuri: https://example.com/x\n{show}",
            "d.html": f"---\nuri: /../../escape.html\n{show}",
            "e.html": f"---\nuri:\n{show}",
        })
        self.assertEqual(self.build().count("invalid uri"), 3)
        self.assertEqual(self.read("about/index.html"), "/about/ /about/ /about/")
        self.assertEqual(self.read("team/us.html"), "/team/us /team/us /team/")
        for name in "cde":
            self.assertEqual(self.read(f"{name}/index.html"), f"/{name}/ /{name}/ /{name}/")
        self.assertFalse((self.tmp / "escape.html").exists())

    def test_plugins_move_a_page_by_uri_or_url(self):
        self.write({
            "_plugins/move.py": (
                "def register(lanyon):\n"
                "    lanyon.front_matter('to', lambda value, page, site: page.update(uri=value))\n"
                "def before_build(site):\n"
                "    site['pages'][1]['url'] = '/z/b.html'\n"
            ),
            "a.html": "---\nto: /y/a.html\n---\n{{ page.url }} {{ page.dir }}",
            "b.html": "---\n---\n{{ page.uri }} {{ page.dir }}",
        })
        self.build()
        self.assertEqual(self.read("y/a.html"), "/y/a.html /y/")
        self.assertEqual(self.read("z/b.html"), "/z/b.html /z/")

    def test_plugins_can_look_pages_up_and_change_them(self):
        self.write({
            "_plugins/links.py": (
                "import re\n"
                "def before_build(site):\n"
                "    for page in site['pages']:\n"
                "        page['title'] = page['title'].upper()\n"
                "def before_render(site, page, body, path):\n"
                "    page['title'] = 'leak'\n"
                "    urls = {p['title']: p['url'] for p in site['pages']}\n"
                "    return page, re.sub(r'\\[\\[(.+?)\\]\\]', lambda m: urls[m[1].upper()], body)\n"
            ),
            "a.md": "---\ntitle: One\n---\n[[Two]]",
            "b.md": "---\ntitle: Two\n---\n[[One]]",
        })
        self.build()
        self.assertEqual((self.read("a.md"), self.read("b.md")), ("/b.md", "/a.md"))

    def test_plugin_filters_and_common_liquid(self):
        self.write({
            "_plugins/shout.py": "def register_filters(env):\n    env.filters['shout'] = lambda s, end='!': str(s).upper() + end\n    env.filters['up'] = env.filters['upcase']\n",
            "_includes/x.html": "inc {{ page.title }}",
            "a.html": (
                "---\ntitle: hi\ntags: [b, a]\n---\n"
                "{{ page.title | shout }} {{ page.title | shout: '?' }} {{ page.title | up }} {% include 'x.html' %} {% assign t = page.tags | sort %}{{ t | join: ',' }} "
                "{% if page.nope %}no{% else %}{{ page.nope | default: 'yes' }}{% endif %} {{ '2026-01-02' | date: '%Y' }}"
            ),
        })
        self.assertNotIn("WARNING", self.build())
        self.assertEqual(self.read("a/index.html"), "HI! HI? HI inc hi a,b yes 2026")

    def test_incremental(self):
        self.write({"index.html": LIST, "a.html": "---\ntitle: A\n---\nx"})
        self.build(incremental=True)
        self.assertIn("0 written", self.build(incremental=True))

        # Body only: just that page.
        self.write({"a.html": "---\ntitle: A\n---\nlonger"})
        self.assertIn("1 written", self.build(incremental=True))
        self.assertEqual(self.read("a/index.html"), "longer")

        # Front matter, a new page and a removed page all reach the listing.
        self.write({"a.html": "---\ntitle: AA\n---\nlonger"})
        self.build(incremental=True)
        self.assertEqual(self.read("index.html"), "AA=/a/;Home=/;")
        self.write({"b.html": "---\ntitle: B\n---\n"})
        self.build(incremental=True)
        self.assertEqual(self.read("index.html"), "AA=/a/;B=/b/;Home=/;")
        (self.src / "a.html").unlink()
        self.build(incremental=True)
        self.assertEqual(self.read("index.html"), "B=/b/;Home=/;")
        self.assertFalse((self.out / "a").exists())

    def test_incremental_restores_missing_files(self):
        self.write({"index.html": "home", "a/b.txt": "b", "c.txt": "c"})
        self.build(incremental=True)
        (self.out / "c.txt").unlink()
        self.assertIn("1 written, 2 unchanged", self.build(incremental=True))
        shutil.rmtree(self.out)
        self.assertIn("3 written, 0 unchanged", self.build(incremental=True))
        self.assertEqual(self.read("a/b.txt"), "b")

    def test_upgrading_lanyon_rebuilds(self):
        self.write({"index.html": "home"})
        self.build(incremental=True)
        self.assertIn("0 written, 1 unchanged", self.build(incremental=True))
        with mock.patch("lanyon.site.program_fingerprint", return_value="another version"):
            self.assertIn("1 written, 0 unchanged", self.build(incremental=True))


if __name__ == "__main__":
    unittest.main()
