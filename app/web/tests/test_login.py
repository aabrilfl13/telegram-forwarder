import io
import json
import os
import urllib.request
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import django
import pytest

ENV = {
    "DJANGO_SETTINGS_MODULE": "web.settings",
    "DJANGO_SECRET_KEY": "test",
    "DATABASE_URL": "sqlite:///:memory:",
    "SUPABASE_URL": "https://ref.supabase.co/",
    "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_x",
    "SITE_URL": "https://site.example",
    "LOGIN_ALLOWED_EMAILS": "Ana@example.com, leo@example.com",
}


@pytest.fixture(scope="module", autouse=True)
def _django():
    with mock.patch.dict(os.environ, ENV):
        django.setup()
    from django.core.management import call_command
    from django.test.utils import setup_test_environment, teardown_test_environment

    setup_test_environment()
    call_command("migrate", verbosity=0)
    yield
    teardown_test_environment()


@pytest.fixture
def client():
    from django.test import Client

    return Client()


def google(email, verified=True):
    return {"provider": "google", "identity_data": {"email": email, "email_verified": verified}}


def sign_in(client, monkeypatch, user, next_url="/avatar/1"):
    """Run the whole flow with a fake Supabase that answers `user`. Returns the callback response and what was sent."""
    sent = []

    def urlopen(request, timeout):
        sent.append((request.full_url, json.loads(request.data)))
        return io.BytesIO(json.dumps({"user": user}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    client.get("/login/google", {"next": next_url})
    return client.get("/login/callback", {"code": "abc"}), sent


@pytest.mark.parametrize("path", ["/", "/avatar/1", "/precios/ORCL"])
def test_every_page_asks_for_login(client, path):
    r = client.get(path)
    assert (r.status_code, urlsplit(r.url).path) == (302, "/login")


def test_start_sends_to_google_through_supabase(client):
    url = urlsplit(client.get("/login/google").url)
    query = parse_qs(url.query)
    assert (url.netloc, url.path) == ("ref.supabase.co", "/auth/v1/authorize")
    assert query["provider"] == ["google"]
    assert query["redirect_to"] == ["https://site.example/login/callback"]


def test_allowed_email_gets_in_and_returns_to_the_page(client, monkeypatch):
    r, sent = sign_in(client, monkeypatch, {"identities": [google("ana@example.com")]})
    assert (r.status_code, r.url) == (302, "/avatar/1")
    assert sent[0][0] == "https://ref.supabase.co/auth/v1/token?grant_type=pkce"
    assert sent[0][1]["auth_code"] == "abc" and sent[0][1]["code_verifier"]
    assert client.get("/avatar/1").status_code == 404  # past the login: there is no such photo


def test_removing_an_email_ends_its_session(client, monkeypatch):
    from django.test import override_settings

    sign_in(client, monkeypatch, {"identities": [google("ana@example.com")]})
    with override_settings(LOGIN_ALLOWED_EMAILS={"leo@example.com"}):
        assert client.get("/avatar/1").status_code == 302


@pytest.mark.parametrize(
    "user",
    [
        {"identities": [google("eve@example.com")]},
        {"identities": [google("ana@example.com", verified=False)]},
        # Signed up in Supabase with someone else's address, without Google
        {
            "email": "ana@example.com",
            "identities": [
                {"provider": "email", "identity_data": {"email": "ana@example.com", "email_verified": True}}
            ],
        },
        {},
    ],
)
def test_anyone_else_is_refused(client, monkeypatch, user):
    r, _ = sign_in(client, monkeypatch, user)
    assert r.status_code == 403
    assert client.get("/avatar/1").status_code == 302


def test_next_cannot_leave_the_site(client, monkeypatch):
    r, _ = sign_in(client, monkeypatch, {"identities": [google("ana@example.com")]}, "https://evil.example/")
    assert r.url == "/"


def test_code_without_a_started_login_is_refused(client):
    assert client.get("/login/callback", {"code": "abc"}).status_code == 400


def test_admin_keeps_its_own_login(client):
    assert client.get("/admin/").url.startswith("/admin/login/")
    assert client.get("/admin/login/").status_code == 200
