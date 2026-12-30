"""_data/. Run: python3 -m unittest discover tests"""
import unittest

from test_pages import SiteTest


class DataTest(SiteTest):
    def test_available_in_pages_layouts_and_includes(self):
        self.write({
            "_data/dataobject.yaml": "asd: qwe\n",
            "_layouts/default.html": "layout={{ data.dataobject.asd }} {{ content }}",
            "_includes/inc.html": "include={{ data.dataobject.asd }}",
            "index.html": "---\nlayout: default\n---\npage={{ data.dataobject.asd }} {% include 'inc.html' %}",
            "plain.txt": "---\n---\n{{ data.dataobject.asd }} {{ site.data.dataobject.asd }}",
        })
        self.build()
        self.assertEqual(self.read("index.html"), "layout=qwe page=qwe include=qwe")
        self.assertEqual(self.read("plain.txt"), "qwe qwe")
        self.assertFalse((self.out / "_data").exists())

    def test_lists_and_subdirectories(self):
        self.write({
            "_data/nav.yml": "- a\n- b\n",
            "_data/team.yaml": "name: Core\n",
            "_data/team/members.yaml": "- Ann\n",
            "_data/notes.txt": "{not data",
            "a.txt": "---\n---\n{% for n in data.nav %}{{ n }},{% endfor %}{{ data.team.name }}:{{ data.team.members[0] }}",
        })
        self.build()
        self.assertEqual(self.read("a.txt"), "a,b,Core:Ann")

    def test_name_clash_warns(self):
        self.write({"_data/x.yaml": "one", "_data/x.yml": "two", "_data/x/y.yaml": "three", "a.txt": "---\n---\n{{ data.x }}"})
        log = self.build()
        self.assertIn("_data/x.yml has the same name", log)
        self.assertIn("_data/x/y.yaml has the same name", log)
        self.assertEqual(self.read("a.txt"), "one")

    def test_invalid_yaml_names_the_file(self):
        self.write({"_data/bad.yaml": "a: [", "a.txt": ""})
        with self.assertRaisesRegex(ValueError, "_data/bad.yaml"):
            self.build()

    def test_missing_data_dir(self):
        self.write({"a.txt": "---\n---\n[{{ data.x.y }}]"})
        self.build()
        self.assertEqual(self.read("a.txt"), "[]")

    def test_plugin_can_add_data(self):
        self.write({
            "_plugins/p.py": "def before_build(site):\n    return {**site, 'data': {**site['data'], 'gen': 1}}\n",
            "_data/x.yaml": "2",
            "a.txt": "---\n---\n{{ data.gen }}{{ data.x }}",
        })
        self.build()
        self.assertEqual(self.read("a.txt"), "12")

    def test_change_rebuilds_incrementally(self):
        self.write({"_data/x.yaml": "old", "a.txt": "---\n---\n{{ data.x }}"})
        self.build(incremental=True)
        self.write({"_data/x.yaml": "newer"})
        self.build(incremental=True)
        self.assertEqual(self.read("a.txt"), "newer")


if __name__ == "__main__":
    unittest.main()
