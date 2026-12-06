from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import csv
import io
import secrets

from flask import Blueprint, Response, current_app, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy import func, or_

from models import AIAnalysis, PlatformCost, Product, PurchaseRequest, Transaction, User, db, utcnow
from routes.auth import authenticate_user
from routes.common import admin_required
from services.admin_finance import build_admin_finance_report, get_platform_setting
from services.finance_common import cached_llm_summary, decimal_value, llm_api_key, parse_iso_date


admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
PER_PAGE = 20
PLATFORM_COST_CATEGORIES = {
    "hosting", "sms", "marketing", "salaries", "other",
}


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        if g.user.role == "admin":
            return redirect(url_for("admin.dashboard"))
        flash("This page is for authorized administrators only.", "error")
        return redirect(url_for("auth.role_select"))
    if request.method == "POST":
        user, reason = authenticate_user(
            request.form.get("email", ""),
            request.form.get("password", ""),
            "admin",
        )
        if user is None:
            if reason == "rate_limited":
                message = "Too many failed sign-in attempts. Try again in a few minutes."
            elif reason == "inactive":
                message = "This administrator account is deactivated."
            elif reason == "wrong_role":
                account_role = User.query.filter_by(
                    email=request.form.get("email", "").strip().lower()
                ).with_entities(User.role).scalar()
                if account_role in {"farmer", "buyer"}:
                    flash(
                        f"This account is registered as a {account_role}. "
                        f"Please use the {account_role} sign-in page.",
                        "error",
                    )
                    return redirect(url_for(f"auth.{account_role}_login"))
                message = "This account is not an administrator. Contact an authorized operator."
            else:
                message = "Administrator email or password is incorrect."
            flash(message, "error")
            return render_template("admin_login.html")
        session.clear()
        session["user_id"] = user.id
        session.permanent = True
        flash("Administrator session started.", "success")
        return redirect(url_for("admin.dashboard"))
    return render_template("admin_login.html")


@admin_bp.route("/")
@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    visible_users = User.query.filter_by(is_deleted=False)
    user_count = visible_users.count()
    farmer_count = visible_users.filter_by(role="farmer").count()
    buyer_count = visible_users.filter_by(role="buyer").count()
    product_count = Product.query.count()
    pending_count = PurchaseRequest.query.filter_by(request_status="pending").count()
    accepted_value = db.session.query(
        func.coalesce(func.sum(Transaction.amount), 0)
    ).scalar()
    accepted_transactions = Transaction.query.count()
    analysis_count = AIAnalysis.query.count()

    today = date.today()
    signup_days = [today - timedelta(days=offset) for offset in range(13, -1, -1)]
    signups_by_day = dict(
        db.session.query(func.date(User.created_at), func.count(User.id))
        .filter(User.is_deleted.is_(False))
        .group_by(func.date(User.created_at))
        .all()
    )
    request_counts = dict(
        db.session.query(PurchaseRequest.request_status, func.count(PurchaseRequest.id))
        .group_by(PurchaseRequest.request_status)
        .all()
    )
    category_counts = dict(
        db.session.query(Product.category, func.count(Product.id))
        .group_by(Product.category)
        .order_by(Product.category)
        .all()
    )
    activity = _recent_activity(limit=8)
    return render_template(
        "admin_dashboard.html",
        stats={
            "users": user_count,
            "farmers": farmer_count,
            "buyers": buyer_count,
            "products": product_count,
            "pending": pending_count,
            "accepted_value": float(accepted_value or 0),
            "accepted_transactions": accepted_transactions,
            "analyses": analysis_count,
            "deactivated": User.query.filter_by(is_active=False, is_deleted=False).count(),
        },
        signup_chart={
            "labels": [day.strftime("%b %d") for day in signup_days],
            "values": [int(signups_by_day.get(day.isoformat(), 0)) for day in signup_days],
        },
        request_chart={
            "labels": ["Pending", "Accepted", "Rejected"],
            "values": [
                int(request_counts.get(status, 0))
                for status in ("pending", "accepted", "rejected")
            ],
        },
        product_chart={
            "labels": list(category_counts.keys()),
            "values": [int(value) for value in category_counts.values()],
        },
        activity=activity,
    )


@admin_bp.route("/users")
@admin_required
def users():
    query = User.query
    search = request.args.get("q", "").strip()
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(
            User.name.ilike(pattern),
            User.email.ilike(pattern),
            User.phone.ilike(pattern),
            User.location.ilike(pattern),
        ))
    page = query.order_by(User.created_at.desc(), User.id.desc()).paginate(
        page=_page_number(), per_page=PER_PAGE, error_out=False
    )
    return render_template("admin_users.html", page=page, search=search)


@admin_bp.route("/users/<int:user_id>")
@admin_required
def user_detail(user_id):
    user = db.get_or_404(User, user_id)
    return render_template("admin_user_detail.html", account=user)


@admin_bp.route("/users/<int:user_id>/toggle-active", methods=["POST"])
@admin_required
def toggle_user_active(user_id):
    account = db.get_or_404(User, user_id)
    if account.id == g.user.id:
        flash("You cannot deactivate your own administrator account.", "error")
        return redirect(_users_return_url())
    if account.is_deleted:
        flash("Deleted accounts cannot be reactivated.", "error")
        return redirect(_users_return_url())
    if account.is_active and account.role == "admin":
        active_admins = User.query.filter_by(
            role="admin", is_active=True, is_deleted=False
        ).count()
        if active_admins <= 1:
            flash("The last active administrator cannot be deactivated.", "error")
            return redirect(_users_return_url())
    account.is_active = not account.is_active
    db.session.commit()
    flash(
        f"{account.name}'s account is now "
        f"{'active' if account.is_active else 'deactivated'}.",
        "success",
    )
    return redirect(_users_return_url())


@admin_bp.route("/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def delete_user(user_id):
    account = db.get_or_404(User, user_id)
    if account.id == g.user.id:
        flash("You cannot delete your own administrator account.", "error")
        return redirect(_users_return_url())
    if account.is_deleted:
        flash("This account has already been deleted.", "error")
        return redirect(_users_return_url())
    if account.role == "admin" and account.is_active:
        active_admins = User.query.filter_by(
            role="admin", is_active=True, is_deleted=False
        ).count()
        if active_admins <= 1:
            flash("The last active administrator cannot be deleted.", "error")
            return redirect(_users_return_url())

    account_id = account.id
    account.name = f"Deleted account {account_id}"
    account.email = f"deleted-{account_id}@deleted.invalid"
    account.phone = "0000000000"
    account.location = "Removed"
    account.farm_size = None
    account.main_crops = None
    account.buyer_type = None
    account.business_name = None
    account.password_hash = secrets.token_hex(32)
    account.is_active = False
    account.is_deleted = True
    AIAnalysis.query.filter_by(user_id=account_id).update(
        {AIAnalysis.user_id: None}, synchronize_session=False
    )
    Product.query.filter_by(farmer_id=account_id).update(
        {Product.status: "removed", Product.updated_at: utcnow()},
        synchronize_session=False,
    )
    db.session.commit()
    flash(
        f"Account {account_id} was deleted and its personal details were removed. "
        "Historical requests and transactions were retained.",
        "success",
    )
    return redirect(_users_return_url())


@admin_bp.route("/products")
@admin_required
def products():
    query = Product.query.join(User, Product.farmer_id == User.id)
    farmer_id = request.args.get("farmer_id", type=int)
    category = request.args.get("category", "").strip()
    search = request.args.get("q", "").strip()
    if farmer_id:
        query = query.filter(Product.farmer_id == farmer_id)
    if category:
        query = query.filter(Product.category == category)
    if search:
        query = query.filter(or_(
            Product.product_name.ilike(f"%{search}%"),
            User.name.ilike(f"%{search}%"),
        ))
    page = query.order_by(Product.created_at.desc(), Product.id.desc()).paginate(
        page=_page_number(), per_page=PER_PAGE, error_out=False
    )
    farmers = User.query.filter_by(role="farmer", is_deleted=False).order_by(User.name).all()
    categories = [
        row[0] for row in db.session.query(Product.category).distinct().order_by(Product.category)
    ]
    return render_template(
        "admin_products.html", page=page, farmers=farmers,
        categories=categories, farmer_id=farmer_id, category=category, search=search,
    )


@admin_bp.route("/products/<int:product_id>/remove", methods=["POST"])
@admin_required
def remove_product(product_id):
    product = db.get_or_404(Product, product_id)
    product.status = "removed"
    db.session.commit()
    flash(f"{product.product_name} was removed from the marketplace.", "success")
    return redirect(url_for("admin.products"))


@admin_bp.route("/requests")
@admin_required
def requests():
    page = PurchaseRequest.query.order_by(
        PurchaseRequest.created_at.desc(), PurchaseRequest.id.desc()
    ).paginate(page=_page_number(), per_page=PER_PAGE, error_out=False)
    return render_template("admin_requests.html", page=page)


@admin_bp.route("/transactions")
@admin_required
def transactions():
    page = Transaction.query.order_by(
        Transaction.created_at.desc(), Transaction.id.desc()
    ).paginate(page=_page_number(), per_page=PER_PAGE, error_out=False)
    return render_template("admin_transactions.html", page=page)


@admin_bp.route("/ai-analyses")
@admin_required
def analyses():
    page = AIAnalysis.query.order_by(
        AIAnalysis.created_at.desc(), AIAnalysis.id.desc()
    ).paginate(page=_page_number(), per_page=PER_PAGE, error_out=False)
    return render_template("admin_analyses.html", page=page)


@admin_bp.route("/activity")
@admin_required
def activity():
    return render_template("admin_activity.html", activity=_recent_activity(limit=100))


@admin_bp.route("/finance")
@admin_required
def finance():
    start_raw = request.args.get("start", "")
    end_raw = request.args.get("end", "")
    start = parse_iso_date(start_raw)
    end = parse_iso_date(end_raw)
    if (start_raw and start is None) or (end_raw and end is None):
        flash("Enter valid start and end dates.", "error")
        start = end = None
    if start and end and start > end:
        flash("The start date must be on or before the end date.", "error")
        start = end = None
    setting = get_platform_setting()
    rate_raw = request.args.get("what_if_rate", "")
    costs_raw = request.args.get("what_if_costs", "")
    rate = decimal_value(rate_raw, None) if rate_raw else None
    costs = decimal_value(costs_raw, None) if costs_raw else None
    if rate_raw and (rate is None or rate < 0 or rate > 100):
        flash("What-if commission rate must be between 0 and 100 percent.", "error")
        rate = None
    if costs_raw and (costs is None or costs < 0 or costs > Decimal("1000000000")):
        flash("Enter a non-negative what-if cost amount.", "error")
        costs = None
    report = build_admin_finance_report(
        start, end,
        what_if_rate=rate,
        what_if_costs=costs,
    )
    summary = None
    try:
        summary = cached_llm_summary(
            "admin", None, report["period_key"], report["aggregates_for_llm"]
        )
    except RuntimeError as exc:
        current_app.logger.warning("Optional platform insight failed: %s", exc)
        flash("The optional written insight could not be generated. Deterministic figures are still available.", "error")
    return render_template(
        "admin_finance.html", report=report, setting=setting,
        llm_summary=summary, llm_enabled=bool(llm_api_key()),
        start=start.isoformat() if start else start_raw,
        end=end.isoformat() if end else end_raw,
        categories=PLATFORM_COST_CATEGORIES,
    )


@admin_bp.route("/finance.csv")
@admin_required
def finance_csv():
    start_raw = request.args.get("start", "")
    end_raw = request.args.get("end", "")
    start = parse_iso_date(start_raw)
    end = parse_iso_date(end_raw)
    if (start_raw and start is None) or (end_raw and end is None) or (start and end and start > end):
        flash("Enter a valid finance date range.", "error")
        return redirect(url_for("admin.finance"))
    report = build_admin_finance_report(start, end)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Month", "Gross merchandise value", "Commission due (offline payment)",
        "Platform costs", "Net profit or loss", "Transactions without saved commission rate",
    ])
    for row in report["monthly_rows"]:
        writer.writerow([
            row["label"], row["gmv"], row["commission"], row["costs"], row["net"],
            row["unpriced"],
        ])
    return Response(
        output.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=agriconnect-monthly-finance.csv"},
    )


@admin_bp.route("/costs", methods=["GET"])
@admin_required
def platform_costs():
    costs = PlatformCost.query.order_by(PlatformCost.date.desc(), PlatformCost.id.desc()).all()
    return render_template(
        "admin_costs.html", costs=costs, cost=None,
        categories=sorted(PLATFORM_COST_CATEGORIES),
    )


@admin_bp.route("/costs/add", methods=["POST"])
@admin_required
def add_platform_cost():
    cost, error = _parse_platform_cost_form()
    if error:
        flash(error, "error")
    else:
        db.session.add(PlatformCost(**cost))
        db.session.commit()
        flash("Platform cost recorded.", "success")
    return redirect(url_for("admin.platform_costs"))


@admin_bp.route("/costs/<int:cost_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_platform_cost(cost_id):
    cost_record = db.get_or_404(PlatformCost, cost_id)
    if request.method == "POST":
        values, error = _parse_platform_cost_form()
        if error:
            flash(error, "error")
        else:
            for key, value in values.items():
                setattr(cost_record, key, value)
            db.session.commit()
            flash("Platform cost updated.", "success")
            return redirect(url_for("admin.platform_costs"))
    costs = PlatformCost.query.order_by(PlatformCost.date.desc(), PlatformCost.id.desc()).all()
    return render_template(
        "admin_costs.html", costs=costs, cost=cost_record,
        categories=sorted(PLATFORM_COST_CATEGORIES),
    )


@admin_bp.route("/costs/<int:cost_id>/delete", methods=["POST"])
@admin_required
def delete_platform_cost(cost_id):
    cost_record = db.get_or_404(PlatformCost, cost_id)
    db.session.delete(cost_record)
    db.session.commit()
    flash("Platform cost deleted.", "success")
    return redirect(url_for("admin.platform_costs"))


@admin_bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    setting = get_platform_setting()
    if request.method == "POST":
        rate = decimal_value(request.form.get("commission_rate"), None)
        if rate is None or rate < 0 or rate > 100:
            flash("Commission rate must be between 0 and 100 percent.", "error")
        else:
            setting.commission_rate = rate.quantize(Decimal("0.01"))
            setting.updated_at = utcnow()
            db.session.commit()
            flash("Commission setting updated. Existing transaction rates are unchanged.", "success")
            return redirect(url_for("admin.settings"))
    return render_template("admin_settings.html", setting=setting)


@admin_bp.route("/finance/insights/regenerate", methods=["POST"])
@admin_required
def regenerate_finance_insights():
    start = parse_iso_date(request.form.get("start", ""))
    end = parse_iso_date(request.form.get("end", ""))
    if start and end and start > end:
        flash("The start date must be on or before the end date.", "error")
        return redirect(url_for("admin.finance"))
    report = build_admin_finance_report(start, end)
    try:
        cached_llm_summary(
            "admin", None, report["period_key"],
            report["aggregates_for_llm"], regenerate=True,
        )
        flash("AI insight regenerated from aggregated figures only.", "success")
    except RuntimeError as exc:
        current_app.logger.warning("Optional platform insight regeneration failed: %s", exc)
        flash("The optional written insight could not be regenerated.", "error")
    return redirect(url_for("admin.finance", start=start.isoformat() if start else "", end=end.isoformat() if end else ""))


def _parse_platform_cost_form():
    category = request.form.get("category", "").strip().lower()
    note = request.form.get("note", "").strip()
    cost_date = parse_iso_date(request.form.get("date", ""))
    amount = decimal_value(request.form.get("amount"), None)
    if category not in PLATFORM_COST_CATEGORIES:
        return None, "Choose a valid platform cost category."
    if cost_date is None:
        return None, "Enter a valid cost date."
    if amount is None or amount <= 0 or amount > Decimal("1000000000"):
        return None, "Enter a positive platform cost amount."
    if len(note) > 500:
        return None, "Cost notes must be 500 characters or fewer."
    return {"category": category, "date": cost_date, "amount": amount, "note": note}, None


def _page_number():
    return max(request.args.get("page", 1, type=int), 1)


def _users_return_url():
    page = _page_number()
    search = request.args.get("q", "").strip()
    return url_for("admin.users", page=page, q=search) if search else url_for("admin.users", page=page)


def _recent_activity(limit):
    events = []
    for user in User.query.filter_by(is_deleted=False).order_by(
        User.created_at.desc()
    ).limit(limit).all():
        events.append({
            "kind": "user",
            "title": f"{user.role.title()} account created",
            "detail": user.name,
            "created_at": user.created_at,
            "icon": "fa-user-plus",
        })
    for product in Product.query.order_by(Product.created_at.desc()).limit(limit).all():
        events.append({
            "kind": "product",
            "title": "Product listing created",
            "detail": product.product_name,
            "created_at": product.created_at,
            "icon": "fa-box",
        })
    for purchase in PurchaseRequest.query.order_by(
        PurchaseRequest.created_at.desc()
    ).limit(limit).all():
        events.append({
            "kind": "request",
            "title": f"Purchase request {purchase.request_status}",
            "detail": purchase.product.product_name if purchase.product else "Product removed",
            "created_at": purchase.created_at,
            "icon": "fa-arrow-right-arrow-left",
        })
    for analysis in AIAnalysis.query.order_by(AIAnalysis.created_at.desc()).limit(limit).all():
        events.append({
            "kind": "analysis",
            "title": "AI image analysis completed",
            "detail": analysis.detected_class or "No supported product detected",
            "created_at": analysis.created_at,
            "icon": "fa-wand-magic-sparkles",
        })
    return sorted(
        events, key=lambda event: event["created_at"] or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )[:limit]
