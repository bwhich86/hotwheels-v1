from sqlalchemy import String, Integer, Float, ForeignKey, func, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base

class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)

    # New: multi-brand + packaging
    brand: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    package_type: Mapped[str | None] = mapped_column(String, nullable=True, index=True)

    # Catalog link uses a stable key (hash) so export/import is robust
    catalog_key: Mapped[str | None] = mapped_column(String, nullable=True, index=True)

    # Filterable attributes (can be auto-filled after confirming match)
    make: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    model_name: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    series: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    color: Mapped[str | None] = mapped_column(String, nullable=True, index=True)

    qty: Mapped[int] = mapped_column(Integer, default=1)
    avg_sold_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Manual/unit value override (if set, this is the "current" single-unit value)
    unit_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str | None] = mapped_column(String, nullable=True)
    last_price_check_utc: Mapped[str | None] = mapped_column(String, nullable=True)

    # Optional display override for the list (instead of derived year/make/model)
    display_name: Mapped[str | None] = mapped_column(String, nullable=True, index=True)

    # Optional eBay selection for the item (when user clicks a match)
    ebay_title: Mapped[str | None] = mapped_column(String, nullable=True)
    ebay_url: Mapped[str | None] = mapped_column(String, nullable=True)
    ebay_item_id: Mapped[str | None] = mapped_column(String, nullable=True)

    notes: Mapped[str | None] = mapped_column(String, nullable=True)

    created_utc: Mapped[str] = mapped_column(
        String, server_default=func.strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
    )
    updated_utc: Mapped[str] = mapped_column(
        String,
        server_default=func.strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
        onupdate=func.strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
    )

    photos: Mapped[list["Photo"]] = relationship(
        back_populates="item", cascade="all, delete-orphan"
    )

class Photo(Base):
    __tablename__ = "photos"
    __table_args__ = (
        UniqueConstraint("path", name="uq_photo_path"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    item_id: Mapped[int] = mapped_column(Integer, ForeignKey("items.id"), index=True)

    path: Mapped[str] = mapped_column(String, nullable=False)
    phash: Mapped[str] = mapped_column(String, nullable=False, index=True)

    role: Mapped[str | None] = mapped_column(String, nullable=True, index=True)  # front/back/other

    created_utc: Mapped[str] = mapped_column(
        String, server_default=func.strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
    )

    item: Mapped["Item"] = relationship(back_populates="photos")

class CatalogItem(Base):
    __tablename__ = "catalog_items"
    __table_args__ = (
        UniqueConstraint("catalog_key", name="uq_catalog_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    catalog_key: Mapped[str] = mapped_column(String, nullable=False, index=True)

    brand: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    package_type: Mapped[str | None] = mapped_column(String, nullable=True, index=True)

    line: Mapped[str | None] = mapped_column(String, nullable=True, index=True)          # e.g., RLC, Car Culture
    product_name: Mapped[str | None] = mapped_column(String, nullable=True, index=True) # e.g., "Fast & Furious 5-Pack"
    vehicle_name: Mapped[str | None] = mapped_column(String, nullable=True, index=True) # e.g., "Datsun 510"
    year: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    series: Mapped[str | None] = mapped_column(String, nullable=True, index=True)       # e.g., "HW J-Imports"
    assortment_no: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    item_no: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    scale: Mapped[str | None] = mapped_column(String, nullable=True, index=True)        # e.g., "1:64"
    colorway: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    notes: Mapped[str | None] = mapped_column(String, nullable=True)

    created_utc: Mapped[str] = mapped_column(
        String, server_default=func.strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
    )
