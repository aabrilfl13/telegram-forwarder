"""Sign in with Google through Supabase Auth (PKCE flow). Only the emails in `LOGIN_ALLOWED_EMAILS` get in."""

import base64
import hashlib
import json
import logging
import secrets
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth.backends import BaseBackend
from django.contrib.auth.decorators import login_not_required
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

log = logging.getLogger(__name__)


class GoogleBackend(BaseBackend):
    """Loads the signed-in user on each request, so removing an email from the list also ends its sessions."""

    def get_user(self, user_id: int):
        user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
        return user if user and user.username in settings.LOGIN_ALLOWED_EMAILS else None


@login_not_required
def page(request: HttpRequest) -> HttpResponse:
    return _page(request, next_url=request.GET.get("next", ""))


@login_not_required
def start(request: HttpRequest) -> HttpResponseRedirect:
    """Send the browser to Google through Supabase. The verifier stays in the session: only it can redeem the code."""
    verifier = secrets.token_urlsafe(48)
    request.session["login_verifier"] = verifier
    request.session["login_next"] = request.GET.get("next", "")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    query = {
        "provider": "google",
        "redirect_to": settings.SITE_URL + reverse("login-callback"),
        "code_challenge": challenge,
        "code_challenge_method": "s256",
    }
    return redirect(f"{settings.SUPABASE_URL}/auth/v1/authorize?{urllib.parse.urlencode(query)}")


@login_not_required
def callback(request: HttpRequest) -> HttpResponse:
    verifier = request.session.pop("login_verifier", None)
    next_url = request.session.pop("login_next", "")
    code = request.GET.get("code")
    if not code or not verifier:
        log.warning("Login without code or verifier: %r", request.GET.get("error_description"))
        return _page(request, "No se pudo completar el inicio de sesión. Prueba otra vez.", 400, next_url)
    try:
        supabase_user = _redeem(code, verifier)
    except (OSError, ValueError) as e:  # URLError and timeouts are OSError, a bad body is ValueError
        log.warning("Supabase refused the login code: %s", e)
        return _page(request, "No se pudo completar el inicio de sesión. Prueba otra vez.", 502, next_url)
    email = google_email(supabase_user)
    if email not in settings.LOGIN_ALLOWED_EMAILS:
        log.warning("Login refused for %s", email)
        return _page(request, "Esta cuenta de Google no tiene acceso.", 403, next_url)
    user, _ = get_user_model().objects.get_or_create(username=email, defaults={"email": email})
    login(request, user, backend="web.login.GoogleBackend")
    return redirect(next_url if url_has_allowed_host_and_scheme(next_url, {request.get_host()}) else "report")


def google_email(user: dict) -> str | None:
    """The address Google verified. Not `user["email"]`: that one can come from a Supabase sign-up without Google."""
    for identity in user.get("identities") or []:
        data = identity.get("identity_data") or {}
        if identity.get("provider") == "google" and data.get("email_verified") is True and data.get("email"):
            return data["email"].lower()
    return None


def _redeem(code: str, verifier: str) -> dict:
    request = urllib.request.Request(
        f"{settings.SUPABASE_URL}/auth/v1/token?grant_type=pkce",
        data=json.dumps({"auth_code": code, "code_verifier": verifier}).encode(),
        headers={"apikey": settings.SUPABASE_PUBLISHABLE_KEY, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=10) as r:
        return json.load(r).get("user") or {}


def _page(request: HttpRequest, error: str = "", status: int = 200, next_url: str = "") -> HttpResponse:
    return render(request, "login.html", {"error": error, "next": next_url}, status=status)
