"""Fine-tune an Ultralytics detector on a local YOLO-format dataset."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path, help="Path to dataset data.yaml")
    parser.add_argument("--model", default="yolov8n.pt", help="Starting detector weights")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--device", default=None, help="For example 0, cpu, or mps")
    parser.add_argument("--project", default="runs/produce")
    parser.add_argument("--name", default="custom")
    args = parser.parse_args()

    data_path = args.data.expanduser().resolve()
    if not data_path.is_file():
        parser.error(f"Dataset YAML does not exist: {data_path}")
    if args.epochs < 1 or args.imgsz < 32:
        parser.error("--epochs must be positive and --imgsz must be at least 32")

    from ultralytics import YOLO

    model = YOLO(args.model)
    train_options = {
        "data": str(data_path),
        "epochs": args.epochs,
        "imgsz": args.imgsz,
        "project": args.project,
        "name": args.name,
    }
    if args.device:
        train_options["device"] = args.device
    result = model.train(**train_options)
    save_dir = Path(result.save_dir)
    print(f"Best weights: {save_dir / 'weights' / 'best.pt'}")


if __name__ == "__main__":
    main()
