"""Definitions under decorators whose arguments run over several lines."""


def route(path, methods=None):
    return lambda function: function


# Serves the gauge reading.
@route(
    "/gauge",
    methods=["GET"],
)
def commented_multiline_case():
    return 10


@route(
    "/plain",
)
def plain_multiline_case():
    return dict(
        name="gauge",
    )


def after_payload_case():
    return 12
