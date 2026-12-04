"""Flask comment/docstring matrix: none of the routes below are real."""
from flask import Flask

app = Flask(__name__)

# @app.route("/commented")
# def commented():
#     return "no"


def documented():
    """
    @app.route("/inside-a-docstring")
    """
    return "no"


@app.route("/has#hash-in-path")
def has_hash():
    return "yes"
