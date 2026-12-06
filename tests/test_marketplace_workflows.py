from models import Product, PurchaseRequest, Transaction, db

from tests.conftest import login


def test_homepage_returns_200_for_anonymous_user(client):
    response = client.get("/")

    assert response.status_code == 200
    assert b"Connecting Farmers Directly to Buyers" in response.data
    assert b"Login" in response.data
    assert b"Join" in response.data


def test_homepage_returns_200_for_signed_in_user(client):
    login(client, "farmer@example.test", "FarmerPass!23")
    response = client.get("/")

    assert response.status_code == 200
    assert b"Dashboard" in response.data
    assert b"Logout" in response.data
    assert b'href="/farmer/dashboard"' in response.data


def test_authentication_and_role_guards(client, ids):
    response = client.get("/farmer/dashboard")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    login(client, "buyer@example.test", "BuyerPass!23")
    assert client.get("/buyer/dashboard").status_code == 200
    assert client.get("/farmer/dashboard").status_code == 403
    assert client.get("/farmer/ai-analysis").status_code == 403


def test_buyer_cannot_request_more_than_available_stock(app, client, ids):
    login(client, "buyer@example.test", "BuyerPass!23")
    response = client.post(
        f"/buyer/products/{ids['product']}/request", data={"quantity": "11"}
    )
    assert response.status_code == 302
    with app.app_context():
        assert PurchaseRequest.query.count() == 0
        assert db.session.get(Product, ids["product"]).quantity == 10


def test_accepting_request_twice_does_not_deduct_stock_twice(app, client, ids):
    with app.app_context():
        purchase = PurchaseRequest(
            product_id=ids["product"], buyer_id=ids["buyer"], farmer_id=ids["farmer"],
            requested_quantity=4, total_price=100,
        )
        db.session.add(purchase)
        db.session.commit()
        request_id = purchase.id
    login(client, "farmer@example.test", "FarmerPass!23")

    assert client.post(f"/farmer/requests/{request_id}/accept").status_code == 302
    assert client.post(f"/farmer/requests/{request_id}/accept").status_code == 302
    with app.app_context():
        assert db.session.get(Product, ids["product"]).quantity == 6
        assert db.session.get(PurchaseRequest, request_id).request_status == "accepted"
        assert Transaction.query.filter_by(request_id=request_id).count() == 1


def test_notifications_are_role_scoped_and_unread_count_clears(app, client, ids):
    with app.app_context():
        purchase = PurchaseRequest(
            product_id=ids["product"], buyer_id=ids["buyer"], farmer_id=ids["farmer"],
            requested_quantity=2, total_price=50,
        )
        db.session.add(purchase)
        db.session.commit()
        request_id = purchase.id
    login(client, "farmer@example.test", "FarmerPass!23")
    assert b"Notifications" in client.get("/").data
    assert client.get("/notifications/").status_code == 200
    with app.app_context():
        assert db.session.get(PurchaseRequest, request_id).farmer_seen_at is not None
    client.post(f"/farmer/requests/{request_id}/accept")
    client.post("/logout")
    login(client, "buyer@example.test", "BuyerPass!23")
    assert client.get("/notifications/buyer").status_code == 200
    with app.app_context():
        assert db.session.get(PurchaseRequest, request_id).buyer_seen_at is not None
