"""Plugins included with lanyon: the Liquid functions every site can use.

They are ordinary plugins (see lanyon/plugins.py) that load before all others,
so any plugin can replace a function by registering one with the same name.
They are imported here, rather than found on disk, so that PyInstaller puts
them in the compiled binary.
"""
from . import content, dates, links, lists, text_case

PLUGINS = [text_case, links, dates, lists, content]
