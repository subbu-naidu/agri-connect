# Fine-tune a custom produce detector

Use a labelled YOLO **object-detection** dataset that you have permission to use. Roboflow Universe and Kaggle are possible sources; check the dataset licence and annotations yourself. No dataset or image is downloaded by these tools.

The dataset should contain `data.yaml`, image folders, and matching YOLO text labels. Every label row is `class_id x_center y_center width height`, with normalized coordinates. The class IDs must follow the `names` order in `data.yaml`; keep validation images separate from training images.

```text
produce/
  data.yaml
  images/
    train/
    val/
  labels/
    train/
    val/
```

Run locally:

```powershell
python tools/train_yolo.py --data "C:\data\produce\data.yaml" --model yolov8n.pt --epochs 50 --imgsz 640
$env:DETECTOR_BACKEND = "custom"
$env:MODEL_PATH = "runs\produce\custom\weights\best.pt"
flask --app app run
```

Colab-friendly example (upload or mount your own dataset first):

```python
!pip install ultralytics
!python tools/train_yolo.py --data /content/produce/data.yaml --model yolov8n.pt --epochs 50 --imgsz 640
```

Review validation metrics and inspect predictions on images not used in training before using a model. The detector only provides editable suggestions; farmers must confirm product names and grades.
