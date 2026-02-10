from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Engine

def _has_column(engine: Engine, table: str, col: str) -> bool:
    rows = engine.execute(text(f"PRAGMA table_info({table})")).fetchall()
    return any(r[1] == col for r in rows)

def ensure_schema(engine: Engine) -> None:
    # Add new columns to items if they don't exist (simple migration)
    # SQLite supports ALTER TABLE ADD COLUMN.
    with engine.begin() as conn:
        cols = conn.execute(text("PRAGMA table_info(items)")).fetchall()
        existing = {r[1] for r in cols}

        for col_def in [
            ("brand", "TEXT"),
            ("package_type", "TEXT"),
            ("catalog_key", "TEXT"),
            ("unit_value", "REAL"),
            ("display_name", "TEXT"),
            ("ebay_title", "TEXT"),
            ("ebay_url", "TEXT"),
            ("ebay_item_id", "TEXT"),
        ]:
            if col_def[0] not in existing:
                conn.execute(text(f"ALTER TABLE items ADD COLUMN {col_def[0]} {col_def[1]}"))

        
        # Photos table role column (front/back)
        try:
            cols_p = conn.execute(text("PRAGMA table_info(photos)")).fetchall()
            existing_p = {r[1] for r in cols_p}
            if "role" not in existing_p:
                conn.execute(text("ALTER TABLE photos ADD COLUMN role TEXT"))
        except Exception:
            pass

        # Catalog table
        conn.execute(text("""
        CREATE TABLE IF NOT EXISTS catalog_items (
            id INTEGER PRIMARY KEY,
            catalog_key TEXT NOT NULL UNIQUE,
            brand TEXT,
            package_type TEXT,
            line TEXT,
            product_name TEXT,
            vehicle_name TEXT,
            year INTEGER,
            series TEXT,
            assortment_no TEXT,
            item_no TEXT,
            scale TEXT,
            colorway TEXT,
            notes TEXT,
            created_utc TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
        );
        """))

        # FTS5 (if available). If not available, app still works with LIKE fallback.
        try:
            conn.execute(text("""
            CREATE VIRTUAL TABLE IF NOT EXISTS catalog_fts USING fts5(
                catalog_key UNINDEXED,
                brand,
                package_type,
                line,
                product_name,
                vehicle_name,
                series,
                assortment_no,
                item_no,
                scale,
                colorway,
                content=''
            );
            """))

            # Rebuild FTS from existing catalog items (idempotent-ish)
            conn.execute(text("DELETE FROM catalog_fts;"))
            conn.execute(text("""
            INSERT INTO catalog_fts(catalog_key, brand, package_type, line, product_name, vehicle_name, series, assortment_no, item_no, scale, colorway)
            SELECT catalog_key, brand, package_type, line, product_name, vehicle_name, series, assortment_no, item_no, scale, colorway
            FROM catalog_items;
            """))
        except Exception:
            # FTS not available in this SQLite build; ignore.
            pass
