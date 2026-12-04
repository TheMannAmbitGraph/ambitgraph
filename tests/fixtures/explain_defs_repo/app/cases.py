"""A small module covering every doc shape the asking rule must tell apart."""


def documented_case():
    """Builds a case record from the submitted form."""
    return 1


def undocumented_case():
    return 2


class DocumentedThing:
    """Represents a folder of related cases."""

    def method(self):
        return 3


class PlainThing:
    def alpha(self):
        return 4

    def beta(self):
        return 5


def trailing_case():  # handles trailing work for a case
    return 6


# Handles the separated case.

def separated_case():
    return 7


def identity(passthrough):
    return passthrough


@identity
def decorated_case():
    return 8


# Explains the gauge reading.
@identity
def commented_decorated_case():
    return 9
