"""An admin blueprint -- its url_prefix is a declared blind spot in v1."""
from flask import Blueprint

admin = Blueprint("admin", __name__, url_prefix="/admin")


@admin.route("/users", methods=["GET"])
def users():
    """List admin users."""
    return []


@admin.route("/users/<user_id>", methods=["POST", "DELETE"])
def edit_user(user_id):
    """Edit one admin user."""
    return user_id
