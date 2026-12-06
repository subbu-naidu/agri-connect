from pathlib import Path

from PIL import Image, ImageDraw


def process_image(source_path, output_path, boxes=None):
    """Resize and annotate an image; color percentages are experimental only."""
    try:
        with Image.open(source_path) as source:
            image = source.convert("RGB")
    except (OSError, ValueError) as exc:
        raise ValueError("The uploaded file could not be decoded as an image.") from exc

    width, height = image.size
    scale = min(1280 / max(width, height), 1.0)
    if scale < 1:
        image = image.resize(
            (max(1, round(width * scale)), max(1, round(height * scale))),
            Image.Resampling.LANCZOS,
        )
    scale_x = image.width / width
    scale_y = image.height / height

    sample = image.copy()
    sample.thumbnail((256, 256), Image.Resampling.BOX)
    hsv_pixels = sample.convert("HSV").get_flattened_data()
    pixel_count = sample.width * sample.height
    dark_count = 0
    brown_count = 0
    for hue, saturation, value in hsv_pixels:
        dark_count += value < 60
        brown_count += (
            7 <= hue <= 43 and saturation >= 45 and 20 <= value <= 180
        )
    dark_pixel_percent = round(dark_count / pixel_count * 100, 1)
    brown_pixel_percent = round(brown_count / pixel_count * 100, 1)

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    crop_names = []
    draw = ImageDraw.Draw(image)
    if boxes:
        for index, box in enumerate(boxes, start=1):
            x1, y1, x2, y2 = box["xyxy"]
            x1 = max(int(x1 * scale_x), 0)
            y1 = max(int(y1 * scale_y), 0)
            x2 = min(int(x2 * scale_x), image.width)
            y2 = min(int(y2 * scale_y), image.height)
            if x2 > x1 and y2 > y1:
                crop_name = f"{Path(output_path).stem}-crop-{index}.jpg"
                crop_path = Path(output_path).parent / crop_name
                image.crop((x1, y1, x2, y2)).save(crop_path, format="JPEG", quality=90)
                crop_names.append(crop_name)
            draw.rectangle((x1, y1, x2, y2), outline=(67, 143, 43), width=2)
            draw.text((x1, max(y1 - 18, 0)), box["label"], fill=(67, 143, 43))

    image.save(output_path, format="JPEG", quality=90)

    return {
        "dark_pixel_percent": dark_pixel_percent,
        "brown_pixel_percent": brown_pixel_percent,
        "note": (
            "Experimental visual indicator only; not a freshness, damage, ripeness, "
            "or food-safety assessment."
        ),
        "crops": crop_names,
    }
