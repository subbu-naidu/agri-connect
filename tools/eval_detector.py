"""Evaluate product-name suggestions against tests/sample_images/<class_name>/."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vision.detector import detect_objects


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def evaluate(dataset_root):
    class_directories = sorted(
        path for path in dataset_root.iterdir()
        if path.is_dir() and not path.name.startswith(".")
    ) if dataset_root.is_dir() else []
    image_count = sum(
        1 for class_directory in class_directories
        for path in class_directory.rglob("*")
        if path.is_file() and path.suffix.casefold() in IMAGE_SUFFIXES
    )
    if not image_count:
        print(f"No evaluation images found under {dataset_root}.")
        return False

    total_correct = 0
    total_images = 0
    for class_directory in class_directories:
        images = sorted(
            path for path in class_directory.rglob("*")
            if path.is_file() and path.suffix.casefold() in IMAGE_SUFFIXES
        )
        if not images:
            continue
        correct = 0
        failures = []
        for image_path in images:
            result = detect_objects(image_path)
            predicted = result.get("detected_class")
            if predicted and predicted.casefold() == class_directory.name.casefold():
                correct += 1
            else:
                failures.append(
                    f"{image_path.relative_to(dataset_root)} -> "
                    f"{predicted or 'no suggestion'}"
                )
        total_correct += correct
        total_images += len(images)
        print(
            f"{class_directory.name}: {correct}/{len(images)} "
            f"({correct / len(images):.1%})"
        )
        for failure in failures:
            print(f"  FAIL: {failure}")
    print(f"Overall: {total_correct}/{total_images} ({total_correct / total_images:.1%})")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "dataset",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "tests" / "sample_images",
        help="image folders named after the expected product class",
    )
    args = parser.parse_args()
    evaluate(args.dataset)


if __name__ == "__main__":
    main()
