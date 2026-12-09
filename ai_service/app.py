import hmac
import os
import tempfile
from pathlib import Path

from flask import Flask, jsonify, request
from PIL import Image, UnidentifiedImageError

from vision.detector import detect_objects
from vision.quality_classifier import classify_quality


app = Flask(__name__)
app.config.update(
    DETECTOR_BACKEND=os.environ.get("DETECTOR_BACKEND", "coco"),
    MODEL_PATH=os.environ.get("MODEL_PATH") or os.environ.get("YOLO_MODEL_PATH"),
    YOLO_CONFIDENCE_THRESHOLD=os.environ.get("YOLO_CONFIDENCE_THRESHOLD", "0.25"),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
)


@app.get("/healthz")
def health():
    return jsonify(status="ok")


@app.post("/analyze")
def analyze():
    expected_secret = os.environ.get("AI_SERVICE_SECRET", "")
    supplied_secret = request.headers.get("X-AgriConnect-AI-Secret", "")
    if not expected_secret or not hmac.compare_digest(supplied_secret, expected_secret):
        return jsonify(error="Unauthorized"), 401

    upload = request.files.get("image")
    if upload is None:
        return jsonify(error="Upload an image in the image field."), 400
    try:
        image = Image.open(upload.stream)
        if image.format not in {"JPEG", "PNG", "WEBP"}:
            return jsonify(error="Upload a JPEG, PNG, or WebP image."), 400
        if image.width > 8000 or image.height > 8000:
            return jsonify(error="Image dimensions must not exceed 8000 by 8000 pixels."), 400
        image.verify()
        upload.stream.seek(0)
        image = Image.open(upload.stream).convert("RGB")
        if image.width > 8000 or image.height > 8000:
            return jsonify(error="Image dimensions must not exceed 8000 by 8000 pixels."), 400
        image.thumbnail((1600, 1600))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return jsonify(error="The uploaded file is not a valid image."), 400

    with tempfile.TemporaryDirectory(prefix="agriconnect-ai-") as directory:
        image_path = Path(directory) / "produce.jpg"
        image.save(image_path, format="JPEG", quality=88, optimize=True)
        detection = detect_objects(image_path)
        quality = classify_quality(image_path)
    return jsonify(detection=detection, quality=quality)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
