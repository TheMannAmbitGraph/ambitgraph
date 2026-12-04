"""A small Flask app: literal routes, a methods list, one runtime path."""
from flask import Flask

from blueprints.admin import admin
from models import Widget

app = Flask(__name__)
app.register_blueprint(admin)

VERSION = "1"


@app.route("/")
def home():
    """The index page."""
    return "home"


@app.route("/widgets", methods=["GET", "POST"])
def widgets():
    """List or create widgets."""
    return Widget.all()


@app.route("/widgets/<int:widget_id>")
def widget(widget_id):
    """One widget."""
    return Widget.one(widget_id)


@app.route(f"/{VERSION}/health")
def health():
    """A path built at runtime -- disclosed, never guessed."""
    return "ok"


# @app.route("/commented-out")
# def never():
#     return "no"
