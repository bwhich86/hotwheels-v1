from __future__ import annotations

from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import text, select

from .models import CatalogItem

def _fts_available(db: Session) -> bool:
    try:
        db.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='catalog_fts'"))
        return True
    except Exception:
        return False

def search_catalog(db: Session, query: str, brand: Optional[str] = None, limit: int = 10) -> List[CatalogItem]:
    query = (query or "").strip()
    if not query:
        stmt = select(CatalogItem).order_by(CatalogItem.id.desc()).limit(limit)
        if brand:
            stmt = stmt.where(CatalogItem.brand == brand)
        return list(db.execute(stmt).scalars().all())

    # Prefer FTS5
    try:
        # Basic tokenization: replace quotes, collapse whitespace, allow prefix matches
        q = query.replace('"', ' ').strip()
        q = " ".join([t for t in q.split() if len(t) >= 2])
        if not q:
            q = query[:64]

        if brand:
            # run fts then filter by brand in join
            rows = db.execute(text("""
                SELECT c.id
                FROM catalog_fts f
                JOIN catalog_items c ON c.catalog_key = f.catalog_key
                WHERE catalog_fts MATCH :q AND c.brand = :brand
                ORDER BY bm25(catalog_fts) ASC
                LIMIT :lim
            """), {"q": q, "brand": brand, "lim": limit}).fetchall()
        else:
            rows = db.execute(text("""
                SELECT c.id
                FROM catalog_fts f
                JOIN catalog_items c ON c.catalog_key = f.catalog_key
                WHERE catalog_fts MATCH :q
                ORDER BY bm25(catalog_fts) ASC
                LIMIT :lim
            """), {"q": q, "lim": limit}).fetchall()

        ids = [r[0] for r in rows]
        if not ids:
            return []

        items = db.execute(select(CatalogItem).where(CatalogItem.id.in_(ids))).scalars().all()
        # preserve order
        by_id = {i.id: i for i in items}
        return [by_id[i] for i in ids if i in by_id]
    except Exception:
        # Fallback: LIKE over a few fields
        like = f"%{query}%"
        stmt = select(CatalogItem).where(
            (CatalogItem.product_name.ilike(like)) |
            (CatalogItem.vehicle_name.ilike(like)) |
            (CatalogItem.series.ilike(like)) |
            (CatalogItem.line.ilike(like)) |
            (CatalogItem.item_no.ilike(like)) |
            (CatalogItem.assortment_no.ilike(like))
        ).limit(limit)
        if brand:
            stmt = stmt.where(CatalogItem.brand == brand)
        return list(db.execute(stmt).scalars().all())
