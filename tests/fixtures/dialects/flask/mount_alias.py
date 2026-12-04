"""Flask mount ALIAS matrix (ALIAS -> IDENTITY): a bare mount
identifier imported under a local alias, a bare identifier imported with
no alias at all, and an attribute-form mount whose head is a plain module
import."""
from flask import Flask
from .auth import bp as auth_bp
from .public import bp
import blueprints.admin as admin_mod

app = Flask(__name__)

app.register_blueprint(auth_bp, url_prefix="/auth")
app.register_blueprint(bp, url_prefix="/public")
app.register_blueprint(admin_mod.bp, url_prefix="/admin")
