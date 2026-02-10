import io
import json
import shutil
import tempfile
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session
from sqlalchemy import select

from .models import Item, Photo, CatalogItem
from .duplicate import compute_phash

def _photo_abs_path(photo_path: str, img_dir: Path) -> Path:
    fname = photo_path.replace("/images/", "").lstrip("/").strip()
    return img_dir / fname

def export_zip_bytes(db: Session, img_dir: Path) -> tuple[bytes, str]:
    items = db.execute(select(Item).order_by(Item.id.asc())).scalars().unique().all()
    for it in items:
        _ = it.photos

    catalog = db.execute(select(CatalogItem).order_by(CatalogItem.id.asc())).scalars().all()

    manifest: dict[str, Any] = {
        "version": 3,
        "exported_utc": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "catalog_items": [],
        "items": []
    }

    for c in catalog:
        manifest["catalog_items"].append({
            "catalog_key": c.catalog_key,
            "brand": c.brand,
            "package_type": c.package_type,
            "line": c.line,
            "product_name": c.product_name,
            "vehicle_name": c.vehicle_name,
            "year": c.year,
            "series": c.series,
            "assortment_no": c.assortment_no,
            "item_no": c.item_no,
            "scale": c.scale,
            "colorway": c.colorway,
            "notes": c.notes,
        })

    for it in items:
        manifest["items"].append({
            "display_name": getattr(it, "display_name", None),
            "brand": it.brand,
            "package_type": it.package_type,
            "catalog_key": it.catalog_key,
            "make": it.make,
            "year": it.year,
            "model_name": it.model_name,
            "series": it.series,
            "color": it.color,
            "qty": it.qty,
            "avg_sold_price": it.avg_sold_price,
            "unit_value": getattr(it, "unit_value", None),
            "currency": it.currency,
            "last_price_check_utc": it.last_price_check_utc,
            "ebay_title": getattr(it, "ebay_title", None),
            "ebay_url": getattr(it, "ebay_url", None),
            "ebay_item_id": getattr(it, "ebay_item_id", None),
            "notes": it.notes,
            "photos": [{"path": p.path, "phash": p.phash} for p in it.photos],
        })

    buf = io.BytesIO()
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"hotwheels_export_{ts}.zip"

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2))

        added = set()
        for it in items:
            for p in it.photos:
                abs_path = _photo_abs_path(p.path, img_dir)
                if abs_path.exists() and abs_path.is_file():
                    arcname = f"images/{abs_path.name}"
                    if arcname not in added:
                        z.write(abs_path, arcname=arcname)
                        added.add(arcname)

    return buf.getvalue(), filename

def import_zip(
    db: Session,
    img_dir: Path,
    zip_bytes: bytes,
    strategy: str = "skip_duplicates",
) -> dict[str, int]:
    if strategy not in {"skip_duplicates", "increment_qty", "always_create"}:
        raise ValueError("Invalid strategy")

    summary = {
        "created_items": 0,
        "merged_items": 0,
        "skipped_items": 0,
        "imported_photos": 0,
        "skipped_photos": 0,
        "imported_catalog": 0,
    }

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        zpath = td_path / "import.zip"
        zpath.write_bytes(zip_bytes)

        with zipfile.ZipFile(zpath, "r") as z:
            z.extractall(td_path)

        manifest_path = td_path / "manifest.json"
        if not manifest_path.exists():
            raise ValueError("manifest.json not found in zip")

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        items = manifest.get("items", [])
        catalog_items = manifest.get("catalog_items", [])

        # Import catalog snapshot first (upsert by catalog_key)
        for c in catalog_items:
            ck = c.get("catalog_key")
            if not ck:
                continue
            existing = db.execute(select(CatalogItem).where(CatalogItem.catalog_key == ck)).scalars().first()
            if existing:
                continue
            db.add(CatalogItem(
                catalog_key=ck,
                brand=c.get("brand"),
                package_type=c.get("package_type"),
                line=c.get("line"),
                product_name=c.get("product_name"),
                vehicle_name=c.get("vehicle_name"),
                year=c.get("year"),
                series=c.get("series"),
                assortment_no=c.get("assortment_no"),
                item_no=c.get("item_no"),
                scale=c.get("scale"),
                colorway=c.get("colorway"),
                notes=c.get("notes"),
            ))
            summary["imported_catalog"] += 1
        db.commit()

        # existing phash -> item id for duplicate decisions
        from .models import Photo, Item
        existing_photos = db.execute(select(Photo)).scalars().all()
        phash_to_item: dict[str, int] = {p.phash: p.item_id for p in existing_photos}

        for it in items:
            photos = it.get("photos", [])
            photo_hashes = [p.get("phash") for p in photos if p.get("phash")]

            matched_item_id = None
            for h in photo_hashes:
                if h in phash_to_item:
                    matched_item_id = phash_to_item[h]
                    break

            if matched_item_id is not None and strategy != "always_create":
                if strategy == "skip_duplicates":
                    summary["skipped_items"] += 1
                    continue

                if strategy == "increment_qty":
                    existing_item = db.get(Item, matched_item_id)
                    if existing_item:
                        existing_item.qty += int(it.get("qty") or 1)
                        summary["merged_items"] += 1
                        db.commit()
                    else:
                        summary["skipped_items"] += 1
                    continue

            # Create new item
            new_item = Item(
                display_name=it.get("display_name"),
                brand=it.get("brand"),
                package_type=it.get("package_type"),
                catalog_key=it.get("catalog_key"),
                make=it.get("make"),
                year=it.get("year"),
                model_name=it.get("model_name"),
                series=it.get("series"),
                color=it.get("color"),
                qty=int(it.get("qty") or 1),
                avg_sold_price=it.get("avg_sold_price"),
                unit_value=it.get("unit_value"),
                currency=it.get("currency"),
                last_price_check_utc=it.get("last_price_check_utc"),
                ebay_title=it.get("ebay_title"),
                ebay_url=it.get("ebay_url"),
                ebay_item_id=it.get("ebay_item_id"),
                notes=it.get("notes"),
            )
            db.add(new_item)
            db.flush()

            for p in photos:
                old_path = p.get("path")
                if not old_path:
                    continue
                fname = old_path.replace("/images/", "").lstrip("/").strip()
                src = td_path / "images" / fname
                if not src.exists():
                    summary["skipped_photos"] += 1
                    continue

                ext = src.suffix.lower() or ".jpg"
                new_name = f"{uuid.uuid4().hex}{ext}"
                dst = img_dir / new_name
                shutil.copy2(src, dst)

                phash = compute_phash(str(dst))
                phash_to_item[phash] = new_item.id

                db.add(Photo(
                    item_id=new_item.id,
                    path=f"/images/{new_name}",
                    phash=phash,
                ))
                summary["imported_photos"] += 1

            db.commit()
            summary["created_items"] += 1

    return summary
