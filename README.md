# AgriConnect

AgriConnect is a Flask and SQLite marketplace demo that helps farmers publish produce listings and buyers send direct purchase requests. Farmers can use optional YOLO assistance to review product photos; model suggestions never replace a farmer's review.

## Features

- Separate farmer and buyer registration/login pages, profiles, role-protected dashboards, and an administrator console for platform oversight.
- Product creation, image upload, editing, search, filters, price comparisons, pagination, farmer profiles, and product details.
- Purchase requests with stock checks. Farmer acceptance updates stock atomically and records one transaction. Payment is not handled by this demo.
- Notifications for new farmer requests and buyer request decisions, with unread counts.
- Optional YOLO object detection, Pillow annotations/crops, and experimental dark/brown pixel indicators.
- A separate quality-classifier interface for Fresh, Damaged, and Rotten. Without trained weights it returns DEMO MODE with no prediction; farmers select and manually confirm the listing grade.
- CSRF-protected forms, hashed passwords, image content and extension validation, dimension and request-size limits, and unique generated upload names.

## Install and run

Python 3.12 and pip are required. From the project folder in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
$env:SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
flask --app app seed-demo
flask --app app run --debug
```

For full local YOLO inference (do not install this on the Vercel web app):

```powershell
pip install -r requirements-ai.txt
```

`requirements.txt` contains only the light web runtime. AI libraries are imported lazily; without Ultralytics, the web app and manual listing workflow still work.

Open `http://127.0.0.1:5000`. The app creates `instance/agriconnect.db` automatically. `seed-demo` creates clearly labelled fictional sample accounts, produce, requests, costs, and analysis activity; all sample prices are illustrative and are not real market rates. It is safe to run repeatedly. Use `flask --app app seed-demo --reset` to rebuild only rows explicitly marked as sample data. The command refuses to remove sample listings that have real, non-sample activity attached. It does not create or download produce photos.

### Sample accounts

| Role | Email | Password |
|---|---|---|
| Farmer | `ramesh.kumar@demo.agriconnect` | `Demo@1234` |
| Farmer | `lakshmi.devi@demo.agriconnect` | `Demo@1234` |
| Farmer | `suresh.reddy@demo.agriconnect` | `Demo@1234` |
| Farmer | `anitha.rao@demo.agriconnect` | `Demo@1234` |
| Farmer | `venkat.naidu@demo.agriconnect` | `Demo@1234` |
| Buyer | `anil.traders@demo.agriconnect` | `Demo@1234` |
| Buyer | `fresh.basket@demo.agriconnect` | `Demo@1234` |
| Buyer | `sri.sai.hotel@demo.agriconnect` | `Demo@1234` |
| Buyer | `green.mart@demo.agriconnect` | `Demo@1234` |
| Admin (sample only) | `admin@demo.com` | `Admin@1234` |

These are local sample credentials, not production credentials. Replace or remove them before making a demo publicly accessible. The admin console displays a **Sample data** badge when sample rows are present.

## Role-specific sign-in and administrator access

- Farmers: `/farmer/signup` and `/farmer/login`
- Buyers: `/buyer/signup` and `/buyer/login`
- Administrators: `/admin/login`
- The old `/login` and `/register` paths redirect to `/choose-role`.

Public administrator registration is intentionally unavailable. Create an administrator from the project directory using the interactive CLI command:

```powershell
flask --app app create-admin
```

The command prompts for a name, email, and password. The `seed-demo` command creates the demo-only administrator listed above; do not use that account outside a local demo. The public footer contains a low-prominence administrator access link.

### Existing SQLite database

The app applies additive SQLite migrations automatically on startup for user status/profile fields, AI analysis metadata, product-cost fields, original stock quantities, and transaction-time finance snapshots. New finance tables are created by SQLAlchemy. Existing products get their current quantity copied to `original_quantity`; historical transactions are not assigned a made-up commission rate or product cost. Back up `instance/agriconnect.db` before upgrading. If an old local database cannot be migrated, stop the app, move that database aside, then run `flask --app app seed-demo` to create a fresh demo database. This reset discards local accounts, listings, and requests.

## Finance and farmer profit & loss

The administrator console includes a Finance page, a platform-cost ledger, and Settings. The default commission rate is 2%; an administrator can change it. Commission is calculated on accepted transaction value and labelled **Commission due (offline payment)**. AgriConnect does not process payments, so commission is not revenue received. Each newly accepted transaction keeps the commission rate that applied at acceptance; older transactions with no saved rate are shown as unpriced rather than backfilled.

Platform monthly net = commission due − recorded platform costs. Costs are entered and managed by an administrator. The finance report's GMV is accepted sales value, not collected payment. The report also exposes its assumptions and marks incomplete historical commission data.

Farmers can open **Profit & Loss** from their dashboard. Product costs are private to the owning farmer and are not included in buyer pages, public APIs, search, or the homepage hero. A listing can use simple cost per unit or itemized batch costs. Each restock is recorded as a separate batch with its own costing method; the product's current unit cost is the weighted mean of fully costed batches. Accepted transactions snapshot the product unit cost when accepted so later edits do not rewrite realized cost of goods sold. Existing sales without a cost snapshot remain unknown, not estimated.

Farmer report formulas:

- Realized revenue = accepted transaction amounts; units sold = accepted quantities.
- Cost of goods sold = accepted units × the cost-per-unit snapshot saved at acceptance.
- Realized profit/loss = agreed sales value − cost of goods sold.
- Margin = realized profit/loss ÷ agreed sales value; markup = profit/loss ÷ cost.
- Unsold stock at cost = remaining quantity × current unit cost. Potential profit at the listed price is explicitly **not guaranteed**.
- Itemized cost per unit for a batch = total itemized batch costs ÷ batch quantity. Simple cost per unit is entered directly by the farmer.

Accepted sales are agreements arranged offline, not proof of money received. Pending and rejected requests are excluded. The optional written AI summary is disabled unless `OPENAI_API_KEY` is set; when enabled, it receives aggregate figures only. Deterministic calculations remain available without an API key. Verify any generated summary before acting.

## Using YOLO with a custom model

The default detector is `DETECTOR_BACKEND=coco` and lazily loads Ultralytics `yolov8n.pt`; this COCO model only recognizes a limited set of common objects and does not recognize every crop. Suggestions are editable and are never treated as facts. Use `python tools/eval_detector.py` with labeled images under `tests/sample_images/<class_name>/` to measure performance before relying on a model. No evaluation images are bundled.

The optional open-vocabulary backend uses YOLO-World with a single editable class list in `config.py`. It requires Ultralytics and the weights (the default is `yolov8s-worldv2.pt`). Select a backend and model path before starting Flask:

```powershell
$env:DETECTOR_BACKEND = "yoloworld"
$env:MODEL_PATH = "yolov8s-worldv2.pt"
flask --app app run
```

For a custom trained model:

```powershell
$env:DETECTOR_BACKEND = "custom"
$env:MODEL_PATH = "C:\models\agriculture-detect.pt"
flask --app app run
```

Set `YOLO_CONFIDENCE_THRESHOLD` to a value from greater than zero through 1 (default `0.25`). Only mapped produce labels above that threshold can be suggested. When several items are detected, the most frequent supported class is the primary suggestion and other classes are one-click alternatives. Low-confidence results ask the farmer to identify the produce manually.

To fine-tune on a YOLO-format dataset, see [tools/train_custom.md](tools/train_custom.md) and run `python tools/train_yolo.py --data "C:\data\produce\data.yaml"`.

## Adding a trained quality model

No trained quality model or dataset is included. To enable the adapter, train an Ultralytics image-classification model with precisely these class directory names:

```text
quality_dataset/
  train/
    Fresh/
    Damaged/
    Rotten/
  val/
    Fresh/
    Damaged/
    Rotten/
```

For example:

```powershell
yolo classify train model=yolov8n-cls.pt data="C:\data\quality_dataset" epochs=50 imgsz=224
$env:QUALITY_MODEL_PATH = "C:\runs\classify\train\weights\best.pt"
flask --app app run
```

The adapter accepts only those three class labels and returns the model confidence with a warning. A missing model file, unavailable Ultralytics dependency, invalid classifier output, or unexpected class names results in no prediction. Farmers must inspect the produce and manually select and confirm the final listing grade; the model result never sets it automatically.

## AI limitations

- General pretrained YOLO is not an agricultural classifier and may miss crops, detect the wrong object, or return an unsupported class. Confidence is not a guarantee of correctness.
- Quality results are DEMO MODE until a separately trained and validated model is configured. Do not use this demo for food-safety decisions.
- Pillow-based dark- and brown-pixel percentages are experimental image indicators only. They do not measure freshness, damage, ripeness, or safety and are never converted into a Fresh/Damaged/Rotten prediction.
- Models need suitable, representative agricultural data and validation for the crops, image conditions, and communities where they will be used.
- Payment, shipping, identity verification, and email/push delivery are not implemented. Accepted purchase requests are not paid transactions.
- The demo testimonial is explicitly labelled sample content and must be replaced only with a verified, consented testimonial.

## Optional homepage hero photo sheets

The homepage hero currently uses local inline SVG art. To replace it with photo cut-outs, provide four licensed photos for each produce type in the matching source folder. The first photo in each folder (alphabetically by filename) is the hero item; the remaining three are the smaller floating pieces. Use already-transparent PNGs, or install the optional `rembg` package to remove backgrounds from JPG/PNG inputs.

```text
tools/hero_src/
  tomato/   01-hero.png  02-half.png  03-slice.png  04-angle.png
  mango/    01-hero.png  02-half.png  03-slice.png  04-angle.png
  spinach/  01-hero.png  02-half.png  03-slice.png  04-angle.png
  brinjal/  01-hero.png  02-half.png  03-slice.png  04-angle.png
```

Before building, record every photo's source, licence, and download date in `static/images/hero/CREDITS.md`. Then run:

```powershell
python tools/build_hero_sheets.py --preview
```

The script writes 2048×2048 transparent WebP sheets and their alpha-crop coordinates to `static/images/hero/`, and checkerboard previews to `tools/hero_previews/`. It does not download or generate photos. Until source photos and metadata are available, the browser keeps using the SVG artwork.

## Tests

Install the runtime and development dependencies, then run:

```powershell
pip install -r requirements-dev.txt
pytest -q
```

The tests cover authentication and role guards, oversell and duplicate-acceptance handling, image validation and size limits, detector/quality fallbacks, image processing, finance calculations and privacy, CSRF-protected finance changes, exports, and linking a reviewed analysis to a saved product.

## Configuration and storage notes

- Set `SECRET_KEY` (or the legacy `AGRICONNECT_SECRET_KEY`) to a long random secret. Local development generates a temporary key if omitted; Vercel requires a configured stable value.
- Administrator creation is CLI-only; no `ADMIN_INVITE_CODE` is required or accepted.
- `DATABASE_URL` can override the default SQLite URI. `postgres://` and `postgresql://` are normalized to the installed `psycopg` driver. SQLite is intended for local demos; use a persistent PostgreSQL service for deployment.
- Set `COOKIE_SECURE=1` behind HTTPS and run under a production WSGI server.
- Uploads are limited to 5 MB and 8000×8000 pixels, resized to at most 1600 px, and saved as optimized JPEG. Locally they live under `static/uploads` and `static/processed`. Set `CLOUDINARY_URL` to store originals, annotations, and crops in Cloudinary; otherwise production uploads use temporary storage.
- The application performs additive SQLite schema migrations for user status/profile fields, AI analysis ownership/source/mode fields, notification read timestamps, farmer-cost fields, and sale-time finance snapshots.

## Deployment

### Full local app and AI

Install `requirements-ai.txt` and run the app with `flask --app app run`. The COCO default model may be downloaded by Ultralytics on first use; set `DETECTOR_BACKEND` and `MODEL_PATH` to select YOLO-World or your custom weights. Keep weights outside the repository. Quality prediction remains in clearly labeled demo mode until `QUALITY_MODEL_PATH` points to a trained classifier; farmers always confirm the name and grade.

### Vercel web app

The root `app.py` exports `app = create_app()` and is a supported Python 3.12 Flask entrypoint. `vercel.json` declares the root app and the `ai_service` Flask service, and routes incoming requests to the root app. The Vercel build copies UI assets from `static/` into `public/static/` for CDN serving. `requirements.txt` intentionally excludes Ultralytics, PyTorch, Torchvision, and OpenCV, so the web app remains a light function. `.vercelignore` excludes tests, tools, datasets, weights, caches, virtual environments, local databases, and generated uploads while retaining the AI service source.

Set these Vercel environment variables:

- `SECRET_KEY`: stable, randomly generated secret (required).
- `DATABASE_URL`: persistent PostgreSQL connection string from Neon or Supabase; the `psycopg` driver is included. Run `flask --app app seed-demo` against that database if you want sample content.
- `CLOUDINARY_URL`: recommended for durable user images. Without it, files go under `/tmp` and are temporary.
- Optional `AI_SERVICE_URL`, `AI_SERVICE_SECRET`, and `AI_SERVICE_TIMEOUT` (1–120 seconds; defaults to 8 seconds on Vercel): connect the light app to the separate inference service below.
- Optional `AI_ENABLED`: override AI availability; by default it is enabled only when local Ultralytics is importable or `AI_SERVICE_URL` is set.

If `DATABASE_URL` is absent, the app uses `/tmp/agriconnect.db` and displays a visible warning that demo data resets between serverless instances. `/tmp` is not persistent or shared between function instances. Without `CLOUDINARY_URL`, image uploads and annotations are also temporary. AI is disabled on the web function unless `AI_SERVICE_URL` is configured; users can still upload product photos and publish listings by entering details manually. The serverless function does not download model weights or write runtime files into the project directory.

### Optional separate AI inference service

Deploy `ai_service.app:app` from the repository root using `ai_service/requirements.txt` on Render, Railway, or Hugging Face Spaces. Set `AI_SERVICE_SECRET` on both services; on the Vercel app also set `AI_SERVICE_URL` to the service's HTTPS base URL. The client sends an authenticated image request with a bounded timeout. If remote inference is down, the app falls back to local AI if installed; otherwise it returns manual-entry guidance. Keep model weights and PyTorch on this service, not in the Vercel function. See [ai_service/README.md](ai_service/README.md).

### Render alternative

For a single service with local inference, deploy the repository on Render using:

- Build command: `pip install -r requirements-ai.txt`
- Start command: `gunicorn app:app`
- Environment: `SECRET_KEY`, persistent PostgreSQL `DATABASE_URL`, and `CLOUDINARY_URL` for durable images.

Use `pip install -r requirements.txt` instead if you want a smaller web-only service; without the optional inference libraries it supports manual product image uploads and listings, not local recognition. Render persistent disks or an external database/object store are needed for durable data. Ensure the host has enough memory/disk for CPU PyTorch and configured model weights; this dependency set is intentionally absent from Vercel.

### Platform feature summary

| Platform/configuration | Marketplace, auth, database | Durable images | AI recognition |
|---|---|---|---|
| Local, `requirements.txt` | Yes; SQLite by default | Local filesystem | Manual entry |
| Local, `requirements-ai.txt` | Yes; SQLite by default | Local filesystem | Local Ultralytics, if model is available |
| Vercel, PostgreSQL + Cloudinary | Yes | Cloudinary | Remote service only; manual fallback |
| Vercel without database/storage vars | Works as a temporary demo | `/tmp`, resets | Manual entry |
| Render, AI requirements + persistent services | Yes | Cloudinary or configured persistent storage | Local CPU inference, subject to host capacity |

## Project layout

```text
app.py                  Flask app factory, routes, CLI, SQLite migration
build.py                Copy static assets into Vercel's public directory
config.py               Environment-based configuration
models.py               SQLAlchemy models
routes/                 Authentication, marketplace, dashboards, requests, AI
services/               Shared finance calculations and AI-summary helpers
vision/                 YOLO detection, Pillow image processing, quality adapter
ai_service/             Optional authenticated remote-inference service
templates/              Responsive Jinja pages
static/css/style.css    Public-site visual system and responsive layout
static/css/admin.css    Isolated administrator-console visual system
static/js/admin.js      Administrator console navigation, charts and confirmation dialogs
static/js/app.js        Navigation and image-analysis interaction
static/css/hero.css     Homepage produce hero and responsive layout
static/js/hero.js       Homepage slider, animation and photo-sheet fallback
tools/build_hero_sheets.py  Optional licensed-photo sheet builder
tests/                  Workflow and vision tests
instance/               Local SQLite database
```
