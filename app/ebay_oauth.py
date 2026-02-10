from __future__ import annotations

import base64
import os
import time
from typing import Optional, Tuple

import requests

EBAY_ENV = os.getenv("EBAY_ENV", "PRODUCTION").upper().strip()
EBAY_CLIENT_ID = os.getenv("EBAY_CLIENT_ID") or ""
EBAY_CLIENT_SECRET = os.getenv("EBAY_CLIENT_SECRET") or ""
EBAY_MARKETPLACE = os.getenv("EBAY_MARKETPLACE", "EBAY_US").strip()

_TOKEN: Optional[str] = None
_TOKEN_EXP: float = 0.0

def _oauth_base() -> str:
    return "https://api.sandbox.ebay.com" if EBAY_ENV == "SANDBOX" else "https://api.ebay.com"

def _basic_auth_header() -> str:
    raw = f"{EBAY_CLIENT_ID}:{EBAY_CLIENT_SECRET}".encode("utf-8")
    return base64.b64encode(raw).decode("ascii")

def get_token() -> Tuple[str, str]:
    global _TOKEN, _TOKEN_EXP
    if not EBAY_CLIENT_ID or not EBAY_CLIENT_SECRET:
        raise RuntimeError("Missing EBAY_CLIENT_ID / EBAY_CLIENT_SECRET")

    now = time.time()
    if _TOKEN and now < (_TOKEN_EXP - 30):
        return _TOKEN, EBAY_MARKETPLACE

    url = _oauth_base() + "/identity/v1/oauth2/token"
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Authorization": "Basic " + _basic_auth_header(),
    }
    data = {
        "grant_type": "client_credentials",
        "scope": "https://api.ebay.com/oauth/api_scope",
    }
    r = requests.post(url, headers=headers, data=data, timeout=20)
    r.raise_for_status()
    payload = r.json()
    token = payload.get("access_token")
    if not token:
        raise RuntimeError("Failed to obtain OAuth token")
    _TOKEN = token
    _TOKEN_EXP = now + float(payload.get("expires_in", 7200))
    return _TOKEN, EBAY_MARKETPLACE

def browse_base() -> str:
    return _oauth_base() + "/buy/browse/v1"
