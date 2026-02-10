from pydantic import BaseModel, Field
from typing import Optional, List

class PhotoOut(BaseModel):
    id: int
    path: str
    phash: str

class ItemOut(BaseModel):
    id: int
    display_name: Optional[str] = None
    brand: Optional[str] = None
    package_type: Optional[str] = None
    catalog_key: Optional[str] = None

    make: Optional[str] = None
    year: Optional[int] = None
    model_name: Optional[str] = None
    series: Optional[str] = None
    color: Optional[str] = None

    qty: int
    avg_sold_price: Optional[float] = None
    unit_value: Optional[float] = None
    currency: Optional[str] = None
    last_price_check_utc: Optional[str] = None
    ebay_title: Optional[str] = None
    ebay_url: Optional[str] = None
    ebay_item_id: Optional[str] = None
    notes: Optional[str] = None
    photos: List[PhotoOut] = []
    image_url_front: Optional[str] = None
    image_url_back: Optional[str] = None

class ItemUpdate(BaseModel):
    display_name: Optional[str] = None
    brand: Optional[str] = None
    package_type: Optional[str] = None

    make: Optional[str] = None
    year: Optional[int] = None
    model_name: Optional[str] = None
    series: Optional[str] = None
    color: Optional[str] = None

    qty: Optional[int] = Field(default=None, ge=0)
    avg_sold_price: Optional[float] = None
    unit_value: Optional[float] = None
    currency: Optional[str] = None
    ebay_title: Optional[str] = None
    ebay_url: Optional[str] = None
    ebay_item_id: Optional[str] = None
    notes: Optional[str] = None

class UploadResult(BaseModel):
    created_item_id: int
    duplicate_of_item_id: Optional[int] = None
    qty_after: int
    color_suggested: Optional[str] = None
    photo_role: Optional[str] = None

class ValuationOut(BaseModel):
    total_items: int
    total_qty: int
    total_value: float
    currency: Optional[str] = None

class AnalyzeOut(BaseModel):
    ocr_enabled: bool
    barcode_enabled: bool
    extracted_text: List[str] = []
    barcodes: List[str] = []
    detected_brand: Optional[str] = None
    detected_package_type: Optional[str] = None

class CatalogItemOut(BaseModel):
    catalog_key: str
    brand: Optional[str] = None
    package_type: Optional[str] = None
    line: Optional[str] = None
    product_name: Optional[str] = None
    vehicle_name: Optional[str] = None
    year: Optional[int] = None
    series: Optional[str] = None
    assortment_no: Optional[str] = None
    item_no: Optional[str] = None
    scale: Optional[str] = None
    colorway: Optional[str] = None
    notes: Optional[str] = None

class EbayOut(BaseModel):
    enabled: bool
    query: Optional[str] = None
    avg_sold_price: Optional[float] = None
    currency: Optional[str] = None
    sample_count: Optional[int] = None
    top_titles: List[str] = []
    error: str | None = None

class EbayListingOut(BaseModel):
    title: str
    url: str
    price: float | None = None
    currency: str | None = None
    item_id: str | None = None


class EbayAutofillOut(BaseModel):
    enabled: bool
    best_title: Optional[str] = None
    best_url: Optional[str] = None
    suggested_brand: Optional[str] = None
    suggested_package_type: Optional[str] = None
    suggested_year: Optional[int] = None
    suggested_model_name: Optional[str] = None
    suggested_series: Optional[str] = None
    suggested_color: Optional[str] = None
    confidence: Optional[float] = None

class MatchOut(BaseModel):
    analysis: AnalyzeOut
    matches: List[CatalogItemOut] = []
    ebay: EbayOut | None = None
    ebay_autofill: EbayAutofillOut | None = None
    ebay_matches: List[EbayListingOut] = []
