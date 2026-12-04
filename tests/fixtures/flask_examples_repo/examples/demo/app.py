from flask import Flask

app = Flask(__name__)


@app.route("/real")
def real():
    return "real"
