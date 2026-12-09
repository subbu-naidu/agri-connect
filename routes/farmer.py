import csv
import io
import math
from datetime import datetime
from decimal import Decimal, InvalidOperation

from flask import Blueprint, Response, abort, current_app, flash, g, redirect, render_template, request, url_for
from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError

from models import AIAnalysis, Product, ProductStockAddition, PurchaseRequest, Transaction, db, utcnow
from routes.ai import create_analysis
from routes.common import role_required
from services.admin_finance import get_platform_setting
from services.finance_common import cached_llm_summary, decimal_value, llm_api_key, parse_iso_date
from services.farmer_finance import (
    COST_CATEGORIES, build_farmer_profit_report, parse_cost_entries, save_cost_batch,
)
from services.product_cutouts import remove_product_cutout, schedule_product_cutout
from vision.detector import PRODUCT_CATEGORIES


farmer_bp = Blueprint("farmer", __name__, url_prefix="/farmer")
CATEGORIES = [
    "Grains", "Vegetables", "Fruits", "Pulses", "Spices", "Oilseeds", "Dairy", "Other"
]
UNITS = ["kg", "quintal", "ton", "bag", "crate", "litre", "dozen", "pieces"]
QUALITIES = ["Fresh", "Damaged", "Rotten", "Premium", "Grade A", "Grade B", "Standard"]


def parse_product_form(product=None):
    name = request.form.get("product_name", "").strip()
    category = request.form.get("category", "").strip()
    unit = request.form.get("unit", "").strip()
    quality = request.form.get("quality", "").strip()
    quality_confirmed = request.form.get("quality_confirmed") == "yes"
    location = request.form.get("location", "").strip()
    description = request.form.get("description", "").strip()
    try:
        quantity = float(request.form.get("quantity", ""))
        price = float(request.form.get("price", ""))
    except ValueError:
        return None, "Enter valid numeric values for quantity and price."
    if not name or len(name) > 100 or category not in CATEGORIES:
        return None, "Enter a product name and choose a valid category."
    if unit not in UNITS or quality not in QUALITIES:
        return None, "Choose a valid unit and quality grade."
    if not quality_confirmed:
        return None, "Review the produce and confirm your selected quality grade."
    if not location or len(location) > 120 or len(description) > 2000:
        return None, "Enter a valid location and a description under 2,000 characters."
    if (
        not math.isfinite(quantity) or not math.isfinite(price)
        or quantity < 0 or quantity > 1_000_000_000
        or price <= 0 or price > 1_000_000_000
    ):
        return None, "Quantity must be zero or more, and price must be greater than zero."
    cost_quantity = Decimal(str(quantity))
    if product and product.stock_additions:
        latest_batch = _latest_cost_batch(product)
        if latest_batch:
            cost_quantity = decimal_value(latest_batch.quantity)
    elif product and product.original_quantity:
        cost_quantity = decimal_value(product.original_quantity)
    cost_data, cost_error = parse_cost_entries(request.form, cost_quantity)
    if cost_error:
        return None, cost_error
    target_raw = request.form.get("target_margin_percent", "").strip()
    target_margin = decimal_value(target_raw, None) if target_raw else None
    if target_raw and target_margin is None:
        return None, "Enter a valid target margin."
    if target_margin is not None and (target_margin < 0 or target_margin >= 100):
        return None, "Target margin must be between 0 and 99.99 percent."
    reference_raw = request.form.get("reference_price", "").strip()
    reference_price = decimal_value(reference_raw, None) if reference_raw else None
    if reference_raw and (
        reference_price is None or reference_price <= 0
        or reference_price > Decimal("1000000000")
    ):
        return None, "Enter a valid manual reference price."
    reference_source = request.form.get("reference_source", "").strip()
    reference_date_raw = request.form.get("reference_date", "").strip()
    reference_date = parse_iso_date(reference_date_raw)
    if reference_date_raw and reference_date is None:
        return None, "Enter a valid reference date."
    if reference_price is not None and (
        not reference_source or not reference_date or len(reference_source) > 160
    ):
        return None, "A manual reference price needs its source and date."
    if reference_price is None and (reference_source or reference_date_raw):
        return None, "Enter a reference price when providing its source or date."
    return {
        "product_name": name,
        "category": category,
        "unit": unit,
        "quality": quality,
        "location": location,
        "description": description,
        "quantity": quantity,
        "price": price,
        "status": "available" if quantity > 0 else "sold_out",
        "target_margin_percent": target_margin,
        "reference_price": reference_price,
        "reference_source": reference_source or None,
        "reference_date": reference_date,
        "cost_data": cost_data,
    }, None


@farmer_bp.route("/dashboard")
@role_required("farmer")
def dashboard():
    products = Product.query.filter_by(farmer_id=g.user.id).order_by(
        Product.updated_at.desc(), Product.id.desc()
    ).all()
    requests_list = PurchaseRequest.query.filter_by(farmer_id=g.user.id).order_by(
        PurchaseRequest.created_at.desc()
    ).limit(6).all()
    transactions = Transaction.query.filter_by(farmer_id=g.user.id).order_by(
        Transaction.created_at.desc()
    ).limit(5).all()
    pending = PurchaseRequest.query.filter_by(farmer_id=g.user.id, request_status="pending").count()
    accepted = PurchaseRequest.query.filter_by(farmer_id=g.user.id, request_status="accepted").count()
    profit_report = build_farmer_profit_report(g.user.id, period="all")
    return render_template(
        "farmer_dashboard.html", products=products, requests=requests_list,
        transactions=transactions, pending=pending, accepted=accepted,
        active_products=sum(1 for product in products if product.status == "available"),
        profit_report=profit_report,
    )


@farmer_bp.route("/ai-analysis", methods=["GET", "POST"])
@role_required("farmer")
def ai_analysis():
    if request.method == "POST":
        upload = request.files.get("image")
        if upload is None or not upload.filename:
            flash("Choose an image to analyze.", "error")
            return render_template("ai_analysis.html", result=None, categories=CATEGORIES)
        try:
            analysis, detection, quality, visual = create_analysis(upload)
            db.session.commit()
        except ValueError as exc:
            flash(str(exc), "error")
            return render_template("ai_analysis.html", result=None, categories=CATEGORIES)
        except RuntimeError as exc:
            current_app.logger.error("Computer vision is unavailable: %s", exc)
            flash("Image analysis is unavailable because its dependencies are missing.", "error")
            return render_template("ai_analysis.html", result=None, categories=CATEGORIES)
        except OSError:
            current_app.logger.exception("Unable to process AI analysis upload")
            flash("Image processing failed. Please try another image.", "error")
            return render_template("ai_analysis.html", result=None, categories=CATEGORIES)
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Unable to save AI analysis")
            flash("The image was analyzed, but its results could not be saved.", "error")
            return render_template("ai_analysis.html", result=None, categories=CATEGORIES)
        result = {
            "analysis": analysis,
            "detected_class": detection["detected_class"],
            "confidence": detection["confidence"],
            "suggested_category": detection["suggested_category"],
            "suggestions": detection.get("suggestions", []),
            "detection_message": detection["message"],
            "quality": quality,
            "visual": visual,
        }
        return render_template("ai_analysis.html", result=result, categories=CATEGORIES)
    return render_template("ai_analysis.html", result=None, categories=CATEGORIES)


@farmer_bp.route("/products/new", methods=["GET", "POST"])
@role_required("farmer")
def add_product():
    if request.method == "POST":
        values, error = parse_product_form()
        upload = request.files.get("image")
        analysis_id = request.form.get("analysis_id", "").strip()
        analysis = None
        if analysis_id:
            if not analysis_id.isdigit():
                if not error:
                    error = "The selected image analysis is invalid. Analyze your image again."
            else:
                analysis = AIAnalysis.query.filter_by(
                    id=int(analysis_id), user_id=g.user.id, product_id=None
                ).first()
                if (analysis is None or not analysis.source_image) and not error:
                    error = "The selected image analysis has expired. Analyze your image again."
        if not error and (upload is None or not upload.filename) and analysis is None:
            error = "Choose a product image or analyze one first."
        if error:
            flash(error, "error")
            return render_template(
                "add_product.html", product=None, cost_batch=None,
                cost_categories=sorted(COST_CATEGORIES),
                analysis=analysis, categories=CATEGORIES,
                units=UNITS, qualities=QUALITIES,
            )
        screening_available = bool(analysis and analysis.analysis_image)
        if upload and upload.filename and analysis is None:
            try:
                analysis, _detection, _quality, _visual = create_analysis(upload)
                screening_available = bool(analysis.analysis_image)
            except ValueError as exc:
                flash(str(exc), "error")
                return render_template(
                    "add_product.html", product=None, cost_batch=None,
                    cost_categories=sorted(COST_CATEGORIES),
                    analysis=None, categories=CATEGORIES,
                    units=UNITS, qualities=QUALITIES,
                )
            except RuntimeError as exc:
                current_app.logger.error("Computer vision is unavailable: %s", exc)
                flash("The image could not be saved to the configured storage. Check its settings and try again.", "error")
                return redirect(url_for("farmer.add_product"))
            except OSError:
                current_app.logger.exception("Unable to process product image")
                flash("Image processing failed. Please try another image.", "error")
                return redirect(url_for("farmer.add_product"))
        cost_data = values.pop("cost_data")
        product = Product(
            farmer_id=g.user.id, image=analysis.source_image,
            cost_per_unit=cost_data["cost_per_unit"],
            cost_method=cost_data["method"],
            cost_notes=cost_data["notes"],
            original_quantity=Decimal(str(values["quantity"])),
            **values,
        )
        db.session.add(product)
        db.session.flush()
        save_cost_batch(product, g.user.id, values["quantity"], cost_data)
        analysis.product_id = product.id
        db.session.commit()
        schedule_product_cutout(
            current_app._get_current_object(), product.id, product.image
        )
        if analysis.detected_class:
            flash(
                f"Listing published. Image detection suggestion: {analysis.detected_class} "
                f"({analysis.confidence:.0%}); please review your product details.",
                "success",
            )
        else:
            flash("Listing published. Product name and grade were set by you.", "success")
        if not screening_available:
            flash("OpenCV screening is unavailable. The original image was saved without visual analysis.", "info")
        return redirect(url_for("farmer.dashboard"))
    analysis = None
    analysis_id = request.args.get("analysis_id", "").strip()
    if analysis_id:
        if not analysis_id.isdigit():
            flash("The selected image analysis is invalid.", "error")
            return redirect(url_for("farmer.add_product"))
        analysis = AIAnalysis.query.filter_by(
            id=int(analysis_id), user_id=g.user.id, product_id=None
        ).first()
        if analysis is None:
            flash("The selected image analysis has expired. Analyze your image again.", "error")
            return redirect(url_for("farmer.ai_analysis"))
    return render_template(
        "add_product.html", product=None, cost_batch=None,
        cost_categories=sorted(COST_CATEGORIES), analysis=analysis,
        categories=CATEGORIES, units=UNITS, qualities=QUALITIES,
        suggested_category=(
            PRODUCT_CATEGORIES.get(analysis.detected_class.casefold())
            if analysis and analysis.detected_class else None
        ),
    )


@farmer_bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@role_required("farmer")
def edit_product(product_id):
    product = Product.query.filter_by(id=product_id, farmer_id=g.user.id).first_or_404()
    if request.method == "POST":
        values, error = parse_product_form(product)
        upload = request.files.get("image")
        if not error and values["quantity"] > product.quantity:
            error = "Use the Restock section to add stock and record its batch costs."
        if error:
            flash(error, "error")
        else:
            cost_data = values.pop("cost_data")
            previous_cutout = product.cutout_image
            replacement_image = None
            product.product_name = values["product_name"]
            product.category = values["category"]
            product.unit = values["unit"]
            product.quality = values["quality"]
            product.location = values["location"]
            product.description = values["description"]
            product.quantity = values["quantity"]
            product.price = values["price"]
            product.status = values["status"]
            product.target_margin_percent = values["target_margin_percent"]
            product.reference_price = values["reference_price"]
            product.reference_source = values["reference_source"]
            product.reference_date = values["reference_date"]
            if upload and upload.filename:
                try:
                    analysis, _detection, _quality, _visual = create_analysis(upload)
                    analysis.product_id = product.id
                    product.image = analysis.source_image
                    product.cutout_image = None
                    replacement_image = product.image
                except ValueError as exc:
                    db.session.rollback()
                    flash(str(exc), "error")
                    return render_template(
                        "add_product.html", product=product, cost_batch=_latest_cost_batch(product),
                        cost_categories=sorted(COST_CATEGORIES), analysis=None, categories=CATEGORIES,
                        units=UNITS, qualities=QUALITIES,
                    )
                except RuntimeError as exc:
                    db.session.rollback()
                    current_app.logger.error("Image storage or remote analysis is unavailable: %s", exc)
                    flash("The image could not be saved or analyzed. Check storage and AI service settings, then try again.", "error")
                    return redirect(url_for("farmer.edit_product", product_id=product.id))
                except OSError:
                    db.session.rollback()
                    current_app.logger.exception("Unable to process replacement product image")
                    flash("Image processing failed. Please try another image.", "error")
                    return redirect(url_for("farmer.edit_product", product_id=product.id))
            batch = _latest_cost_batch(product)
            if batch:
                save_cost_batch(
                    product, g.user.id, batch.quantity, cost_data, existing_batch=batch
                )
            else:
                batch_quantity = decimal_value(
                    product.original_quantity or product.quantity
                )
                if batch_quantity > 0:
                    save_cost_batch(product, g.user.id, batch_quantity, cost_data)
                else:
                    product.cost_per_unit = cost_data["cost_per_unit"]
                    product.cost_method = cost_data["method"]
                    product.cost_notes = cost_data["notes"]
            product.updated_at = utcnow()
            db.session.commit()
            if replacement_image:
                remove_product_cutout(current_app._get_current_object(), previous_cutout)
                schedule_product_cutout(
                    current_app._get_current_object(), product.id, replacement_image
                )
            flash("Product listing updated.", "success")
            return redirect(url_for("farmer.dashboard"))
    return render_template(
        "add_product.html", product=product, cost_batch=_latest_cost_batch(product),
        cost_categories=sorted(COST_CATEGORIES), analysis=None,
        categories=CATEGORIES, units=UNITS, qualities=QUALITIES,
    )


@farmer_bp.route("/products/<int:product_id>/restock", methods=["POST"])
@role_required("farmer")
def restock_product(product_id):
    product = Product.query.filter_by(id=product_id, farmer_id=g.user.id).first_or_404()
    if product.status == "removed":
        abort(404)
    try:
        quantity = Decimal(request.form.get("restock_quantity", ""))
    except (InvalidOperation, ValueError):
        quantity = Decimal("NaN")
    if not quantity.is_finite() or quantity <= 0 or quantity > Decimal("1000000000"):
        flash("Restock quantity must be greater than zero and within the supported limit.", "error")
        return redirect(url_for("farmer.edit_product", product_id=product.id))
    parsed, error = parse_cost_entries(request.form, quantity)
    if error:
        flash(error, "error")
        return redirect(url_for("farmer.edit_product", product_id=product.id))
    if not product.stock_additions and decimal_value(product.original_quantity) > 0:
        db.session.add(ProductStockAddition(
            product_id=product.id, farmer_id=g.user.id,
            quantity=product.original_quantity,
            cost_method=product.cost_method or "simple",
            cost_per_unit=product.cost_per_unit,
            cost_notes=product.cost_notes,
        ))
        db.session.flush()
    save_cost_batch(product, g.user.id, quantity, parsed)
    product.quantity = float(decimal_value(product.quantity) + quantity)
    product.status = "available"
    product.updated_at = utcnow()
    db.session.commit()
    flash("Restock recorded with a separate cost batch.", "success")
    return redirect(url_for("farmer.edit_product", product_id=product.id))


def _latest_cost_batch(product):
    return max(
        product.stock_additions,
        key=lambda row: row.created_at.replace(tzinfo=None) if row.created_at else datetime.min,
        default=None,
    )


@farmer_bp.route("/products/<int:product_id>/delete", methods=["POST"])
@role_required("farmer")
def delete_product(product_id):
    product = Product.query.filter_by(id=product_id, farmer_id=g.user.id).first_or_404()
    if product.requests:
        flash("This listing has a request history and cannot be deleted. Set its quantity to zero instead.", "error")
    else:
        cutout_image = product.cutout_image
        db.session.delete(product)
        db.session.commit()
        remove_product_cutout(current_app._get_current_object(), cutout_image)
        flash("Product listing deleted.", "success")
    return redirect(url_for("farmer.dashboard"))


@farmer_bp.route("/requests")
@role_required("farmer")
def requests():
    requests_list = PurchaseRequest.query.filter_by(farmer_id=g.user.id).order_by(
        PurchaseRequest.created_at.desc()
    ).all()
    return render_template("requests.html", requests=requests_list, role="farmer")


@farmer_bp.route("/profit-loss")
@role_required("farmer")
def profit_loss():
    period = request.args.get("period", "all")
    if period not in {"month", "3months", "6months", "all"}:
        period = "all"
    category = request.args.get("category", "").strip()
    report = build_farmer_profit_report(g.user.id, period, category)
    summary = None
    try:
        summary = cached_llm_summary(
            "farmer", g.user.id, f"{period}:{category or 'all'}",
            report["llm_aggregates"],
        )
    except RuntimeError as exc:
        current_app.logger.warning("Optional farmer insight failed: %s", exc)
        flash("The optional written insight could not be generated. Deterministic figures are still available.", "error")
    return render_template(
        "profit_loss.html", report=report, llm_summary=summary,
        llm_enabled=bool(llm_api_key()),
    )


@farmer_bp.route("/profit-loss.csv")
@role_required("farmer")
def profit_loss_csv():
    period = request.args.get("period", "all")
    if period not in {"month", "3months", "6months", "all"}:
        period = "all"
    category = request.args.get("category", "").strip()
    report = build_farmer_profit_report(g.user.id, period, category)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Product", "Units sold", "Agreed sales value (payment arranged offline)",
        "Cost of goods sold", "Realised profit or loss", "Margin percent", "Status",
    ])
    for row in report["rows"]:
        writer.writerow([
            _csv_safe(row["product"].product_name),
            str(row["units_sold"]),
            _csv_money(row["revenue"]),
            _csv_money(row["cost_of_goods"]),
            _csv_money(row["profit"]),
            _csv_money(row["margin"]),
            row["status"],
        ])
    return Response(
        output.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=farmer-profit-loss.csv"},
    )


@farmer_bp.route("/profit-loss/insights/regenerate", methods=["POST"])
@role_required("farmer")
def regenerate_profit_insights():
    period = request.form.get("period", "all")
    category = request.form.get("category", "").strip()
    if period not in {"month", "3months", "6months", "all"}:
        period = "all"
    report = build_farmer_profit_report(g.user.id, period, category)
    try:
        cached_llm_summary(
            "farmer", g.user.id, f"{period}:{category or 'all'}",
            report["llm_aggregates"], regenerate=True,
        )
        flash("AI insight regenerated from aggregated figures only.", "success")
    except RuntimeError as exc:
        current_app.logger.warning("Optional farmer insight regeneration failed: %s", exc)
        flash("The optional written insight could not be regenerated.", "error")
    return redirect(url_for("farmer.profit_loss", period=period, category=category))


def _csv_safe(value):
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def _csv_money(value):
    return "" if value is None else format(value, "f")


def accept_purchase_request(purchase, farmer_id, *, is_demo=False):
    """Atomically deduct stock and add the transaction for one pending request."""
    changed = db.session.execute(
        update(Product)
        .where(
            Product.id == purchase.product_id,
            Product.farmer_id == farmer_id,
            Product.quantity >= purchase.requested_quantity,
            Product.status == "available",
        )
        .values(
            quantity=Product.quantity - purchase.requested_quantity,
            updated_at=utcnow(),
        )
    )
    if changed.rowcount != 1:
        return False

    purchase.request_status = "accepted"
    product = db.session.get(Product, purchase.product_id)
    if product.quantity == 0:
        product.status = "sold_out"
    commission_setting = get_platform_setting()
    db.session.add(Transaction(
        request_id=purchase.id,
        buyer_id=purchase.buyer_id,
        farmer_id=purchase.farmer_id,
        quantity=purchase.requested_quantity,
        amount=purchase.total_price,
        transaction_status="awaiting_payment",
        created_at=purchase.created_at,
        commission_rate=commission_setting.commission_rate,
        product_cost_per_unit=product.cost_per_unit,
        is_demo=is_demo,
    ))
    return True


@farmer_bp.route("/requests/<int:request_id>/<action>", methods=["POST"])
@role_required("farmer")
def update_request(request_id, action):
    if action not in {"accept", "reject"}:
        abort(404)
    try:
        purchase = PurchaseRequest.query.filter_by(
            id=request_id, farmer_id=g.user.id
        ).with_for_update().first_or_404()
        if purchase.request_status != "pending":
            flash("This request has already been processed.", "error")
            return redirect(url_for("farmer.requests"))
        if action == "reject":
            purchase.request_status = "rejected"
            db.session.commit()
            flash("Purchase request rejected.", "success")
            return redirect(url_for("farmer.requests"))

        if not accept_purchase_request(purchase, g.user.id):
            db.session.rollback()
            purchase = PurchaseRequest.query.get_or_404(request_id)
            if purchase.farmer_id != g.user.id:
                return redirect(url_for("farmer.requests"))
            purchase.request_status = "rejected"
            db.session.commit()
            flash("Not enough stock remains; the request was rejected.", "error")
            return redirect(url_for("farmer.requests"))

        db.session.commit()
        flash("Request accepted and stock updated. Payment is not processed on this platform.", "success")
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Could not update purchase request %s", request_id)
        flash("The request could not be updated. Please try again.", "error")
    return redirect(url_for("farmer.requests"))
