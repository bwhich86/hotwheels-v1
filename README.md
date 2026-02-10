# Hot Wheels & Die-cast Inventory (Photo Import + Catalog Matching)

This repo contains a local-first inventory app for mixed die-cast collections (Hot Wheels, RLC, 5-packs, M2, GreenLight, Jada, etc.)
It supports:
- Photo upload/import
- Duplicate detection (pHash) to auto-increment qty
- OCR + barcode/UPC scanning (optional system deps)
- Catalog import (CSV) + full-text search
- Match suggestions + confirm to fill attributes
- Running valuation
- Export/Import as a portable .zip (items + images + catalog snapshot)

## Run locally

### 1) Create venv + install deps
```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2) Optional: install OCR & barcode system dependencies
These are optional. The app runs without them, but OCR/barcode features will be disabled.

**macOS**
```bash
brew install tesseract zbar
```

**Ubuntu/Debian**
```bash
sudo apt-get update
sudo apt-get install -y tesseract-ocr libzbar0
```

**Windows**
- Install Tesseract: https://github.com/UB-Mannheim/tesseract/wiki
- Install ZBar (or use a prebuilt package). If ZBar isn't installed, barcode decoding will be disabled.

### 3) Start the server
```bash
uvicorn app.main:app --reload
```

Open: http://127.0.0.1:8000

## Host on GitHub
This is a backend web app (FastAPI). GitHub Pages can host only static sites, not Python servers.
Recommended options:
- Put this repo on GitHub, then deploy the FastAPI server to Render/Fly.io/Railway (or your own VPS).
- Keep GitHub as the source repo; deploy via Docker if you prefer.

If you want, add a `Dockerfile` + deploy to Render/Fly in minutes.

## Catalog import CSV
Use the UI to upload a CSV with columns like:
- brand, package_type, line, product_name, vehicle_name, year, series, assortment_no, item_no, scale, colorway, notes

You can start small: even `brand, product_name, vehicle_name, year` is helpful.

## Deploy on Render (recommended)

### Option A: Blueprint (fastest)
1. Push this repo to GitHub
2. In Render, click **New +** → **Blueprint**
3. Select your GitHub repo
4. Render will detect `render.yaml` and create a Docker web service automatically

### Option B: Manual Docker deploy
1. Render → **New +** → **Web Service**
2. Connect your GitHub repo
3. Environment: **Docker**
4. Deploy

Notes:
- The Docker image installs `tesseract-ocr` and `libzbar0` so OCR + barcode decoding work out of the box.
- Data is stored on the service filesystem. For persistence across deploys/restarts, attach a Render Disk and mount it to `/app/data`.


**Persistence note:** The app stores the SQLite database at `./data/hotwheels.db` and uploads at `./data/images/` so mounting a Render Disk at `/app/data` persists everything.


## Hybrid matching (Catalog + eBay validation)

If you set `EBAY_APP_ID` on Render, **Suggest Matches** will also query eBay using OCR + barcode text and show:
- an estimated **average sold price** (completed listings)
- sample count
- top active listing titles (helps validate names/sets)

This complements your local catalog matching.


## eBay integration (auto-fill + market price)

This build uses eBay **OAuth + Browse API** to:
- auto-fill Brand / Package Type / Year / Model Name / Series / Color from the best matching listing title
- compute a robust **market price** from active listings (median)

### Required environment variables (Render)
- `EBAY_CLIENT_ID`
- `EBAY_CLIENT_SECRET`
- `EBAY_ENV` = `SANDBOX` or `PRODUCTION`
- `EBAY_MARKETPLACE` = `EBAY_US` (default)

Notes:
- Sandbox is for testing only (mock data). Use Production keys for real matching and pricing.


## eBay "HTTP endpoint" + verification token (Marketplace Account Deletion compliance)

eBay requires developers to provide a **Notification Endpoint URL** and a **Verification Token**. eBay will validate ownership by calling:

`GET <endpoint>?challenge_code=...`

Your endpoint must respond with JSON:

`{"challengeResponse": sha256(challenge_code + verification_token + endpoint)}`

### Set these env vars in Render
- `EBAY_NOTIFICATION_ENDPOINT` = `https://<your-domain>/api/ebay/notifications`
- `EBAY_NOTIFICATION_VERIFICATION_TOKEN` = your 32-80 char token (letters/numbers/_/-)

This repo provides the endpoint at:
`/api/ebay/notifications` (supports GET + POST).


## Fresh install (Render)
1) Push this repo to GitHub.
2) Render: New Web Service -> connect repo.
3) Build command: `pip install -r requirements.txt`
4) Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
5) Environment:
   - `EBAY_CLIENT_ID`, `EBAY_CLIENT_SECRET`
   - `EBAY_ENV` = `SANDBOX` or `PRODUCTION`
   - `EBAY_MARKETPLACE` = `EBAY_US`
   - For endpoint verification: set
     - `EBAY_NOTIFICATION_ENDPOINT` = `https://<your-render-url>/api/ebay/notifications`
     - `EBAY_NOTIFICATION_VERIFICATION_TOKEN` = <token you set in eBay portal>
6) Verify deploy: open `/api/version`.


## Photo matching via eBay image search
This build attempts eBay Browse API `search_by_image` using the uploaded photo first, then falls back to keyword search from OCR/barcodes.

Important: eBay's docs state `search_by_image` is **not supported in Sandbox**, so you need **PRODUCTION** keys (`EBAY_ENV=PRODUCTION`) to use photo-based searching.


## Docker mode (Render)
If your Render service is set to **Docker**, there is no Start Command in Render. The container starts from the `CMD` in `Dockerfile`.

Recommended Render settings:
- **Docker Build Context**: `.`
- **Dockerfile Path**: `./Dockerfile`

The Dockerfile runs:
- `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000}`
