"""Check both sign-out flows in the private QQQ All Keycloak stack."""

import base64
import copy
import hashlib
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request

from smoke import LoginForm, SmokeClient, allow_loopback_http_cookies, oidc_login


class LogoutForm(LoginForm):
    def handle_starttag(self, tag, attrs):
        if tag == "form" and dict(attrs).get("method", "").lower() == "post":
            self.action = dict(attrs).get("action")
            self.inside = True
        else:
            super().handle_starttag(tag, attrs)


def silent_login(browser, base_url, realm, allowed):
    state = secrets.token_urlsafe(24)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(secrets.token_bytes(48)).digest()).rstrip(b"=").decode()
    query = urllib.parse.urlencode(dict(client_id="qqq-all", response_type="code", scope="openid",
                                      redirect_uri=base_url + "/", state=state, prompt="none",
                                      code_challenge=challenge, code_challenge_method="S256"))
    try:
        with browser.open(realm + "/protocol/openid-connect/auth?" + query, timeout=12):
            raise AssertionError("Expected the silent login callback")
    except urllib.error.HTTPError as error:
        with error:
            callback = urllib.parse.urlsplit(error.headers.get("Location", ""))
            if error.code not in (302, 303) or callback._replace(query="", fragment="").geturl() != base_url + "/":
                raise AssertionError("Unexpected silent login response") from None
            values = urllib.parse.parse_qs(callback.query)
    if values.get("state") != [state]:
        raise AssertionError("Silent login state mismatch")
    if allowed:
        if not values.get("code") or "error" in values:
            raise AssertionError("App logout unexpectedly ended SSO")
    elif values.get("error") != ["login_required"] or "code" in values:
        raise AssertionError("Company logout did not force a new sign-in")


def company_logout(browser, cookies, endpoint, realm):
    target = urllib.parse.urlsplit(endpoint)
    expected = urllib.parse.urlsplit(realm + "/protocol/openid-connect/logout")
    if target._replace(query="") != expected:
        raise AssertionError("Unexpected provider logout endpoint")
    with browser.open(endpoint, timeout=12) as response:
        form = LogoutForm()
        form.feed(response.read().decode())
    if not form.action or not form.values.get("session_code"):
        raise AssertionError("Missing Keycloak logout confirmation")
    action = urllib.parse.urljoin(endpoint, form.action)
    confirm = urllib.parse.urlsplit(action)
    if (confirm.scheme, confirm.netloc) != (expected.scheme, expected.netloc):
        raise AssertionError("Unexpected provider confirmation origin")
    if confirm.path != expected.path + "/logout-confirm":
        raise AssertionError("Unexpected provider confirmation path " + confirm.path)
    allow_loopback_http_cookies(cookies, realm)
    print("Keycloak confirmation form validated.")
    with browser.open(action, data=urllib.parse.urlencode(form.values).encode(), timeout=12) as response:
        response.read()


def check_logout(base_url, keycloak_url):
    clients = []
    for name in ("user", "admin"):
        client = SmokeClient(base_url)
        browser, cookies = oidc_login(client, keycloak_url, "demo-" + name, os.environ["DEMO_" + name.upper() + "_PASSWORD"])
        client.require_record("customer", "name", "Ada Lovelace")
        clients.append((client, browser, cookies))
    for index, (client, browser, cookies) in enumerate(clients):
        replay = SmokeClient(base_url)
        for cookie in client.cookies:
            if cookie.name == "sessionUUID":
                replay.cookies.set_cookie(copy.copy(cookie))
        replay.require_record("customer", "name", "Ada Lovelace")
        result = client.json("/qqq/v1/logout", {})
        if result.get("status") != "LOGGED_OUT":
            raise AssertionError("Logout not acknowledged")
        if any(cookie.name == "sessionUUID" and cookie.value for cookie in client.cookies):
            raise AssertionError("Session cookie remains after logout")
        replay.request("/qqq/v1/table/customer/query", {}, expected_status=401)
        if index == 0:
            clients[1][0].require_record("customer", "name", "Ada Lovelace")
        print("Old application session rejected with HTTP 401.")
        allow_loopback_http_cookies(cookies, keycloak_url)
        silent_login(browser, base_url, keycloak_url, True)
        print("App sign-out kept provider SSO available.")
        company_logout(browser, cookies, result.get("endSessionUrl", ""), keycloak_url)
        allow_loopback_http_cookies(cookies, keycloak_url)
        silent_login(browser, base_url, keycloak_url, False)
        print("Company sign-out verified with login_required.")
