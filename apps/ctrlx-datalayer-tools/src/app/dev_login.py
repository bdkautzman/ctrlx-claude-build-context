"""Dev only: a stand-in for the ctrlX identity manager's login on the local dev server (never active in the snap).

`./run-local.sh --login` (APP_DEV_LOGIN=1, config.DEV_LOGIN) opens the page like a device opened without the ctrlX menu
(an IXON web view, a bookmark): no token, so the page shows the anonymous view or its login screen (www/kit.js). The
login posts to the same path as on a device, which this module answers instead of the identity manager:
    POST   /identity-manager/api/v2/auth/token   {"name": ..., "password": ...} -> 201 {"access_token", "token_type"}
                                                  wrong user or password -> 400 "Invalid credentials", as ctrlX OS 4.6
                                                  answers (X7, X3, 2026-11-13; the REST spec says 401)
    DELETE /identity-manager/api/v2/auth/token   -> 204 (log out)
Users: the password is the user name; the scopes are those of the kit's test users on the devices (tools/ctrlx.py
test-users) plus the admin and one user without any scope of this app (the page then says "no permission").
The tokens are unsigned JWTs - the dev server, like the app behind the reverse proxy, only reads their scopes.
APP_DEV_TOKEN_SECONDS sets their lifetime (default 8 h, the tokenValidity of the X3, gotchas #110); a short one
shows the "Session expired" login.
"""

import base64
import json
import os
import time

from app import config

ROUTE = "/identity-manager/api/v2/auth/token"     # absolute: the identity manager is not below the app's prefix
USERS = {
    "kit-admin": [config.SCOPE_ADMIN],
    "kit-configure": [config.SCOPE_CONFIGURE],
    "kit-operate": [config.SCOPE_OPERATE],
    "kit-view": [config.SCOPE_VIEW],
    "kit-none": ["rexroth-solutions.web.all.r"],    # a scope of another app only
}


def token_seconds():
    try:
        return max(1, int(os.environ.get("APP_DEV_TOKEN_SECONDS", "28800")))
    except ValueError:
        return 28800


def _b64(obj):
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()


def make_token(name, scopes, seconds):
    now = int(time.time())
    return "{}.{}.dev-unsigned".format(_b64({"alg": "none", "typ": "JWT"}),
                                       _b64({"name": name, "scope": scopes, "iat": now, "exp": now + seconds}))


# what ctrlX OS 4.6 answers to a wrong name or password (and to a body without them), X7 and X3, 2026-11-13
INVALID_CREDENTIALS = {"type": "BadRequest", "title": "HTTP client error", "status": 400, "detail": "Bad request (400)",
                       "mainDiagnosisCode": "080E0200", "detailedDiagnosisCode": "0C7A0202",
                       "dynamicDescription": "Invalid credentials"}


def login(body):
    """(status, body) for POST: 201 with a token for a dev user whose password is its name, else 400 like the device."""
    ok = isinstance(body, dict) and isinstance(body.get("name"), str) and isinstance(body.get("password"), str)
    name = body["name"] if ok else None
    if not ok or name not in USERS or body["password"] != name:
        return 400, dict(INVALID_CREDENTIALS)
    return 201, {"access_token": make_token(name, USERS[name], token_seconds()), "token_type": "Bearer"}
