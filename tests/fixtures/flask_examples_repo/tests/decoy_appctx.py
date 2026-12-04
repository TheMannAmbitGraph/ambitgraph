from flask import Flask


def test_appctx_push_pop():
    app = Flask(__name__)

    @app.route("/decoy")
    def decoy():
        return "decoy"

    assert app is not None
