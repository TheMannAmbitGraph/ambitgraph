"""Flask mount matrix: literal url_prefix, non-literal url_prefix, no
prefix, a computed blueprint expression."""
from flask import Flask, Blueprint

app = Flask(__name__)
admin_bp = Blueprint("admin", __name__)
public_bp = Blueprint("public", __name__)

app.register_blueprint(admin_bp, url_prefix="/admin")
app.register_blueprint(public_bp, url_prefix=make_prefix())
app.register_blueprint(admin_bp)
app.register_blueprint(get_bp(), url_prefix="/computed")
app.register_blueprint(admin_bp, url_prefix="")
app.register_blueprint(admin_bp, url_prefix="noslash")
app.register_blueprint(mod.attr_bp, url_prefix="/attr")
