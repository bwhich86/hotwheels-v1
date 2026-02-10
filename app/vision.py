from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple, Optional

def _safe_import_pytesseract():
    try:
        import pytesseract  # type: ignore
        return pytesseract
    except Exception:
        return None

def _safe_import_cv2():
    try:
        import cv2  # type: ignore
        return cv2
    except Exception:
        return None

def _safe_import_pyzbar():
    try:
        from pyzbar.pyzbar import decode  # type: ignore
        return decode
    except Exception:
        return None

@dataclass
class VisionResult:
    ocr_enabled: bool
    barcode_enabled: bool
    extracted_text: List[str]
    barcodes: List[str]

def extract_text_and_barcodes(image_path: str) -> VisionResult:
    pytesseract = _safe_import_pytesseract()
    cv2 = _safe_import_cv2()
    zbar_decode = _safe_import_pyzbar()

    extracted: List[str] = []
    barcodes: List[str] = []

    ocr_enabled = pytesseract is not None and cv2 is not None
    barcode_enabled = zbar_decode is not None

    if ocr_enabled:
        try:
            import numpy as np
            from PIL import Image

            img = Image.open(image_path).convert("RGB")
            arr = np.array(img)

            # preprocess: grayscale + resize + threshold
            gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
            gray = cv2.resize(gray, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
            gray = cv2.GaussianBlur(gray, (3, 3), 0)
            th = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                       cv2.THRESH_BINARY, 31, 2)

            text = pytesseract.image_to_string(th, lang="eng")
            # Normalize into lines
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            # De-noise super short junk lines
            extracted = [ln for ln in lines if len(ln) >= 3]
        except Exception:
            extracted = []

    if barcode_enabled:
        try:
            from PIL import Image
            img = Image.open(image_path)
            decoded = zbar_decode(img)
            vals = []
            for d in decoded:
                try:
                    vals.append(d.data.decode("utf-8", errors="ignore").strip())
                except Exception:
                    continue
            barcodes = [v for v in vals if v]
        except Exception:
            barcodes = []

    return VisionResult(
        ocr_enabled=ocr_enabled,
        barcode_enabled=barcode_enabled,
        extracted_text=extracted,
        barcodes=barcodes
    )
