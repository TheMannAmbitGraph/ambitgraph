"""Flask methods= edge cases: fabrication from lookalike text inside the
path literal, suppression of a real route by lookalike path text, and
non-literal methods= expressions that merely BEGIN with a literal list."""
from flask import Flask

app = Flask(__name__)

EXTRA = ["POST"]


@app.route("/search?methods=['DELETE']")
def fabricated_from_path():
    return "no"


@app.route("/api/methods=list")
def lookalike_path_a():
    return "no"


@app.route("/help/methods=[GET]")
def lookalike_path_b():
    return "no"


@app.route("/c", methods=["GET"] + EXTRA)
def concatenated_methods():
    return "no"


@app.route("/t", methods=["GET"] if True else ["POST"])
def ternary_methods():
    return "no"
