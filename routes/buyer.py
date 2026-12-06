import math

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from models import Product, PurchaseRequest, Transaction, User, db
from routes.common import role_required


buyer_bp = Blueprint("buyer", __name__, url_prefix="/buyer")


@buyer_bp.route("/dashboard")
@role_required("buyer")
def dashboard():
    requests_list = PurchaseRequest.query.filter_by(buyer_id=g.user.id).order_by(
        PurchaseRequest.created_at.desc()
    ).all()
    transactions = Transaction.query.filter_by(buyer_id=g.user.id).order_by(
        Transaction.created_at.desc()
    ).all()
    recent_products = Product.query.join(User, Product.farmer_id == User.id).filter(
        Product.status == "available",
        Product.quantity > 0,
        User.role == "farmer",
        User.is_active.is_(True),
        User.is_deleted.is_(False),
    ).order_by(Product.updated_at.desc(), Product.id.desc()).limit(6).all()
    return render_template(
        "buyer_dashboard.html", requests=requests_list, transactions=transactions,
        recent_products=recent_products,
        available_count=Product.query.filter_by(status="available").filter(Product.quantity > 0).count(),
    )


@buyer_bp.route("/products/<int:product_id>/request", methods=["POST"])
@role_required("buyer")
def request_product(product_id):
    product = Product.query.filter_by(id=product_id, status="available").first_or_404()
    try:
        quantity = float(request.form.get("quantity", ""))
    except ValueError:
        flash("Enter a valid requested quantity.", "error")
        return redirect(url_for("products.details", product_id=product.id))
    if not math.isfinite(quantity) or quantity <= 0 or quantity > 1_000_000_000:
        flash("Requested quantity must be greater than zero.", "error")
        return redirect(url_for("products.details", product_id=product.id))
    if product.farmer_id == g.user.id:
        flash("You cannot request your own product.", "error")
        return redirect(url_for("products.details", product_id=product.id))
    if quantity > product.quantity:
        flash("Requested quantity exceeds available stock.", "error")
        return redirect(url_for("products.details", product_id=product.id))
    purchase = PurchaseRequest(
        product_id=product.id,
        buyer_id=g.user.id,
        farmer_id=product.farmer_id,
        requested_quantity=quantity,
        total_price=round(product.price * quantity, 2),
    )
    db.session.add(purchase)
    db.session.commit()
    flash("Purchase request sent to the farmer.", "success")
    return redirect(url_for("buyer.dashboard"))


@buyer_bp.route("/requests")
@role_required("buyer")
def requests():
    requests_list = PurchaseRequest.query.filter_by(buyer_id=g.user.id).order_by(
        PurchaseRequest.created_at.desc()
    ).all()
    return render_template("requests.html", requests=requests_list, role="buyer")
