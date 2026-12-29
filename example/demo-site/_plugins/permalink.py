"""Lets a page choose its own URL: `permalink: /about/` in its front matter."""


def register(lanyon):
    lanyon.front_matter("permalink", set_url)


def set_url(value, page, site):
    page["url"] = "/" + str(value).lstrip("/")
