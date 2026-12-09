import json
import logging
import uuid
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request as URLRequest, urlopen

from flask import Blueprint, current_app, g, jsonify, request
from PIL import Image, UnidentifiedImageError
from sqlalchemy.exc import SQLAlchemyError

from models import AIAnalysis, db
from routes.common import role_required
from services.image_storage import image_url, store_image
from vision.detector import detect_objects
from vision.image_processing import process_image
from vision.quality_classifier import classify_quality


ai_bp = Blueprint("ai", __name__, url_prefix="/api/ai")
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
logger = logging.getLogger(__name__)
MANUAL_MESSAGE = (
    "AI recognition is not available on this server, enter details manually."
)


def save_valid_image(upload):
    extension = Path(upload.filename or "").suffix.casefold()
    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError("Upload a JPEG, PNG, or WebP image file.")
    try:
        image = Image.open(upload.stream)
        if image.format not in ALLOWED_FORMATS:
            raise ValueError("Upload a JPEG, PNG, or WebP image.")
        if image.width > 8000 or image.height > 8000:
            raise ValueError("Image dimensions must not exceed 8000 by 8000 pixels.")
        image.verify()
        upload.stream.seek(0)
        image = Image.open(upload.stream)
        if image.width > 8000 or image.height > 8000:
            raise ValueError("Image dimensions must not exceed 8000 by 8000 pixels.")
        image = image.convert("RGB")
    except (UnidentifiedImageError, OSError):
        raise ValueError("The uploaded file is not a valid image.")
    except Image.DecompressionBombError:
        raise ValueError("The image dimensions are too large.")

    image.thumbnail((1600, 1600))
    output = BytesIO()
    image.save(output, format="JPEG", quality=88, optimize=True)
    filename = f"{uuid.uuid4().hex}.jpg"
    return store_image(output.getvalue(), filename)


def _manual_detection(message=MANUAL_MESSAGE):
    return {
        "detected_class": None,
        "confidence": None,
        "suggested_category": None,
        "suggestions": [],
        "class_counts": {},
        "boxes": [],
        "recognition_available": False,
        "message": message,
    }


def _remote_analysis(source_path):
    service_url = current_app.config.get("AI_SERVICE_URL", "").rstrip("/")
    secret = current_app.config.get("AI_SERVICE_SECRET", "")
    if not service_url or not secret:
        raise RuntimeError("AI service URL or shared secret is not configured.")
    try:
        parsed_url = urlsplit(service_url)
    except ValueError as exc:
        raise RuntimeError("AI_SERVICE_URL is not a valid service URL.") from exc
    if (
        parsed_url.scheme not in {"https", "http"}
        or not parsed_url.hostname
        or (current_app.config.get("IS_PRODUCTION") and parsed_url.scheme != "https")
    ):
        raise RuntimeError("AI_SERVICE_URL must be an HTTPS URL in production.")

    boundary = f"----AgriConnect{uuid.uuid4().hex}"
    image_contents = source_path.read_bytes()
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="image"; filename="produce.jpg"\r\n'
        "Content-Type: image/jpeg\r\n\r\n"
    ).encode("ascii") + image_contents + f"\r\n--{boundary}--\r\n".encode("ascii")
    http_request = URLRequest(
        f"{service_url}/analyze",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-AgriConnect-AI-Secret": secret,
        },
        method="POST",
    )
    try:
        with urlopen(
            http_request, timeout=current_app.config["AI_SERVICE_TIMEOUT"]
        ) as response:
            result = json.loads(response.read(1024 * 1024).decode("utf-8"))
    except (
        HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError,
        UnicodeDecodeError,
    ) as exc:
        raise RuntimeError("The configured AI service could not analyze this image.") from exc

    detection = result.get("detection") if isinstance(result, dict) else None
    quality = result.get("quality") if isinstance(result, dict) else None
    if not isinstance(detection, dict) or not isinstance(quality, dict):
        raise RuntimeError("The configured AI service returned an invalid response.")
    detection.setdefault("detected_class", None)
    detection.setdefault("confidence", None)
    detection.setdefault("suggested_category", None)
    detection.setdefault("boxes", [])
    detection.setdefault(
        "message", "Remote model suggestions; confirm details manually."
    )
    detection.setdefault("suggestions", [])
    detection.setdefault("class_counts", {})
    if (
        not isinstance(detection.get("detected_class"), (str, type(None)))
        or not isinstance(detection.get("confidence"), (int, float, type(None)))
        or not isinstance(detection.get("suggested_category"), (str, type(None)))
        or not isinstance(detection.get("message"), str)
        or not isinstance(detection.get("boxes", []), list)
    ):
        raise RuntimeError("The configured AI service returned invalid detection fields.")
    for box in detection.get("boxes", []):
        if (
            not isinstance(box, dict)
            or not isinstance(box.get("label"), str)
            or not isinstance(box.get("xyxy"), list)
            or len(box["xyxy"]) != 4
            or any(not isinstance(value, (int, float)) for value in box["xyxy"])
        ):
            raise RuntimeError("The configured AI service returned invalid detection boxes.")
    if (
        not isinstance(quality.get("mode"), str)
        or not isinstance(quality.get("prediction"), (str, type(None)))
        or not isinstance(quality.get("confidence"), (int, float, type(None)))
    ):
        raise RuntimeError("The configured AI service returned invalid quality fields.")
    quality.setdefault("warning", "Remote quality output is only a model suggestion.")
    quality.setdefault("message", "Inspect the produce and confirm its grade manually.")
    detection.setdefault("recognition_available", True)
    return detection, quality


def _analyze(source_path):
    if not current_app.config.get("AI_ENABLED", False):
        detection = _manual_detection()
        quality = classify_quality(source_path)
        return detection, quality

    if current_app.config.get("AI_SERVICE_URL"):
        try:
            return _remote_analysis(source_path)
        except RuntimeError as exc:
            logger.warning("Remote AI analysis unavailable: %s", exc)
            if not current_app.config.get("LOCAL_AI_AVAILABLE", False):
                detection = _manual_detection(
                    "Remote AI recognition is unavailable; enter details manually."
                )
                return detection, classify_quality(source_path)

    detection = detect_objects(source_path)
    detection.setdefault(
        "recognition_available",
        bool(current_app.config.get("LOCAL_AI_AVAILABLE", False)),
    )
    quality = classify_quality(source_path)
    return detection, quality


def create_analysis(upload):
    """Validate, persist, and analyze one upload for a farmer."""
    stored_source = None
    stored_processed = None
    stored_crops = []
    try:
        stored_source = save_valid_image(upload)
        detection, quality = _analyze(stored_source.path)
        processed_name = f"annotated-{stored_source.path.name}"
        processed_path = Path(current_app.config["PROCESSED_FOLDER"]) / processed_name
        visual = process_image(stored_source.path, processed_path, detection.get("boxes", []))
        stored_processed = store_image(
            processed_path.read_bytes(), processed_name, area="processed"
        )
        for crop_name in visual["crops"]:
            crop_path = Path(current_app.config["PROCESSED_FOLDER"]) / crop_name
            stored_crops.append(
                store_image(crop_path.read_bytes(), crop_name, area="processed")
            )
        visual["crops"] = [crop.reference for crop in stored_crops]
        analysis = AIAnalysis(
            user_id=g.user.id,
            detected_class=detection["detected_class"],
            confidence=detection["confidence"],
            quality_prediction=quality["prediction"],
            quality_confidence=quality["confidence"],
            quality_mode={
                "trained_model": "model",
                "demo": "demo",
            }.get(quality["mode"], quality["mode"]),
            analysis_image=stored_processed.reference,
            source_image=stored_source.reference,
        )
        db.session.add(analysis)
        db.session.flush()
    except Exception:
        db.session.rollback()
        for stored in [stored_source, stored_processed, *stored_crops]:
            if stored:
                stored.path.unlink(missing_ok=True)
        raise
    return analysis, detection, quality, visual


def analysis_payload(analysis, detection, quality, visual):
    visual_payload = dict(visual)
    visual_payload["crops"] = [image_url(item) for item in visual["crops"]]
    return {
        "analysis_id": analysis.id,
        "image": image_url(analysis.source_image),
        "processed_image": image_url(analysis.analysis_image)
        if analysis.analysis_image else None,
        "detected_class": detection["detected_class"],
        "confidence": detection["confidence"],
        "suggested_category": detection["suggested_category"],
        "suggestions": detection.get("suggestions", []),
        "detection_message": detection["message"],
        "recognition_available": detection.get("recognition_available", False),
        "visual_screening": visual_payload,
        "crops": visual_payload["crops"],
        "quality": quality,
    }


@ai_bp.route("/analyze", methods=["POST"])
@role_required("farmer")
def analyze():
    upload = request.files.get("image")
    if upload is None or not upload.filename:
        return jsonify(error="Choose an image to analyze."), 400
    try:
        analysis, detection, quality, visual = create_analysis(upload)
        db.session.commit()
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except RuntimeError as exc:
        current_app.logger.error("Image-analysis service is unavailable: %s", exc)
        return jsonify(error=str(exc)), 503
    except OSError:
        current_app.logger.exception("Unable to process uploaded image")
        return jsonify(error="Image processing failed. Please try another image."), 500
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Unable to save AI analysis")
        return jsonify(error="The image was analyzed, but its results could not be saved."), 500

    return jsonify(analysis_payload(analysis, detection, quality, visual))
