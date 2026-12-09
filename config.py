import os
from importlib.util import find_spec
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
IS_VERCEL = bool(os.environ.get("VERCEL"))
IS_PRODUCTION = (
    IS_VERCEL
    or bool(os.environ.get("RENDER"))
    or os.environ.get("APP_ENV", "").casefold() == "production"
    or os.environ.get("FLASK_ENV", "").casefold() == "production"
)
DEMO_CONTACT = {
    "email": "hello@agriconnect.example",
    "phone": "90000 00099",
    "is_demo": True,
}


def _database_uri():
    database_url = os.environ.get("DATABASE_URL", "").strip()
    if database_url.startswith("postgres://"):
        return "postgresql+psycopg://" + database_url[len("postgres://"):]
    if database_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + database_url[len("postgresql://"):]
    if database_url:
        return database_url
    if IS_VERCEL:
        return "sqlite:////tmp/agriconnect.db"
    return f"sqlite:///{BASE_DIR / 'instance' / 'agriconnect.db'}"


def _local_ai_available():
    try:
        return find_spec("ultralytics") is not None
    except (ImportError, ValueError):
        return False


def _env_bool(name, default):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().casefold() in {"1", "true", "yes", "on"}


def _ai_service_timeout():
    try:
        default = "8" if IS_VERCEL else "20"
        timeout = float(os.environ.get("AI_SERVICE_TIMEOUT", default))
    except ValueError as exc:
        raise RuntimeError("AI_SERVICE_TIMEOUT must be a number from 1 to 120 seconds.") from exc
    if not 1 <= timeout <= 120:
        raise RuntimeError("AI_SERVICE_TIMEOUT must be a number from 1 to 120 seconds.")
    return timeout


_LOCAL_AI_AVAILABLE = _local_ai_available()
_AI_SERVICE_URL = os.environ.get("AI_SERVICE_URL", "").strip()
_CLOUDINARY_URL = os.environ.get("CLOUDINARY_URL", "").strip()
_TEMP_STORAGE_ROOT = (
    Path("/tmp/agriconnect") if IS_PRODUCTION else BASE_DIR / "static"
)

DETECTOR_CLASSES = (
    "tomato", "potato", "onion", "carrot", "cabbage", "cauliflower",
    "brinjal", "eggplant", "okra", "ladyfinger", "green chilli",
    "green chili", "cucumber", "spinach", "banana", "apple", "orange",
    "mango", "grapes", "grape", "pomegranate", "lemon", "sweet lime",
    "lime", "papaya", "watermelon", "coconut", "sweet potato", "pumpkin",
    "broccoli", "rice", "red chilli", "red chili", "turmeric", "groundnut",
    "peanut", "toor dal", "lentil", "wheat", "maize", "corn", "garlic",
    "ginger", "capsicum", "bell pepper", "pear", "pineapple", "strawberry",
    "blueberry", "avocado", "radish", "beetroot", "lettuce", "grapefruit",
    "jackfruit",
)

PRODUCT_CATEGORIES = {
    "apple": "Fruits",
    "banana": "Fruits",
    "orange": "Fruits",
    "grape": "Fruits",
    "grapes": "Fruits",
    "mango": "Fruits",
    "pear": "Fruits",
    "peach": "Fruits",
    "strawberry": "Fruits",
    "blueberry": "Fruits",
    "pomegranate": "Fruits",
    "papaya": "Fruits",
    "avocado": "Fruits",
    "grapefruit": "Fruits",
    "jackfruit": "Fruits",
    "pineapple": "Fruits",
    "watermelon": "Fruits",
    "lemon": "Fruits",
    "lime": "Fruits",
    "sweet lime": "Fruits",
    "coconut": "Other",
    "carrot": "Vegetables",
    "broccoli": "Vegetables",
    "tomato": "Vegetables",
    "potato": "Vegetables",
    "sweet potato": "Vegetables",
    "onion": "Vegetables",
    "cucumber": "Vegetables",
    "pepper": "Vegetables",
    "green chilli": "Vegetables",
    "green chili": "Vegetables",
    "green chili pepper": "Vegetables",
    "chilli": "Vegetables",
    "chili": "Vegetables",
    "bell pepper": "Vegetables",
    "capsicum": "Vegetables",
    "cabbage": "Vegetables",
    "cauliflower": "Vegetables",
    "spinach": "Vegetables",
    "brinjal": "Vegetables",
    "eggplant": "Vegetables",
    "aubergine": "Vegetables",
    "okra": "Vegetables",
    "ladyfinger": "Vegetables",
    "pumpkin": "Vegetables",
    "radish": "Vegetables",
    "beetroot": "Vegetables",
    "lettuce": "Vegetables",
    "okra pod": "Vegetables",
    "garlic": "Vegetables",
    "ginger": "Vegetables",
    "corn": "Grains",
    "maize": "Grains",
    "rice": "Grains",
    "wheat": "Grains",
    "toor dal": "Pulses",
    "lentil": "Pulses",
    "turmeric": "Spices",
    "red chilli": "Spices",
    "red chili": "Spices",
    "groundnut": "Oilseeds",
    "peanut": "Oilseeds",
    "ground nuts": "Oilseeds",
}


class Config:
    STATIC_FOLDER = str(
        BASE_DIR / "public" / "static" if IS_VERCEL else BASE_DIR / "static"
    )
    SECRET_KEY = os.environ.get("SECRET_KEY") or os.environ.get("AGRICONNECT_SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = _database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = (
        {"connect_args": {"timeout": 30}}
        if SQLALCHEMY_DATABASE_URI.startswith("sqlite:")
        else {}
    )
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024
    DETECTOR_BACKEND = os.environ.get("DETECTOR_BACKEND", "coco").strip().casefold()
    MODEL_PATH = os.environ.get("MODEL_PATH") or os.environ.get("YOLO_MODEL_PATH")
    LOCAL_AI_AVAILABLE = _LOCAL_AI_AVAILABLE
    AI_SERVICE_URL = _AI_SERVICE_URL
    AI_SERVICE_SECRET = os.environ.get("AI_SERVICE_SECRET", "")
    AI_SERVICE_TIMEOUT = _ai_service_timeout()
    AI_ENABLED = _env_bool(
        "AI_ENABLED", bool(_LOCAL_AI_AVAILABLE or _AI_SERVICE_URL)
    )
    IS_VERCEL = IS_VERCEL
    IS_PRODUCTION = IS_PRODUCTION
    DATABASE_TEMPORARY = IS_VERCEL and not bool(os.environ.get("DATABASE_URL"))
    CLOUDINARY_URL = _CLOUDINARY_URL
    TEMP_STORAGE_ROOT = str(_TEMP_STORAGE_ROOT)
    TEMP_FILE_STORAGE = IS_PRODUCTION and not bool(_CLOUDINARY_URL)
    DETECTOR_CLASSES = DETECTOR_CLASSES
    PRODUCT_CATEGORIES = PRODUCT_CATEGORIES
    YOLO_CONFIDENCE_THRESHOLD = os.environ.get("YOLO_CONFIDENCE_THRESHOLD", "0.25")
    UPLOAD_FOLDER = str(_TEMP_STORAGE_ROOT / "uploads")
    PROCESSED_FOLDER = str(_TEMP_STORAGE_ROOT / "processed")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 24 * 7
