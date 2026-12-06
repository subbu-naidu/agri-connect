import re
import threading
import time

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy.exc import IntegrityError

from models import User, db


auth_bp = Blueprint("auth", __name__)
_LOGIN_LIMIT = 5
_LOGIN_WINDOW_SECONDS = 300
_login_attempts = {}
_login_attempts_lock = threading.Lock()
_EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_PHONE_PATTERN = re.compile(r"\d{10}")
_BUYER_TYPES = {"individual", "retailer", "wholesaler", "restaurant"}


def authenticate_user(email, password, expected_role):
    """Authenticate a role-specific login with a process-local failed-attempt limit."""
    email = email.strip().lower()
    remote = request.remote_addr or "unknown"
    key = f"{remote}:{expected_role}:{email}"
    now = time.monotonic()
    with _login_attempts_lock:
        stale = [
            attempt_key for attempt_key, (_, timestamp) in _login_attempts.items()
            if now - timestamp >= _LOGIN_WINDOW_SECONDS
        ]
        for attempt_key in stale:
            _login_attempts.pop(attempt_key, None)
        attempts, updated_at = _login_attempts.get(key, (0, now))
        if attempts >= _LOGIN_LIMIT and now - updated_at < _LOGIN_WINDOW_SECONDS:
            return None, "rate_limited"

    user = User.query.filter_by(email=email).first()
    if user is not None and user.check_password(password):
        if not user.is_active or user.is_deleted:
            return None, "inactive"
        if user.role != expected_role:
            _record_failed_login(key, now)
            return None, "wrong_role"
        with _login_attempts_lock:
            _login_attempts.pop(key, None)
        return user, None

    _record_failed_login(key, now)
    return None, "invalid"


def _record_failed_login(key, now):
    with _login_attempts_lock:
        attempts, _ = _login_attempts.get(key, (0, now))
        _login_attempts[key] = (attempts + 1, now)


def _redirect_for_role(role):
    if role == "admin":
        return redirect(url_for("admin.dashboard"))
    return redirect(url_for(f"{role}.dashboard"))


def _signup(role):
    if g.user:
        return _redirect_for_role(g.user.role)
    template = f"{role}_signup.html"
    if request.method == "GET":
        return render_template(template, buyer_types=sorted(_BUYER_TYPES))

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    raw_phone = request.form.get("phone", "").strip()
    phone = re.sub(r"\D", "", raw_phone)
    password = request.form.get("password", "")
    confirm = request.form.get("confirm_password", "")
    location = request.form.get("location", "").strip()
    farm_size = request.form.get("farm_size", "").strip() if role == "farmer" else None
    main_crops = request.form.get("main_crops", "").strip() if role == "farmer" else None
    buyer_type = request.form.get("buyer_type", "").strip() if role == "buyer" else None
    business_name = request.form.get("business_name", "").strip() if role == "buyer" else None

    errors = []
    if not 2 <= len(name) <= 100:
        errors.append("Enter a name between 2 and 100 characters.")
    if len(email) > 254 or not _EMAIL_PATTERN.fullmatch(email):
        errors.append("Enter a valid email address.")
    if not re.fullmatch(r"[0-9\s()+-]+", raw_phone) or not _PHONE_PATTERN.fullmatch(phone):
        errors.append("Enter a valid 10-digit mobile number.")
    if len(password) < 8:
        errors.append("Password must contain at least 8 characters.")
    if password != confirm:
        errors.append("Passwords do not match.")
    if not 2 <= len(location) <= 120:
        errors.append("Enter a location between 2 and 120 characters.")
    if role == "farmer":
        if len(farm_size or "") > 50:
            errors.append("Farm size must be 50 characters or fewer.")
        if len(main_crops or "") > 250:
            errors.append("Main crops must be 250 characters or fewer.")
    else:
        if buyer_type and buyer_type not in _BUYER_TYPES:
            errors.append("Choose a valid buyer type.")
        if len(business_name or "") > 120:
            errors.append("Business name must be 120 characters or fewer.")
    if email and User.query.filter_by(email=email).first():
        errors.append("An account with that email already exists.")

    if errors:
        for error in errors:
            flash(error, "error")
        return render_template(template, buyer_types=sorted(_BUYER_TYPES))

    user = User(
        name=name,
        email=email,
        phone=phone,
        role=role,
        location=location,
        farm_size=farm_size or None,
        main_crops=main_crops or None,
        buyer_type=buyer_type or None,
        business_name=business_name or None,
    )
    user.set_password(password)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("An account with that email already exists.", "error")
        return render_template(template, buyer_types=sorted(_BUYER_TYPES))

    session.clear()
    session["user_id"] = user.id
    session.permanent = True
    flash("Your account is ready. Welcome to AgriConnect!", "success")
    return _redirect_for_role(role)


def _login(role):
    if g.user:
        return _redirect_for_role(g.user.role)
    if request.method == "POST":
        user, reason = authenticate_user(
            request.form.get("email", ""),
            request.form.get("password", ""),
            role,
        )
        if user is None:
            if reason == "wrong_role":
                account_role = User.query.filter_by(
                    email=request.form.get("email", "").strip().lower()
                ).with_entities(User.role).scalar()
                other = account_role if account_role in {"farmer", "buyer", "admin"} else "the correct"
                login_page = {
                    "farmer": url_for("auth.farmer_login"),
                    "buyer": url_for("auth.buyer_login"),
                    "admin": url_for("admin.login"),
                }.get(other, url_for("auth.role_select"))
                flash(
                    f"This account is registered as a {other}. Please use the right sign-in page.",
                    "error",
                )
                return redirect(login_page)
            elif reason == "inactive":
                flash("This account is deactivated. Contact support for assistance.", "error")
            elif reason == "rate_limited":
                flash("Too many failed sign-in attempts. Try again in a few minutes.", "error")
            else:
                flash("Email or password is incorrect.", "error")
            return render_template(f"{role}_login.html")
        session.clear()
        session["user_id"] = user.id
        session.permanent = True
        flash("You are now signed in.", "success")
        return _redirect_for_role(role)
    return render_template(f"{role}_login.html")


@auth_bp.route("/choose-role")
def role_select():
    if g.user:
        return _redirect_for_role(g.user.role)
    return render_template("role_select.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    return redirect(url_for("auth.role_select"))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    return redirect(url_for("auth.role_select"))


@auth_bp.route("/farmer/signup", methods=["GET", "POST"])
def farmer_signup():
    return _signup("farmer")


@auth_bp.route("/farmer/login", methods=["GET", "POST"])
def farmer_login():
    return _login("farmer")


@auth_bp.route("/buyer/signup", methods=["GET", "POST"])
def buyer_signup():
    return _signup("buyer")


@auth_bp.route("/buyer/login", methods=["GET", "POST"])
def buyer_login():
    return _login("buyer")


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("products.home"))


@auth_bp.route("/profile", methods=["GET", "POST"])
def profile():
    if not g.user:
        return redirect(url_for("auth.login"))
    if g.user.role == "admin":
        return redirect(url_for("admin.dashboard"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = re.sub(r"\D", "", request.form.get("phone", ""))
        location = request.form.get("location", "").strip()
        if (
            not 2 <= len(name) <= 100
            or not _PHONE_PATTERN.fullmatch(phone)
            or not 2 <= len(location) <= 120
        ):
            flash("Enter a valid name, 10-digit mobile number, and location.", "error")
        else:
            g.user.name, g.user.phone, g.user.location = name, phone, location
            db.session.commit()
            flash("Profile updated.", "success")
            return redirect(url_for("auth.profile"))
    return render_template("profile.html")
