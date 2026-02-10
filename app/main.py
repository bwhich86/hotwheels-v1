import uuid
import csv
import os
import re
import pathlib
import hashlib
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import select, text

from .db import Base, engine, get_db
from .migrate import ensure_schema
from .models import Item, Photo, CatalogItem
from .schemas import ItemOut, ItemUpdate, UploadResult, ValuationOut, AnalyzeOut, CatalogItemOut, MatchOut, EbayOut, EbayAutofillOut, EbayListingOut
from .duplicate import compute_phash, is_duplicate
from .color import suggest_color
from .pricing import build_query, PriceLookupError, ebay_completed_avg_price
from .ebay_oauth import EBAY_ENV
from .ebay_browse import search_listings, search_by_image_file, market_price_from_active, infer_fields_from_title
from .backup import export_zip_bytes, import_zip
from .vision import extract_text_and_barcodes
from .catalog import detect_brand_and_package, build_search_query, make_catalog_key
from .matcher import search_catalog

DATA_DIR = Path("./data")
IMG_DIR = DATA_DIR / "images"
IMG_DIR.mkdir(parents=True, exist_ok=True)

Base.metadata.create_all(bind=engine)
ensure_schema(engine)

app = FastAPI(title="Die-cast Inventory (Photo + Catalog Matching)")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.mount("/images", StaticFiles(directory=str(IMG_DIR)), name="images")

# --- eBay Notifications endpoint (required for Marketplace Account Deletion compliance) ---
# eBay will validate this endpoint by sending:
#   GET <endpoint>?challenge_code=...
# We must return: {"challengeResponse": sha256(challenge_code + verification_token + endpoint)}
# See eBay docs for details.
@app.get("/api/ebay/notifications")
@app.get("/api/ebay/notifications/")
async def ebay_notifications_challenge(request: Request, challenge_code: str = Query(..., alias="challenge_code")):
    verification_token = os.getenv("EBAY_NOTIFICATION_VERIFICATION_TOKEN") or os.getenv("EBAY_VERIFICATION_TOKEN")
    if not verification_token:
        raise HTTPException(status_code=500, detail="Missing EBAY_NOTIFICATION_VERIFICATION_TOKEN env var")

    # IMPORTANT: This must exactly match the endpoint URL you entered in the eBay developer portal (no query string).
    endpoint = os.getenv("EBAY_NOTIFICATION_ENDPOINT")
    if not endpoint:
        endpoint = str(request.url).split("?", 1)[0]

    digest = hashlib.sha256((challenge_code + verification_token + endpoint).encode("utf-8")).hexdigest()
    return JSONResponse({"challengeResponse": digest})

@app.post("/api/ebay/notifications")
@app.post("/api/ebay/notifications/")
async def ebay_notifications_receiver(payload: dict):
    # For now we simply acknowledge receipt. If you ever store eBay user data,
    # you must delete it when receiving MARKETPLACE_ACCOUNT_DELETION notifications.
    return JSONResponse({"status": "ok"})

@app.get("/", response_class=HTMLResponse)
def home():
    return Path("app/static/index.html").read_text(encoding="utf-8")

def item_to_out(item: Item) -> ItemOut:
    # Determine front/back images from photo roles (fallback: first photo is front)
    front = None
    back = None
    photos_sorted = list(item.photos or [])
    # stable order
    photos_sorted.sort(key=lambda p: p.id or 0)

    for p in photos_sorted:
        role = (getattr(p, "role", None) or "").lower()
        if role == "front" and not front:
            front = p.path
        elif role == "back" and not back:
            back = p.path

    # fallback if roles not set
    if not front and photos_sorted:
        front = photos_sorted[0].path
    if not back and len(photos_sorted) > 1:
        back = photos_sorted[1].path

    return ItemOut(
        id=item.id,
        display_name=getattr(item, "display_name", None),
        brand=item.brand,
        package_type=item.package_type,
        catalog_key=item.catalog_key,
        make=item.make,
        year=item.year,
        model_name=item.model_name,
        series=item.series,
        color=item.color,
        qty=item.qty,
        avg_sold_price=item.avg_sold_price,
        unit_value=getattr(item, "unit_value", None),
        currency=item.currency,
        last_price_check_utc=item.last_price_check_utc,
        ebay_title=getattr(item, "ebay_title", None),
        ebay_url=getattr(item, "ebay_url", None),
        ebay_item_id=getattr(item, "ebay_item_id", None),
        notes=item.notes,
        photos=[{"id": p.id, "path": p.path, "phash": p.phash} for p in photos_sorted],
        image_url_front=front,
        image_url_back=back,
    )

def catalog_to_out(c: CatalogItem) -> CatalogItemOut:
    return CatalogItemOut(
        catalog_key=c.catalog_key,
        brand=c.brand,
        package_type=c.package_type,
        line=c.line,
        product_name=c.product_name,
        vehicle_name=c.vehicle_name,
        year=c.year,
        series=c.series,
        assortment_no=c.assortment_no,
        item_no=c.item_no,
        scale=c.scale,
        colorway=c.colorway,
        notes=c.notes,
    )

@app.post("/api/upload", response_model=UploadResult)
async def upload_photo(file: UploadFile = File(...), db: Session = Depends(get_db), item_id: int | None = None, role: str = 'front'):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Upload an image file")

    ext = (Path(file.filename).suffix or ".jpg").lower()
    name = f"{uuid.uuid4().hex}{ext}"
    out_path = IMG_DIR / name

    content = await file.read()
    out_path.write_bytes(content)

    phash = compute_phash(str(out_path))
    color_guess = suggest_color(str(out_path))

    # If item_id is provided, attach this photo to that item (e.g., back photo) and do not change qty.
    if item_id is not None:
        item = db.get(Item, item_id)
        if not item:
            raise HTTPException(status_code=404, detail='Item not found')
        db.add(Photo(item_id=item.id, path=f"/images/{name}", phash=phash, role=role))
        # optionally fill missing color from back photo
        if not item.color and color_guess:
            item.color = color_guess
        db.commit()
        db.refresh(item)
        return UploadResult(created_item_id=item.id, duplicate_of_item_id=None, qty_after=item.qty, color_suggested=color_guess, photo_role=role)

    # duplicate detection by pHash
    existing_photos = db.execute(select(Photo)).scalars().all()
    dup_item_id = None
    for p in existing_photos:
        if is_duplicate(phash, p.phash, threshold=6):
            dup_item_id = p.item_id
            break

    if dup_item_id is not None:
        item = db.get(Item, dup_item_id)
        if not item:
            raise HTTPException(status_code=500, detail="Duplicate item record not found")

        item.qty += 1
        db.add(Photo(item_id=item.id, path=f"/images/{name}", phash=phash, role=role))
        if not item.color and color_guess:
            item.color = color_guess
        db.commit()
        db.refresh(item)
        return UploadResult(created_item_id=item.id, duplicate_of_item_id=item.id, qty_after=item.qty, color_suggested=color_guess, photo_role=role)

    # new item
    item = Item(qty=1, color=color_guess)
    db.add(item)
    db.flush()
    db.add(Photo(item_id=item.id, path=f"/images/{name}", phash=phash, role=role))
    db.commit()
    db.refresh(item)
    return UploadResult(created_item_id=item.id, duplicate_of_item_id=None, qty_after=item.qty, color_suggested=color_guess, photo_role=role)

@app.get("/api/items", response_model=list[ItemOut])
def list_items(
    db: Session = Depends(get_db),
    q: str | None = Query(default=None),
    brand: str | None = None,
    package_type: str | None = None,
    make: str | None = None,
    series: str | None = None,
    color: str | None = None,
):
    stmt = select(Item).order_by(Item.id.desc())
    if brand:
        stmt = stmt.where(Item.brand == brand)
    if package_type:
        stmt = stmt.where(Item.package_type == package_type)
    if make:
        stmt = stmt.where(Item.make == make)
    if series:
        stmt = stmt.where(Item.series == series)
    if color:
        stmt = stmt.where(Item.color == color)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            (Item.model_name.ilike(like)) |
            (Item.series.ilike(like)) |
            (Item.make.ilike(like)) |
            (Item.brand.ilike(like)) |
            (Item.display_name.ilike(like)) |
            (Item.ebay_title.ilike(like)) |
            (Item.notes.ilike(like))
        )

    items = db.execute(stmt).scalars().unique().all()
    for it in items:
        _ = it.photos
    return [item_to_out(it) for it in items]

@app.patch("/api/items/{item_id}", response_model=ItemOut)
def update_item(item_id: int, patch: ItemUpdate, db: Session = Depends(get_db)):
    item = db.get(Item, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")

    data = patch.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(item, k, v)

    db.commit()
    db.refresh(item)
    _ = item.photos
    return item_to_out(item)

@app.get("/api/valuation", response_model=ValuationOut)
def valuation(db: Session = Depends(get_db)):
    items = db.execute(select(Item)).scalars().all()
    total_items = len(items)
    total_qty = sum(i.qty for i in items)
    currency = next((i.currency for i in items if i.currency), None)
    total_value = 0.0
    for i in items:
        unit = getattr(i, "unit_value", None)
        if unit is None:
            unit = i.avg_sold_price
        if unit is not None:
            total_value += float(unit) * i.qty
    return ValuationOut(total_items=total_items, total_qty=total_qty, total_value=round(total_value, 2), currency=currency)

@app.post("/api/items/{item_id}/price/refresh", response_model=ItemOut)
def refresh_price(item_id: int, db: Session = Depends(get_db)):
    item = db.get(Item, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")

    query = build_query(item.brand, item.make, item.year, item.model_name, item.series, item.color).strip()
    if not query:
        raise HTTPException(status_code=400, detail="Not enough info to price this item yet. Add brand/make/model (or run eBay autofill) first.")

    # Prefer SOLD average when EBAY_APP_ID/ClientID is available (Finding API), else fall back to active-listing median (Browse API).
    avg = None
    currency = None
    sample_count = 0

    # Try sold prices (Finding API)
    try:
        avg_sold, cur_sold, n_sold = ebay_completed_avg_price(query=query, max_results=35)
        avg, currency, sample_count = avg_sold, cur_sold, n_sold
    except PriceLookupError:
        # No AppID configured -> ignore and fall back to active listings
        pass
    except Exception as e:
        # If sold lookup fails for other reasons, still fall back to active listings
        pass

    # Fallback: active listings median price (Browse API)
    if avg is None:
        try:
            listings = search_listings(query=query, limit=35)
            avg_active, cur_active, n_active = market_price_from_active(listings)
            if avg_active is None:
                raise PriceLookupError("No prices found in active listings")
            avg, currency, sample_count = avg_active, cur_active, n_active
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Pricing lookup failed: {e}")

    item.avg_sold_price = round(float(avg), 2)
    # If the user hasn't set a manual unit value yet, initialize it from the latest lookup.
    if getattr(item, "unit_value", None) is None:
        item.unit_value = item.avg_sold_price
    item.currency = currency or item.currency or "USD"
    item.last_price_check_utc = __import__("datetime").datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    db.commit()
    db.refresh(item)
    _ = item.photos
    return item_to_out(item)

# --- Export/Import ---
@app.get("/api/export")
def export_database(db: Session = Depends(get_db)):
    zip_bytes, filename = export_zip_bytes(db=db, img_dir=IMG_DIR)
    return StreamingResponse(iter([zip_bytes]), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{filename}"'})

@app.post("/api/import")
async def import_database(
    file: UploadFile = File(...),
    strategy: str = Query(default="skip_duplicates", description="skip_duplicates|increment_qty|always_create"),
    db: Session = Depends(get_db),
):
    if not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Upload a .zip export file")
    zip_bytes = await file.read()
    try:
        summary = import_zip(db=db, img_dir=IMG_DIR, zip_bytes=zip_bytes, strategy=strategy)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Import failed: {e}")
    return summary

# --- Catalog import/search ---
@app.post("/api/catalog/import")
async def import_catalog_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Upload a .csv file")

    content = (await file.read()).decode("utf-8", errors="ignore").splitlines()
    reader = csv.DictReader(content)
    inserted = 0
    for row in reader:
        brand = (row.get("brand") or "").strip() or None
        package_type = (row.get("package_type") or "").strip() or None
        line = (row.get("line") or "").strip() or None
        product_name = (row.get("product_name") or "").strip() or None
        vehicle_name = (row.get("vehicle_name") or "").strip() or None
        year = row.get("year")
        try:
            year_i = int(year) if year and str(year).strip() else None
        except:
            year_i = None
        series = (row.get("series") or "").strip() or None
        assortment_no = (row.get("assortment_no") or "").strip() or None
        item_no = (row.get("item_no") or "").strip() or None
        scale = (row.get("scale") or "").strip() or None
        colorway = (row.get("colorway") or "").strip() or None
        notes = (row.get("notes") or "").strip() or None

        ck = make_catalog_key(brand, product_name, vehicle_name, year_i, item_no, assortment_no, scale)
        existing = db.execute(select(CatalogItem).where(CatalogItem.catalog_key == ck)).scalars().first()
        if existing:
            continue

        db.add(CatalogItem(
            catalog_key=ck,
            brand=brand,
            package_type=package_type,
            line=line,
            product_name=product_name,
            vehicle_name=vehicle_name,
            year=year_i,
            series=series,
            assortment_no=assortment_no,
            item_no=item_no,
            scale=scale,
            colorway=colorway,
            notes=notes,
        ))
        inserted += 1

    db.commit()

    # Refresh FTS index if present
    try:
        db.execute(text("DELETE FROM catalog_fts;"))
        db.execute(text("""
            INSERT INTO catalog_fts(catalog_key, brand, package_type, line, product_name, vehicle_name, series, assortment_no, item_no, scale, colorway)
            SELECT catalog_key, brand, package_type, line, product_name, vehicle_name, series, assortment_no, item_no, scale, colorway
            FROM catalog_items;
        """))
        db.commit()
    except Exception:
        pass

    return {"inserted": inserted}

@app.get("/api/catalog/search", response_model=list[CatalogItemOut])
def catalog_search(q: str = "", brand: str | None = None, db: Session = Depends(get_db)):
    results = search_catalog(db, q, brand=brand, limit=15)
    return [catalog_to_out(r) for r in results]

# --- Analyze + match suggestion ---
@app.post("/api/items/{item_id}/suggest_matches", response_model=MatchOut)
def suggest_matches(item_id: int, db: Session = Depends(get_db)):
    item = db.get(Item, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")

    # Use first photo for analysis
    if not item.photos:
        _ = item.photos
    if not item.photos:
        raise HTTPException(status_code=400, detail="Item has no photos")

    photo = item.photos[0]
    fname = photo.path.replace("/images/", "").lstrip("/").strip()
    img_path = str(IMG_DIR / fname)

    vision = extract_text_and_barcodes(img_path)
    detected_brand, detected_pkg = detect_brand_and_package(vision.extracted_text)

    analysis = AnalyzeOut(
        ocr_enabled=vision.ocr_enabled,
        barcode_enabled=vision.barcode_enabled,
        extracted_text=vision.extracted_text,
        barcodes=vision.barcodes,
        detected_brand=detected_brand,
        detected_package_type=detected_pkg,
    )

    # Auto-fill brand/package_type if empty (non-destructive)
    if not item.brand and detected_brand:
        item.brand = detected_brand
    if not item.package_type and detected_pkg:
        item.package_type = detected_pkg
    db.commit()

    query = build_search_query(vision.extracted_text, vision.barcodes)
    matches = search_catalog(db, query=query, brand=item.brand or detected_brand, limit=10)

    ebay_block = None
    ebay_autofill = None
    ebay_matches = []
    try:
        # Build a robust query: prefer item fields (if already known), then barcodes, then OCR text.
        q_parts: list[str] = []
        for v in [item.brand or detected_brand, item.make, str(item.year) if item.year else None, item.model_name, item.series, item.color]:
            if v:
                q_parts.append(str(v).replace("_", " "))

        if vision.barcodes:
            q_parts.extend(vision.barcodes[:2])

        q_parts.extend((vision.extracted_text or [])[:10])
        ebay_query = " ".join([p for p in q_parts if p]).strip()
        # Sanitize/cap query so requests never fail on OCR junk characters
        ebay_query = re.sub(r"[^0-9A-Za-z \-\+\#\&\(\)\[\]\,\.\/\:]", " ", ebay_query)
        ebay_query = re.sub(r"\s+", " ", ebay_query).strip()[:180]

        if ebay_query:
            listings = []
            # Prefer eBay image search when available (PRODUCTION only). Fallback to keyword search.
            if os.path.exists(img_path):
                try:
                    listings = search_by_image_file(img_path, limit=25)
                except Exception:
                    listings = search_listings(ebay_query, limit=25)
            else:
                listings = search_listings(ebay_query, limit=25)
            mp, cur, n = market_price_from_active(listings)
            top_titles = [l.title for l in listings[:10]]
            ebay_matches = [EbayListingOut(title=l.title, url=l.web_url, price=l.price, currency=l.currency, item_id=l.item_id) for l in listings[:10]]
            ebay_block = EbayOut(
                enabled=True,
                query=ebay_query,
                avg_sold_price=mp,
                currency=cur,
                sample_count=n,
                top_titles=top_titles,
            )

            if listings:
                best = listings[0]
                inf = infer_fields_from_title(best.title)
                conf = 0.55 + (0.15 if vision.barcodes else 0.0) + (0.10 if (inf.get("brand") or detected_brand) else 0.0) + (0.05 if inf.get("year") else 0.0)
                if conf > 0.95:
                    conf = 0.95

                ebay_autofill = EbayAutofillOut(
                    enabled=True,
                    best_title=best.title,
                    best_url=best.web_url,
                    suggested_brand=inf.get("brand") or detected_brand,
                    suggested_package_type=inf.get("package_type"),
                    suggested_year=inf.get("year"),
                    suggested_model_name=inf.get("model_name"),
                    suggested_series=inf.get("series"),
                    suggested_color=inf.get("color"),
                    confidence=conf,
                )
        else:
            ebay_block = EbayOut(enabled=False, query=ebay_query, error='Empty/invalid eBay query after OCR sanitization')
            ebay_autofill = EbayAutofillOut(enabled=False)
    except Exception as e:
        ebay_block = EbayOut(enabled=False, query=ebay_query if 'ebay_query' in locals() else None, error=str(e)[:220])
        ebay_autofill = EbayAutofillOut(enabled=False)

    return MatchOut(
        analysis=analysis,
        matches=[catalog_to_out(m) for m in matches],
        ebay=ebay_block,
        ebay_autofill=ebay_autofill,
        ebay_matches=ebay_matches,
    )

@app.post("/api/items/{item_id}/confirm_match/{catalog_key}", response_model=ItemOut)
def confirm_match(item_id: int, catalog_key: str, db: Session = Depends(get_db)):
    item = db.get(Item, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")

    cat = db.execute(select(CatalogItem).where(CatalogItem.catalog_key == catalog_key)).scalars().first()
    if not cat:
        raise HTTPException(status_code=404, detail="Catalog item not found")

    item.catalog_key = cat.catalog_key

    # Fill fields (overwrite only if empty)
    if not item.brand and cat.brand:
        item.brand = cat.brand
    if not item.package_type and cat.package_type:
        item.package_type = cat.package_type

    if not item.year and cat.year:
        item.year = cat.year
    if not item.series and cat.series:
        item.series = cat.series

    # Prefer vehicle_name as model_name; product_name goes into notes if model_name already set
    if not item.model_name and cat.vehicle_name:
        item.model_name = cat.vehicle_name
    if not item.model_name and cat.product_name:
        item.model_name = cat.product_name

    if cat.line and not item.notes:
        item.notes = cat.line
    elif cat.line and item.notes and cat.line.lower() not in item.notes.lower():
        item.notes = (item.notes + " | " + cat.line).strip(" |")

    db.commit()
    db.refresh(item)
    _ = item.photos
    return item_to_out(item)


@app.get('/api/version')
def api_version():
    return {'version': 'whichwheels-v6-front-back-delete', 'deployed': True}


@app.get("/api/ebay/status")
def ebay_status():
    return {
        "env": os.getenv("EBAY_ENV", "PRODUCTION").upper().strip(),
        "marketplace": os.getenv("EBAY_MARKETPLACE", "EBAY_US").strip(),
        "keys_present": bool(os.getenv("EBAY_CLIENT_ID")) and bool(os.getenv("EBAY_CLIENT_SECRET")),
        "image_search_supported": (os.getenv("EBAY_ENV", "PRODUCTION").upper().strip() != "SANDBOX"),
    }



@app.delete("/api/items/{item_id}")
def delete_item(item_id: int, db=Depends(get_db)):
    item = db.query(Item).filter(Item.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")

    # delete images from disk if present
    for p in [getattr(item, "image_path_front", None), getattr(item, "image_path_back", None), getattr(item, "image_path", None)]:
        try:
            if p and os.path.exists(p):
                os.remove(p)
        except Exception:
            pass

    db.delete(item)
    db.commit()
    return {"ok": True}


@app.get("/api/ebay/ping")
def ebay_ping():
    """Validate eBay credentials/connectivity by making a tiny search."""
    try:
        listings = search_listings("hot wheels", limit=3)
        return {"ok": True, "sample_titles": [l.title for l in listings], "count": len(listings)}
    except Exception as e:
        return {"ok": False, "error": str(e)[:400]}
