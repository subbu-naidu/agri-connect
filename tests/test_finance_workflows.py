import csv
import io
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from werkzeug.datastructures import MultiDict

from models import (
    AIInsightCache, PlatformCost, PlatformSetting, Product, ProductCosts,
    ProductStockAddition, PurchaseRequest, Transaction, User, db,
)
from services.admin_finance import build_admin_finance_report
from services.farmer_finance import build_farmer_profit_report, parse_cost_entries
from tests.conftest import login


def create_admin(app):
    with app.app_context():
        admin = User(
            name="Finance Admin", email="finance-admin@example.test",
            phone="0000000000", role="admin", location="Test",
        )
        admin.set_password("FinanceAdmin!23")
        db.session.add(admin)
        db.session.commit()
        return admin.id


def login_admin(client, admin_id):
    with client.session_transaction() as session:
        session["user_id"] = admin_id


def add_sale(app, ids, amount, quantity, cost_per_unit=Decimal("10"), status="accepted", created_at=None, rate=Decimal("2")):
    with app.app_context():
        purchase = PurchaseRequest(
            product_id=ids["product"], buyer_id=ids["buyer"], farmer_id=ids["farmer"],
            requested_quantity=quantity, total_price=amount, request_status=status,
        )
        db.session.add(purchase)
        db.session.flush()
        transaction = Transaction(
            request_id=purchase.id, buyer_id=ids["buyer"], farmer_id=ids["farmer"],
            quantity=quantity, amount=amount, transaction_status="awaiting_payment",
            commission_rate=rate, product_cost_per_unit=cost_per_unit,
            created_at=created_at or datetime.now(timezone.utc),
        )
        db.session.add(transaction)
        db.session.commit()
        return transaction.id, purchase.id


def test_admin_finance_routes_are_forbidden_to_non_admins(client):
    login(client, "farmer@example.test", "FarmerPass!23")
    assert client.get("/admin/finance").status_code == 403
    assert client.get("/admin/costs").status_code == 403
    assert client.get("/admin/settings").status_code == 403


def test_acceptance_snapshots_commission_and_cost_rate(app, client, ids):
    with app.app_context():
        db.session.get(Product, ids["product"]).cost_per_unit = Decimal("10")
        db.session.add(PlatformSetting(commission_rate=Decimal("2.00")))
        purchase = PurchaseRequest(
            product_id=ids["product"], buyer_id=ids["buyer"], farmer_id=ids["farmer"],
            requested_quantity=2, total_price=50,
        )
        db.session.add(purchase)
        db.session.commit()
        purchase_id = purchase.id

    login(client, "farmer@example.test", "FarmerPass!23")
    assert client.post(f"/farmer/requests/{purchase_id}/accept").status_code == 302
    with app.app_context():
        transaction = Transaction.query.filter_by(request_id=purchase_id).one()
        assert transaction.commission_rate == Decimal("2.00")
        assert transaction.product_cost_per_unit == Decimal("10.0000")
        setting = PlatformSetting.query.first()
        setting.commission_rate = Decimal("5.00")
        db.session.commit()
        assert db.session.get(Transaction, transaction.id).commission_rate == Decimal("2.00")


def test_farmer_profit_uses_only_accepted_sales_and_sale_time_cost(app, ids):
    with app.app_context():
        product = db.session.get(Product, ids["product"])
        product.cost_per_unit = Decimal("7.50")
    add_sale(app, ids, 100, 10, Decimal("6.00"), "accepted")
    add_sale(app, ids, 999, 2, Decimal("1.00"), "pending")
    add_sale(app, ids, 500, 3, Decimal("1.00"), "rejected")

    with app.app_context():
        report = build_farmer_profit_report(ids["farmer"])
        row = next(item for item in report["rows"] if item["product"].id == ids["product"])
        assert row["revenue"] == Decimal("100.00")
        assert row["units_sold"] == Decimal("10.00")
        assert row["cost_of_goods"] == Decimal("60.00")
        assert row["profit"] == Decimal("40.00")
        assert report["revenue"] == Decimal("100.00")


def test_restock_records_batch_and_weighted_cost(app, client, ids):
    with app.app_context():
        product = db.session.get(Product, ids["product"])
        product.original_quantity = Decimal("10")
        product.cost_per_unit = Decimal("10")
        db.session.add(ProductStockAddition(
            product_id=product.id, farmer_id=ids["farmer"], quantity=10,
            cost_method="simple", cost_per_unit=Decimal("10"),
        ))
        db.session.commit()

    login(client, "farmer@example.test", "FarmerPass!23")
    response = client.post(
        f"/farmer/products/{ids['product']}/restock",
        data={
            "restock_quantity": "10",
            "cost_method": "simple",
            "cost_per_unit": "20",
        },
    )
    assert response.status_code == 302
    with app.app_context():
        product = db.session.get(Product, ids["product"])
        assert product.quantity == 20
        assert product.original_quantity == Decimal("20.00")
        assert product.cost_per_unit == Decimal("15.0000")
        assert ProductStockAddition.query.filter_by(product_id=product.id).count() == 2


def test_itemized_cost_per_unit_and_missing_cost_states(app, client, ids):
    parsed, error = parse_cost_entries(MultiDict([
        ("cost_method", "itemized"),
        ("cost_category", "seeds"), ("cost_amount", "100"), ("cost_item_note", ""),
        ("cost_category", "labour"), ("cost_amount", "50"), ("cost_item_note", ""),
    ]), Decimal("10"))
    assert error is None
    assert parsed["cost_per_unit"] == Decimal("15.0000")

    login(client, "farmer@example.test", "FarmerPass!23")
    page = client.get("/farmer/profit-loss")
    assert page.status_code == 200
    assert b"Add cost to see profit" in page.data
    assert b"Not enough platform data" in page.data


def test_farmer_chart_payload_includes_itemized_cost_breakdown(app, ids):
    with app.app_context():
        db.session.add(ProductCosts(
            product_id=ids["product"], farmer_id=ids["farmer"],
            category="seeds", amount=Decimal("125.50"),
        ))
        db.session.commit()
        report = build_farmer_profit_report(ids["farmer"])
        assert report["chart"]["cost_breakdown"] == {
            "labels": ["seeds"], "values": [125.5],
        }


def test_price_below_cost_warning_and_benchmark_threshold(app, client, ids):
    with app.app_context():
        product = db.session.get(Product, ids["product"])
        product.cost_per_unit = Decimal("30")
        db.session.commit()
    login(client, "farmer@example.test", "FarmerPass!23")
    response = client.get("/farmer/profit-loss")
    assert response.status_code == 200
    assert b"You would lose \xe2\x82\xb95.00 per unit" in response.data
    with app.app_context():
        report = build_farmer_profit_report(ids["farmer"])
        benchmark = report["rows"][0]["benchmark"]
        assert benchmark["enough_data"] is False
        assert benchmark["count"] < 3


def test_cost_data_is_private_from_buyers_and_public_endpoints(app, client, ids):
    with app.app_context():
        product = db.session.get(Product, ids["product"])
        product.cost_per_unit = Decimal("918273.45")
        product.cost_notes = "private-cost-note"
        db.session.commit()
        product_id = product.id

    assert client.get("/farmer/profit-loss").status_code == 302
    login(client, "buyer@example.test", "BuyerPass!23")
    assert client.get("/farmer/profit-loss").status_code == 403
    assert client.get(f"/farmer/products/{product_id}/edit").status_code == 403
    details = client.get(f"/products/{product_id}")
    api = client.get("/api/hero-products")
    assert details.status_code == 200
    assert b"private-cost-note" not in details.data
    assert b"918273.45" not in details.data
    assert b"private-cost-note" not in api.data
    assert b"cost_per_unit" not in api.data
    payload = api.get_json()
    assert "cost_per_unit" not in payload["products"][0]


def test_other_farmer_cannot_edit_or_restock_product(app, client, ids):
    with app.app_context():
        other = User(
            name="Another Farmer", email="other-farmer@example.test", phone="333",
            role="farmer", location="Pune",
        )
        other.set_password("OtherPass!23")
        db.session.add(other)
        db.session.commit()
    login(client, "other-farmer@example.test", "OtherPass!23")
    assert client.get(f"/farmer/products/{ids['product']}/edit").status_code == 404
    assert client.post(
        f"/farmer/products/{ids['product']}/restock",
        data={"restock_quantity": "3", "cost_method": "simple", "cost_per_unit": "2"},
    ).status_code == 404


def test_admin_profit_is_commission_due_minus_recorded_costs(app, client, ids):
    add_sale(app, ids, 1000, 10, Decimal("10"))
    with app.app_context():
        db.session.add(PlatformCost(
            date=date.today(), category="hosting", amount=Decimal("30.00"),
            note="hosting",
        ))
        db.session.commit()
        report = build_admin_finance_report()
        assert report["selected_gmv"] == Decimal("1000.00")
        assert report["selected_commission"] == Decimal("20.00")
        assert report["selected_costs"] == Decimal("30.00")
        assert report["selected_net"] == Decimal("-10.00")
        assert report["insights"]["forecast"] is None

    admin_id = create_admin(app)
    login_admin(client, admin_id)
    response = client.get("/admin/finance")
    assert response.status_code == 200
    assert b"Commission due (offline payment)" in response.data
    assert b"not received" in response.data


def test_finance_forecast_requires_three_data_months(app, ids):
    add_sale(app, ids, 100, 2, Decimal("10"))
    with app.app_context():
        report = build_admin_finance_report()
        assert report["insights"]["forecast"] is None
        assert report["insights"]["forecast_note"] == "Not enough data yet"


def test_llm_payload_contains_only_aggregated_numbers(app, ids, monkeypatch):
    add_sale(app, ids, 100, 2)
    from services import finance_common

    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps({
                "choices": [{"message": {"content": "Summary. Observations. Actions."}}],
            }).encode()

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode())
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(finance_common, "urlopen", fake_urlopen)
    with app.app_context():
        report = build_farmer_profit_report(ids["farmer"])
        summary = finance_common.request_llm_summary(report["llm_aggregates"])
        db.session.add(AIInsightCache(
            scope="farmer", owner_id=ids["farmer"], cache_key="all:all",
            content=summary,
        ))
        db.session.commit()
    payload_text = json.dumps(captured["payload"])
    for private_value in ("Test Farmer", "farmer@example.test", "111", "Nashik"):
        assert private_value not in payload_text
    assert captured["timeout"] == 20


def test_finance_csrf_protects_cost_and_settings_changes(app, client):
    admin_id = create_admin(app)
    login_admin(client, admin_id)
    with app.app_context():
        db.session.add(PlatformSetting(commission_rate=Decimal("2.00")))
        db.session.commit()
    app.config["WTF_CSRF_ENABLED"] = True
    cost_response = client.post(
        "/admin/costs/add",
        data={"date": date.today().isoformat(), "category": "hosting", "amount": "10"},
    )
    settings_response = client.post("/admin/settings", data={"commission_rate": "5"})
    assert cost_response.status_code == settings_response.status_code == 302
    with app.app_context():
        assert PlatformCost.query.count() == 0
        assert PlatformSetting.query.first().commission_rate == Decimal("2.00")


def test_admin_monthly_csv_matches_finance_report(app, client, ids):
    add_sale(app, ids, 250, 5)
    with app.app_context():
        db.session.add(PlatformCost(
            date=date.today(), category="sms", amount=Decimal("12.50"), note="sms",
        ))
        db.session.commit()
        expected = build_admin_finance_report()["monthly_rows"][-1]
    admin_id = create_admin(app)
    login_admin(client, admin_id)
    response = client.get("/admin/finance.csv")
    assert response.status_code == 200
    rows = list(csv.reader(io.StringIO(response.data.decode())))
    row = next(item for item in rows[1:] if item[0] == expected["label"])
    assert Decimal(row[1]) == expected["gmv"]
    assert Decimal(row[2]) == expected["commission"]
    assert Decimal(row[3]) == expected["costs"]
    assert Decimal(row[4]) == expected["net"]


def test_farmer_profit_csv_matches_report(app, client, ids):
    with app.app_context():
        db.session.get(Product, ids["product"]).cost_per_unit = Decimal("5")
    add_sale(app, ids, 100, 10, Decimal("5"))
    login(client, "farmer@example.test", "FarmerPass!23")
    response = client.get("/farmer/profit-loss.csv")
    rows = list(csv.reader(io.StringIO(response.data.decode())))
    assert response.status_code == 200
    assert rows[1][0] == "Tomato"
    assert Decimal(rows[1][2]) == Decimal("100.00")
    assert Decimal(rows[1][3]) == Decimal("50.00")
    assert Decimal(rows[1][4]) == Decimal("50.00")
