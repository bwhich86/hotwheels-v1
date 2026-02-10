from __future__ import annotations

import re
import base64
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import re
import base64
import requests

from .ebay_oauth import browse_base, get_token, EBAY_ENV

@dataclass
class EbayListing:
    title: str
    item_id: str
    web_url: str
    price: Optional[float]
    currency: Optional[str]

def search_listings(query: str, limit: int = 20) -> List[EbayListing]:
    token, marketplace = get_token()
    url = browse_base() + "/item_summary/search"
    headers = {
        "Authorization": f"Bearer {token}",
        "X-EBAY-C-MARKETPLACE-ID": marketplace,
        "Accept": "application/json",
    }
    params = {"q": query, "limit": str(min(max(limit, 1), 50))}
    r = requests.get(url, headers=headers, params=params, timeout=20)
    r.raise_for_status()
    data = r.json()
    out: List[EbayListing] = []
    for it in (data.get("itemSummaries") or []):
        try:
            title = (it.get("title") or "").strip()
            item_id = (it.get("itemId") or "").strip()
            web = (it.get("itemWebUrl") or "").strip()
            price_obj = it.get("price") or {}
            price = float(price_obj.get("value")) if price_obj.get("value") is not None else None
            cur = price_obj.get("currency")
            if title and item_id and web:
                out.append(EbayListing(title=title, item_id=item_id, web_url=web, price=price, currency=cur))
        except Exception:
            continue
    return out


def search_by_image_bytes(image_bytes: bytes, limit: int = 20) -> List[EbayListing]:
    """Image search via Browse API. Note: eBay docs state this is NOT supported in Sandbox."""
    if EBAY_ENV == "SANDBOX":
        raise RuntimeError("eBay search_by_image is not supported in Sandbox; use PRODUCTION keys for image search")
    token, marketplace = get_token()
    url = browse_base() + "/item_summary/search_by_image"
    headers = {
        "Authorization": f"Bearer {token}",
        "X-EBAY-C-MARKETPLACE-ID": marketplace,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    b64 = base64.b64encode(image_bytes).decode("ascii")
    payload = {"image": b64}
    params = {"limit": str(min(max(limit, 1), 200))}
    r = requests.post(url, headers=headers, params=params, json=payload, timeout=25)
    r.raise_for_status()
    data = r.json()
    out: List[EbayListing] = []
    for it in (data.get("itemSummaries") or []):
        try:
            title = (it.get("title") or "").strip()
            item_id = (it.get("itemId") or "").strip()
            web = (it.get("itemWebUrl") or "").strip()
            price_obj = it.get("price") or {}
            price = float(price_obj.get("value")) if price_obj.get("value") is not None else None
            cur = price_obj.get("currency")
            if title and item_id and web:
                out.append(EbayListing(title=title, item_id=item_id, web_url=web, price=price, currency=cur))
        except Exception:
            continue
    return out

def search_by_image_file(path: str, limit: int = 20) -> List[EbayListing]:
    with open(path, "rb") as f:
        return search_by_image_bytes(f.read(), limit=limit)

def market_price_from_active(listings: List[EbayListing]) -> Tuple[Optional[float], Optional[str], int]:
    prices = [l.price for l in listings if isinstance(l.price, (int, float))]
    if not prices:
        return None, None, 0
    prices = sorted([float(p) for p in prices])
    med = prices[len(prices)//2]
    cur = next((l.currency for l in listings if l.currency), None)
    return float(round(med, 2)), cur, len(prices)

_COLOR_WORDS = [
    "black","white","gray","grey","silver","gold","red","blue","green","yellow","orange","purple","pink",
    "brown","tan","teal","turquoise","maroon","chrome","copper","bronze"
]

def infer_fields_from_title(title: str) -> Dict[str, Any]:
    t = title.strip()
    low = t.lower()

    years = re.findall(r"\b(19\d{2}|20\d{2})\b", t)
    year = None
    for y in years:
        yi = int(y)
        if 1950 <= yi <= 2035:
            year = yi
            break

    brand = None
    if "hot wheels" in low:
        brand = "Hot Wheels"
    elif "matchbox" in low:
        brand = "Matchbox"
    elif "greenlight" in low:
        brand = "GreenLight"
    elif "m2" in low or "m2 machines" in low:
        brand = "M2 Machines"

    package_type = "single"
    if "rlc" in low or "red line club" in low:
        package_type = "rlc"
    elif "5 pack" in low or "5-pack" in low or "five pack" in low:
        package_type = "5-pack"
    elif "team transport" in low:
        package_type = "team transport"

    series = None
    for s in ["super treasure hunt","sth","treasure hunt","th","premium","car culture","boulevard","retro entertainment","fast & furious","hollywood"]:
        if s in low:
            series = s.upper() if s in ["sth","th"] else s.title()
            break

    color = None
    for c in _COLOR_WORDS:
        if re.search(rf"\b{re.escape(c)}\b", low):
            color = "gray" if c == "grey" else c
            break

    noise = ["hot wheels","matchbox","greenlight","m2","m2 machines","1:64","1/64","diecast","sealed","new","rare","lot","carded","blister","mint","nib","chase"]
    model = t
    for n in noise:
        model = re.sub(re.escape(n), "", model, flags=re.IGNORECASE)
    model = re.sub(r"\s+", " ", model).strip(" -|")

    return {
        "brand": brand,
        "package_type": package_type,
        "series": series,
        "color": color,
        "year": year,
        "model_name": model if model else None,
    }
