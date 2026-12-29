"""Content: number_of_words, normalize_whitespace, xml_escape, jsonify."""
import datetime as dt
import json
from xml.sax.saxutils import escape

from .values import is_nil, to_text


def register_filters(env):
    env.filters["number_of_words"] = lambda value: len(to_text(value).split())
    env.filters["normalize_whitespace"] = lambda value: " ".join(to_text(value).split())
    env.filters["xml_escape"] = lambda value: escape(to_text(value), {'"': "&quot;"})
    env.filters["jsonify"] = jsonify


def jsonify(value):
    # "</script>" in the data would otherwise end the script it's used in.
    return json.dumps(_plain(value), ensure_ascii=False).replace("</", "<\\/")


def _plain(value):
    if is_nil(value):
        return None
    if isinstance(value, dict):
        return {_key(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (str, int, float)):
        return value
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    if hasattr(value, "__iter__"):
        return [_plain(item) for item in value]
    return str(value)


def _key(key):
    return key.isoformat() if isinstance(key, dt.date) else key
