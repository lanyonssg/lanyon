"""Built-in Liquid functions. Run: python3 -m unittest discover tests"""
import functools
import http.server
import re
import threading
import urllib.request

from lanyon.serve import Handler
from test_pages import SiteTest

DATA = """
name: Phrases LikE This
day: 2026-12-09
time: 2026-12-29 10:05:00 -05:00
tags: [a, b, c]
posts:
  - {title: One, year: 2025, tags: [x, y], draft: true}
  - {title: Two, year: 2026, tags: [y]}
  - {title: Three, year: 2026, tags: x}
  - {title: Four}
"""


class BuiltinTest(SiteTest):
    def check(self, cases, config="{}", files={}):
        """cases: {template: expected output}"""
        body = "\n".join(f"[[{template}]]" for template in cases)
        self.write({"_config.yml": config, "_data/d.yaml": DATA, "a.txt": "---\n---\n" + body, **files})
        self.assertNotIn("WARNING", self.build())
        results = re.findall(r"\[\[(.*?)\]\]", self.read("a.txt"), re.S)
        self.assertEqual(dict(zip(cases, results, strict=True)), cases)

    def test_text_case(self):
        self.check({
            "{{ data.d.name | snake_case }}": "phrases_like_this",
            "{{ data.d.name | kebab_case }}": "phrases-like-this",
            "{{ data.d.name | camel_case }}": "phrasesLikeThis",
            "{{ data.d.name | pascal_case }}": "PhrasesLikeThis",
            "{{ data.d.name | title_case }}": "Phrases Like This",
            "{{ data.d.name | slugify }}": "phrases-like-this",
            "{{ ' Don’t -- stop_me, é2! ' | snake_case }}": "dont_stop_me_é2",
            "{{ \"it's a well-known_FACT!\" | title_case }}": "It's A Well-Known Fact!",
            "{{ nope | snake_case }}{{ nope | camel_case }}{{ nope | title_case }}{{ nope | slugify }}": "",
            "{{ 'हिन्दी में' | kebab_case }}": "हिन्दी-में",
            "{{ 'The _config.yml file' | slugify }}": "the-config-yml-file",
            "{{ 'The _config.yml file' | slugify: 'pretty' }}": "the-_config.yml-file",
            "{{ 'The _config.yml file' | slugify: 'raw' }}": "the-_config.yml-file",
            "{{ 'The _config.yml file' | slugify: 'none' }}": "the _config.yml file",
            "{{ 'Ça Straße' | slugify }}": "ça-straße",
            "{{ 'Ça va' | slugify: 'ascii' }}": "a-va",
            "{{ 'Ça Straße' | slugify: 'latin' }}": "ca-strasse",
        })

    def test_links(self):
        cases = {
            "{{ '/a b/é.html?x=1#y' | relative_url }}": "/blog/a%20b/%C3%A9.html?x=1#y",
            "{{ '/a%20b.html' | relative_url }}": "/blog/a%20b.html",
            "{{ 'a.css' | relative_url }}": "/blog/a.css",
            "{{ '/' | absolute_url }}": "https://example.com/blog/",
            "{{ 'https://x.org/a' | relative_url }} {{ '//x.org/a' | absolute_url }}": "https://x.org/a //x.org/a",
            "{{ nope | relative_url }}{{ nope | absolute_url }}": "",
            "{{ site.pages.last | absolute_url }}": "https://example.com/blog/p/",
            "{% render 'link.html' %}": "/blog/x",
        }
        files = {"p.html": "---\n---\n", "_includes/link.html": "{{ '/x' | relative_url }}"}
        self.check(cases, "url: https://example.com/\nbaseurl: blog/", files)

    def test_links_without_config(self):
        self.check({"{{ '/a' | relative_url }} {{ 'a' | absolute_url }}": "/a /a"})

    def test_dates(self):
        self.check({
            "{{ data.d.day | date_to_string }}": "09 Dec 2026",
            "{{ data.d.day | date_to_long_string }}": "09 December 2026",
            "{{ data.d.day | date_to_string: 'ordinal' }}": "9th Dec 2026",
            "{{ '2026-12-22' | date_to_long_string: 'ordinal', 'US' }}": "December 22nd, 2026",
            "{{ data.d.time | date_to_xmlschema }}": "2026-12-29T10:05:00-05:00",
            "{{ data.d.time | date_to_rfc822 }}": "Tue, 29 Dec 2026 10:05:00 -0500",
            "{{ 'soon' | date_to_string }}{{ nope | date_to_rfc822 }}": "soon",
            "{{ data.d.day | date: '%Y/%m' }} {{ '2026-01-02' | date: '%d' }}": "2026/12 02",
        })
        self.write({"a.txt": "---\n---\n{{ data.d.day | date_to_xmlschema }}"})
        self.build()
        self.assertRegex(self.read("a.txt"), r"^2026-12-09T00:00:00[+-]\d\d:\d\d$")

    def test_lists(self):
        titles = " | map: 'title' | join: ' '"
        self.check({
            "{{ data.d.posts | where: 'tags', 'x'" + titles + " }}": "One Three",
            "{{ data.d.posts | where: 'year', 2026" + titles + " }}": "Two Three",
            "{{ data.d.posts | where: 'draft'" + titles + " }}": "One",
            "{{ data.d.posts | where_exp: 'p', 'p.year == 2026 and p.tags contains \"y\"'" + titles + " }}": "Two",
            "{% assign y = 2025 %}{{ data.d.posts | where_exp: 'p', 'p.year == y'" + titles + " }}": "One",
            "{% assign gs = data.d.posts | group_by: 'year' %}{% for g in gs %}{{ g.name }}:{{ g.size }}:{{ g.items" + titles + " }};{% endfor %}":
                "2025:1:One;2026:2:Two Three;:1:Four;",
            "{% assign gs = data.d.posts | group_by: 'tags' %}{% for g in gs %}{{ g.name }}:{{ g.size }};{% endfor %}": "x:2;y:2;:1;",
            "{{ data.d.tags | push: 'd' | unshift: 'z' | join }}": "z a b c d",
            "{{ data.d.tags | pop | join }},{{ data.d.tags | pop: 9 | join }},{{ data.d.tags | pop: 0 | join }}": "a b,,a b c",
            "{{ data.d.tags | shift | join }},{{ data.d.tags | shift: 2 | join }}": "b c,c",
            "{{ data.d.tags | join }}": "a b c",  # none of the above changed it
            "{{ data.d.tags | array_to_sentence_string }}": "a, b, and c",
            "{{ data.d.tags | pop | array_to_sentence_string: 'or' }}": "a or b",
            "{{ nope | where: 'a', 1 | size }}{{ nope | group_by: 'a' | size }}{{ nope | array_to_sentence_string }}": "00",
        })

    def test_content(self):
        self.check({
            "{{ ' one  two\n three ' | number_of_words }}": "3",
            "{{ ' one  two\n three ' | normalize_whitespace }}": "one two three",
            "{{ '<a href=\"x\">&' | xml_escape }}": "&lt;a href=&quot;x&quot;&gt;&amp;",
            "{{ data.d.posts.first | jsonify }}": '{"title": "One", "year": 2025, "tags": ["x", "y"], "draft": true}',
            "{{ data.d.day | jsonify }} {{ nope | jsonify }} {{ '</script>é' | jsonify }}": '"2026-12-09" null "<\\/script>é"',
        })

    def test_in_uri_patterns_and_with_a_replaced_site(self):
        self.write({
            "_config.yml": "collections:\n  posts: {uri: '/{{ post.category | kebab_case }}/{{ post.title | slugify }}'}\n",
            "_plugins/p.py": "def before_build(site):\n    return {**site, 'baseurl': '/blog'}\n",
            "posts/x.html": "---\ntitle: Phrases LikE This\ncategory: My Cat\n---\n{{ page.uri | relative_url }}",
        })
        self.assertNotIn("WARNING", self.build())
        self.assertEqual(self.read("my-cat/phrases-like-this.html"), "/blog/my-cat/phrases-like-this")

    def test_a_site_can_replace_one(self):
        plugin = "def register_filters(env):\n    env.filters['snake_case'] = lambda s: 'mine'\n"
        self.check({"{{ 'A b' | snake_case }}": "mine"}, files={"_plugins/x.py": plugin})

    def test_dev_server_uses_baseurl(self):
        self.write({"docs/index.html": "hello"})
        self.build()

        class Quiet(Handler):
            def log_message(self, *args):
                pass

        handler = functools.partial(Quiet, directory=str(self.out), baseurl="/blog")
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            for path in ("/blog/docs", "/docs/"):
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                        f"http://127.0.0.1:{server.server_port}{path}") as response:
                    self.assertEqual(response.read(), b"hello")
            server.shutdown()
