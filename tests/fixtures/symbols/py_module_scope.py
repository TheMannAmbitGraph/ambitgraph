"""Module docstring, ignored for symbol purposes."""


def add(a, b):
    """Adds two numbers and returns the sum."""
    return a + b


class Config:
    """Holds configuration values."""


def _helper(x):
    # a class in a function body, and a method inside it: both are symbols
    class Inner:
        def method(self):
            return None
    return Inner
