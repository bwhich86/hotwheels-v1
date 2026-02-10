from __future__ import annotations

import hashlib
import re
from typing import Optional, Dict, Any, List

BRAND_HINTS = [
    ("hot_wheels", [r"hot\s*wheels", r"hw\b", r"mattel"]),
    ("rlc", [r"red\s*line\s*club", r"\brlc\b"]),
    ("m2", [r"\bm2\b", r"m2\s*machines"]),
    ("greenlight", [r"green\s*light", r"greenlight"]),
    ("jada", [r"\bjada\b", r"jada\s*toys"]),
]

def normalize_text(lines: List[str]) -> str:
    s = " ".join(lines).lower()
    s = re.sub(r"[^a-z0-9:/\-\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s

def detect_brand_and_package(lines: List[str]) -> tuple[Optional[str], Optional[str]]:
    txt = normalize_text(lines)

    detected_brand: Optional[str] = None
    detected_pkg: Optional[str] = None

    # brand
    for b, pats in BRAND_HINTS:
        for p in pats:
            if re.search(p, txt):
                detected_brand = b
                break
        if detected_brand:
            break

    # package type heuristics
    if re.search(r"\b5\s*pack\b|\b5\-pack\b|\b5pk\b", txt):
        detected_pkg = "multi_pack"
    elif re.search(r"\brlc\b|red\s*line\s*club", txt):
        detected_pkg = "rlc"
        if detected_brand is None:
            detected_brand = "hot_wheels"
    elif re.search(r"\bcar\s*culture\b|\bpremium\b", txt):
        detected_pkg = "premium_blister"
    else:
        detected_pkg = "single_blister"

    # If brand is explicitly RLC, normalize to hot_wheels brand but keep pkg rlc
    if detected_brand == "rlc":
        detected_brand = "hot_wheels"
        detected_pkg = "rlc"

    return detected_brand, detected_pkg

def make_catalog_key(
    brand: Optional[str],
    product_name: Optional[str],
    vehicle_name: Optional[str],
    year: Optional[int],
    item_no: Optional[str],
    assortment_no: Optional[str],
    scale: Optional[str],
) -> str:
    # Stable key: prefer item_no/assortment_no when present
    parts = [
        (brand or "").strip().lower(),
        (item_no or "").strip().lower(),
        (assortment_no or "").strip().lower(),
        str(year or "").strip(),
        (scale or "").strip().lower(),
        (product_name or "").strip().lower(),
        (vehicle_name or "").strip().lower(),
    ]
    raw = "|".join(parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()

def build_search_query(lines: List[str], barcodes: List[str]) -> str:
    # Keep words that help matching; include barcode strings
    txt = normalize_text(lines)
    # add barcodes as tokens
    if barcodes:
        txt = txt + " " + " ".join([b.lower() for b in barcodes])
    return txt.strip()
