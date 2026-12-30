"""site.posts and other collections. Run: python3 -m unittest discover tests"""
import http.client
import functools
import http.server
import threading
import unittest

from lanyon.builtin.text_case import snake_case
from lanyon.serve import Handler
from test_pages import SiteTest

FM = "---\n---\n"
URI = "collections:\n  posts:\n    uri: /posts/{{ post.category }}/{{ post.title | snake_case }}\n"


def names(*collections):
    return FM + "|".join("{%% for p in site.%s %%}{{ p.name }} {%% endfor %%}" % c for c in collections)


class CollectionsTest(SiteTest):
    def outputs(self):
        return sorted(p.relative_to(self.out).as_posix() for p in self.out.rglob("*") if p.is_file())

    def test_folder_decides(self):
        self.write({
            "_config.yml": "collections: {posts: , recipes: }",
            "index.html": names("pages", "posts", "recipes", "all_pages"),
            "posts/index.html": FM,
            "posts/a.html": FM + "{{ page.collection }} {{ page.title }} {{ page.slug }}",
            "posts/tool.html": "{{ no front matter }}",
            "posts/tech/deep/b-c.html": FM + "{{ page.title }} {{ page.path }} {{ page.dir }}[{{ page.category }}]",
            "posts/tech/photo.png": b"\xff\xfe",
            "posts/_drafts/d.html": FM,
            "posts/.hidden": "x",
            "recipes/soup.html": FM,
            "_other/o.html": FM,
        })
        self.build()
        self.assertEqual(self.read("index.html"), (
            "index.html |a.html b-c.html index.html |soup.html |a.html b-c.html index.html index.html soup.html "
        ))
        self.assertEqual(self.read("posts/a/index.html"), "posts A a")
        self.assertEqual(self.read("posts/tech/deep/b-c/index.html"), "B C posts/tech/deep/b-c.html /posts/tech/deep/b-c/[]")
        self.assertEqual(self.outputs(), [
            "index.html", "posts/a/index.html", "posts/index.html", "posts/tech/deep/b-c/index.html",
            "posts/tech/photo.png", "posts/tool.html", "recipes/soup/index.html",
        ])

    def test_nothing_is_a_collection_unless_defined(self):
        self.write({"index.html": names("pages", "posts", "all_pages"), "_posts/a.html": FM, "posts/b.html": FM})
        self.build()
        self.assertEqual(self.read("index.html"), "b.html index.html ||b.html index.html ")
        self.assertEqual(self.outputs(), ["index.html", "posts/b/index.html"])

        # Defined, it is posts/. Jekyll's _posts/ means nothing.
        self.write({"_config.yml": "collections: [posts]"})
        self.build()
        self.assertEqual(self.read("index.html"), "index.html |b.html |b.html index.html ")
        self.assertEqual(self.outputs(), ["index.html", "posts/b/index.html"])

    def test_directory(self):
        self.write({
            "_config.yml": (
                "collections:\n"
                "  notes: {directory: Notes}\n"
                "  some-collection: {directory: ./Notes/Run books/}\n"
                "  private: {directory: _vault/Public}\n"
                "  missing: {directory: notes/nope}\n"
            ),
            "index.html": names("pages", "notes", "some-collection", "private", "missing"),
            "Notes/a.html": FM,
            "Notes/Other/b.html": FM,
            "Notes/Run books/sub/My Page.html": FM + "{{ page.uri }} {{ page.title }} {{ page.collection }}",
            "Notes/Run books/.obsidian/app.json": "{}",
            "Notes/Run booksish/c.html": FM,
            "NotesToo/d.html": FM,
            "_vault/Public/e.html": FM,
            "_vault/f.html": FM,
        })
        log = self.build()
        self.assertEqual(self.read("index.html"), "d.html index.html |a.html b.html c.html |My Page.html |e.html |")
        self.assertEqual(self.outputs(), [
            "Notes/Other/b/index.html", "Notes/Run books/sub/My Page/index.html", "Notes/Run booksish/c/index.html",
            "Notes/a/index.html", "NotesToo/d/index.html", "_vault/Public/e/index.html", "index.html",
        ])
        self.assertEqual(self.read("Notes/Run books/sub/My Page/index.html"),
                         "/Notes/Run%20books/sub/My%20Page/ My Page some-collection")
        self.assertIn("collection missing is empty", log)
        self.assertEqual(log.count("WARNING"), 1)

    def test_folders(self):
        self.write({
            "_config.yml": "collections:\n  docs: {directory: docs/Documentation}\n",
            "docs/Documentation/Some Page/Some Page Info.html": FM + "{{ page.title }} {{ page.dir }}",
            "docs/Documentation/some-dir/index.html": FM + "{{ page.title }} {{ page.uri }}",
            "docs/Documentation/gone/deep/x.html": "",
        })
        (self.src / "docs/Documentation/empty").mkdir()
        self.build(incremental=True)
        self.assertEqual(self.read("docs/Documentation/Some Page/Some Page Info/index.html"),
                         "Some Page Info /docs/Documentation/Some%20Page/Some%20Page%20Info/")
        self.assertEqual(self.read("docs/Documentation/some-dir/index.html"), "Index /docs/Documentation/some-dir/")
        self.assertFalse((self.out / "docs/Documentation/empty").exists())

        (self.src / "docs/Documentation/gone/deep/x.html").unlink()
        self.build(incremental=True)
        self.assertFalse((self.out / "docs/Documentation/gone").exists())
        self.assertTrue((self.out / "docs/Documentation/some-dir").exists())

    def test_index_pages_in_different_folders(self):
        self.write({
            "_config.yml": "collections:\n  documentation: {directory: docs/Documentation}\n",
            "index.html": FM + "{% for p in site.documentation %}{{ p.title }}={{ p.uri }};{% endfor %}",
            "docs/Documentation/index.html": FM + "top",
            "docs/Documentation/Some Page/index.html": FM + "nested",
        })
        self.assertNotIn("WARNING", self.build())
        self.assertEqual(self.read("index.html"),
                         "Index=/docs/Documentation/Some%20Page/;Index=/docs/Documentation/;")
        self.assertEqual(self.read("docs/Documentation/index.html"), "top")
        self.assertEqual(self.read("docs/Documentation/Some Page/index.html"), "nested")

    def test_paths_are_verbatim_without_pretty_links_unless_uri_is_set(self):
        self.write({
            "_plugins/md.py": "def register(lanyon):\n    lanyon.file_type('.md', lambda c, page, site: c, output='.html', needs_front_matter=False)\n",
            "_config.yml": "prettify_extensions: []\ncollections:\n  docs: {directory: Docs}\n",
            "SomeThing.md": "{{ page.uri }}",
            "some-dir/index.md": "{{ page.uri }}",
            "some-dir/SoMeThInG.md": "---\ntitle: Something\nuri: /something/\n---\n{{ page.uri }}",
            "Docs/Sub Dir/SoMeThInG.md": "{{ page.uri }}",
            "Docs/Sub Dir/index.md": "{{ page.uri }}",
            "Docs/Sub Dir/moved.md": "---\nuri: /else/\n---\n{{ page.uri }}",
        })
        self.build()
        for path, uri in {
            "SomeThing.html": "/SomeThing.html", "some-dir/index.html": "/some-dir/index.html",
            "something/index.html": "/something/", "Docs/Sub Dir/SoMeThInG.html": "/Docs/Sub%20Dir/SoMeThInG.html",
            "Docs/Sub Dir/index.html": "/Docs/Sub%20Dir/index.html", "else/index.html": "/else/",
        }.items():
            self.assertEqual(self.read(path), uri)
        self.assertEqual(len(self.outputs()), 6)

    def test_loop_through_collections(self):
        self.write({
            "_config.yml": "collections:\n  posts:\n  docs: {directory: Notes/Docs}\n  empty: {directory: Notes}\n",
            "index.html": FM + (
                "{% for collection in site.collections %}{{ collection.name }} {{ collection.directory }}:"
                "{% for page in collection.pages %} {{ page.uri }}{% endfor %};{% endfor %}"
            ),
            "posts/2026-01-01-old.html": FM,
            "posts/2026-01-02-new.html": FM,
            "Notes/Docs/d.html": FM,
        })
        self.build()
        self.assertEqual(self.read("index.html"),
                         "posts posts: /posts/2026-01-02-new/ /posts/2026-01-01-old/;docs Notes/Docs: /Notes/Docs/d/;empty Notes:;")

        self.write({"_config.yml": ""})
        self.build()
        self.assertEqual(self.read("index.html"), "")

    def test_defaults(self):
        self.write({
            "_config.yml": (
                "collections:\n  docs:\n    directory: Docs\n    layout: doc\n    category: general\n"
                "    tags: [x]\n    uri: '/{{ page.category }}/{{ page.slug }}'\n"
            ),
            "_layouts/doc.html": "[{{ content }}]",
            "_plugins/p.py": "def before_build(site):\n    site['docs'][0]['tags'].append('y')\n",
            "Docs/a.html": FM + "{{ page.category }} {{ page.tags | join: ',' }}",
            "Docs/b.html": "---\ncategory: own\nlayout:\n---\n{{ page.category }} {{ page.tags | join: ',' }}",
            "c.html": FM + "{{ page.category }}",
        })
        self.build()
        self.assertEqual(self.read("general/a.html"), "[general x,y]")
        self.assertEqual(self.read("own/b.html"), "own x")
        self.assertEqual(self.read("c/index.html"), "")

    def test_uri_setting(self):
        self.write({
            "_config.yml": URI,
            "index.html": FM + "{% for p in site.posts %}{{ p.uri }} {% endfor %}",
            "posts/x/2026-01-05-a.html": "---\ntitle: What's New?\ncategory: tech\n---\n{{ page.url }} {{ page.dir }}",
            "posts/x/2026-01-04-no-category.html": FM,
            "posts/2026-01-03-c.html": "---\nuri: /own/\n---\n",
            "posts/2026-01-02-d.html": "---\ntitle: Crème 100%\n---\n",
        })
        self.assertNotIn("WARNING", self.build())
        self.assertEqual(self.read("index.html"),
                         "/posts/tech/whats_new /posts/no_category /own/ /posts/cr%C3%A8me_100 ")
        self.assertEqual(self.read("posts/tech/whats_new.html"), "/posts/tech/whats_new /posts/tech/")
        self.assertEqual(self.outputs(), [
            "index.html", "own/index.html", "posts/crème_100.html", "posts/no_category.html", "posts/tech/whats_new.html",
        ])

    def test_uri_setting_with_plugin_filter_date_and_dots(self):
        self.write({
            "_plugins/p.py": "def register_filters(env):\n    env.filters['shout'] = lambda s: s.upper()\n",
            "_config.yml": (
                "base: blog\ncollections:\n"
                "  posts: {uri: \"{{ site.base }}/{{ post.date | date: '%Y/%m' }}/{{ page.slug | shout }}/\"}\n"
                "  notes: {uri: '/n/{{ page.slug }}'}\n"
            ),
            "posts/2026-01-05-a.html": FM,
            "notes/v1.2.html": FM,
            "notes/up.html": "---\nslug: ../../../escape\n---\n",
        })
        self.assertIn("invalid uri", self.build())
        self.assertEqual(self.outputs(), ["blog/2026/01/A/index.html", "n/v1.2.html", "notes/up/index.html"])

    def test_same_uri_warns(self):
        self.write({"_config.yml": "collections: {posts: {uri: '/{{ post.slug }}'}}", "posts/a/x.html": FM, "posts/b/x.html": FM})
        self.assertIn("both written to x.html", self.build())

    def test_snake_case(self):
        for text, result in {"Hello,  World!": "hello_world", "it’s v2.0": "its_v2_0", None: "", 5: "5"}.items():
            self.assertEqual(snake_case(text), result)

    def test_newest_first(self):
        self.write({
            "index.html": names("posts") + "{% for p in site.posts limit: 1 %}{{ p.date | date: '%d %b %Y' }}{% endfor %}",
            "_config.yml": "collections: [posts]",
            "posts/undated.html": FM,
            "posts/2026-01-05-e.html": FM,
            "posts/2026-01-01-moved.html": "---\ndate: 2026-02-01\n---\n",
            "posts/2026-13-01-notadate.html": FM,
            "posts/c.html": "---\ndate: 2026-01-05 10:00 -0500\n---\n",
            "posts/d.html": "---\ndate: 2026-01-05T12:00:00Z\n---\n",
            "posts/f.html": "---\ndate: 2026-01-04 09:00:00\n---\n",
            "posts/word.html": "---\ndate: soon\n---\n",
        })
        log = self.build()
        self.assertEqual(self.read("index.html"), (
            "2026-01-01-moved.html c.html d.html 2026-01-05-e.html f.html "
            "2026-13-01-notadate.html undated.html word.html 01 Feb 2026"
        ))
        self.assertIn("invalid date 'soon'", log)

    def test_rejects_bad_config(self):
        self.write({"posts/a.html": FM})
        for config in ("collections: {a: 5}", "collections: [a/b]", "collections: [_a]",
                       "collections: [pages]", "collections: {a: {directory: _layouts}}", "collections: {a: {directory: _plugins/x}}",
                       "collections: {a: {directory: ../x}}", "collections: {a: {directory: /x}}",
                       "collections: {a: {directory: .}}", "collections: {a: {directory: }}",
                       "collections: {a: {directory: x}, b: {directory: ./x/}}",
                       "collections: [data]", "collections: 5",
                       "collections: [name]\nname: x", "collections: {posts: {uri: 5}}",
                       "collections: {posts: {uri: '/{{ post.title | nope }}'}}"):
            self.write({"_config.yml": config})
            with self.subTest(config), self.assertRaises(ValueError):
                self.build()

    def test_incremental(self):
        self.write({"_config.yml": URI, "index.html": names("posts"), "posts/a.html": "---\ntitle: One\n---\n"})
        self.build(incremental=True)
        self.assertIn("0 written", self.build(incremental=True))
        self.write({"posts/a.html": "---\ntitle: One\n---\nbody"})
        self.assertIn("1 written", self.build(incremental=True))
        self.write({"posts/a.html": "---\ntitle: Two\n---\n"})
        self.build(incremental=True)
        self.assertEqual(self.outputs(), ["index.html", "posts/two.html"])
        self.write({"_config.yml": URI.replace("/posts/", "/blog/")})
        self.build(incremental=True)
        self.assertEqual(self.outputs(), ["blog/two.html", "index.html"])

    def test_dev_server_finds_uris_without_extension(self):
        self.write({"_config.yml": URI, "posts/a.html": FM + "hi"})
        self.build()

        class Quiet(Handler):
            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(self.out)))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        for path, status in {"/posts/a": 200, "/posts/a.html": 200, "/posts/b": 404}.items():
            connection = http.client.HTTPConnection(*server.server_address)
            connection.request("GET", path)
            response = connection.getresponse()
            self.assertEqual(response.status, status)
            # Or browsers show the old page or stylesheet after a rebuild.
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            connection.close()


if __name__ == "__main__":
    unittest.main()
