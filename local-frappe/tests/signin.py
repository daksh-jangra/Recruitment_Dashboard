"""Two-step sign-in for the local tests (phase 3, checkpoint 7).

Every account now needs the 6-digit code Frappe emails after the password
(System Settings: two_factor_method = Email). Locally that email lands in the
fake mailbox (Mailpit), so the tests read the code from there and send it,
exactly as a person would type it on the sign-in page (frappe/www/login.js:
a second "login" call with otp and tmp_id).

Usage:
    status, reply = sign_in(post, user, password)
where post(data: dict) -> (HTTP status, body bytes) sends one form POST to
/api/method/login with the caller's own cookies.
"""

import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

STACK = Path(__file__).resolve().parent.parent


def _env():
    env = {}
    for line in (STACK / ".env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


MAILPIT = f"http://127.0.0.1:{_env().get('MAILPIT_HTTP_PORT', '8025')}"
CODE_SUBJECT = "Login Verification Code"


def _mailpit(path, method="GET"):
    req = urllib.request.Request(MAILPIT + path, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = resp.read()
    return json.loads(body) if body and resp.headers.get("Content-Type", "").startswith("application/json") else body


def _query(user):
    return urllib.parse.quote(f'to:"{user}" subject:"{CODE_SUBJECT}"')


def user_email(user):
    """The address Frappe sends the code to (Administrator has its own)."""
    if "@" in user:
        return user
    from test_hiring_access import site  # noqa: PLC0415 (only for Administrator)
    return site("result = frappe.db.get_value('User', P['u'], 'email')", u=user)


def clear_codes(user):
    """Remove earlier code emails for this account, so the next one is unambiguous."""
    _mailpit(f"/api/v1/search?query={_query(user_email(user))}", "DELETE")


def latest_code(user, timeout=30):
    """The 6-digit code in the newest code email for this account."""
    address = user_email(user)
    end = time.time() + timeout
    while time.time() < end:
        found = _mailpit(f"/api/v1/search?query={_query(address)}&limit=1").get("messages") or []
        if found:
            full = _mailpit(f"/api/v1/message/{found[0]['ID']}")
            match = re.search(r"\b(\d{6})\b", full.get("Text", "") or full.get("HTML", ""))
            if match:
                return match.group(1)
        time.sleep(0.5)
    raise RuntimeError(f"no sign-in code email arrived for {user}")


def sign_in(post, user, password, code=True):
    """Password, then (if Frappe asks for it) the emailed code.

    code=False stops after the password step and returns that reply, for tests
    that check the code is really required."""
    clear_codes(user)
    status, body = post({"usr": user, "pwd": password})
    try:
        reply = json.loads(body or b"{}")
    except ValueError:
        reply = {}
    if status != 200 or not reply.get("verification") or not code:
        return status, reply
    otp = latest_code(user)
    status, body = post({"otp": otp, "tmp_id": reply["tmp_id"]})
    try:
        return status, json.loads(body or b"{}")
    except ValueError:
        return status, {}
