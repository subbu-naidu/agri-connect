from types import SimpleNamespace

import pytest

from models import User, db
from tests.conftest import login


def create_admin(app, email="admin@example.test"):
    with app.app_context():
        admin = User(
            name="Test Administrator",
            email=email,
            phone="0000000000",
            role="admin",
            location="Test",
        )
        admin.set_password("AdminPass!23")
        db.session.add(admin)
        db.session.commit()
        return admin.id


@pytest.mark.parametrize(
    ("path", "email", "phone", "tampered_role", "expected_role"),
    [
        ("/farmer/signup", "new-farmer@example.test", "1234567890", "admin", "farmer"),
        ("/buyer/signup", "new-buyer@example.test", "0987654321", "farmer", "buyer"),
    ],
)
def test_signup_forces_role_and_ignores_tampered_form_role(
    app, client, path, email, phone, tampered_role, expected_role
):
    response = client.post(
        path,
        data={
            "name": "New Account",
            "email": email,
            "phone": phone,
            "location": "Town, State",
            "password": "LongEnough!23",
            "confirm_password": "LongEnough!23",
            "role": tampered_role,
        },
    )
    assert response.status_code == 302
    with app.app_context():
        account = User.query.filter_by(email=email).one()
        assert account.role == expected_role


def test_signup_rejects_non_digit_phone(app, client):
    response = client.post(
        "/farmer/signup",
        data={
            "name": "Invalid Phone",
            "email": "invalid-phone@example.test",
            "phone": "abc1234567",
            "location": "Town, State",
            "password": "LongEnough!23",
            "confirm_password": "LongEnough!23",
        },
    )
    assert response.status_code == 200
    assert b"valid 10-digit mobile number" in response.data
    with app.app_context():
        assert User.query.filter_by(email="invalid-phone@example.test").first() is None


@pytest.mark.parametrize(
    ("path", "email", "password", "expected_location", "expected_message"),
    [
        (
            "/farmer/login",
            "buyer@example.test",
            "BuyerPass!23",
            "/buyer/login",
            b"registered as a buyer",
        ),
        (
            "/buyer/login",
            "farmer@example.test",
            "FarmerPass!23",
            "/farmer/login",
            b"registered as a farmer",
        ),
    ],
)
def test_cross_role_login_redirects_to_correct_page(
    client, path, email, password, expected_location, expected_message
):
    response = client.post(path, data={"email": email, "password": password})
    assert response.status_code == 302
    assert response.headers["Location"].endswith(expected_location)
    landing = client.get(response.headers["Location"])
    assert expected_message in landing.data


def test_admin_login_rejects_farmer_account_with_correct_link(client):
    response = client.post(
        "/admin/login",
        data={"email": "farmer@example.test", "password": "FarmerPass!23"},
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/farmer/login")
    assert b"registered as a farmer" in client.get(response.headers["Location"]).data


@pytest.mark.parametrize("path", ["/login", "/register"])
def test_legacy_auth_paths_open_role_choice(client, path):
    response = client.get(path)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/choose-role")
    assert b"Farmer" in client.get(response.headers["Location"]).data


def test_deactivated_account_cannot_log_in(app, client, ids):
    with app.app_context():
        account = db.session.get(User, ids["farmer"])
        account.is_active = False
        db.session.commit()
    response = client.post(
        "/farmer/login",
        data={"email": "farmer@example.test", "password": "FarmerPass!23"},
    )
    assert response.status_code == 200
    assert b"account is deactivated" in response.data
    assert client.get("/farmer/dashboard").status_code == 302


def test_admin_signup_is_cli_only(app, client):
    assert client.get("/admin/signup").status_code == 404
    assert "create-admin" in app.cli.commands


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/admin/"),
        ("get", "/admin/dashboard"),
        ("get", "/admin/users"),
        ("get", "/admin/users/1"),
        ("post", "/admin/users/1/toggle-active"),
        ("post", "/admin/users/1/delete"),
        ("get", "/admin/products"),
        ("post", "/admin/products/1/remove"),
        ("get", "/admin/requests"),
        ("get", "/admin/transactions"),
        ("get", "/admin/ai-analyses"),
        ("get", "/admin/activity"),
    ],
)
def test_anonymous_admin_routes_redirect_to_admin_login(client, method, path):
    response = getattr(client, method)(path)
    assert response.status_code == 302
    assert response.headers["Location"].startswith("/admin/login")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/admin/"),
        ("get", "/admin/users"),
        ("get", "/admin/users/1"),
        ("post", "/admin/users/1/toggle-active"),
        ("post", "/admin/users/1/delete"),
        ("get", "/admin/products"),
        ("post", "/admin/products/1/remove"),
        ("get", "/admin/requests"),
        ("get", "/admin/transactions"),
        ("get", "/admin/ai-analyses"),
        ("get", "/admin/activity"),
    ],
)
def test_non_admin_is_forbidden_from_admin_routes(client, method, path):
    login(client, "farmer@example.test", "FarmerPass!23")
    response = getattr(client, method)(path)
    assert response.status_code == 403


def test_admin_cannot_deactivate_or_delete_self(app, client):
    admin_id = create_admin(app)
    with client.session_transaction() as session:
        session["user_id"] = admin_id

    toggle_response = client.post(f"/admin/users/{admin_id}/toggle-active")
    delete_response = client.post(f"/admin/users/{admin_id}/delete")
    assert toggle_response.status_code == delete_response.status_code == 302
    with app.app_context():
        admin = db.session.get(User, admin_id)
        assert admin.is_active is True
        assert admin.is_deleted is False


def test_admin_sees_admin_console_in_public_navigation(app, client):
    admin_id = create_admin(app)
    with client.session_transaction() as session:
        session["user_id"] = admin_id

    response = client.get("/")
    assert response.status_code == 200
    assert b"Admin console" in response.data
    assert b"My requests" not in response.data


def test_admin_cannot_remove_last_active_admin(app, client):
    admin_id = create_admin(app)
    with app.app_context():
        target = User(
            name="Only Active Administrator",
            email="last-admin@example.test",
            phone="0000000001",
            role="admin",
            location="Test",
        )
        target.set_password("AdminPass!23")
        db.session.add(target)
        db.session.commit()
        target_id = target.id
        db.session.get(User, admin_id).is_active = False
        db.session.commit()

    from flask import g
    from routes import admin as admin_routes

    with app.test_request_context(f"/admin/users/{target_id}/delete", method="POST"):
        g.user = SimpleNamespace(id=admin_id + 100, role="admin")
        response = admin_routes.delete_user.__wrapped__(target_id)
    assert response.status_code == 302
    with app.app_context():
        target = db.session.get(User, target_id)
        assert target.is_active is True
        assert target.is_deleted is False


def test_admin_mutation_rejects_missing_csrf_token(app, client):
    admin_id = create_admin(app)
    with client.session_transaction() as session:
        session["user_id"] = admin_id
    app.config["WTF_CSRF_ENABLED"] = True

    response = client.post("/admin/users/1/toggle-active")
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(User, 1).is_active is True
