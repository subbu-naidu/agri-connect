import uuid
from pathlib import Path

from flask import Blueprint, current_app, g, jsonify, request, url_for
from PIL import Image, UnidentifiedImageError
from sqlalchemy.exc import SQLAlchemyError

from models import AIAnalysis, db
from routes.common import role_required
from vision.detector import detect_objects
from vision.image_processing import process_image
from vision.quality_classifier import classify_quality


ai_bp = Blueprint("ai", __name__, url_prefix="/api/ai")
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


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

    filename = f"{uuid.uuid4().hex}.jpg"
    path = Path(current_app.config["UPLOAD_FOLDER"]) / filename
    image.thumbnail((1600, 1600))
    image.save(path, format="JPEG", quality=88, optimize=True)
    return filename, path


def create_analysis(upload):
    """Validate, persist, and analyze one upload for a farmer."""
    filename, source_path = save_valid_image(upload)
    try:
        detection = detect_objects(source_path)
        processed_name = f"annotated-{filename}"
        processed_path = Path(current_app.config["PROCESSED_FOLDER"]) / processed_name
        visual = process_image(source_path, processed_path, detection["boxes"])
        quality = classify_quality(source_path)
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
            analysis_image=f"processed/{processed_name}",
            source_image=f"uploads/{filename}",
        )
        db.session.add(analysis)
        db.session.flush()
    except Exception:
        db.session.rollback()
        (Path(current_app.config["UPLOAD_FOLDER"]) / filename).unlink(missing_ok=True)
        (Path(current_app.config["PROCESSED_FOLDER"]) / f"annotated-{filename}").unlink(
            missing_ok=True
        )
        raise
    return analysis, detection, quality, visual


def analysis_payload(analysis, detection, quality, visual):
    return {
        "analysis_id": analysis.id,
        "image": url_for("static", filename=analysis.source_image),
        "processed_image": url_for("static", filename=analysis.analysis_image)
        if analysis.analysis_image else None,
        "detected_class": detection["detected_class"],
        "confidence": detection["confidence"],
        "suggested_category": detection["suggested_category"],
        "suggestions": detection.get("suggestions", []),
        "detection_message": detection["message"],
        "visual_screening": visual,
        "crops": [
            url_for("static", filename=f"processed/{crop}")
            for crop in visual["crops"]
        ],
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
        current_app.logger.error("Image-analysis dependencies are unavailable: %s", exc)
        return jsonify(error="Image analysis is unavailable because its dependencies are missing."), 503
    except OSError:
        current_app.logger.exception("Unable to process uploaded image")
        return jsonify(error="Image processing failed. Please try another image."), 500
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Unable to save AI analysis")
        return jsonify(error="The image was analyzed, but its results could not be saved."), 500

    return jsonify(analysis_payload(analysis, detection, quality, visual))
