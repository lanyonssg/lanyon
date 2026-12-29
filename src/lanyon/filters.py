"""Liquid filters lanyon adds to, or adjusts in, python-liquid's own."""
import functools
import re
from datetime import date, datetime, time
from typing import Callable

from liquid import Environment


def add_filters(env: Environment) -> None:
    env.filters["snake_case"] = snake_case
    env.filters["date"] = _accept_plain_dates(env.filters["date"])


def snake_case(*args) -> str:
    """Liquid filter: "What's New?" -> "whats_new"."""
    text = str(args[-1] if args[-1] is not None else "")  # python-liquid 3 passes a context first
    return re.sub(r"\W+", "_", re.sub(r"['\u2019]", "", text.lower())).strip("_")


def _accept_plain_dates(func: Callable) -> Callable:
    """python-liquid 3 leaves a date without a time, such as YAML's 2026-12-29, unformatted."""
    @functools.wraps(func)  # also keeps the attributes python-liquid 2 marks filters with
    def wrapper(*args, **kwargs):
        args = [datetime.combine(a, time()) if type(a) is date else a for a in args]
        return func(*args, **kwargs)
    return wrapper
