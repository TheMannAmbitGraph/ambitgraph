"""Flask route matrix: literal path, a methods list, no methods."""
from flask import Flask

app = Flask(__name__)


@app.route("/")
def index():
    return "ok"


@app.route("/widgets", methods=["GET", "POST"])
def widgets():
    return "widgets"


@app.route("/legacy", methods=("GET",))
def legacy():
    return "legacy"
