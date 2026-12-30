"""The `exclude` list in _config.yml. Run: python3 -m unittest discover tests"""
import unittest

from lanyon.exclude import load_exclude
from test_pages import SiteTest


class PatternTest(unittest.TestCase):
    def test_patterns(self):
        for pattern, excluded, kept in [
            ("AGENT.md", ["AGENT.md", "a/b/AGENT.md", "a/AGENT.md/x"], ["agent.md", "MY-AGENT.md", "AGENT.md.txt"]),
            ("*.yaml", ["a.yaml", "a/b.yaml"], ["a.yml", "a.yaml.txt"]),
            ("./AGENT.md", ["AGENT.md", "AGENT.md/x"], ["a/AGENT.md"]),
            ("/AGENT.md", ["AGENT.md"], ["a/AGENT.md"]),
            ("./*.yaml", ["a.yaml"], ["a/b.yaml"]),
            ("a/b", ["a/b", "a/b/c/d"], ["b", "x/a/b", "a/bc"]),
            ("a/*.txt", ["a/b.txt"], ["a/b/c.txt", "b.txt"]),
            ("a/**/*.txt", ["a/b.txt", "a/b/c/d.txt"], ["b.txt", "x/a/b.txt"]),
            ("drafts/", ["drafts/a", "x/drafts/a"], ["drafts", "x/drafts"]),
            ("./drafts/", ["drafts/a"], ["drafts", "x/drafts/a"]),
        ]:
            [parsed] = load_exclude({"exclude": [pattern]})
            for path in excluded + kept:
                with self.subTest(pattern=pattern, path=path):
                    self.assertEqual(parsed.matches(path), path in excluded)

    def test_invalid(self):
        for value in ({"a": "b"}, 3, [3], [None], [""], ["./"], ["../a"]):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "exclude in _config.yml"):
                load_exclude({"exclude": value})
        self.assertEqual(load_exclude({"exclude": None}), [])


class ExcludeTest(SiteTest):
    def outputs(self):
        return sorted(p.relative_to(self.out).as_posix() for p in self.out.rglob("*") if p.is_file())

    def test_build(self):
        self.write({
            "_config.yml": (
                'exclude: [AGENT.md, "*.yaml", ./secret]\n'
                "collections:\n  notes: {directory: Notes, uri: '/notes/{{ page.slug }}.html'}\n"
            ),
            "_data/team.yaml": "lead: Ann",
            "index.html": "---\n---\n{{ data.team.lead }}:{% for p in site.all_pages %}{{ p.path }} {% endfor %}",
            "AGENT.md": "---\n---\n",
            "a.yaml": "x",
            "secret/a.html": "---\n---\n",
            "sub/secret/b.txt": "kept",
            "Notes/AGENT.md": "---\n---\n",
            "Notes/deep/b.yaml": "x",
            "Notes/n.html": "---\n---\n",
        })
        self.build()
        self.assertEqual(self.outputs(), ["index.html", "notes/n.html", "sub/secret/b.txt"])
        self.assertEqual(self.read("index.html"), "Ann:index.html Notes/n.html ")

    def test_incremental(self):
        self.write({"index.html": "home", "AGENT.md": "a", "sub/AGENT.md": "b"})
        self.build(incremental=True)
        for config, outputs in [
            ("exclude: [./AGENT.md]", ["index.html", "sub/AGENT.md"]),
            ("exclude: [AGENT.md]", ["index.html"]),
            ("title: none excluded", ["AGENT.md", "index.html", "sub/AGENT.md"]),
        ]:
            self.write({"_config.yml": config})
            self.build(incremental=True)
            self.assertEqual(self.outputs(), outputs)

    def test_unquoted_star(self):
        for pattern in ("*.yaml", "*draft"):
            self.write({"_config.yml": f"exclude:\n  - {pattern}\n", "index.html": "home"})
            with self.subTest(pattern=pattern), self.assertRaisesRegex(ValueError, "needs quotes"):
                self.build()


if __name__ == "__main__":
    unittest.main()
