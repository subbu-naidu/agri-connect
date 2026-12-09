from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import event

from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash


db = SQLAlchemy()


def utcnow():
    return datetime.now(timezone.utc)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    phone = db.Column(db.String(30), nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(10), nullable=False)
    location = db.Column(db.String(120), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True, server_default="true")
    is_deleted = db.Column(db.Boolean, nullable=False, default=False, server_default="false")
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default="false")
    farm_size = db.Column(db.String(50))
    main_crops = db.Column(db.String(250))
    buyer_type = db.Column(db.String(30))
    business_name = db.Column(db.String(120))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    products = db.relationship("Product", back_populates="farmer", lazy=True)
    buyer_requests = db.relationship(
        "PurchaseRequest", foreign_keys="PurchaseRequest.buyer_id", back_populates="buyer"
    )
    ai_analyses = db.relationship("AIAnalysis", back_populates="user", lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    farmer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    product_name = db.Column(db.String(100), nullable=False, index=True)
    category = db.Column(db.String(60), nullable=False, index=True)
    image = db.Column(db.String(255))
    quantity = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(20), nullable=False)
    quality = db.Column(db.String(30), nullable=False)
    price = db.Column(db.Float, nullable=False)
    location = db.Column(db.String(120), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="available", index=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default="false")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    cutout_image = db.Column(db.String(255))
    cost_per_unit = db.Column(db.Numeric(14, 4))
    cost_notes = db.Column(db.Text)
    cost_method = db.Column(db.String(20), nullable=False, default="simple")
    original_quantity = db.Column(db.Numeric(14, 2), nullable=False, default=0)
    target_margin_percent = db.Column(db.Numeric(5, 2))
    reference_price = db.Column(db.Numeric(14, 2))
    reference_source = db.Column(db.String(160))
    reference_date = db.Column(db.Date)

    farmer = db.relationship("User", back_populates="products")
    requests = db.relationship("PurchaseRequest", back_populates="product", lazy=True)
    stock_additions = db.relationship(
        "ProductStockAddition", back_populates="product", cascade="all, delete-orphan",
        order_by="ProductStockAddition.created_at",
    )
    itemized_costs = db.relationship(
        "ProductCosts", back_populates="product", cascade="all, delete-orphan"
    )
    ai_analyses = db.relationship(
        "AIAnalysis", back_populates="product", cascade="all, delete-orphan"
    )


@event.listens_for(Product, "before_insert")
def _set_initial_product_quantity(_mapper, _connection, product):
    if (
        product.quantity is not None
        and Decimal(str(product.quantity)) > 0
        and (product.original_quantity is None or Decimal(str(product.original_quantity)) == 0)
    ):
        product.original_quantity = Decimal(str(product.quantity))


class PurchaseRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False, index=True)
    buyer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    farmer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    requested_quantity = db.Column(db.Float, nullable=False)
    total_price = db.Column(db.Float, nullable=False)
    request_status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default="false")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    farmer_seen_at = db.Column(db.DateTime(timezone=True))
    buyer_seen_at = db.Column(db.DateTime(timezone=True))

    product = db.relationship("Product", back_populates="requests")
    buyer = db.relationship("User", foreign_keys=[buyer_id], back_populates="buyer_requests")
    farmer = db.relationship("User", foreign_keys=[farmer_id])
    transaction = db.relationship("Transaction", back_populates="request", uselist=False)


class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(
        db.Integer, db.ForeignKey("purchase_request.id"), nullable=False, unique=True
    )
    buyer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    farmer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    amount = db.Column(db.Float, nullable=False)
    transaction_status = db.Column(db.String(30), nullable=False, default="awaiting_payment")
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default="false")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    commission_rate = db.Column(db.Numeric(5, 2))
    product_cost_per_unit = db.Column(db.Numeric(14, 4))

    request = db.relationship("PurchaseRequest", back_populates="transaction")
    buyer = db.relationship("User", foreign_keys=[buyer_id])
    farmer = db.relationship("User", foreign_keys=[farmer_id])


class ProductStockAddition(db.Model):
    __tablename__ = "product_stock_addition"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False, index=True)
    farmer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    quantity = db.Column(db.Numeric(14, 2), nullable=False)
    cost_method = db.Column(db.String(20), nullable=False)
    cost_per_unit = db.Column(db.Numeric(14, 4))
    cost_notes = db.Column(db.Text)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default="false")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    product = db.relationship("Product", back_populates="stock_additions")
    itemized_costs = db.relationship(
        "ProductCosts", back_populates="stock_addition", cascade="all, delete-orphan"
    )


class ProductCosts(db.Model):
    __tablename__ = "product_costs"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False, index=True)
    farmer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    stock_addition_id = db.Column(
        db.Integer, db.ForeignKey("product_stock_addition.id"), nullable=True, index=True
    )
    category = db.Column(db.String(20), nullable=False)
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    note = db.Column(db.Text)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default="false")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    product = db.relationship("Product", back_populates="itemized_costs")
    stock_addition = db.relationship("ProductStockAddition", back_populates="itemized_costs")


class PlatformSetting(db.Model):
    __tablename__ = "platform_setting"

    id = db.Column(db.Integer, primary_key=True)
    commission_rate = db.Column(db.Numeric(5, 2), nullable=False, default=2)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class PlatformCost(db.Model):
    __tablename__ = "platform_cost"

    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, index=True)
    category = db.Column(db.String(30), nullable=False)
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    note = db.Column(db.String(500))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)


class AIInsightCache(db.Model):
    __tablename__ = "ai_insight_cache"

    id = db.Column(db.Integer, primary_key=True)
    scope = db.Column(db.String(20), nullable=False, index=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True)
    cache_key = db.Column(db.String(80), nullable=False, index=True)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)


class AIAnalysis(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    detected_class = db.Column(db.String(100))
    confidence = db.Column(db.Float)
    quality_prediction = db.Column(db.String(50))
    quality_confidence = db.Column(db.Float)
    quality_mode = db.Column(db.String(20))
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default="false")
    analysis_image = db.Column(db.String(255))
    source_image = db.Column(db.String(255))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    product = db.relationship("Product", back_populates="ai_analyses")
    user = db.relationship("User", back_populates="ai_analyses")
