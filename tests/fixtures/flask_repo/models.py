"""Plain module: no route declaration anywhere."""


class Widget:
    """A widget row."""

    @staticmethod
    def all():
        """Every widget."""
        return []

    @staticmethod
    def one(widget_id):
        """One widget by id."""
        return {"id": widget_id}
