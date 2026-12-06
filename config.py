import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DEMO_CONTACT = {
    "email": "hello@agriconnect.example",
    "phone": "90000 00099",
    "is_demo": True,
}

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
    SECRET_KEY = os.environ.get("SECRET_KEY") or os.environ.get("AGRICONNECT_SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{BASE_DIR / 'instance' / 'agriconnect.db'}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = (
        {"connect_args": {"timeout": 30}}
        if SQLALCHEMY_DATABASE_URI.startswith("sqlite:")
        else {}
    )
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024
    DETECTOR_BACKEND = os.environ.get("DETECTOR_BACKEND", "coco").strip().casefold()
    MODEL_PATH = os.environ.get("MODEL_PATH") or os.environ.get("YOLO_MODEL_PATH")
    DETECTOR_CLASSES = DETECTOR_CLASSES
    PRODUCT_CATEGORIES = PRODUCT_CATEGORIES
    YOLO_CONFIDENCE_THRESHOLD = os.environ.get("YOLO_CONFIDENCE_THRESHOLD", "0.25")
    UPLOAD_FOLDER = str(BASE_DIR / "static" / "uploads")
    PROCESSED_FOLDER = str(BASE_DIR / "static" / "processed")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 24 * 7
