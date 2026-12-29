"""Text case: snake_case, kebab_case, camel_case, pascal_case, title_case, slugify."""
import re
import unicodedata

from .values import is_nil, to_text

APOSTROPHES = re.compile("['\u2019]")
TITLE_WORD = re.compile("[^\\W_]+(?:['\u2019][^\\W_]+)*")

PRETTY = "._~!$&'()+,;=@"
# Letters that don't decompose into a plain letter and an accent.
LATIN = str.maketrans({
    "ß": "ss", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ø": "o", "Ø": "O",
    "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ð": "d", "Ð": "D", "þ": "th", "Þ": "Th", "ı": "i",
})


def register_filters(env):
    env.filters["snake_case"] = snake_case
    env.filters["kebab_case"] = kebab_case
    env.filters["camel_case"] = camel_case
    env.filters["pascal_case"] = pascal_case
    env.filters["title_case"] = title_case
    env.filters["slugify"] = slugify


def _is_word_char(char: str) -> bool:
    # Marks are included because many scripts write vowels with them.
    category = unicodedata.category(char)
    return category[0] in "LM" or category == "Nd"


def _split(text: str, keep=_is_word_char) -> list[str]:
    return "".join(char if keep(char) else " " for char in text).split()


def _words(value) -> list[str]:
    """Words are separated by spaces and punctuation, never by a change of case."""
    return _split(APOSTROPHES.sub("", to_text(value)))


def _capitalize(word: str) -> str:
    return word[:1].upper() + word[1:].lower()


def snake_case(value):
    return "_".join(_words(value)).lower()


def kebab_case(value):
    return "-".join(_words(value)).lower()


def pascal_case(value):
    return "".join(_capitalize(word) for word in _words(value))


def camel_case(value):
    first, *rest = _words(value) or [""]
    return first.lower() + "".join(_capitalize(word) for word in rest)


def title_case(value):
    """For display, so it keeps the punctuation: "it's a well-known FACT!" is "It's A Well-Known Fact!"."""
    text = unicodedata.normalize("NFC", to_text(value)).replace("_", " ")
    return TITLE_WORD.sub(lambda match: _capitalize(match[0]), text)


def slugify(value, mode=None):
    """Jekyll's slugify, with the same modes."""
    text = to_text(value)
    mode = "default" if is_nil(mode) else mode
    if mode == "raw":
        return re.sub("^-|-$", "", re.sub(r"\s+", "-", text)).lower()
    if mode == "latin":
        text = unicodedata.normalize("NFKD", text.translate(LATIN))
        text = "".join(char for char in text if not unicodedata.combining(char))
        mode = "ascii"
    if mode == "default":
        words = _split(text)
    elif mode == "pretty":
        words = _split(text, lambda char: _is_word_char(char) or char in PRETTY)
    elif mode == "ascii":
        words = _split(text, lambda char: char.isascii() and char.isalnum())
    else:  # "none", or anything else
        return text.lower()
    return "-".join(words).lower()
