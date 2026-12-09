import logging
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import click
from sqlalchemy import inspect, text
from flask import Flask, flash, g, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy.exc import IntegrityError

from config import Config, DEMO_CONTACT
from services.image_storage import image_url, storage_bp
from models import (
    AIAnalysis, PlatformSetting, Product, ProductCosts, ProductStockAddition,
    PurchaseRequest, Transaction, User, db,
)
from routes.ai import ai_bp
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.buyer import buyer_bp
from routes.common import current_user
from routes.farmer import accept_purchase_request, farmer_bp
from routes.notifications import notifications_bp
from routes.products import products_bp


csrf = CSRFProtect()

DEMO_FARMERS = (
    ("Ramesh Kumar", "ramesh.kumar@demo.agriconnect", "90000 00001", "Guntur, Andhra Pradesh", "3 acres", "Tomato, brinjal"),
    ("Lakshmi Devi", "lakshmi.devi@demo.agriconnect", "90000 00002", "Vijayawada, Andhra Pradesh", "2 acres", "Tomato, cabbage, banana"),
    ("Suresh Reddy", "suresh.reddy@demo.agriconnect", "90000 00003", "Ongole, Andhra Pradesh", "4 acres", "Onion, mango, coconut"),
    ("Anitha Rao", "anitha.rao@demo.agriconnect", "90000 00004", "Nellore, Andhra Pradesh", "2.5 acres", "Onion, cucumber, papaya"),
    ("Venkat Naidu", "venkat.naidu@demo.agriconnect", "90000 00005", "Kurnool, Andhra Pradesh", "5 acres", "Potato, spinach, groundnut"),
)
DEMO_BUYERS = (
    ("Anil Traders", "anil.traders@demo.agriconnect", "90000 00006", "Hyderabad, Telangana", "wholesaler"),
    ("Fresh Basket Retail", "fresh.basket@demo.agriconnect", "90000 00007", "Visakhapatnam, Andhra Pradesh", "retailer"),
    ("Sri Sai Hotel", "sri.sai.hotel@demo.agriconnect", "90000 00008", "Tirupati, Andhra Pradesh", "restaurant"),
    ("Green Mart", "green.mart@demo.agriconnect", "90000 00009", "Chennai, Tamil Nadu", "retailer"),
)
DEMO_ADMIN = ("Demo Administrator", "admin@demo.com", "90000 00010", "Demo environment")
DEMO_PASSWORD = "Demo@1234"

# Illustrative local sample listings, not market-rate recommendations.
DEMO_PRODUCTS = (
    ("Tomato", "Vegetables", 500, "kg", "Grade A", 28, 0, "Ramesh's field-grown tomatoes are sorted and packed for local buyers.", 12),
    ("Tomato", "Vegetables", 800, "kg", "Grade B", 24, 1, "Lakshmi's ripe tomatoes are packed in ventilated crates for nearby shops.", 11),
    ("Brinjal", "Vegetables", 300, "kg", "Grade A", 32, 0, "These firm purple brinjals are harvested fresh from a small Guntur plot.", 14),
    ("Okra", "Vegetables", 150, "kg", "Grade A", 45, 2, "Tender okra pods from Ongole are sorted and ready for a quick collection.", 17),
    ("Green Chilli", "Vegetables", 120, "kg", "Grade A", 60, 3, "Fresh green chillies from Nellore are packed in small market-ready lots.", 35),
    ("Onion", "Vegetables", 2, "ton", "Grade B", 22, 2, "Well-cured onions from Suresh's Ongole farm are stored in ventilated sacks.", 13),
    ("Onion", "Vegetables", 1, "ton", "Grade A", 22, 3, "Anitha's sorted onions are dry, clean, and ready for wholesale pickup.", 14),
    ("Potato", "Vegetables", 1.5, "ton", "Grade A", 26, 4, "Kurnool potatoes are firm, graded, and packed for bulk kitchen orders.", 16),
    ("Carrot", "Vegetables", 250, "kg", "Grade A", 35, 0, "These clean carrots are harvested in Guntur and packed for local delivery.", 20),
    ("Cabbage", "Vegetables", 400, "kg", "Grade B", 18, 1, "Lakshmi's compact cabbages are packed carefully for neighborhood retailers.", 10),
    ("Cauliflower", "Vegetables", 200, "kg", "Grade A", 30, 2, "Fresh cauliflower heads from Ongole are trimmed and packed in reusable crates.", 18),
    ("Cucumber", "Vegetables", 180, "kg", "Grade A", 25, 3, "Nellore cucumbers are crisp, clean, and available in convenient wholesale quantities.", 15),
    ("Spinach", "Vegetables", 80, "kg", "Grade A", 20, 4, "Venkat's spinach leaves are bundled after an early-morning Kurnool harvest.", 12),
    ("Pumpkin", "Vegetables", 350, "kg", "Grade B", 15, 0, "Mature pumpkins from Ramesh's farm are sorted by size for bulk buyers.", 9),
    ("Banana", "Fruits", 300, "dozen", "Grade B", 40, 1, "Lakshmi's bananas are picked mature and packed by the dozen for retailers.", 23),
    ("Mango (Banganapalli)", "Fruits", 600, "kg", "Grade A", 70, 2, "Banganapalli mangoes from Suresh's orchard are hand sorted for careful transport.", 45),
    ("Papaya", "Fruits", 220, "kg", "Grade A", 28, 3, "Nellore papayas are selected at a firm stage and packed in protective crates.", 16),
    ("Pomegranate", "Fruits", 140, "kg", "Grade A", 110, 4, "Venkat's pomegranates are graded for size and packed in sturdy cartons.", 125),
    ("Watermelon", "Fruits", 1, "ton", "Grade B", 14, 0, "These field-ripe watermelons are offered by the tonne for local collection.", 8),
    ("Sweet Lime", "Fruits", 260, "kg", "Grade A", 48, 1, "Fresh sweet limes from Lakshmi's orchard are sorted and ready for retail.", None),
    ("Coconut", "Other", 500, "pieces", "Grade A", 24, 2, "Suresh's mature coconuts are counted individually and packed for bulk orders.", 14),
    ("Rice (Sona Masuri)", "Grains", 40, "bag", "Grade A", 1450, 3, "Clean Sona Masuri rice is packed in sealed bags from Anitha's local supply.", 1020),
    ("Red Chilli (dried)", "Spices", 20, "quintal", "Grade A", 15000, 4, "Sun-dried red chillies are sorted and stored in dry sacks before dispatch.", 17000),
    ("Turmeric (dried)", "Spices", 12, "quintal", "Grade A", 9500, 0, "Dried turmeric fingers from Guntur are cleaned and packed in moisture-safe bags.", 6800),
    ("Groundnut", "Oilseeds", 30, "quintal", "Grade B", 6200, 1, "Lakshmi's groundnuts are cleaned and bagged for local processors and retailers.", 4400),
    ("Toor Dal", "Pulses", 25, "quintal", "Grade A", 7800, 3, "Sorted toor dal is packed in dry sacks for wholesale kitchen supply.", 5500),
)

DEMO_REQUESTS = (
    (12, 0, 80, "accepted"),
    (0, 1, 75, "accepted"),
    (1, 2, 100, "accepted"),
    (2, 3, 40, "accepted"),
    (3, 0, 140, "accepted"),
    (20, 1, 500, "accepted"),
    (14, 2, 35, "accepted"),
    (21, 3, 8, "accepted"),
    (4, 0, 10, "pending"),
    (5, 1, 0.3, "pending"),
    (7, 2, 0.4, "pending"),
    (8, 3, 25, "pending"),
    (15, 0, 50, "pending"),
    (25, 1, 2, "pending"),
    (6, 2, 0.2, "rejected"),
    (9, 3, 50, "rejected"),
    (11, 0, 15, "rejected"),
    (16, 1, 20, "rejected"),
    (18, 2, 0.2, "rejected"),
    (24, 3, 2, "rejected"),
)


def create_app(test_config=None):
    app = Flask(__name__, static_folder=Config.STATIC_FOLDER)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    if app.config.get("IS_VERCEL") and not app.config.get("SECRET_KEY"):
        raise RuntimeError("Set SECRET_KEY in the Vercel project environment variables.")
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = secrets.token_hex(32)
        app.logger.warning(
            "AGRICONNECT_SECRET_KEY is not set; sessions will expire when the app restarts."
        )

    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    Path(app.config["PROCESSED_FOLDER"]).mkdir(parents=True, exist_ok=True)
    database_uri = app.config["SQLALCHEMY_DATABASE_URI"]
    if database_uri.startswith("sqlite:///") and database_uri != "sqlite:///:memory:":
        Path(database_uri.replace("sqlite:///", "", 1)).parent.mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)
    app.register_blueprint(auth_bp)
    app.register_blueprint(products_bp)
    app.register_blueprint(farmer_bp)
    app.register_blueprint(buyer_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(storage_bp)

    @app.before_request
    def load_user():
        g.user = current_user()

    @app.context_processor
    def inject_template_globals():
        user = g.get("user")
        endpoint = request.endpoint or ""
        page_descriptions = {
            "products.home": "Connect local farmers and buyers, discover produce listings, and see sample marketplace activity on AgriConnect.",
            "products.marketplace": "Browse available produce by name, category, location, and listed price on AgriConnect.",
            "products.details": "Review produce availability, farmer details, grade, and request terms on AgriConnect.",
            "auth.farmer_login": "Sign in to manage farm listings, buyer requests, and farmer reports on AgriConnect.",
            "auth.buyer_login": "Sign in to browse produce and manage purchase requests on AgriConnect.",
            "auth.farmer_signup": "Create a farmer account to publish produce listings and respond to buyer requests.",
            "auth.buyer_signup": "Create a buyer account to find local produce and send purchase requests.",
            "admin.login": "Authorized administrator sign-in for the AgriConnect operations console.",
        }
        notifications = 0
        if user:
            if user.role == "farmer":
                notifications = PurchaseRequest.query.filter(
                    PurchaseRequest.farmer_id == user.id,
                    PurchaseRequest.request_status == "pending",
                    PurchaseRequest.farmer_seen_at.is_(None),
                ).count()
            elif user.role == "buyer":
                notifications = PurchaseRequest.query.filter(
                    PurchaseRequest.buyer_id == user.id,
                    PurchaseRequest.request_status.in_(("accepted", "rejected")),
                    PurchaseRequest.buyer_seen_at.is_(None),
                ).count()
        return {
            "current_user": user,
            "now_year": datetime.now().year,
            "pending_notifications": notifications,
            "demo_data": bool(
                user and user.role == "admin" and User.query.filter_by(is_demo=True).first()
            ),
            "demo_contact": DEMO_CONTACT,
            "image_url": image_url,
            "deployment_notice": _deployment_notice(app.config),
            "ai_enabled": app.config.get("AI_ENABLED", False),
            "page_description": page_descriptions.get(
                endpoint,
                "AgriConnect connects farmers and buyers through produce listings and direct purchase requests.",
            ),
        }

    @app.errorhandler(CSRFError)
    def csrf_error(_error):
        flash("Your form session expired. Please try again.", "error")
        return redirect(url_for("products.home"))

    @app.errorhandler(413)
    def upload_too_large(_error):
        return render_template("error.html", code=413, message="Image uploads are limited to 5 MB."), 413

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template(
            "error.html", code=403, message="You do not have permission to view this page."
        ), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template(
            "error.html", code=404, message="We could not find the page you requested."
        ), 404

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        return render_template(
            "error.html", code=500,
            message="Something went wrong while loading this page. Please try again.",
        ), 500

    @app.cli.command("seed-demo")
    @click.option("--reset", "reset_demo", is_flag=True, help="Rebuild only explicitly marked sample rows.")
    def seed_demo(reset_demo):
        """Create clearly marked sample accounts, listings, and activity."""
        db.create_all()
        accounts = []
        for index, (name, email, phone, location, farm_size, crops) in enumerate(DEMO_FARMERS):
            accounts.append({
                "name": name, "email": email, "phone": phone, "location": location,
                "role": "farmer", "farm_size": farm_size, "main_crops": crops,
                "buyer_type": None, "business_name": None, "days": 82 - index * 6,
                "password": DEMO_PASSWORD,
            })
        for index, (name, email, phone, location, buyer_type) in enumerate(DEMO_BUYERS):
            accounts.append({
                "name": name, "email": email, "phone": phone, "location": location,
                "role": "buyer", "farm_size": None, "main_crops": None,
                "buyer_type": buyer_type, "business_name": name, "days": 70 - index * 7,
                "password": DEMO_PASSWORD,
            })
        accounts.append({
            "name": DEMO_ADMIN[0], "email": DEMO_ADMIN[1], "phone": DEMO_ADMIN[2],
            "location": DEMO_ADMIN[3], "role": "admin", "farm_size": None,
            "main_crops": None, "buyer_type": None, "business_name": None,
            "days": 88, "password": "Admin@1234",
        })

        admin_existing = User.query.filter_by(email=DEMO_ADMIN[1]).first()
        if admin_existing and not admin_existing.is_demo and admin_existing.name != DEMO_ADMIN[0]:
            raise click.ClickException(
                "admin@demo.com already belongs to a non-sample account; "
                "the sample administrator was not changed."
            )
        if reset_demo:
            demo_product_ids = [
                row[0] for row in db.session.query(Product.id).filter_by(is_demo=True).all()
            ]
            if demo_product_ids:
                has_real_requests = PurchaseRequest.query.filter(
                    PurchaseRequest.product_id.in_(demo_product_ids),
                    PurchaseRequest.is_demo.is_(False),
                ).first()
                has_real_analyses = AIAnalysis.query.filter(
                    AIAnalysis.product_id.in_(demo_product_ids),
                    AIAnalysis.is_demo.is_(False),
                ).first()
                has_real_costs = ProductCosts.query.filter(
                    ProductCosts.product_id.in_(demo_product_ids),
                    ProductCosts.is_demo.is_(False),
                ).first()
                has_real_batches = ProductStockAddition.query.filter(
                    ProductStockAddition.product_id.in_(demo_product_ids),
                    ProductStockAddition.is_demo.is_(False),
                ).first()
                if any((has_real_requests, has_real_analyses, has_real_costs, has_real_batches)):
                    raise click.ClickException(
                        "Sample listings have non-sample activity attached. "
                        "No rows were deleted; remove or resolve that activity before resetting."
                    )
            AIAnalysis.query.filter_by(is_demo=True).delete(synchronize_session=False)
            db.session.query(ProductCosts).filter_by(is_demo=True).delete(synchronize_session=False)
            db.session.query(ProductStockAddition).filter_by(is_demo=True).delete(synchronize_session=False)
            db.session.query(Transaction).filter_by(is_demo=True).delete(synchronize_session=False)
            db.session.query(PurchaseRequest).filter_by(is_demo=True).delete(synchronize_session=False)
            db.session.query(Product).filter_by(is_demo=True).delete(synchronize_session=False)

        farmer_users = []
        buyer_users = []
        now = datetime.now(timezone.utc)
        try:
            for details in accounts:
                email = details["email"]
                user = User.query.filter_by(email=email).first()
                if user and not user.is_demo:
                    if email != DEMO_ADMIN[1] or user.name != DEMO_ADMIN[0]:
                        raise click.ClickException(
                            f"{email} already exists and is not marked as sample data."
                        )
                    user.is_demo = True
                if user is None:
                    user = User(
                        name=details["name"], email=email, phone=details["phone"],
                        role=details["role"], location=details["location"], is_demo=True,
                    )
                    db.session.add(user)
                user.name = details["name"]
                user.phone = details["phone"]
                user.role = details["role"]
                user.location = details["location"]
                user.farm_size = details["farm_size"]
                user.main_crops = details["main_crops"]
                user.buyer_type = details["buyer_type"]
                user.business_name = details["business_name"]
                user.is_demo = True
                user.is_active = True
                user.is_deleted = False
                user.created_at = now - timedelta(days=details["days"])
                user.set_password(details["password"])
                if details["role"] == "farmer":
                    farmer_users.append(user)
                elif details["role"] == "buyer":
                    buyer_users.append(user)
            db.session.flush()

            existing_products = Product.query.filter_by(is_demo=True).count()
            existing_requests = PurchaseRequest.query.filter_by(is_demo=True).count()
            if existing_products or existing_requests:
                if existing_products != len(DEMO_PRODUCTS) or existing_requests != len(DEMO_REQUESTS):
                    raise click.ClickException(
                        "Sample rows are incomplete. Run seed-demo --reset to rebuild them safely."
                    )
                db.session.commit()
                click.echo("Sample data already exists; no duplicate listings or activity added.")
                return

            products = []
            for index, (
                name, category, quantity, unit, quality, price, farmer_index,
                description, cost,
            ) in enumerate(DEMO_PRODUCTS):
                farmer = farmer_users[farmer_index]
                created_at = now - timedelta(days=(index * 3 + 2) % 89)
                product = Product(
                    farmer_id=farmer.id, product_name=name, category=category,
                    quantity=quantity, unit=unit, quality=quality, price=price,
                    location=farmer.location, description=description,
                    status="available", created_at=created_at, updated_at=created_at,
                    cost_per_unit=cost, cost_method="simple",
                    original_quantity=quantity, is_demo=True,
                )
                db.session.add(product)
                db.session.flush()
                products.append(product)
                if cost is not None:
                    db.session.add(ProductStockAddition(
                        product_id=product.id, farmer_id=farmer.id,
                        quantity=quantity, cost_method="simple",
                        cost_per_unit=cost, created_at=created_at, is_demo=True,
                    ))

            for index, (product_index, buyer_index, quantity, status) in enumerate(DEMO_REQUESTS):
                product = products[product_index]
                buyer = buyer_users[buyer_index]
                created_at = now - timedelta(days=88 - index * 4)
                purchase = PurchaseRequest(
                    product_id=product.id, buyer_id=buyer.id, farmer_id=product.farmer_id,
                    requested_quantity=quantity,
                    total_price=round(product.price * quantity, 2),
                    request_status="pending", created_at=created_at, is_demo=True,
                )
                db.session.add(purchase)
                db.session.flush()
                if status == "accepted":
                    if not accept_purchase_request(
                        purchase, product.farmer_id, is_demo=True
                    ):
                        raise click.ClickException(
                            f"Sample request {index + 1} could not be accepted due to stock."
                        )
                else:
                    purchase.request_status = status

            for index, farmer in enumerate(farmer_users[:3]):
                db.session.add(AIAnalysis(
                    user_id=farmer.id,
                    detected_class=("Tomato", "Mango", "Onion")[index],
                    confidence=(0.82, 0.76, 0.71)[index],
                    quality_mode="demo",
                    created_at=now - timedelta(days=18 + index * 19),
                    is_demo=True,
                ))
            db.session.commit()
        except click.ClickException:
            db.session.rollback()
            raise
        except IntegrityError:
            db.session.rollback()
            raise click.ClickException(
                "Could not create sample data because an email is already in use."
            )
        click.echo("Sample data ready. All listed prices are illustrative, not market rates.")
        click.echo("Farmers and buyers: Demo@1234")
        click.echo("Admin (sample only): admin@demo.com / Admin@1234")

    @app.cli.command("create-admin")
    def create_admin():
        """Create an administrator account interactively."""
        name = click.prompt("Administrator name").strip()
        email = click.prompt("Administrator email").strip().lower()
        if len(name) < 2 or len(name) > 100 or "@" not in email or len(email) > 254:
            raise click.ClickException("Enter a valid name and email address.")
        if User.query.filter_by(email=email).first():
            raise click.ClickException("An account with that email already exists.")
        password = click.prompt(
            "Administrator password", hide_input=True, confirmation_prompt=True
        )
        if len(password) < 8:
            raise click.ClickException("Password must contain at least 8 characters.")
        admin = User(
            name=name, email=email, phone="0000000000",
            role="admin", location="Administrator",
        )
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        click.echo(f"Administrator account created for {email}.")

    with app.app_context():
        if app.config["SQLALCHEMY_DATABASE_URI"].startswith("postgresql"):
            with db.engine.begin() as connection:
                connection.execute(text("SELECT pg_advisory_xact_lock(756294018721)"))
                db.metadata.create_all(bind=connection)
        else:
            db.create_all()
        if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite:"):
            _migrate_sqlite_additive_columns()
        if PlatformSetting.query.first() is None:
            db.session.add(PlatformSetting(commission_rate=2))
            db.session.commit()

    return app


def _deployment_notice(config):
    notices = []
    if config.get("DATABASE_TEMPORARY"):
        notices.append("Demo data resets between serverless instances; configure DATABASE_URL for persistent storage.")
    if config.get("TEMP_FILE_STORAGE"):
        notices.append("Uploaded images are temporary on this server.")
    return " ".join(notices)


def _migrate_sqlite_additive_columns():
    """Add nullable fields introduced after the initial local demo database."""
    additions = {
        "user": {
            "is_active": "BOOLEAN NOT NULL DEFAULT 1",
            "is_deleted": "BOOLEAN NOT NULL DEFAULT 0",
            "is_demo": "BOOLEAN NOT NULL DEFAULT 0",
            "farm_size": "VARCHAR(50)",
            "main_crops": "VARCHAR(250)",
            "buyer_type": "VARCHAR(30)",
            "business_name": "VARCHAR(120)",
        },
        "purchase_request": {
            "farmer_seen_at": "DATETIME",
            "buyer_seen_at": "DATETIME",
            "is_demo": "BOOLEAN NOT NULL DEFAULT 0",
        },
        "ai_analysis": {
            "user_id": "INTEGER REFERENCES user(id)",
            "source_image": "VARCHAR(255)",
            "quality_mode": "VARCHAR(20)",
            "is_demo": "BOOLEAN NOT NULL DEFAULT 0",
        },
        "product": {
            "updated_at": "DATETIME",
            "cutout_image": "VARCHAR(255)",
            "cost_per_unit": "NUMERIC(14, 4)",
            "cost_notes": "TEXT",
            "cost_method": "VARCHAR(20) NOT NULL DEFAULT 'simple'",
            "original_quantity": "NUMERIC(14, 2)",
            "target_margin_percent": "NUMERIC(5, 2)",
            "reference_price": "NUMERIC(14, 2)",
            "reference_source": "VARCHAR(160)",
            "reference_date": "DATE",
            "is_demo": "BOOLEAN NOT NULL DEFAULT 0",
        },
        "transaction": {
            "commission_rate": "NUMERIC(5, 2)",
            "product_cost_per_unit": "NUMERIC(14, 4)",
            "is_demo": "BOOLEAN NOT NULL DEFAULT 0",
        },
        "product_stock_addition": {
            "is_demo": "BOOLEAN NOT NULL DEFAULT 0",
        },
        "product_costs": {
            "is_demo": "BOOLEAN NOT NULL DEFAULT 0",
        },
    }
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    with db.engine.begin() as connection:
        for table_name, columns in additions.items():
            if table_name not in tables:
                continue
            existing = {column["name"] for column in inspector.get_columns(table_name)}
            for name, column_type in columns.items():
                if name not in existing:
                    connection.execute(text(
                        f'ALTER TABLE "{table_name}" ADD COLUMN "{name}" {column_type}'
                    ))
                    existing.add(name)
            if table_name == "product" and "updated_at" in existing:
                connection.execute(text(
                    "UPDATE product SET updated_at = COALESCE(updated_at, created_at, CURRENT_TIMESTAMP)"
                ))
            if table_name == "product" and "original_quantity" in existing:
                connection.execute(text(
                    "UPDATE product SET original_quantity = COALESCE(original_quantity, quantity, 0)"
                ))


app = create_app()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    app.run(debug=False)
