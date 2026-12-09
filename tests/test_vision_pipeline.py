from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw
from werkzeug.datastructures import FileStorage

from models import AIAnalysis, Product, db
from routes.ai import save_valid_image
from services.image_storage import image_url, store_image
from tests.conftest import login
from vision import detector, quality_classifier
from vision.image_processing import process_image


def png_bytes(size=(64, 64), color=(40, 130, 30)):
    output = BytesIO()
    Image.new("RGB", size, color).save(output, format="PNG")
    return output.getvalue()


@pytest.mark.parametrize(
    ("filename", "content", "expected_status"),
    [
        ("bad.bmp", png_bytes(), 400),
        ("not-image.png", b"this is not an image", 400),
        ("large.png", b"\x00" * (5 * 1024 * 1024 + 128), 413),
    ],
)
def test_upload_validation(client, app, filename, content, expected_status):
    login(client, "farmer@example.test", "FarmerPass!23")
    response = client.post(
        "/api/ai/analyze",
        data={"image": (BytesIO(content), filename)},
        content_type="multipart/form-data",
    )
    assert response.status_code == expected_status
    with app.app_context():
        assert AIAnalysis.query.count() == 0


def test_detector_reports_missing_ultralytics_without_fabricating_class(monkeypatch, tmp_path):
    def missing_dependency(_model_path):
        raise ImportError("No module named ultralytics")

    monkeypatch.setattr(detector, "_load_model", missing_dependency)
    result = detector.detect_objects(tmp_path / "input.png")
    assert result["detected_class"] is None
    assert result["confidence"] is None
    assert "Ultralytics" in result["message"]


def test_detector_suggests_only_supported_classes_when_model_available(monkeypatch, tmp_path):
    class FakeBox:
        cls = [SimpleNamespace(item=lambda: 0)]
        conf = [SimpleNamespace(item=lambda: 0.91)]
        xyxy = [SimpleNamespace(tolist=lambda: [10, 12, 50, 60])]

    class FakeModel:
        def predict(self, **kwargs):
            assert kwargs["conf"] == pytest.approx(0.001)
            return [SimpleNamespace(names={0: "apple"}, boxes=[FakeBox()])]

    monkeypatch.setattr(detector, "_load_model", lambda _path: FakeModel())
    supported = detector.detect_objects(tmp_path / "apple.jpg")
    assert supported["detected_class"] == "Apple"
    assert supported["suggested_category"] == "Fruits"
    assert supported["confidence"] == pytest.approx(0.91)
    assert supported["boxes"]

    class UnsupportedModel:
        def predict(self, **_kwargs):
            return [SimpleNamespace(names={0: "chair"}, boxes=[FakeBox()])]

    monkeypatch.setattr(detector, "_load_model", lambda _path: UnsupportedModel())
    unsupported = detector.detect_objects(tmp_path / "rice.jpg")
    assert unsupported["detected_class"] is None
    assert unsupported["suggested_category"] is None
    assert "not a supported agricultural product" in unsupported["message"]
    assert unsupported["boxes"] == []

    class LowConfidenceModel:
        def predict(self, **_kwargs):
            low_box = SimpleNamespace(
                cls=[SimpleNamespace(item=lambda: 0)],
                conf=[SimpleNamespace(item=lambda: 0.21)],
                xyxy=[SimpleNamespace(tolist=lambda: [10, 12, 50, 60])],
            )
            return [SimpleNamespace(names={0: "apple"}, boxes=[low_box])]

    monkeypatch.setattr(detector, "_load_model", lambda _path: LowConfidenceModel())
    low_confidence = detector.detect_objects(tmp_path / "uncertain.png")
    assert low_confidence["detected_class"] is None
    assert low_confidence["confidence"] == pytest.approx(0.21)
    assert "low-confidence" in low_confidence["message"]
    assert low_confidence["boxes"] == []


def test_detector_suggests_most_frequent_class_and_keeps_alternatives(monkeypatch, tmp_path):
    def box(class_id, confidence, coords):
        return SimpleNamespace(
            cls=[SimpleNamespace(item=lambda: class_id)],
            conf=[SimpleNamespace(item=lambda: confidence)],
            xyxy=[SimpleNamespace(tolist=lambda: coords)],
        )

    class MultiItemModel:
        def predict(self, **_kwargs):
            return [SimpleNamespace(
                names={0: "apple", 1: "banana", 2: "chair"},
                boxes=[
                    box(0, 0.71, [1, 2, 20, 22]),
                    box(0, 0.65, [24, 2, 44, 22]),
                    box(1, 0.99, [48, 2, 68, 22]),
                    box(2, 0.999, [72, 2, 92, 22]),
                ],
            )]

    monkeypatch.setenv("DETECTOR_BACKEND", "coco")
    monkeypatch.delenv("MODEL_PATH", raising=False)
    monkeypatch.delenv("YOLO_MODEL_PATH", raising=False)
    monkeypatch.setattr(detector, "_load_model", lambda _path: MultiItemModel())
    result = detector.detect_objects(tmp_path / "multiple.jpg")
    assert result["detected_class"] == "Apple"
    assert result["class_counts"] == {"Apple": 2, "Banana": 1}
    assert [item["label"] for item in result["suggestions"]] == ["Apple", "Banana"]
    assert len(result["boxes"]) == 3


def test_yoloworld_and_custom_backends_are_configurable(monkeypatch, tmp_path):
    class TomatoModel:
        def predict(self, **_kwargs):
            box = SimpleNamespace(
                cls=[SimpleNamespace(item=lambda: 0)],
                conf=[SimpleNamespace(item=lambda: 0.8)],
                xyxy=[SimpleNamespace(tolist=lambda: [1, 2, 20, 22])],
            )
            return [SimpleNamespace(names={0: "tomato"}, boxes=[box])]

    loaded = []
    monkeypatch.setenv("DETECTOR_BACKEND", "yoloworld")
    monkeypatch.delenv("MODEL_PATH", raising=False)
    monkeypatch.delenv("YOLO_MODEL_PATH", raising=False)
    monkeypatch.setattr(
        detector, "_load_world_model",
        lambda path: loaded.append(path) or TomatoModel(),
    )
    result = detector.detect_objects(tmp_path / "tomato.jpg")
    assert loaded == ["yolov8s-worldv2.pt"]
    assert result["detected_class"] == "Tomato"

    monkeypatch.setenv("DETECTOR_BACKEND", "custom")
    custom_without_path = detector.detect_objects(tmp_path / "tomato.jpg")
    assert custom_without_path["detected_class"] is None
    assert "MODEL_PATH" in custom_without_path["message"]


def test_saved_uploads_are_resized_and_optimised_jpeg(app):
    source = BytesIO()
    Image.new("RGB", (2400, 1200), (80, 120, 45)).save(source, format="PNG")
    source.seek(0)
    upload = FileStorage(stream=source, filename="large-produce.png")
    with app.app_context():
        stored = save_valid_image(upload)
        path = stored.path
        with Image.open(path) as saved:
            assert path.name.endswith(".jpg")
            assert saved.format == "JPEG"
            assert saved.size == (1600, 800)


def test_ai_route_returns_manual_guidance_when_vision_is_unavailable(
    app, client, monkeypatch
):
    app.config.update(AI_ENABLED=False, LOCAL_AI_AVAILABLE=False)
    monkeypatch.delenv("QUALITY_MODEL_PATH", raising=False)
    login(client, "farmer@example.test", "FarmerPass!23")

    response = client.post(
        "/api/ai/analyze",
        data={"image": (BytesIO(png_bytes()), "produce.png")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    result = response.get_json()
    assert result["recognition_available"] is False
    assert result["detected_class"] is None
    assert result["detection_message"] == (
        "AI recognition is not available on this server, enter details manually."
    )
    assert result["quality"]["mode"] == "demo"
    assert result["processed_image"]


def test_ai_route_falls_back_to_manual_entry_when_remote_service_is_down(
    app, client, monkeypatch
):
    app.config.update(
        AI_ENABLED=True,
        AI_SERVICE_URL="https://inference.example",
        AI_SERVICE_SECRET="test-shared-key",
        LOCAL_AI_AVAILABLE=False,
    )

    def unavailable(_path):
        raise RuntimeError("service unavailable")

    monkeypatch.setattr("routes.ai._remote_analysis", unavailable)
    login(client, "farmer@example.test", "FarmerPass!23")

    response = client.post(
        "/api/ai/analyze",
        data={"image": (BytesIO(png_bytes()), "produce.png")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    result = response.get_json()
    assert result["recognition_available"] is False
    assert result["detection_message"] == (
        "Remote AI recognition is unavailable; enter details manually."
    )


def test_temporary_image_storage_uses_temporary_media_route(app, client, tmp_path):
    app.config.update(
        TEMP_FILE_STORAGE=True,
        TEMP_STORAGE_ROOT=str(tmp_path),
        UPLOAD_FOLDER=str(tmp_path / "uploads"),
        PROCESSED_FOLDER=str(tmp_path / "processed"),
    )
    with app.app_context():
        stored = store_image(png_bytes(), "sample.png")
        with app.test_request_context():
            path = image_url(stored.reference)

    assert path.startswith("/_temporary-media/uploads/")
    response = client.get(path)
    assert response.status_code == 200
    assert response.data == png_bytes()


def test_quality_classifier_demo_mode_has_no_prediction(monkeypatch, tmp_path):
    monkeypatch.delenv("QUALITY_MODEL_PATH", raising=False)
    result = quality_classifier.classify_quality(tmp_path / "produce.jpg")
    assert result["mode"] == "demo"
    assert result["prediction"] is None
    assert result["confidence"] is None
    assert "manual" in result["warning"].lower()
    monkeypatch.setenv("QUALITY_MODEL_PATH", str(tmp_path / "missing.pt"))
    missing = quality_classifier.classify_quality(tmp_path / "produce.jpg")
    assert missing["mode"] == "demo"
    assert missing["prediction"] is None


def test_quality_classifier_accepts_trained_labels_only(monkeypatch, tmp_path):
    model_path = tmp_path / "quality.pt"
    model_path.write_bytes(b"test model marker")

    class FakeClassifier:
        def predict(self, **_kwargs):
            probabilities = SimpleNamespace(top1=0, top1conf=SimpleNamespace(item=lambda: 0.87))
            return [SimpleNamespace(probs=probabilities, names={0: "fresh"})]

    monkeypatch.setenv("QUALITY_MODEL_PATH", str(model_path))
    monkeypatch.setattr(quality_classifier, "_load_classifier", lambda _path: FakeClassifier())
    result = quality_classifier.classify_quality(tmp_path / "produce.jpg")
    assert result["mode"] == "trained_model"
    assert result["prediction"] == "Fresh"
    assert result["confidence"] == pytest.approx(0.87)
    assert "may be incorrect" in result["warning"]

    class WrongLabelsClassifier:
        def predict(self, **_kwargs):
            probabilities = SimpleNamespace(top1=0, top1conf=SimpleNamespace(item=lambda: 0.99))
            return [SimpleNamespace(probs=probabilities, names={0: "tomato"})]

    monkeypatch.setattr(
        quality_classifier, "_load_classifier", lambda _path: WrongLabelsClassifier()
    )
    result = quality_classifier.classify_quality(tmp_path / "produce.jpg")
    assert result["prediction"] is None
    assert result["confidence"] is None
    assert "No quality prediction" in result["message"]


def test_quality_classifier_falls_back_when_ultralytics_is_missing(monkeypatch, tmp_path):
    model_path = tmp_path / "trained-quality.pt"
    model_path.write_bytes(b"model marker")
    monkeypatch.setenv("QUALITY_MODEL_PATH", str(model_path))

    def missing_dependency(_path):
        raise ImportError("No module named ultralytics")

    monkeypatch.setattr(quality_classifier, "_load_classifier", missing_dependency)
    result = quality_classifier.classify_quality(tmp_path / "produce.jpg")
    assert result["mode"] == "unavailable"
    assert result["prediction"] is None
    assert result["confidence"] is None
    assert "Manual quality inspection" in result["warning"]


def test_image_processing_resizes_and_writes_annotated_crop(tmp_path):
    source = tmp_path / "source.png"
    output = tmp_path / "processed" / "annotated.jpg"
    image = Image.new("RGB", (2400, 1600), (0, 0, 0))
    ImageDraw.Draw(image).rectangle((0, 0, 1199, 1599), fill=(70, 40, 20))
    image.save(source)

    visual = process_image(
        source, output,
        boxes=[{"xyxy": [100, 100, 900, 900], "label": "Apple"}],
    )
    assert output.is_file()
    assert visual["dark_pixel_percent"] > 0
    assert visual["brown_pixel_percent"] > 0
    assert "Experimental visual indicator only" in visual["note"]
    crop = output.parent / visual["crops"][0]
    assert crop.is_file()
    with Image.open(output) as processed:
        assert max(processed.size) <= 1280


def test_upload_analysis_is_linked_to_product_after_manual_confirmation(
    app, client, ids, monkeypatch
):
    app.config.update(AI_ENABLED=True, LOCAL_AI_AVAILABLE=True)
    monkeypatch.setattr(
        "routes.ai.detect_objects",
        lambda _path: {
            "detected_class": "Apple", "confidence": 0.92,
            "suggested_category": "Fruits",
            "message": "Test detector suggestion.",
            "boxes": [{"label": "Apple", "confidence": 0.92, "xyxy": [5, 5, 45, 45]}],
        },
    )
    login(client, "farmer@example.test", "FarmerPass!23")
    response = client.post(
        "/farmer/ai-analysis",
        data={"image": (BytesIO(png_bytes()), "apple.png")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert b"Apple" in response.data
    assert b"Experimental visual indicator" in response.data
    with app.app_context():
        analysis = AIAnalysis.query.one()
        analysis_id = analysis.id
        assert analysis.user_id == ids["farmer"]
        assert analysis.product_id is None
        assert analysis.analysis_image and analysis.source_image

    response = client.get(
        f"/farmer/products/new?analysis_id={analysis_id}&product_name=Apple&category=Fruits"
    )
    assert response.status_code == 200
    assert b'value="Apple"' in response.data
    assert b'value="Fruits" selected' in response.data
    response = client.post(
        "/farmer/products/new",
        data={
            "analysis_id": str(analysis_id),
            "product_name": "Red apple",
            "category": "Fruits",
            "quality": "Fresh",
            "quality_confirmed": "yes",
            "quantity": "5",
            "unit": "kg",
            "price": "40",
            "location": "Nashik",
            "description": "Manual grade confirmed.",
        },
    )
    assert response.status_code == 302
    with app.app_context():
        product = Product.query.filter_by(product_name="Red apple").one()
        analysis = AIAnalysis.query.filter_by(id=analysis_id).one()
        assert analysis.product_id == product.id
        assert product.image == analysis.source_image
        assert product.quality == "Fresh"


def test_quality_grade_requires_manual_confirmation(client):
    login(client, "farmer@example.test", "FarmerPass!23")
    response = client.post(
        "/farmer/products/new",
        data={
            "product_name": "Test crop", "category": "Vegetables", "quality": "Fresh",
            "quantity": "2", "unit": "kg", "price": "12", "location": "Town",
        },
    )
    assert response.status_code == 200
    assert b"confirm your selected quality grade" in response.data
