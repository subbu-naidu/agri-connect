from pathlib import Path


def process_image(source_path, output_path, boxes=None):
    """Resize and annotate an image; color percentages are experimental only."""
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("OpenCV and NumPy are required for image processing.") from exc

    image = cv2.imread(str(source_path))
    if image is None:
        raise ValueError("The uploaded file could not be decoded as an image.")

    height, width = image.shape[:2]
    scale = min(1280 / max(width, height), 1.0)
    if scale < 1:
        image = cv2.resize(
            image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA
        )
    scale_x = image.shape[1] / width
    scale_y = image.shape[0] / height

    rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    hsv_image = cv2.cvtColor(rgb_image, cv2.COLOR_RGB2HSV)
    hue, saturation, value = cv2.split(hsv_image)
    dark_pixels = value < 60
    brown_pixels = (
        (hue >= 5) & (hue <= 30) & (saturation >= 45) & (value >= 20) & (value <= 180)
    )
    dark_pixel_percent = round(float(np.count_nonzero(dark_pixels)) / dark_pixels.size * 100, 1)
    brown_pixel_percent = round(float(np.count_nonzero(brown_pixels)) / brown_pixels.size * 100, 1)

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    crop_names = []
    if boxes:
        for index, box in enumerate(boxes, start=1):
            x1, y1, x2, y2 = [
                int(value * scale_x) if index % 2 == 0 else int(value * scale_y)
                for index, value in enumerate(box["xyxy"])
            ]
            x1, x2 = max(x1, 0), min(x2, image.shape[1])
            y1, y2 = max(y1, 0), min(y2, image.shape[0])
            if x2 > x1 and y2 > y1:
                crop_name = f"{Path(output_path).stem}-crop-{index}.jpg"
                crop_path = Path(output_path).parent / crop_name
                if not cv2.imwrite(str(crop_path), image[y1:y2, x1:x2]):
                    raise OSError("Could not save a detected-object crop.")
                crop_names.append(crop_name)
            cv2.rectangle(image, (x1, y1), (x2, y2), (43, 143, 67), 2)
            cv2.putText(
                image, box["label"], (x1, max(y1 - 8, 18)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (43, 143, 67), 2,
            )

    if not cv2.imwrite(str(output_path), image):
        raise OSError("Could not save the processed image.")

    return {
        "dark_pixel_percent": dark_pixel_percent,
        "brown_pixel_percent": brown_pixel_percent,
        "note": (
            "Experimental visual indicator only; not a freshness, damage, ripeness, "
            "or food-safety assessment."
        ),
        "crops": crop_names,
    }
