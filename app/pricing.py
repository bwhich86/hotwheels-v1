import os
import requests
from statistics import mean

EBAY_APP_ID = os.getenv('EBAY_APP_ID') or os.getenv('EBAY_CLIENT_ID')

class PriceLookupError(Exception):
    pass

def ebay_completed_avg_price(query: str, max_results: int = 30) -> tuple[float, str, int]:
    if not EBAY_APP_ID:
        raise PriceLookupError("EBAY_APP_ID not configured")

    url = "https://svcs.ebay.com/services/search/FindingService/v1"
    params = {
        "OPERATION-NAME": "findCompletedItems",
        "SERVICE-VERSION": "1.13.0",
        "SECURITY-APPNAME": EBAY_APP_ID,
        "RESPONSE-DATA-FORMAT": "JSON",
        "REST-PAYLOAD": "true",
        "keywords": query,
        "paginationInput.entriesPerPage": str(min(max_results, 100)),
        "itemFilter(0).name": "SoldItemsOnly",
        "itemFilter(0).value": "true",
        "sortOrder": "EndTimeSoonest",
    }

    r = requests.get(url, params=params, timeout=20)
    r.raise_for_status()
    data = r.json()

    items = data["findCompletedItemsResponse"][0]["searchResult"][0].get("item", [])
    prices = []
    currency = None
    for it in items:
        selling_status = it.get("sellingStatus", [{}])[0]
        cur_price = selling_status.get("currentPrice", [{}])[0]
        val = cur_price.get("__value__")
        cur = cur_price.get("@currencyId")
        if val is None:
            continue
        try:
            f = float(val)
            prices.append(f)
            currency = currency or cur
        except:
            continue

    if not prices:
        raise PriceLookupError("No sold-price samples found")

    return (mean(prices), currency or "USD", len(prices))

def build_query(brand: str | None, make: str | None, year: int | None, model_name: str | None, series: str | None, color: str | None) -> str:
    parts = []
    if brand:
        parts.append(brand.replace("_", " ").title())
    if make:
        parts.append(make)
    if year:
        parts.append(str(year))
    if model_name:
        parts.append(model_name)
    if series:
        parts.append(series)
    if color:
        parts.append(color)
    return " ".join(parts).strip()


def ebay_active_titles(query: str, max_results: int = 20) -> list[str]:
    """Return listing titles for active items (helps validate/normalize names)."""
    if not EBAY_APP_ID:
        raise PriceLookupError("EBAY_APP_ID not configured")

    url = "https://svcs.ebay.com/services/search/FindingService/v1"
    params = {
        "OPERATION-NAME": "findItemsAdvanced",
        "SERVICE-VERSION": "1.13.0",
        "SECURITY-APPNAME": EBAY_APP_ID,
        "RESPONSE-DATA-FORMAT": "JSON",
        "REST-PAYLOAD": "true",
        "keywords": query,
        "paginationInput.entriesPerPage": str(min(max_results, 100)),
        "sortOrder": "BestMatch",
    }

    r = requests.get(url, params=params, timeout=20)
    r.raise_for_status()
    data = r.json()
    items = data.get("findItemsAdvancedResponse", [{}])[0].get("searchResult", [{}])[0].get("item", [])

    titles: list[str] = []
    for it in items:
        t = it.get("title")
        if t and isinstance(t, str):
            titles.append(t.strip())
    return titles[:max_results]
