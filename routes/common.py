from functools import wraps

from flask import abort, g, redirect, session, url_for

from models import User


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("auth.login", next=requested_path()))
        return view(*args, **kwargs)
    return wrapped


def role_required(role):
    def decorate(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user.role != role:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorate


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("admin.login", next=requested_path()))
        if g.user.role != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def requested_path():
    from flask import request
    return request.full_path


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = db_user(user_id)
    if user is None or not user.is_active or user.is_deleted:
        session.clear()
        return None
    return user


def db_user(user_id):
    from models import db
    return db.session.get(User, user_id)
