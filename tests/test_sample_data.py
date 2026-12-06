import pytest

from models import (
    AIAnalysis, Product, PurchaseRequest, ProductCosts, ProductStockAddition,
    Transaction, User, db,
)


def test_seed_demo_is_idempotent_and_reset_only_rebuilds_sample_rows(app, client, ids):
    runner = app.test_cli_runner()
    first = runner.invoke(args=["seed-demo"])
    assert first.exit_code == 0, first.output
    second = runner.invoke(args=["seed-demo"])
    assert second.exit_code == 0, second.output

    with app.app_context():
        assert User.query.filter_by(is_demo=True).count() == 10
        assert Product.query.filter_by(is_demo=True).count() == 26
        assert PurchaseRequest.query.filter_by(is_demo=True).count() == 20
        assert Transaction.query.filter_by(is_demo=True).count() == 8
        assert AIAnalysis.query.filter_by(is_demo=True).count() == 3
        assert ProductStockAddition.query.filter_by(is_demo=True).count() == 25
        assert ProductCosts.query.filter_by(is_demo=True).count() == 0
        assert PurchaseRequest.query.filter_by(
            is_demo=True, request_status="accepted"
        ).count() == 8
        assert PurchaseRequest.query.filter_by(
            is_demo=True, request_status="pending"
        ).count() == 6
        assert PurchaseRequest.query.filter_by(
            is_demo=True, request_status="rejected"
        ).count() == 6
        assert Product.query.filter_by(is_demo=True, status="sold_out").count() == 2
        low_stock = Product.query.filter_by(
            is_demo=True, product_name="Okra"
        ).one()
        assert low_stock.quantity == pytest.approx(10)

        farmer = User.query.filter_by(
            email="ramesh.kumar@demo.agriconnect"
        ).one()
        assert farmer.check_password("Demo@1234")
        for product in Product.query.filter_by(is_demo=True):
            assert product.quantity >= 0
        for purchase in PurchaseRequest.query.filter_by(
            is_demo=True, request_status="accepted"
        ):
            transaction = Transaction.query.filter_by(request_id=purchase.id).one()
            assert transaction.amount == pytest.approx(purchase.total_price)
            assert transaction.quantity == pytest.approx(purchase.requested_quantity)
        assert db.session.get(Product, ids["product"]).is_demo is False
        assert db.session.get(User, ids["farmer"]).is_demo is False

    client.post(
        "/buyer/login",
        data={"email": "anil.traders@demo.agriconnect", "password": "Demo@1234"},
    )
    with app.app_context():
        sold_out_id = Product.query.filter_by(
            is_demo=True, product_name="Spinach"
        ).one().id
    history_product = client.get(f"/products/{sold_out_id}")
    assert history_product.status_code == 200
    assert b"sold out" in history_product.data

    reset = runner.invoke(args=["seed-demo", "--reset"])
    assert reset.exit_code == 0, reset.output
    with app.app_context():
        assert Product.query.filter_by(is_demo=True).count() == 26
        assert PurchaseRequest.query.filter_by(is_demo=True).count() == 20
        assert Transaction.query.filter_by(is_demo=True).count() == 8
        assert Product.query.filter_by(id=ids["product"]).one().quantity == 10
        assert User.query.filter_by(id=ids["farmer"]).one().email == "farmer@example.test"
