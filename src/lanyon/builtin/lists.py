"""Lists: group_by, where, where_exp, push, pop, shift, unshift, array_to_sentence_string."""
import io

import liquid

from .values import get, is_nil, to_list, to_text


def register_filters(env):
    env.filters["group_by"] = group_by
    env.filters["where"] = where
    env.filters["push"] = lambda items, item: [*items, item] if _is_list(items) else items
    env.filters["unshift"] = lambda items, item: [item, *items] if _is_list(items) else items
    env.filters["pop"] = lambda items, count=1: items[:max(len(items) - _count(count), 0)] if _is_list(items) else items
    env.filters["shift"] = lambda items, count=1: items[_count(count):] if _is_list(items) else items
    env.filters["array_to_sentence_string"] = array_to_sentence_string

    # where_exp needs the template's variables, which python-liquid 2 and 3
    # pass differently. See _without_context in lanyon/plugins.py for 3.
    if hasattr(liquid, "FilterContext"):
        env.filters["where_exp"] = lambda context, *args: where_exp(*args, context=context.context)
    else:
        from liquid.filter import with_context
        env.filters["where_exp"] = with_context(where_exp)


def _is_list(value) -> bool:
    return isinstance(value, (list, tuple))


def _count(value) -> int:
    return max(int(value), 0)


def where(items, key, value=None):
    """Liquid's own `where`, except that a list matches if it contains the value."""
    def matches(found):
        if is_nil(value):
            return found is not None and found is not False
        return found == value or (_is_list(found) and value in found)

    return [item for item in to_list(items) if matches(get(item, key))]


def where_exp(items, name, expression, *, context):
    """The items for which the condition is true, with each one in turn as the variable `name`."""
    condition = context.env.parse("{% if " + str(expression) + " %}1{% endif %}")
    result = []
    for item in to_list(items):
        output = io.StringIO()
        with context.extend({str(name): item}):
            condition.render_with_context(context, output)
        if output.getvalue():
            result.append(item)
    return result


def group_by(items, key):
    """[{name, items, size}, ...] in order of first appearance.

    An item whose key is a list, such as tags, is in the group of each entry.
    """
    groups = {}
    for item in to_list(items):
        value = get(item, key)
        names = [_name(entry) for entry in value] if _is_list(value) else [_name(value)]
        for name in dict.fromkeys(names):
            groups.setdefault(name, []).append(item)
    return [{"name": name, "items": found, "size": len(found)} for name, found in groups.items()]


def _name(value) -> str:
    return str(value).lower() if isinstance(value, bool) else to_text(value)


def array_to_sentence_string(items, connector="and"):
    items = [to_text(item) for item in to_list(items)]
    if len(items) <= 2:
        return f" {connector} ".join(items)
    return f"{', '.join(items[:-1])}, {connector} {items[-1]}"
