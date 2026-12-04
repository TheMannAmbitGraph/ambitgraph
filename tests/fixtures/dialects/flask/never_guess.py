"""Flask never-guess matrix: every one of these must yield an UnknownSite,
never a Route."""
from flask import Flask

app = Flask(__name__)
PREFIX = "/api"


@app.route(f"/x/{1}")
def fstring_path():
    return "no"


@app.route("/a" + "b")
def concat_path():
    return "no"


@app.route(PREFIX)
def variable_path():
    return "no"


@app.route("/verbs", methods=VERBS)
def variable_methods():
    return "no"


@app.route("/onemethod", methods=[v])
def nonliteral_methods_list():
    return "no"


@app.route("/stacked-a")
@app.route("/stacked-b")
def stacked():
    return "no"
