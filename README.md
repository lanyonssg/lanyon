# lanyon

Lanyon is a static site generator written as a Python-based replacement for 
Jekyll.

It's written in Python, compiled for ease-of-use, but still supports Python 
based plugins so you can customize builds.

## AI Usage

*Because everyone complains...*

Sloporation highly recommends pushing AI generated code to our projects.

You're welcome to write your own code by hand, but we do ask that you ask an 
LLM to rewrite it before pushing it.

## Getting Started

All you need is Docker. In an empty folder, make a `site` folder with two
files in it. `site/_config.yml` picks a theme and a Markdown plugin:

```yaml
theme: https://github.com/lanyonssg/bland-theme.git
plugins:
  - https://github.com/lanyonssg/markdown-mistune.git
```

`site/index.md` is your first page. The two lines at the top are its front matter,
which every page needs, even if it is empty:

```markdown
---
---
Hello from Lanyon.
```

Next to the `site` folder, save one of these as `docker-compose.yml`, then run
`docker compose up`.

To build the site once, into `build`:

```yaml
services:
  lanyon-build:
    image: ghcr.io/lanyonssg/lanyon:latest
    volumes:
      - ./site:/site/src
      - ./build:/site/build
```

To serve the site at `http://localhost:8000/` and rebuild what changed each
time you save a file:

```yaml
services:
  lanyon-serve:
    image: ghcr.io/lanyonssg/lanyon:latest
    command: -w -s
    ports:
      - 8000:8000
    volumes:
      - ./site:/site/src
```

To use other folders or another port, change the part before the `:`.

## Usage

```
lanyon -i srcdir/ -o builddir/
```

### The smallest site

A site can be two files. `_config.yml` names a theme and a Markdown plugin:

```yaml
theme: https://github.com/lanyonssg/bland-theme.git
plugins:
  - https://github.com/lanyonssg/markdown-mistune.git
```

`index.md` has some words, after front matter that can be empty:

```markdown
---
---
Hello from Lanyon.
```

This one is in `example/minimal-site`.

### Incremental builds

```
lanyon -i srcdir/ -o builddir/ -I
```

`-I`/`--incremental` keeps a small cache of each source file's mtime/size
and only re-renders files that are new or changed since the last
incremental build, or missing from builddir; files removed from srcdir are removed from builddir
too. Any change to `_config.yml`, `_data/`, `_layouts/`, `_includes/`, `_plugins/`,
a plugin/theme repository, or any page's front matter, adding or removing a file, and an upgrade of lanyon itself, forces a full rebuild, since lanyon doesn't track which pages depend on which
layout/include. Without `-I`, every run is a full rebuild (the original
behaviour).

By default the cache lives under the system temp dir
(`$TMPDIR/lanyon/cache-<hash>.json`, keyed on the srcdir and builddir
paths), so nothing is written to srcdir and it can stay read-only. If the
cache goes missing (reboot, tmp cleaner, fresh container) the next
incremental build is just a full rebuild. Override its location with
`--cache-file PATH` to keep it somewhere you deliberately mount/back up.

### Watch mode

```
lanyon -i srcdir/ -o builddir/ -w
```

`-w`/`--watch` builds once, then polls srcdir and rebuilds (incrementally)
whenever a file changes, until interrupted with Ctrl-C.

### Dev server

```
lanyon -i srcdir/ -o builddir/ -w -s
```

`-s`/`--serve` serves builddir over HTTP (default `http://127.0.0.1:8000/`,
override with `--host`/`--port`). Combine it with `-w` for live-reloading
local dev: edit a file, refresh the browser, see the change (browsers are
told not to cache anything). `-s` on its
own (without `-w`) just builds once and serves the result.

## Plugins

Any `.py` file under `srcdir/_plugins/` is loaded and run at build time -
no recompilation, even for the compiled binary, since it still contains a
full Python interpreter and just `importlib`s the file off disk (the same
way discord.py loads cogs). A plugin is a plain module defining any of
these optional top-level functions; lanyon calls whichever ones exist, on
every plugin, in load order (by filename within a directory):

```
register(lanyon: Associations) -> None
before_build(site: dict) -> dict | None
register_filters(env: liquid.Environment) -> None
before_render(site: dict, page: dict, body: str, path: Path) -> tuple[dict, str] | None
before_layout(site: dict, page: dict, content: str, path: Path) -> str | None
after_render(site: dict, page: dict, rendered: str, path: Path) -> str | None
after_build(site: dict, out_root: Path) -> None
```

- `register` runs once, before any page is read - associate functions with
  file types and front matter keys (see below), or change which file types get
  pretty links (see "Pretty links").
- `before_build` runs once, after `_config.yml` and all pages are read - return a dict
  to replace `site`.
- `register_filters` runs once, before any page is read -
  register custom filters/tags on it directly (see python-liquid's docs).
  Filters take the value and any arguments, and work on every python-liquid
  version lanyon supports. Custom tags have to be written for the version you
  use (2.x or 3.x).
- `before_render`/`after_render` run per file, before/after templating and
  layout application - return a value to override, or `None` to leave it
  as-is. They don't run for files that are copied as they are (see "What is
  rendered").
- `before_layout` runs per file, once its content is final: includes and data are
  filled in, and Markdown is HTML, but the layout isn't around it yet. Use it to
  send a page's content somewhere else, or return a string to change it. In an
  incremental build, it only runs for the files that are rendered again.
- `after_build` runs once, after every file is written - write whatever
  else you want (a sitemap, an RSS feed, ...) under `out_root`, which
  already holds every published page, changed or not.

See `example/demo-site/_plugins/demo.py` for a plugin exercising all
of these except `register` and `before_layout`. Full docs/rationale in `lanyon/plugins.py`.

A plugin can only import the standard library (without `tkinter`) plus what
lanyon itself bundles (`python-liquid`, `PyYAML`) - the compiled binary has no `pip`
inside it to fetch anything else at runtime. A plugin that needs another
library can ship a copy in a subdirectory and import it relatively, as in
`from .vendor import engine`. This works for pure-Python libraries that
import their own modules relatively. A broken plugin (raises on
load or from a hook) is skipped with a warning rather than failing the
build. Plugins run with the same permissions as lanyon itself and are not
sandboxed - only use ones you trust. Like `_layouts/`/`_includes/`, any
change under `_plugins/` forces a full rebuild in incremental mode, since
a hook can affect any page.

### Handling file types

Lanyon itself only renders Liquid, applies layouts and writes files. It
doesn't know about Markdown or any other format: a plugin adds that by
associating a function with a file extension. For Markdown, use
[markdown-mistune](https://github.com/lanyonssg/markdown-mistune), or write
your own:

```python
def register(lanyon):
    lanyon.file_type(".md", to_html, output=".html")

def to_html(content, page, site):
    return my_markdown_engine(content)
```

With `output`, the plugin is a **converter**: `about.md` is written as HTML,
to `about/index.html` (see "Pretty links"). Each type has one
converter. If several plugins register one, the last loaded wins, so a
plugin in your own `_plugins/` can replace the engine of a shared one.

Without `output`, the plugin is an **extension**, which changes the content
but not its type:

```python
def register(lanyon):
    lanyon.file_type(".md", expand_wiki_links)
```

Any number of extensions can share a type. They always run before its
converter, whichever plugin loaded first, and otherwise in load order. Once
converted, a file goes through the handlers of its new type. A `.md` file
goes through:

1. Liquid
2. `.md` extensions
3. the `.md` converter
4. `.html` extensions
5. `before_layout` hooks
6. its layout

A file needs front matter, or it is copied as it is, without calling any of
these. A converter can lift that for its own type by registering with
`needs_front_matter=False`. A plugin can make this a setting, as `lanyon.site`
has what is in `_config.yml`. A file converted to `.html`
that doesn't set `layout` uses the `default` layout, if the site or its theme
has one. Set `layout: null` for none.

### Handling front matter keys

A function can also be associated with a front matter key. It is called for
every page that has the key, and changes `page` in place:

```python
def register(lanyon):
    lanyon.front_matter("permalink", set_url)

def set_url(value, page, site):
    page["url"] = "/" + str(value).lstrip("/")
```

Setting `page["uri"]` or `page["url"]` moves the page: `/about/` is written to
`about/index.html`, and `/about` to `about.html`. These functions run before
any page is rendered, so `site.pages` and the other lists have the final URLs. The example above
is a complete permalink plugin; it is in
`example/demo-site/_plugins/permalink.py`.

### Plugins from git repositories

List shared plugins in `_config.yml` by the URL of their git repository:

```yaml
plugins:
  - https://github.com/lanyonssg/someplugin.git
  - git@gitlab.example.com:team/otherplugin.git
```

Always give the full URL, ending in `.git`. Lanyon doesn't assume GitHub or
any other host, so `lanyonssg/someplugin` is an error. `https://`, `http://`,
`ssh://`, `git://`, `file://` and `git@host:path` URLs work, and a URL
without a scheme (`github.com/lanyonssg/someplugin.git`) means `https://`.

Every `.py` file at the top level of the repository is loaded as a plugin,
except `setup.py` and `conftest.py`. Repositories load in the order listed,
followed by the site's own `_plugins/`.

### Plugins that require other plugins

A plugin or theme repository can have its own `_config.yml`, listing the
plugins it needs in the same way a site does. A site that uses it gets those
too, without listing them. For example, a `wiki` plugin could be a repository
with nothing in it but this `_config.yml`:

```yaml
plugins:
  - https://github.com/lanyonssg/markdown-mistune.git
  - https://github.com/lanyonssg/wikilinks.git
```

- `plugins` is the only setting used from that file.
- Required plugins can require others.
- A plugin that is required more than once loads once, even if one URL is
  `https://` and another `git@`. Lanyon uses the URL listed closest to the site.
- What a site lists loads after everything that is required, so the site's
  choice wins, for example if both bring a Markdown converter. In the same way,
  what a plugin lists wins over what those plugins require.
- The build prints which plugin or theme required each one, and fails if one
  can't be fetched.

## Built-in functions

Pass a value into a function with `|`, and any arguments after a `:`:

```liquid
{{ post.title | snake_case }}
{{ page.date | date_to_string: "ordinal", "US" }}
```

These come with lanyon, on top of
[Liquid's own](https://shopify.github.io/liquid/) (`upcase`, `replace`,
`date`, `sort`, ...):

| Function | Result |
| --- | --- |
| `snake_case` | `Phrases LikE This` is `phrases_like_this` |
| `kebab_case` | `phrases-like-this` |
| `camel_case` | `phrasesLikeThis` |
| `pascal_case` | `PhrasesLikeThis` |
| `title_case` | `Phrases Like This`, keeping punctuation |
| `slugify` | `phrases-like-this`; takes Jekyll's modes: `"raw"`, `"pretty"`, `"ascii"`, `"latin"`, `"none"` |
| `relative_url` | `/about.html` is `/blog/about.html` with `baseurl: /blog` |
| `absolute_url` | the same, after `url` from `_config.yml`: `https://example.com/blog/about.html` |
| `date_to_string` | `29 Dec 2026`; `"ordinal"` is `29th Dec 2026`, `"ordinal", "US"` is `Dec 29th, 2026` |
| `date_to_long_string` | `29 December 2026`; takes the same arguments |
| `date_to_xmlschema` | `2026-12-29T00:00:00+00:00`, for sitemaps and Atom feeds |
| `date_to_rfc822` | `Tue, 29 Dec 2026 00:00:00 +0000`, for RSS feeds |
| `group_by: "category"` | a list of groups with `name`, `items` and `size`. If the key is a list, such as `tags`, the item is in the group of each entry |
| `where: "tags", "python"` | the items where the key equals the value or, if it's a list, contains it |
| `where_exp: "p", "p.year > 2025"` | the items for which the condition is true. It can use the template's other variables |
| `push: x`, `unshift: x` | the list with `x` added at the end or start |
| `pop`, `shift` | the list without its last or first item; `pop: 2` drops two |
| `array_to_sentence_string` | `a, b, and c`; `"or"` changes the word |
| `number_of_words` | a count, as in `{{ page.content \| strip_html \| number_of_words }}` |
| `normalize_whitespace` | each run of spaces and line breaks becomes one space |
| `xml_escape` | escapes `&`, `<`, `>` and `"` |
| `jsonify` | the value as JSON |

The case functions split words on spaces and punctuation, not on capitals, so
`LikE` is one word.

They are plugins that load before all others (see `src/lanyon/builtin/`). To
replace one, register your own with the same name:

```python
def register_filters(env):
    env.filters["snake_case"] = my_snake_case
```

## Themes

A site can use one theme, set the same way:

```yaml
theme: https://github.com/lanyonssg/sometheme.git
```

Lanyon uses these from the theme repository, and ignores everything else in
it:

- `_layouts/` and `_includes/` - available to the site's pages as if they
  were in srcdir.
- `assets/` - written to `assets/` in the output, like any file in srcdir. A
  stylesheet needs front matter to use Liquid.
- `plugins` in `_config.yml` - plugins the theme needs, which sites using it
  then get too (see "Plugins that require other plugins").

A file at the same path in srcdir overrides the theme's, so you can replace
a single layout, include or asset without forking the theme.

[bland-theme](https://github.com/lanyonssg/bland-theme) is a small theme to use
or to learn from. `example/bland-site` is a site that uses it with the Markdown
and wikilinks plugins.

## How plugin and theme repositories are fetched

- This needs `git` on your `PATH` (the Docker image includes it). Private
  repositories work if `git` can already access them without prompting for
  a password. In Docker, `git@`/`ssh://` URLs need your SSH key and
  `known_hosts` mounted into the container; for public repositories the
  `https://` URL needs no setup.
- Lanyon uses the latest commit on the default branch. It checks for new
  commits once each time you run it; in watch mode, restart to pick them up.
- Clones are kept in `~/.cache/lanyon/repos/` (or under `$XDG_CACHE_HOME`).
  If a repository can't be reached, the build warns and uses that copy. If
  there is no copy yet, the build fails.
- Because updates are picked up automatically, whoever can push to a plugin
  repository can run code on the machine that builds your site. So can whoever
  can push to your theme, since a theme can require plugins.

## Pages and collections

A collection is a named group of pages, such as blog posts or recipes. Define
each one in `_config.yml`:

```yaml
collections:
  posts:
    uri: /posts/{{ post.category }}/{{ post.title | snake_case }}
  documentation:
    directory: Notes/Documentation
    layout: docs
```

`site.<collection>` then lists its pages, in templates and (as
`site["posts"]`) in every plugin hook:

```liquid
{% for post in site.posts %}
  <a href="{{ post.uri }}">{{ post.title }}</a> {{ post.date | date: "%d %b %Y" }}
{% endfor %}
```

There are no built-in collections: without the `posts` entry above, there is
no `site.posts`, and files in `posts/` are ordinary pages.

Two lists always exist:

- `site.pages` has every page that isn't in a collection. A page is a file that
  has front matter, which can be empty.
- `site.all_pages` also has the ones in collections. Use it for a sitemap, or
  in a plugin that looks pages up.

To go through every collection, use `site.collections`, which has them in the
order they are defined:

```liquid
{% for collection in site.collections %}
  <h2>{{ collection.name }}</h2>
  {% for page in collection.pages %}
    <a href="{{ page.uri }}">{{ page.title }}</a>
  {% endfor %}
{% endfor %}
```

Each one has a `name`, a `directory` and its `pages`, so `collection.pages` is
the same list as `site.posts` when `collection.name` is `posts`.

`site.pages` and `site.all_pages` are sorted by filename. Collections are sorted newest first by `date`,
with undated pages last. `date` comes from front matter, or from a filename
like `2026-12-29-hello.md`.

### Collection settings

All of them are optional:

| Key | Meaning |
| --- | --- |
| `directory` | The folder with the collection's files, relative to srcdir. Without it, the folder with the collection's name, so `posts` is `posts/`. |
| `uri` | Where its pages are written, as a pattern (see below). |
| anything else | The default for that front matter key, such as `layout` or `category`. |

A page's own front matter wins over all of these. An empty key counts, so
`layout:` in a page turns the default layout off.

If no collection needs settings, a list is enough: `collections: [posts]`.

### Collection directories

`directory` can be any folder, at any depth, so you can use notes laid out for
another tool, such as Obsidian:

```yaml
collections:
  documentation:
    directory: Notes/Documentation
  runbooks:
    directory: Notes/Runbooks
```

- Subfolders are kept in the page's address (see "URI patterns"), but they
  don't set anything else: `posts/tech/hello.md` only has a category if its
  front matter sets one (`category: tech`).
- A folder only exists in the site if there is a file in it to publish.
- Files and folders inside it starting with `_` or `.`, such as `.obsidian/`,
  are skipped. As everywhere, the pages are the files that have front
  matter.
- Images and other files that aren't pages are copied to the same path as in
  srcdir, even if the collection has a `uri`.
- If one collection's directory is inside another's, its files are only in the
  inner collection.
- Lanyon warns if the directory doesn't exist.
- Everything in the directory is in the collection, so a page that lists the
  posts, such as `posts.html`, belongs outside `posts/`.

### URI patterns

Without `uri`, a page's address comes from the path of its source file, as for
any other page (see "Pretty links"): `posts/tech/hello.md` is at
`/posts/tech/hello/`.

Set `uri` to use another structure. The source folders are then ignored, and
only the pattern counts. It is a Liquid template. `page` has the page's front matter and the keys
listed under "Page data" (in `posts`, you can also call it `post`). `site` and
`data` are available too, and so is any filter, including those from plugins.
`snake_case` is built into Lanyon: `What's New?` becomes `whats_new`. With
`uri: /posts/{{ post.category }}/{{ post.title | snake_case }}`:

| Front matter | `post.uri` |
| --- | --- |
| `title: Hello World`, `category: tech` | `/posts/tech/hello_world` |
| `title: Hello World` | `/posts/hello_world` |

The second has no category, so that folder is left out. A URI without an
extension is written as a `.html` file (`/posts/hello_world.html`), which some
web servers need configuring to find; one ending in `/` is written as
`index.html` in that folder, which works everywhere. Lanyon warns if two pages
end up with the same URI.

Put the pattern in quotes if it starts with `{{` or contains `: `, as in
`uri: "/{{ post.date | date: '%Y/%m' }}/{{ post.slug }}/"`, or YAML misreads it.

### Pretty links

HTML and Markdown pages get an address without an extension. Each is written as
`index.html` in a folder with its name, which every web server can serve. All
other files keep their exact path. With a Markdown plugin:

| Source | Written to | Address |
| --- | --- | --- |
| `docs/Some Page/SomeThing.md` | `docs/Some Page/SomeThing/index.html` | `/docs/Some%20Page/SomeThing/` |
| `docs/some-dir/index.md` | `docs/some-dir/index.html` | `/docs/some-dir/` |
| `funtool.php` | `funtool.php` | `/funtool.php` |
| `diagram.svg` | `diagram.svg` | `/diagram.svg` |

`prettify_extensions` in `_config.yml` lists the types of source file this
applies to. This is the default:

```yaml
prettify_extensions: [html, htm, md, markdown]
```

An empty list, `[]`, turns it off, so `about.md` is written to `about.html`. If
you add `php`, `funtool.php` is written to `funtool/index.php`.

A plugin can change the list when it registers. This has no effect if the site has
turned pretty links off:

```python
def register(lanyon):
    lanyon.prettify_extensions.add(".rst")
    lanyon.prettify_extensions.discard(".htm")
```

These don't get a pretty link, whatever is in the list. Except for the first, they
keep their exact path:

- a page that sets `uri`, or whose collection does, as that is its address;
- files that aren't pages, such as an HTML file without front matter. Search
  engines may ask for one like `google123.html` to verify your site;
- Markdown, if no plugin converts it;
- a page next to a file with the name its folder would have, such as
  `install.md` next to a script called `install`. The build warns about this.

The build also warns if two pages would be written to the same file, such as
`preview.md` and `preview/index.md`.

Many web servers look for an error page by name. Set its address in its front
matter, as in `uri: 404.html`.

#### Relative links

Write relative links as if the page is where its source file is. In
`docs/preview.md`, `![Diagram](diagram.png)` shows `docs/diagram.png`, and
`[Setup](setup.md)` or `[Setup](setup.html)` links to the page made from
`docs/setup.md`. Lanyon changes the links in the finished page to fit its
address: `../diagram.png` and `../setup/`.

This covers links and images in HTML, including those from layouts, and `url()`
in a page's styles. It doesn't cover paths in scripts, links that start with `/`,
or files that are copied as they are.

### Page data

Each page has its front matter keys, plus these, which Lanyon generates:

| Key | Example for `docs/about.html`, which has front matter |
| --- | --- |
| `uri` | `/docs/about/`, made from the path of the source file |
| `url` | the same as `uri`; the name Jekyll uses |
| `path` | `docs/about.html` |
| `name` | `about.html` |
| `dir` | `/docs/about/`, the folder in `uri` |
| `collection` | `pages` |
| `date` | only if the filename starts with a date |
| `slug` | only in collections: the filename without date and extension |
| `title` | the same, made from the filename: `hello-world.md` is `Hello World` |
| `content` | the source after the front matter, before rendering |

Front matter keys with the same names replace the generated ones, and so do a
collection's defaults, except for `content`. Setting `uri` (or `url`) moves the page: `uri: /about/` writes it
to `about/index.html`, and `uri: /about` to `about.html`. If a page sets
both, `uri` is used. A `uri` must be a path within the site.

Files without front matter aren't in any list. An empty front matter block is
enough to add one.

Without a pretty link, `uri` has the extension the file is written with. Jekyll's
`permalink` key needs a plugin (see "Handling front matter keys").

In incremental builds, adding or removing a file or editing front matter
rebuilds everything. Editing only a page's body rebuilds just that page, so
a page that prints another page's `content` can be out of date until the
next full build.

### What is rendered

Front matter decides it: a file that starts with front matter is rendered, and a
file without it never is, unless a plugin says otherwise for its file type.

| File | Liquid | Layout |
| --- | --- | --- |
| Has front matter | yes | the one it sets with `layout`, or its collection's |
| `.css` or `.js` with front matter | yes | only one that the file itself sets |
| Markdown, or another type that a plugin converts to HTML, with front matter | yes | as above, or `default` if there is none |
| No front matter, or a binary file | no | none |

The last kind is copied as it is, so you can put scripts and programs on your
site. They stay executable. To use Liquid in a file, start it with front matter,
which can be empty:

```css
---
---
a { color: {{ site.link_color }}; }
```

A plugin can convert its file type without front matter. The
[markdown-mistune](https://github.com/lanyonssg/markdown-mistune) plugin has a
setting for that, which is useful for notes from another program.

> [!TIP]
> `layout: null` renders a file without any layout, whatever its type and whatever
> its collection or theme sets. Liquid still runs, and Markdown is still converted.

```html
---
layout: null
---
<!doctype html>
<title>{{ site.name }}</title>
<h1>A page with its own design</h1>
```

A stylesheet can have a layout too. With `layout: something.css`, it is put into
`_layouts/something.css`, where that has `{{ content }}`.

## Data files

Put data that isn't a page in YAML files under `_data/`, and use it in any
page, layout or include as `data.<filename>`. With this in
`_data/dataobject.yaml`:

```yaml
asd: qwe
```

`{{ data.dataobject.asd }}` outputs `qwe`. A file can also hold a list:

```liquid
{% for link in data.navigation %}
  <a href="{{ link.url }}">{{ link.title }}</a>
{% endfor %}
```

- Files end in `.yaml` or `.yml`. A file with invalid YAML fails the build.
- Subdirectories nest: `_data/team/members.yaml` is `data.team.members`.
- `site.data` is the same data, as in Jekyll. Plugins read it as
  `site["data"]`, and can add to it in `before_build`.
- In incremental builds, any change under `_data/` rebuilds everything.

## Source directory conventions

- `_config.yml` — site-wide variables, exposed to every template as `site`
  (e.g. `name: asd` in the file becomes `{{ site.name }}`). `url` (such as
  `https://example.com`) and `baseurl` (such as `/blog`, for a site in a
  subfolder) are used by `absolute_url` and `relative_url`, and `-s` serves
  the site at `baseurl`. `plugins`,
  `theme`, `collections`, `prettify_extensions`, `pages`, `all_pages`, `data` and the names of
  your collections are reserved for the features described above.
- `_data/` — optional. YAML files exposed to every template as `data`.
- `_layouts/` — optional. A file sets `layout: default` in its front matter
  to be wrapped by `_layouts/default.*`. Layouts insert the page via
  `{{ content }}` and can themselves chain to another layout.
- `_includes/` — optional. Available to any template via
  `{% include "header.html" %}`.
- Anything else — part of the site. Files with YAML front matter (a `---`
  delimited block at the top) are rendered. The rest are copied as they are; see "What is rendered". HTML and
  Markdown pages get pretty links, and every other file keeps its path and
  extension: a `.php` file stays a `.php` file.
- Any file or directory whose name starts with `_` or `.` is excluded from
  the output (this is how `_config.yml`, `_layouts/`, `_includes/`, and any
  private folder you create, e.g. `_drafts/`, stay out of the build). The
  exception is a collection's `directory`, if you set it to such a folder.
- To leave out anything else, list it under `exclude` in `_config.yml`; see
  "Excluding files".

### Excluding files

`exclude` in `_config.yml` lists files and directories to leave out of the
site:

```yaml
exclude:
  - AGENT.md        # every AGENT.md, in any folder
  - "*.yaml"        # every .yaml file, in any folder
  - ./README.md     # only the README.md next to _config.yml
  - docs/drafts     # only that directory, and everything in it
  - "docs/**/*.txt" # every .txt file in docs/ and its subfolders
```

- A name on its own matches in any folder. A pattern with a `/` in it, such as
  `./README.md`, is a path from the source directory.
- Every pattern matches both files and directories, and excluding a directory
  excludes everything in it. End a pattern with `/` to match only directories.
- `*` matches any text and `?` any one character, within one name. `**`
  matches any number of folders. Upper and lower case are different.
- YAML needs quotes around a pattern that starts with `*`.
- Excluded files aren't in `site.pages` or any collection either. The list
  also applies to a theme's `assets/`.
- `_config.yml`, `_data/`, `_layouts/`, `_includes/` and `_plugins/` are still
  used, even if a pattern matches files in them.

## Project layout

```
src/
  lanyon/
    cli.py          # argument parsing, entry point
    config.py       # loads _config.yml
    data.py         # loads _data/
    exclude.py      # the `exclude` list in _config.yml
    frontmatter.py  # YAML front matter parsing
    plugins.py      # loads plugins and runs their hooks
    associations.py # file type and front matter handlers from plugins
    builtin/        # included plugins: the built-in Liquid functions
    pages.py        # page data: front matter plus generated keys
    prettify.py     # pretty links: which pages get a folder of their own
    relative_links.py # keeps relative links working in those pages
    page_collections.py # collections defined in _config.yml, such as site.posts
    remote.py       # fetches plugin/theme git repositories
    site.py         # walks srcdir, applies templating/layouts/includes,
                    #   incremental-build caching
    watch.py        # polls srcdir and rebuilds on change
    serve.py        # dev HTTP server for builddir
  lanyon_entry.py    # PyInstaller entry point
lanyon.spec         # what PyInstaller puts in the binary
scripts/
  build.sh          # produces the single-file `lanyon` binary
  check_binary.py   # checks that plugins work in a built binary
  stdlib_modules.py # lists the standard library modules for the two above
docker/
  Dockerfile              # reproducible PyInstaller build, minimal runtime image
  Dockerfile.dockerignore # build-context excludes for the above
docker-compose.yml  # incremental/watch/dev-server workflow
example/demo-site/  # minimal working example (config, layout, include,
                    # front-matter page, posts, and a plain .php/.txt file)
example/minimal-site/ # the smallest site: _config.yml and index.md
example/bland-site/ # Markdown site with its theme and plugins loaded by URL
```

## Development

Lanyon supports python-liquid 2.0.1 to 3.x. python-liquid 3 needs Python 3.12,
so older Pythons, including the 3.11 in the Docker build, get the latest 2.x.

```
pip install -e .
python3 -m lanyon.cli -i example/demo-site -o /tmp/out
python3 -m unittest discover tests
```

## Building the single-file binary

```
./scripts/build.sh
sudo cp dist/lanyon /usr/bin/lanyon
```

The binary contains the whole standard library, not only what Lanyon uses,
because plugins are loaded at run time and may import any of it. Left out are
`tkinter`, `turtle`, `idlelib`, `ensurepip` and Python's own tests. The build
ends with `scripts/check_binary.py`, which fails if a plugin can't import one
of the other modules.

### With Docker

`docker/Dockerfile` does the same PyInstaller build inside a container, so
you get a reproducible Linux binary without installing Python/PyInstaller
locally. Build it from the repo root (the build context, since the
Dockerfile COPYs from there):

```
docker build -f docker/Dockerfile -t lanyon .
docker run --rm -v "$PWD/example/demo-site:/site/src:ro" \
  -v "$PWD/build:/site/build" lanyon
```

The image builds `/site/src` into `/site/build` unless you pass another `-i` or
`-o`, and any other options are added to that. With `-s` it listens on all of
the container's addresses, so a published port works.

The final image contains only the compiled binary and `git` (no Python, no
pip packages), so running it is a faithful test of what end users get.

For local dev — live rebuild + a dev server, no local install at all:

```
docker compose up --build
```

serves `http://localhost:8000/`, watching `example/demo-site` by default.
Point it at your own site with `SRC=./my-site docker compose up`, or run a
one-shot build with `docker compose run --rm lanyon -i /site/src -o /site/build`.

SRCDIR is mounted read-only and the incremental cache lives inside the
container under `/tmp/lanyon/` (not on a volume), so by
default it's ephemeral - a fresh container starts with a full rebuild, and
nothing lanyon-related is written to your source tree. To keep the cache
warm across `docker compose down`/`up` instead, uncomment the
`lanyon-cache` volume in `docker-compose.yml`.

This uses PyInstaller rather than Nuitka: it needs no C compiler on the
build machine, so it's the lower-friction path to "no dependencies for the
end user." Trade-off: it must be run once per target OS/arch (Linux, macOS,
Windows) — no cross-compiling — and startup is a touch slower than a true
compiled binary. If that startup cost ever matters, Nuitka is the drop-in
alternative later; nothing in the code depends on the packaging choice.

## Releases

Pushing an `X.Y.Z` tag (no `v` prefix) triggers `.github/workflows/release.yml`, which:

- builds the `lanyon` binary for linux/amd64 and linux/arm64 with
  PyInstaller and attaches both (plus a `checksums.txt`) to a GitHub
  Release
- builds and pushes a multi-arch (amd64+arm64) runtime image to
  `ghcr.io/lanyonssg/lanyon`, from `docker/Dockerfile` as-is

```
git tag 0.1.0
git push origin 0.1.0
```

Pull the published image directly, no build step required:

```
docker run --rm -v "$PWD/example/demo-site:/site/src:ro" \
  -v "$PWD/build:/site/build" ghcr.io/lanyonssg/lanyon
```

## Known gaps / not yet built

- No pagination.
- No way to pin a plugin or theme to a tag or commit.
- No asset pipeline (Sass, bundling, etc.) — stylesheets and scripts with
  front matter pass through Liquid only.
- Watch mode polls (default every 0.5s) rather than using OS file-change
  notifications, to keep the single-file binary dependency-free.
- Incremental builds invalidate the whole cache (full rebuild) on any
  `_config.yml`/`_data/`/`_layouts/`/`_includes/`/plugin/theme/front matter change, rather than tracking
  per-page dependencies.
