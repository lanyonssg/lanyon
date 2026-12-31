"""File type and front matter associations. Run: python3 -m unittest discover tests"""
import shutil
import unittest
from pathlib import Path

from test_pages import SiteTest

PERMALINK = Path(__file__).parent.parent / "example/demo-site/_plugins/permalink.py"
MARKDOWN = """
def register(lanyon):
    lanyon.file_type(".md", lambda content, page, site: "<p>" + content + "</p>", output=".html", needs_front_matter=False)
"""


class AssociationsTest(SiteTest):
    def permalink_plugin(self):
        (self.src / "_plugins").mkdir(parents=True, exist_ok=True)
        shutil.copy(PERMALINK, self.src / "_plugins")

    def test_converter(self):
        self.write({
            "_plugins/markdown.py": MARKDOWN,
            "_layouts/default.html": "[{{ content }}]",
            "a.md": "---\nlayout: default\n---\n{{ page.url }} {{ page.path }}",
            "docs/index.md": "---\nlayout: false\n---\n{{ page.url }}",
            "plain.MD": "no front matter",
            "b.txt": "text",
        })
        self.build()
        self.assertEqual(self.read("a/index.html"), "[<p>/a/ a.md</p>]")
        self.assertEqual(self.read("docs/index.html"), "<p>/docs/</p>")
        self.assertEqual(self.read("plain/index.html"), "[<p>no front matter</p>]")
        self.assertEqual(self.read("b.txt"), "text")
        self.assertEqual(len([p for p in self.out.rglob("*") if p.is_file()]), 4)

    def test_converted_files_are_pages_without_front_matter(self):
        self.write({
            "_plugins/markdown.py": MARKDOWN + "    lanyon.file_type('.scss', lambda c, page, site: c, output='.css', needs_front_matter=False)\n",
            "a.md": "words",
            "list.txt": "---\n---\n{% for p in site.pages %}{{ p.url }};{% endfor %}",
            "style.scss": "a {}",
        })
        log = self.build()
        self.assertEqual(self.read("list.txt"), "/a/;/list.txt;")
        # There is no default layout, which is fine.
        self.assertEqual(self.read("a/index.html"), "<p>words</p>")
        self.assertNotIn("WARNING", log)

        self.write({"_layouts/default.html": "[{{ content }}]"})
        self.build()
        self.assertEqual(self.read("a/index.html"), "[<p>words</p>]")
        self.assertEqual(self.read("style.css"), "a {}")
        self.assertEqual(self.read("list.txt"), "/a/;/list.txt;")

    def test_extensions_run_before_the_converter_then_the_output_types(self):
        self.write({
            "_plugins/a_markdown.py": MARKDOWN,
            "_plugins/b_links.py": (
                "def register(lanyon):\n"
                "    lanyon.file_type('.html', lambda c, page, site: c + '!')\n"
                "    lanyon.file_type('.md', lambda c, page, site: c.replace('[[B]]', site['pages'][1]['url']))\n"
            ),
            "a.md": "---\n---\n[[B]]",
            "b.md": "---\n---\nb",
        })
        self.build()
        self.assertEqual(self.read("a/index.html"), "<p>/b/</p>!")

    def test_last_converter_wins(self):
        self.write({
            "_plugins/a.py": MARKDOWN,
            "_plugins/b.py": MARKDOWN.replace("p>", "div>"),
            "a.md": "x",
        })
        self.assertIn("_plugins.b replaces _plugins.a for .md files", self.build())
        self.assertEqual(self.read("a/index.html"), "<div>x</div>")

    def test_broken_plugins_and_circular_converters_do_not_stop_the_build(self):
        self.write({
            "_plugins/a.py": (
                "def register(lanyon):\n"
                "    lanyon.file_type('.x', lambda c, page, site: c + 'y', output='.y')\n"
                "    lanyon.file_type('.y', lambda c, page, site: c + 'x', output='.x')\n"
                "    lanyon.file_type('.x', lambda c, page, site: 1 / 0)\n"
                "    lanyon.file_type('md', None)\n"
            ),
            "a.x": "---\n---\nx",
        })
        log = self.build()
        self.assertEqual(self.read("a.y"), "xy")
        self.assertIn("division by zero", log)
        self.assertIn("must be an extension", log)

    def test_plugins_import_the_modules_they_ship(self):
        plugin = "from .vendor import engine\n" + MARKDOWN.replace('"<p>" + content + "</p>"', "engine.VALUE")
        self.write({"_plugins/markdown.py": plugin, "_plugins/vendor/engine.py": "VALUE = 'one'", "a.md": "x"})
        self.build(incremental=True)
        self.assertEqual(self.read("a/index.html"), "one")
        # An edit is picked up by the next build in the same process (watch mode).
        self.write({"_plugins/vendor/engine.py": "VALUE = 'second'"})
        self.build(incremental=True)
        self.assertEqual(self.read("a/index.html"), "second")

    def test_permalink(self):
        self.permalink_plugin()
        self.write({
            "_plugins/markdown.py": MARKDOWN,
            "a.md": "---\npermalink: /about/\n---\n{{ page.url }} {{ page.dir }}",
            "b.html": "---\npermalink: team\n---\nb",
            "c.html": "---\npermalink: /feed.xml\n---\nc",
            "d.html": "---\npermalink: /../../escape.html\n---\nd",
            "e.html": "---\n---\n{% for p in site.pages %}{{ p.url }} {% endfor %}",
        })
        self.assertIn("invalid uri", self.build())
        self.assertEqual(self.read("about/index.html"), "<p>/about/ /about/</p>")
        self.assertEqual(self.read("team.html"), "b")
        self.assertEqual(self.read("feed.xml"), "c")
        self.assertEqual(self.read("d/index.html"), "d")
        self.assertIn("/about/ /team /feed.xml", self.read("e/index.html"))
        self.assertFalse((self.tmp / "escape.html").exists())

    def test_warns_when_two_files_share_an_output(self):
        self.write({"_plugins/markdown.py": MARKDOWN, "a.md": "x", "a.html": "---\n---\ny", "b.md": "x", "b/index.md": "y"})
        log = self.build()
        self.assertIn("a.html and a.md are both written to a/index.html", log)
        self.assertIn("b/index.md and b.md are both written to b/index.html", log)

    def test_incremental_removes_old_outputs(self):
        self.permalink_plugin()
        self.write({"_plugins/markdown.py": MARKDOWN, "a.md": "---\npermalink: /one/\n---\na", "b.md": "b"})
        self.build(incremental=True)
        self.assertIn("0 written", self.build(incremental=True))

        self.write({"a.md": "---\npermalink: /two/\n---\na"})
        (self.src / "b.md").unlink()
        self.build(incremental=True)
        self.assertTrue((self.out / "two/index.html").exists())
        self.assertFalse((self.out / "one/index.html").exists())
        self.assertFalse((self.out / "b").exists())

        # Without the plugins, the source files are published under their own names.
        shutil.rmtree(self.src / "_plugins")
        self.build(incremental=True)
        self.assertEqual([p.name for p in self.out.rglob("*") if p.is_file()], ["a.md"])

    def test_before_layout_gets_final_content(self):
        self.write({
            # Loaded first, but its hook still runs after the others' handlers.
            "_plugins/a_send.py": (
                "def before_layout(site, page, content, path):\n"
                "    print('sent', path.name, page['url'], content)\n"
                "    return content + '!' if path.name == 'a.md' else None\n"
            ),
            "_plugins/b_markdown.py": MARKDOWN + (
                "    lanyon.file_type('.md', lambda c, page, site: c + ' md')\n"
                "    lanyon.file_type('.html', lambda c, page, site: c + ' html')\n"
            ),
            "_layouts/default.html": "[{{ content }}]",
            "_includes/part.md": "part of {{ page.path }}",
            "_data/team.yml": "- Ann\n- Bo\n",
            "a.md": "---\n---\n{% include 'part.md' %}{% for name in data.team %} {{ name }}{% endfor %}",
            "b.txt": "---\n---\ntext",
            "copied.txt": "no front matter",
        })
        log = self.build(incremental=True)
        self.assertIn("sent a.md /a/ <p>part of a.md Ann Bo md</p> html\n", log)
        self.assertIn("sent b.txt /b.txt text\n", log)
        self.assertNotIn("sent copied.txt", log)
        self.assertEqual(self.read("a/index.html"), "[<p>part of a.md Ann Bo md</p> html!]")
        self.assertEqual(self.read("b.txt"), "text")
        self.assertNotIn("sent", self.build(incremental=True))


if __name__ == "__main__":
    unittest.main()
