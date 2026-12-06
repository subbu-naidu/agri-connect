from datetime import datetime, timezone

from flask import Blueprint, flash, g, redirect, render_template, url_for

from models import PurchaseRequest, db
from routes.common import role_required


notifications_bp = Blueprint("notifications", __name__, url_prefix="/notifications")


@notifications_bp.route("/")
@role_required("farmer")
def farmer_notifications():
    notifications = PurchaseRequest.query.filter_by(
        farmer_id=g.user.id, request_status="pending"
    ).order_by(PurchaseRequest.created_at.desc()).all()
    now = datetime.now(timezone.utc)
    for notification in notifications:
        if notification.farmer_seen_at is None:
            notification.farmer_seen_at = now
    db.session.commit()
    return render_template("notifications.html", notifications=notifications, role="farmer")


@notifications_bp.route("/buyer")
@role_required("buyer")
def buyer_notifications():
    notifications = PurchaseRequest.query.filter(
        PurchaseRequest.buyer_id == g.user.id,
        PurchaseRequest.request_status.in_(("accepted", "rejected")),
    ).order_by(PurchaseRequest.created_at.desc()).all()
    now = datetime.now(timezone.utc)
    for notification in notifications:
        if notification.buyer_seen_at is None:
            notification.buyer_seen_at = now
    db.session.commit()
    return render_template("notifications.html", notifications=notifications, role="buyer")


@notifications_bp.route("/mark-read", methods=["POST"])
@role_required("farmer")
def mark_farmer_notifications_read():
    PurchaseRequest.query.filter(
        PurchaseRequest.farmer_id == g.user.id,
        PurchaseRequest.request_status == "pending",
        PurchaseRequest.farmer_seen_at.is_(None),
    ).update(
        {PurchaseRequest.farmer_seen_at: datetime.now(timezone.utc)},
        synchronize_session=False,
    )
    db.session.commit()
    flash("Farmer notifications marked as read.", "success")
    return redirect(url_for("notifications.farmer_notifications"))


@notifications_bp.route("/buyer/mark-read", methods=["POST"])
@role_required("buyer")
def mark_buyer_notifications_read():
    PurchaseRequest.query.filter(
        PurchaseRequest.buyer_id == g.user.id,
        PurchaseRequest.request_status.in_(("accepted", "rejected")),
        PurchaseRequest.buyer_seen_at.is_(None),
    ).update(
        {PurchaseRequest.buyer_seen_at: datetime.now(timezone.utc)},
        synchronize_session=False,
    )
    db.session.commit()
    flash("Buyer notifications marked as read.", "success")
    return redirect(url_for("notifications.buyer_notifications"))
