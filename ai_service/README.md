# AgriConnect inference service

This small Flask service keeps Ultralytics and model weights outside the Vercel web function. It accepts a JPEG, PNG, or WebP image at `POST /analyze`, requires the `X-AgriConnect-AI-Secret` header, and returns detector suggestions plus the quality-classifier response. `GET /healthz` is an unauthenticated health check.

Deploy from the repository root with `gunicorn ai_service.app:app`. Install `ai_service/requirements.txt` on an inference host such as Render, Railway, or Hugging Face Spaces. Set the same `AI_SERVICE_SECRET` on this service and the web app. Configure `DETECTOR_BACKEND`, `MODEL_PATH` (or `YOLO_MODEL_PATH`), `YOLO_CONFIDENCE_THRESHOLD`, and optionally `QUALITY_MODEL_PATH` on the inference host. Keep model weights in mounted/external storage or fetch them during service startup; never place them in the Vercel web bundle.

For a CPU-only PyTorch installation, install the host's supported CPU wheel before the service requirements:

```sh
pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision
pip install -r ai_service/requirements.txt
```

The service is an optional inference bridge, not a crop-specific accuracy guarantee. Validate any chosen model with representative labeled images and retain the farmer's manual confirmation step. If inference times out or is unavailable, the web app returns manual-entry guidance and continues to support product listings.
