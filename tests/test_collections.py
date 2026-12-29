"""site.posts and other collections. Run: python3 -m unittest discover tests"""
import unittest

from test_pages import SiteTest

FM = "---\n---\n"


def names(*collections):
    return FM + "|".join("{%% for p in site.%s %%}{{ p.name }} {%% endfor %%}" % c for c in collections)


class CollectionsTest(SiteTest):
    def test_folder_or_front_matter_decides(self):
        self.write({
            "_config.yml": "collections: [recipes]",
            "index.html": names("pages", "posts", "recipes", "all_pages"),
            "posts/index.html": FM,
            "posts/a.html": FM + "{{ page.collection }}",
            "posts/trip/index.html": FM,
            "posts/about-posts.html": "---\ncollection: pages\n---\n",
            "docs/posts/b.html": FM,
            "news.html": "---\ncollection: posts\n---\n",
            "recipes/soup.html": FM,
            "typo.html": "---\ncollection: post\n---\n",
            "listy.html": "---\ncollection: [posts]\n---\n",
        })
        log = self.build()
        self.assertEqual(self.read("index.html"), (
            "about-posts.html b.html index.html index.html listy.html typo.html |"
            "a.html index.html news.html |soup.html |"
            "a.html about-posts.html b.html index.html index.html index.html listy.html news.html soup.html typo.html "
        ))
        self.assertEqual(self.read("posts/a.html"), "posts")
        self.assertIn("typo.html is in unknown collection 'post'", log)

    def test_newest_first(self):
        self.write({
            "index.html": names("posts") + "{% for p in site.posts limit: 1 %}{{ p.date | date: '%d %b %Y' }}{% endfor %}",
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
        for config in ("collections: {a: {output: false}}", "collections: [a/b]", "collections: [_a]",
                       "collections: [all_pages]", "collections: [data]", "collections: [name]\nname: x"):
            self.write({"_config.yml": config})
            with self.subTest(config), self.assertRaises(ValueError):
                self.build()

    def test_incremental(self):
        self.write({"index.html": names("posts"), "a.html": FM})
        self.build(incremental=True)
        self.assertEqual(self.read("index.html"), "")
        self.write({"a.html": "---\ncollection: posts\nuri: /new/\n---\n"})
        self.build(incremental=True)
        self.assertEqual(self.read("index.html"), "a.html ")
        self.assertTrue((self.out / "new/index.html").exists())
        self.assertFalse((self.out / "a.html").exists())


if __name__ == "__main__":
    unittest.main()
