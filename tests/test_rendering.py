"""Pretty links, relative links, and which files are rendered. Run: python3 -m unittest discover tests"""
import os
import unittest

from lanyon.prettify import DEFAULT_EXTENSIONS, load_prettify_extensions
from lanyon.relative_links import fix_links
from test_pages import SiteTest

FM = "---\n---\n"
MARKDOWN = "def register(lanyon):\n    lanyon.file_type('.md', lambda c, page, site: c, output='.html', needs_front_matter=False)\n"
LIQUID = "{{ 1 | plus: 1 }}"


class RenderingTest(SiteTest):
    def outputs(self):
        return sorted(p.relative_to(self.out).as_posix() for p in self.out.rglob("*") if p.is_file())


class PrettyLinksTest(RenderingTest):
    def test_default(self):
        self.write({
            "_plugins/md.py": MARKDOWN,
            "docs/Runbooks/PreView.md": "{{ page.uri }}",
            "index.md": "{{ page.uri }}",
            "docs/index.htm": FM + "{{ page.uri }}",
            "a.HTM": FM,
            "v1.2.md": "{{ page.uri }}",
            "set.md": "---\nuri: /Else.html\n---\n",
            "tool.php": FM + "{{ page.uri }}",
            "feed.xml": FM,
            "404.md": "---\nuri: 404.html\n---\n{{ page.uri }}",
            "sub/404.md": "",
            "google123.html": "google-site-verification: google123.html",
            "diagram.svg": "<svg/>",
            "diagram.png": b"\xff\xfe",
        })
        self.assertNotIn("WARNING", self.build())
        self.assertEqual(self.outputs(), sorted([
            "docs/Runbooks/PreView/index.html", "index.html", "docs/index.html", "a/index.html", "v1.2/index.html",
            "Else.html", "tool.php", "feed.xml", "404.html", "sub/404/index.html", "google123.html", "diagram.svg", "diagram.png",
        ]))
        for name, uri in {"docs/Runbooks/PreView/index.html": "/docs/Runbooks/PreView/", "index.html": "/",
                          "docs/index.html": "/docs/", "v1.2/index.html": "/v1.2/", "tool.php": "/tool.php",
                          "404.html": "/404.html"}.items():
            self.assertEqual(self.read(name), uri)

    def test_setting(self):
        files = {"_plugins/md.py": MARKDOWN, "a.md": "", "b.html": FM, "c.php": FM, "docs/index.html": FM + "{{ page.uri }}"}
        for config, outputs, index in [
            ("[]", ["a.html", "b.html", "c.php"], "/docs/index.html"),
            ("", ["a.html", "b.html", "c.php"], "/docs/index.html"),
            ("false", ["a.html", "b.html", "c.php"], "/docs/index.html"),
            ("[md]", ["a/index.html", "b.html", "c.php"], "/docs/index.html"),
            ("[.HTML, php]", ["a.html", "b/index.html", "c/index.php"], "/docs/"),
        ]:
            self.write({**files, "_config.yml": f"prettify_extensions: {config}"})
            with self.subTest(config):
                self.build(incremental=True)  # which also removes what the last one wrote
                self.assertEqual(self.outputs(), sorted([*outputs, "docs/index.html"]))
                self.assertEqual(self.read("docs/index.html"), index)

    def test_invalid_setting(self):
        for value in (5, {"html": True}, [5], [""], ["a/b"], ["*.md"]):
            with self.subTest(value), self.assertRaisesRegex(ValueError, "prettify_extensions"):
                load_prettify_extensions({"prettify_extensions": value})
        self.assertEqual(load_prettify_extensions({}), set(DEFAULT_EXTENSIONS))

    def test_plugins_change_the_list(self):
        plugin = (
            "def register(lanyon):\n"
            "    lanyon.file_type('.rst', lambda c, page, site: c, output='.html', needs_front_matter=False)\n"
            "    lanyon.prettify_extensions |= {'RST', '*'}\n"
            "    lanyon.prettify_extensions.discard('.html')\n"
        )
        files = {"_plugins/p.py": plugin, "a.rst": "{{ site.prettify_extensions | join: ' ' }}", "b.html": FM}
        self.write(files)
        self.assertIn("'*', which isn't a file extension", self.build())
        self.assertEqual(self.outputs(), ["a/index.html", "b.html"])
        self.assertEqual(self.read("a/index.html"), ".htm .markdown .md .rst")

        # Off is off.
        self.write({"_config.yml": "prettify_extensions: []"})
        self.build(incremental=True)
        self.build(incremental=True)
        self.assertTrue((self.out / "a.html").exists())

    def test_markdown_without_a_converter_keeps_its_path(self):
        self.write({"a.md": FM + LIQUID, "b.md": LIQUID})
        self.build()
        self.assertEqual((self.read("a.md"), self.read("b.md")), ("2", LIQUID))

    def test_page_next_to_a_file_with_the_same_name(self):
        self.write({"_plugins/md.py": MARKDOWN, "install": "#!/bin/sh\n", "install.md": "{{ page.uri }}"})
        self.assertIn("install.md is written to install.html, because install is a file", self.build())
        self.assertEqual(self.read("install.html"), "/install.html")

    def test_php_with_a_uri_stays_php(self):
        self.write({"a.php": "---\nuri: /contact/\n---\n<?php ?>", "b.php": "---\nuri: /b2\n---\n<?php ?>"})
        self.build()
        self.assertEqual(self.outputs(), ["b2.php", "contact/index.php"])


class WhatIsRenderedTest(RenderingTest):
    def test_files_without_front_matter_are_copied(self):
        self.write({
            "_config.yml": "collections: [posts]",
            "_plugins/p.py": "def after_render(site, page, rendered, path):\n    return rendered + '!'\n",
            "run.sh": f"#!/bin/sh\r\necho {LIQUID}\n", "posts/x.html": LIQUID, "yes.txt": FM + LIQUID,
            "list.txt": FM + "{% for p in site.all_pages %}{{ p.name }} {% endfor %}",
        })
        (self.src / "run.sh").chmod(0o755)
        self.build(incremental=True)
        self.assertEqual((self.out / "run.sh").read_bytes(), (self.src / "run.sh").read_bytes())
        self.assertTrue(os.access(self.out / "run.sh", os.X_OK))
        self.assertEqual(self.read("posts/x.html"), LIQUID)
        self.assertEqual(self.read("yes.txt"), "2!")
        self.assertEqual(self.read("list.txt"), "list.txt yes.txt !")

        (self.src / "run.sh").chmod(0o444)
        self.assertIn("1 written", self.build(incremental=True))
        (self.src / "run.sh").chmod(0o644)
        self.assertIn("1 written", self.build(incremental=True))
        self.assertTrue(os.access(self.out / "run.sh", os.W_OK))

    def test_converters_need_front_matter_unless_they_say_so(self):
        plugin = (
            "def register(lanyon):\n"
            "    optional = {'needs_front_matter': False} if lanyon.site.get('all_markdown') else {}\n"
            "    lanyon.file_type('.md', lambda c, page, site: '<p>' + c, output='.html', **optional)\n"
        )
        self.write({"_plugins/md.py": plugin, "a.md": LIQUID, "b.md": FM + LIQUID,
                    "c.html": FM + '<a href="a.md">{% for p in site.pages %}{{ p.name }} {% endfor %}'})
        self.assertIn("copied  a.md\n", self.build(incremental=True))
        self.assertEqual(self.outputs(), ["a.md", "b/index.html", "c/index.html"])
        self.assertEqual(self.read("a.md"), LIQUID)
        self.assertEqual(self.read("c/index.html"), '<a href="../a.md">b.md c.html ')

        self.write({"_config.yml": "all_markdown: true"})
        self.build(incremental=True)
        self.assertEqual(self.outputs(), ["a/index.html", "b/index.html", "c/index.html"])
        self.assertEqual(self.read("a/index.html"), "<p>2")

    def test_adding_front_matter_later(self):
        self.write({"a.html": LIQUID})
        self.build(incremental=True)
        self.assertEqual(self.outputs(), ["a.html"])
        self.write({"a.html": FM + LIQUID})
        self.build(incremental=True)
        self.assertEqual(self.outputs(), ["a/index.html"])

    def test_css_and_js(self):
        self.write({
            "_config.yml": "color: red\ncollections:\n  docs: {layout: default}\n",
            "_layouts/default.html": "<html>{{ content }}</html>",
            "_layouts/something.css": "---\nlayout: outer\n---\n/* {{ page.name }} */ {{ content }}",
            "_layouts/outer.css": "@layer x { {{ content }} }",
            "_layouts/outer.html": "wrong",
            "plain.css": "a { color: {{ site.color }} }",
            "docs/a.css": FM + "a { color: {{ site.color }} }",
            "docs/a.js": FM + "color = '{{ site.color }}'",
            "docs/a.html": FM + "page",
            "b.css": "---\nlayout: something.css\n---\na { color: {{ site.color }} }",
            "c.css": "---\nlayout: something\n---\nc",
        })
        self.assertNotIn("WARNING", self.build())
        self.assertEqual(self.read("plain.css"), "a { color: {{ site.color }} }")
        self.assertEqual(self.read("docs/a.css"), "a { color: red }")
        self.assertEqual(self.read("docs/a.js"), "color = 'red'")
        self.assertEqual(self.read("docs/a/index.html"), "<html>page</html>")
        self.assertEqual(self.read("b.css"), "@layer x { /* b.css */ a { color: red } }")
        self.assertEqual(self.read("c.css"), "@layer x { /* c.css */ c }")

    def test_pages_do_not_get_a_stylesheets_layout(self):
        self.write({"_plugins/md.py": MARKDOWN, "_layouts/default.css": "wrong", "a.md": "x"})
        self.assertNotIn("WARNING", self.build())
        self.assertEqual(self.read("a/index.html"), "x")

    def test_layout_null(self):
        null = f"---\nlayout: null\n---\n{LIQUID}"
        self.write({
            "_plugins/md.py": MARKDOWN,
            "_config.yml": "collections:\n  docs: {layout: default}\n",
            "_layouts/default.html": "[{{ content }}]",
            "a.md": null, "b.html": null, "c.css": null, "docs/d.md": null, "docs/e.md": "e",
        })
        self.assertNotIn("WARNING", self.build())
        for name in ("a/index.html", "b/index.html", "c.css", "docs/d/index.html"):
            self.assertEqual(self.read(name), "2")
        self.assertEqual(self.read("docs/e/index.html"), "[e]")


class RelativeLinksTest(RenderingTest):
    KNOWN = {
        "docs/a b.png": "/docs/a%20b.png", "docs/other.md": "/docs/other/", "docs/other/": "/docs/other/", "docs/other.html": "/docs/other/",
        "docs/": "/docs/", "docs/index.md": "/docs/", "/": "/", "docs/sub/": "/docs/sub/", "docs/x:y.md": "/docs/x:y/",
        "moved/near.png": "/moved/near.png",
    }

    def fix(self, html, rel="docs/preview.md", address="/docs/preview/", pretty=True):
        return fix_links(html, rel, address, pretty, self.KNOWN)

    def test_urls(self):
        for url, expected in {
            "a%20b.png": "../a%20b.png", "./a b.png?x=1#y": "../a%20b.png?x=1#y", "other.md#top": "../other/#top",
            "other.html": "../other/", "sub/": "../sub/", "../": "../../", "./": "../", "index.md": "../",
            "later.png": "../later.png", "./later.png?a=1&amp;b=2": "../later.png?a=1&amp;b=2", "../up.png": "../../up.png",
            "../other/": "../other/",  # already written for the new address
            "#top": "#top", "?q": "?q", "": "", "/x.png": "/x.png", "//cdn.example/x": "//cdn.example/x",
            "https://example.com/x": "https://example.com/x", "mailto:a@b.c": "mailto:a@b.c", "data:,x": "data:,x",
        }.items():
            with self.subTest(url):
                self.assertEqual(self.fix(f'<a href="{url}">'), f'<a href="{expected}">')

    def test_pages_that_were_not_moved_or_have_a_uri(self):
        for rel, address, url, expected in [
            ("docs/index.md", "/docs/", "a%20b.png", "a%20b.png"), ("docs/index.md", "/docs/", "other.md", "other/"),
            ("docs/index.md", "/docs/", "later.png", "later.png"), ("docs/index.md", "/docs/", "x:y.md", "x:y.md"),
            ("docs/index.md", "/docs/", "./x:y.md", "./x:y/"),
            ("docs/s.md", "/moved/", "a%20b.png", "../docs/a%20b.png"), ("docs/s.md", "/moved/", "near.png", "near.png"),
            ("docs/s.md", "/moved/", "later.png", "later.png"),
            ("docs/tool.php", "/docs/tool.php", "other.html", "other/"),
        ]:
            with self.subTest(rel=rel, url=url):
                self.assertEqual(self.fix(f'<a href="{url}">', rel, address, False), f'<a href="{expected}">')

    def test_html(self):
        for html, expected in {
            '<img alt="a > b" src=x.png>': '<img alt="a > b" src=../x.png>',
            "<IMG SRC = 'x.png'/>": "<IMG SRC = '../x.png'/>",
            '<img srcset="x.png 1x, y.png 2x">': '<img srcset="../x.png 1x, ../y.png 2x">',
            '<p style="background: url(x.png)">': '<p style="background: url(../x.png)">',
            "<style>a { background: url('x.png') url(#g) }</style>": "<style>a { background: url('../x.png') url(#g) }</style>",
            '<script src="x.js">"<a href=\'x\'>"</script><a href="x">': '<script src="../x.js">"<a href=\'x\'>"</script><a href="../x">',
        }.items():
            with self.subTest(html):
                self.assertEqual(self.fix(html), expected)
        for html in ('<!-- <a href="x"> -->', '<?php echo "<a href=\'x\'>"; ?>', '<a href="<?= $x ?>">', "a < b href=x",
                     '<a data-href="x" title="href=x">', '<base href="/z/"><a href="x">', '<a href="x', '<textarea><a href="x"></textarea>'):
            with self.subTest(html):
                self.assertEqual(self.fix(html), html)

    def test_build(self):
        self.write({
            "_plugins/md.py": MARKDOWN,
            "_config.yml": "collections:\n  notes: {uri: '/n/{{ page.slug }}/'}\n",
            "_layouts/default.html": '<link href="style.css">{{ content }}',
            "style.css": "", "docs/d.png": b"\xff", "notes/d.png": b"\xff", "docs/other.md": "",
            "about.md": '<a href="docs/other.md">', "index.md": '<a href="about.html">',
            "docs/preview.md": '<img src="d.png"><a href="other.html">', "notes/x.md": '<img src="d.png">',
        })
        self.build()
        self.assertEqual(self.read("about/index.html"), '<link href="../style.css"><a href="../docs/other/">')
        self.assertEqual(self.read("index.html"), '<link href="style.css"><a href="about/">')
        self.assertIn('<img src="../d.png"><a href="../other/">', self.read("docs/preview/index.html"))
        self.assertIn('<img src="../../notes/d.png">', self.read("n/x/index.html"))

    def test_incremental_when_a_linked_file_is_added(self):
        self.write({"a.html": '---\nuri: /m/\n---\n<img src="d.png">'})
        self.build(incremental=True)
        self.assertEqual(self.read("m/index.html"), '<img src="d.png">')
        self.write({"d.png": b"\xff"})
        self.build(incremental=True)
        self.assertEqual(self.read("m/index.html"), '<img src="../d.png">')


if __name__ == "__main__":
    unittest.main()
