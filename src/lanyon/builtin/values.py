"""Helpers for the values Liquid passes to functions. Not a plugin."""
import liquid


def is_nil(value) -> bool:
    return value is None or isinstance(value, liquid.Undefined)


def to_text(value) -> str:
    return "" if is_nil(value) else str(value)


def to_list(value) -> list:
    """The items to loop over. A single value is a list of one, as in Liquid's own functions."""
    if is_nil(value):
        return []
    if isinstance(value, (str, dict)) or not hasattr(value, "__iter__"):
        return [value]
    return list(value)


def get(item, key):
    """item[key], or None if it has no such key."""
    return item.get(key) if isinstance(item, dict) else None
