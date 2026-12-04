"""Module docstring, ignored for symbol purposes."""
import typing as t


def with_tuple_default(items=(), *, extra=()):
    """Takes an empty tuple by default."""
    return items, extra


def spanning(
    first,
    second=(),
):
    """Has a parameter list that spans lines and holds a closing paren."""
    return first, second


async def fetch(url):
    """Fetches one url."""
    return url


@t.overload
def widened(value: int) -> int: ...


@t.overload
def widened(value: str) -> str: ...


def widened(value):
    """Returns the value unchanged."""
    return value


class Holder:  # a trailing comment after the class header
    """Holds one value."""

    def __init__(self, value):
        """Stores the value."""
        self.value = value

    def _private(self):
        """Is private by convention."""
        return self.value

    async def slowly(self):
        """Returns the value after nothing at all."""
        return self.value


def outer():
    r"""Has a raw-prefixed docstring, so a \n here is two characters."""

    def inner():
        """Is nested inside outer."""
        return 1

    return inner
