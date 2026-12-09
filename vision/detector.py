import logging
import math
import os
from functools import lru_cache

from config import DETECTOR_CLASSES, PRODUCT_CATEGORIES
from flask import current_app, has_app_context


logger = logging.getLogger(__name__)


def _confidence_threshold(value=None):
    try:
        raw_value = value if value is not None else os.environ.get(
            "YOLO_CONFIDENCE_THRESHOLD", "0.25"
        )
        threshold = float(raw_value)
        if math.isfinite(threshold) and 0 < threshold <= 1:
            return threshold
    except ValueError:
        pass
    logger.warning("Invalid YOLO_CONFIDENCE_THRESHOLD; using 0.25.")
    return 0.25


CONFIDENCE_THRESHOLD = _confidence_threshold()


@lru_cache(maxsize=4)
def _load_model(model_path):
    from ultralytics import YOLO

    return YOLO(model_path)


@lru_cache(maxsize=2)
def _load_world_model(model_path):
    from ultralytics import YOLOWorld

    model = YOLOWorld(model_path)
    model.set_classes(list(DETECTOR_CLASSES))
    return model


def _class_name(names, class_id):
    if isinstance(names, dict):
        return names.get(class_id)
    if 0 <= class_id < len(names):
        return names[class_id]
    return None


def detect_objects(image_path):
    """Return cautious product suggestions from all supported detections."""
    if has_app_context():
        backend = str(current_app.config.get("DETECTOR_BACKEND", "coco")).strip().casefold()
        model_path = (
            current_app.config.get("MODEL_PATH")
            or os.environ.get("MODEL_PATH")
            or os.environ.get("YOLO_MODEL_PATH")
        )
        threshold = _confidence_threshold(
            current_app.config.get("YOLO_CONFIDENCE_THRESHOLD", "0.25")
        )
    else:
        backend = os.environ.get("DETECTOR_BACKEND", "coco").strip().casefold()
        model_path = os.environ.get("MODEL_PATH") or os.environ.get("YOLO_MODEL_PATH")
        threshold = CONFIDENCE_THRESHOLD
    if backend == "coco":
        model_path = model_path or "yolov8n.pt"
        loader = _load_model
    elif backend == "custom":
        if not model_path:
            return _unavailable_result(
                "Custom detection needs MODEL_PATH to point to a trained model."
            )
        loader = _load_model
    elif backend == "yoloworld":
        model_path = model_path or "yolov8s-worldv2.pt"
        loader = _load_world_model
    else:
        return _unavailable_result(
            "DETECTOR_BACKEND must be coco, yoloworld, or custom."
        )

    try:
        model = loader(model_path)
        results = model.predict(
            source=str(image_path), conf=0.001, verbose=False
        )
    except ImportError as exc:
        logger.warning("Object detector dependency is unavailable: %s", exc)
        return _unavailable_result(
            "Object detection is unavailable because Ultralytics or a dependency is not installed."
        )
    except (OSError, RuntimeError) as exc:
        logger.warning("Object detector could not load or run model %s: %s", model_path, exc)
        return _unavailable_result(
            "Object detection is unavailable. Check the configured model path and dependencies."
        )
    except Exception:
        logger.exception("Unexpected object-detector failure")
        return _unavailable_result(
            "Object detection failed unexpectedly. Check the application logs."
        )

    if not results:
        return _unsupported_result(None, None)

    result = results[0]
    names = result.names
    detections = []
    unsupported_seen = False
    for box in result.boxes or []:
        class_id = int(box.cls[0].item())
        confidence = float(box.conf[0].item())
        label = _class_name(names, class_id)
        if label is None:
            continue
        label = str(label).strip()
        category = PRODUCT_CATEGORIES.get(label.casefold())
        if not category:
            unsupported_seen = True
            continue
        detections.append({
            "label": label,
            "confidence": confidence,
            "category": category,
            "xyxy": [int(value) for value in box.xyxy[0].tolist()],
        })

    if not detections:
        return _unsupported_result(
            None, "unsupported_class" if unsupported_seen else None
        )

    confident = [
        detection for detection in detections
        if detection["confidence"] >= threshold
    ]
    if not confident:
        best = max(detections, key=lambda detection: detection["confidence"])
        return _unsupported_result(best["confidence"], "low_confidence")

    grouped = {}
    for detection in confident:
        key = detection["label"].casefold()
        grouped.setdefault(key, []).append(detection)
    ranked_classes = sorted(
        grouped.values(),
        key=lambda items: (len(items), max(item["confidence"] for item in items)),
        reverse=True,
    )
    suggestions = []
    for items in ranked_classes[:4]:
        best = max(items, key=lambda item: item["confidence"])
        suggestions.append({
            "label": best["label"].title(),
            "confidence": best["confidence"],
            "category": best["category"],
            "count": len(items),
        })
    class_counts = {
        max(items, key=lambda item: item["confidence"])["label"].title(): len(items)
        for items in ranked_classes
    }
    primary = suggestions[0]
    supported_boxes = [
        {
            "label": detection["label"].title(),
            "confidence": detection["confidence"],
            "xyxy": detection["xyxy"],
        }
        for detection in confident
    ]
    return {
        "detected_class": primary["label"],
        "confidence": primary["confidence"],
        "suggested_category": primary["category"],
        "suggestions": suggestions,
        "class_counts": class_counts,
        "boxes": supported_boxes,
        "recognition_available": True,
        "message": (
            "Possible produce suggestions from an object-detection model. "
            "It may not identify every crop; confirm or correct the name and category."
        ),
    }


def _unsupported_result(confidence, reason=None):
    if reason == "low_confidence":
        message = (
            "Not sure: this low-confidence detection is below the threshold. "
            "Please identify the produce and confirm it manually."
        )
    elif reason == "unsupported_class":
        message = (
            "The detected object is not a supported agricultural product. "
            "Please identify it manually."
        )
    else:
        message = (
            "No supported produce was identified. The model may not recognize this crop; "
            "please identify it manually."
        )
    return {
        "detected_class": None,
        "confidence": confidence,
        "suggested_category": None,
        "suggestions": [],
        "class_counts": {},
        "boxes": [],
        "recognition_available": True,
        "message": message,
    }


def _unavailable_result(message):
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
