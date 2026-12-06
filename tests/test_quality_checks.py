from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import urlsplit

from flask import abort

from models import User, db
from tests.conftest import login


class HrefParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []
        self.title = False
        self.meta_description = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "a" and values.get("href"):
            self.hrefs.append(values["href"])
        if tag == "title":
            self.title = True
        if tag == "meta" and values.get("name") == "description":
            self.meta_description = bool(values.get("content"))


def _check_links(client, paths):
    pages = []
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200, path
        parser = HrefParser()
        parser.feed(response.get_data(as_text=True))
        assert parser.title, path
        if not path.startswith("/admin/"):
            assert parser.meta_description, path
        pages.append(parser)
    for parser in pages:
        for href in parser.hrefs:
            target = urlsplit(href)
            if target.scheme or target.netloc or not target.path:
                continue
            response = client.get(target.path + (f"?{target.query}" if target.query else ""))
            assert response.status_code not in {404, 500}, href


def test_internal_links_rendered_by_public_and_role_pages_resolve(app, client, ids):
    _check_links(client, [
        "/", "/marketplace", "/choose-role", "/farmer/login", "/farmer/signup",
        "/buyer/login", "/buyer/signup", "/admin/login", "/products/1",
        "/farmers/1", "/buyers/2",
    ])

    login(client, "farmer@example.test", "FarmerPass!23")
    _check_links(client, [
        "/farmer/dashboard", "/farmer/requests", "/farmer/ai-analysis",
        "/farmer/profit-loss", "/profile", "/notifications/",
    ])
    with client.session_transaction() as session:
        session.clear()
    login(client, "buyer@example.test", "BuyerPass!23")
    _check_links(client, [
        "/buyer/dashboard", "/buyer/requests", "/profile", "/notifications/buyer",
    ])

    with app.app_context():
        admin = User(
            name="Test Administrator", email="links-admin@example.test",
            phone="9000000000", role="admin", location="Test",
        )
        admin.set_password("AdminPass!23")
        db.session.add(admin)
        db.session.commit()
        admin_id = admin.id
    with client.session_transaction() as session:
        session.clear()
        session["user_id"] = admin_id
    _check_links(client, [
        "/admin/dashboard", "/admin/users", f"/admin/users/{ids['farmer']}",
        "/admin/products", "/admin/requests", "/admin/transactions",
        "/admin/ai-analyses", "/admin/activity", "/admin/finance",
        "/admin/costs", "/admin/settings",
    ])


def test_error_pages_favicon_and_page_titles(app, client, ids):
    @app.get("/test-force-internal-error")
    def test_force_internal_error():
        abort(500)

    not_found = client.get("/not-a-real-route")
    assert not_found.status_code == 404
    assert b"404" in not_found.data
    assert b"glass.css" in not_found.data

    login(client, "buyer@example.test", "BuyerPass!23")
    forbidden = client.get("/farmer/dashboard")
    assert forbidden.status_code == 403
    assert b"403" in forbidden.data

    with client.session_transaction() as session:
        session.clear()
    login(client, "farmer@example.test", "FarmerPass!23")
    too_large = client.post(
        "/api/ai/analyze",
        data={"image": (BytesIO(bytes(5 * 1024 * 1024 + 128)), "large.jpg")},
        content_type="multipart/form-data",
    )
    assert too_large.status_code == 413
    assert b"413" in too_large.data

    internal_error = client.get("/test-force-internal-error")
    assert internal_error.status_code == 500
    assert b"500" in internal_error.data
    assert b"Traceback" not in internal_error.data

    with client.session_transaction() as session:
        session.clear()
    for path in ("/", "/admin/login"):
        response = client.get(path)
        assert response.status_code == 200
        assert b"<title>" in response.data
        assert b"favicon.svg" in response.data
        assert b"favicon.png" in response.data
        if path == "/":
            assert b'name="description"' in response.data
    assert client.get("/static/favicon.svg").status_code == 200
    assert client.get("/static/favicon.png").status_code == 200
    home_title = client.get("/").data.split(b"<title>", 1)[1].split(b"</title>", 1)[0]
    market_title = client.get("/marketplace").data.split(b"<title>", 1)[1].split(b"</title>", 1)[0]
    assert home_title != market_title
