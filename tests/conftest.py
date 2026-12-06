import pytest

from app import create_app
from models import Product, User, db


@pytest.fixture
def app(tmp_path):
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SECRET_KEY": "test-key-not-for-production",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.db'}",
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "PROCESSED_FOLDER": str(tmp_path / "processed"),
        "MAX_CONTENT_LENGTH": 5 * 1024 * 1024,
    })
    with app.app_context():
        db.drop_all()
        db.create_all()
        farmer = User(
            name="Test Farmer", email="farmer@example.test", phone="111",
            role="farmer", location="Nashik",
        )
        farmer.set_password("FarmerPass!23")
        buyer = User(
            name="Test Buyer", email="buyer@example.test", phone="222",
            role="buyer", location="Pune",
        )
        buyer.set_password("BuyerPass!23")
        db.session.add_all([farmer, buyer])
        db.session.flush()
        product = Product(
            farmer_id=farmer.id, product_name="Tomato", category="Vegetables",
            quantity=10, unit="kg", quality="Grade A", price=25,
            location="Nashik", description="Test produce", status="available",
        )
        db.session.add(product)
        db.session.commit()
        app.config["TEST_IDS"] = {
            "farmer": farmer.id, "buyer": buyer.id, "product": product.id,
        }
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def ids(app):
    return app.config["TEST_IDS"]


def login(client, email, password):
    role = "buyer" if email.startswith("buyer@") else "farmer"
    return client.post(f"/{role}/login", data={"email": email, "password": password})
