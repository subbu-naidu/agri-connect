import math

from flask import Blueprint, abort, g, jsonify, render_template, request, url_for
from sqlalchemy import or_

from models import Product, PurchaseRequest, User


products_bp = Blueprint("products", __name__)

DEMO_HERO_SLIDES = (
    {"key": "demo-tomato", "product_name": "Tomato", "category": "Vegetables", "symbol": "produce-tomato"},
    {"key": "demo-mango", "product_name": "Mango", "category": "Fruits", "symbol": "produce-mango"},
    {"key": "demo-spinach", "product_name": "Spinach", "category": "Vegetables", "symbol": "produce-spinach"},
    {"key": "demo-brinjal", "product_name": "Brinjal", "category": "Vegetables", "symbol": "produce-brinjal"},
)
HERO_CATEGORY_SYMBOLS = {
    "fruits": "produce-mango",
    "vegetables": "produce-spinach",
    "grains": "produce-grain",
    "pulses": "produce-pulse",
    "spices": "produce-spice",
    "dairy": "produce-dairy",
    "oilseeds": "produce-carrot",
    "other": "produce-carrot",
}


def _hero_products_query():
    return Product.query.join(User, Product.farmer_id == User.id).filter(
        Product.status == "available",
        Product.quantity > 0,
        User.role == "farmer",
        User.is_active.is_(True),
        User.is_deleted.is_(False),
    ).order_by(Product.updated_at.desc(), Product.id.desc())


def _hero_product_payload(product):
    return {
        "id": product.id,
        "product_name": product.product_name,
        "category": product.category,
        "symbol": HERO_CATEGORY_SYMBOLS.get(product.category.casefold(), "produce-carrot"),
        "price": product.price,
        "unit": product.unit,
        "quantity": product.quantity,
        "location": product.location,
        "image_url": url_for("static", filename=product.image) if product.image else None,
        "cutout_url": (
            url_for("static", filename=product.cutout_image)
            if product.cutout_image else None
        ),
        "farmer_name": product.farmer.name,
        "is_demo": product.is_demo,
        "details_url": url_for("products.details", product_id=product.id),
        "updated_at": product.updated_at.isoformat() if product.updated_at else None,
    }


@products_bp.route("/")
def home():
    featured = _hero_products_query().limit(6).all()
    hero_products = [
        _hero_product_payload(product) for product in _hero_products_query().limit(8).all()
    ]
    return render_template(
        "index.html",
        featured=featured,
        hero_products=hero_products,
        demo_hero_slides=DEMO_HERO_SLIDES,
        farmer_count=User.query.filter_by(
            role="farmer", is_active=True, is_deleted=False
        ).count(),
        product_count=_hero_products_query().count(),
    )


@products_bp.route("/api/hero-products")
def api_hero_products():
    products = _hero_products_query().limit(8).all()
    response = jsonify(products=[_hero_product_payload(product) for product in products])
    response.headers["Cache-Control"] = "no-store"
    return response


@products_bp.route("/marketplace")
def marketplace():
    query = Product.query.filter_by(status="available").filter(Product.quantity > 0)
    term = request.args.get("q", "").strip()[:100]
    category = request.args.get("category", "").strip()[:60]
    location = request.args.get("location", "").strip()[:120]
    try:
        minimum = float(request.args["min_price"]) if request.args.get("min_price") else None
        maximum = float(request.args["max_price"]) if request.args.get("max_price") else None
        if (minimum is not None and (not math.isfinite(minimum) or minimum < 0)) or (
            maximum is not None and (not math.isfinite(maximum) or maximum < 0)
        ):
            raise ValueError("Invalid price range.")
        if minimum is not None and maximum is not None and minimum > maximum:
            minimum, maximum = maximum, minimum
    except ValueError:
        minimum = maximum = None

    if term:
        query = query.filter(or_(Product.product_name.ilike(f"%{term}%"),
                                 Product.description.ilike(f"%{term}%")))
    if category:
        query = query.filter(Product.category == category)
    if location:
        query = query.filter(Product.location.ilike(f"%{location}%"))
    if minimum is not None:
        query = query.filter(Product.price >= minimum)
    if maximum is not None:
        query = query.filter(Product.price <= maximum)

    page = max(request.args.get("page", 1, type=int), 1)
    pagination = query.order_by(Product.updated_at.desc(), Product.id.desc()).paginate(
        page=page, per_page=12, error_out=False
    )
    categories = [row[0] for row in Product.query.with_entities(Product.category).distinct().all()]
    return render_template(
        "marketplace.html", products=pagination.items, pagination=pagination,
        categories=sorted(categories), filters={
            "q": term, "category": category, "location": location,
            "min_price": request.args.get("min_price", ""),
            "max_price": request.args.get("max_price", ""),
        },
    )


@products_bp.route("/products/<int:product_id>")
def details(product_id):
    product = Product.query.get_or_404(product_id)
    is_owner = bool(g.user and g.user.id == product.farmer_id)
    is_past_buyer = bool(
        g.user and g.user.role == "buyer"
        and PurchaseRequest.query.filter_by(
            product_id=product.id, buyer_id=g.user.id
        ).first()
    )
    if product.status != "available" and not is_owner and not is_past_buyer:
        abort(404)
    return render_template("product_details.html", product=product)


@products_bp.route("/farmers/<int:user_id>")
def farmer_profile(user_id):
    farmer = User.query.filter_by(id=user_id, role="farmer").first_or_404()
    products = Product.query.filter_by(farmer_id=farmer.id, status="available").all()
    return render_template("profile_public.html", profile_user=farmer, products=products)


@products_bp.route("/buyers/<int:user_id>")
def buyer_profile(user_id):
    profile_user = User.query.filter_by(id=user_id, role="buyer").first_or_404()
    return render_template("profile_public.html", profile_user=profile_user, products=[])


@products_bp.route("/api/products")
def api_products():
    products = Product.query.filter_by(status="available").filter(
        Product.quantity > 0
    ).order_by(Product.created_at.desc()).limit(100).all()
    return jsonify(products=[{
        "id": product.id,
        "name": product.product_name,
        "category": product.category,
        "quantity": product.quantity,
        "unit": product.unit,
        "quality": product.quality,
        "price": product.price,
        "location": product.location,
        "image": product.image,
        "farmer": product.farmer.name,
        "url": url_for("products.details", product_id=product.id),
    } for product in products])
