import logging
import os
from functools import lru_cache
from pathlib import Path


QUALITY_LABELS = {"fresh": "Fresh", "damaged": "Damaged", "rotten": "Rotten"}
logger = logging.getLogger(__name__)


@lru_cache(maxsize=4)
def _load_classifier(model_path):
    from ultralytics import YOLO

    return YOLO(model_path)


def classify_quality(image_path):
    """Classify only with an existing trained Ultralytics classification model."""
    model_path = os.environ.get("QUALITY_MODEL_PATH", "").strip()
    if not model_path or not Path(model_path).is_file():
        return {
            "prediction": None,
            "confidence": None,
            "mode": "demo",
            "warning": (
                "Demo mode: no trained quality model file is available. "
                "Manual review is required; no prediction was made."
            ),
            "message": "No quality prediction was made. Inspect the produce and choose its grade yourself.",
        }

    try:
        classifier = _load_classifier(model_path)
        results = classifier.predict(source=str(image_path), verbose=False)
    except ImportError as exc:
        logger.warning("Quality-classifier dependency is unavailable: %s", exc)
        return _unavailable_result(f"Quality model dependencies are unavailable: {exc}")
    except (OSError, RuntimeError) as exc:
        logger.warning("Could not run configured quality model: %s", exc)
        return _unavailable_result(f"Could not load or run the configured quality model: {exc}")
    except Exception as exc:
        logger.exception("Unexpected quality-classifier failure")
        return _unavailable_result("Quality classification failed unexpectedly. Check the application logs.")

    if not results or results[0].probs is None:
        return _unavailable_result(
            "The configured quality model did not return classification probabilities."
        )

    result = results[0]
    top_index = int(result.probs.top1)
    names = result.names
    if isinstance(names, dict):
        label = names.get(top_index)
    elif 0 <= top_index < len(names):
        label = names[top_index]
    else:
        label = None
    prediction = QUALITY_LABELS.get(str(label).strip().casefold())
    confidence = float(result.probs.top1conf.item())
    if prediction is None:
        return _unavailable_result(
            "The configured model labels do not match Fresh, Damaged, and Rotten. "
            "No quality prediction was shown."
        )
    return {
        "prediction": prediction,
        "confidence": confidence,
        "mode": "trained_model",
        "warning": "Model output is an aid for review and may be incorrect.",
        "message": "Review this suggestion and confirm the final quality grade yourself.",
    }


def _unavailable_result(message):
    return {
        "prediction": None,
        "confidence": None,
        "mode": "unavailable",
        "warning": "Manual quality inspection is required.",
        "message": message,
    }
