import hashlib
import json
import mimetypes
import secrets
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from time import time
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

from flask import Blueprint, abort, current_app, send_file, url_for


storage_bp = Blueprint("storage", __name__)
_ALLOWED_AREAS = {"uploads", "processed"}


@dataclass(frozen=True)
class StoredImage:
    reference: str
    path: Path


def store_image(contents, filename, area="uploads"):
    if area not in _ALLOWED_AREAS:
        raise ValueError("Unsupported image storage area.")
    safe_name = Path(filename).name
    if not safe_name or safe_name in {".", ".."}:
        raise ValueError("Invalid image filename.")

    folder_key = "UPLOAD_FOLDER" if area == "uploads" else "PROCESSED_FOLDER"
    local_path = Path(current_app.config[folder_key]) / safe_name
    local_path.parent.mkdir(parents=True, exist_ok=True)
    local_path.write_bytes(contents)

    cloudinary_url = current_app.config.get("CLOUDINARY_URL", "").strip()
    if cloudinary_url:
        try:
            reference = _upload_to_cloudinary(
                cloudinary_url, contents, safe_name, area
            )
        except RuntimeError:
            local_path.unlink(missing_ok=True)
            raise
    elif current_app.config.get("TEMP_FILE_STORAGE"):
        reference = f"temporary:{area}/{safe_name}"
    else:
        reference = f"{area}/{safe_name}"
    return StoredImage(reference=reference, path=local_path)


def image_url(reference):
    if not reference:
        return None
    if reference.startswith("temporary:"):
        return url_for(
            "storage.temporary_media",
            image_key=reference[len("temporary:"):],
        )
    if reference.startswith(("https://", "http://")):
        return reference
    return url_for("static", filename=reference)


def _upload_to_cloudinary(cloudinary_url, contents, filename, area):
    parsed = urlsplit(cloudinary_url)
    cloud_name = parsed.hostname
    api_key = unquote(parsed.username or "")
    api_secret = unquote(parsed.password or "")
    if parsed.scheme != "cloudinary" or not all((cloud_name, api_key, api_secret)):
        raise RuntimeError("CLOUDINARY_URL is not a valid Cloudinary credential URL.")

    timestamp = str(int(time()))
    public_id = f"agriconnect/{area}/{Path(filename).stem}"
    signed_parameters = {"public_id": public_id, "timestamp": timestamp}
    signature_source = "&".join(
        f"{key}={signed_parameters[key]}" for key in sorted(signed_parameters)
    ) + api_secret
    fields = {
        **signed_parameters,
        "api_key": api_key,
        "signature": hashlib.sha1(signature_source.encode("utf-8")).hexdigest(),
    }

    boundary = f"----AgriConnect{secrets.token_hex(16)}"
    body = bytearray()
    for key, value in fields.items():
        body.extend(f"--{boundary}\r\n".encode("ascii"))
        body.extend(
            f'Content-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode(
                "utf-8"
            )
        )
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    body.extend(f"--{boundary}\r\n".encode("ascii"))
    body.extend(
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode(
            "utf-8"
        )
    )
    body.extend(f"Content-Type: {content_type}\r\n\r\n".encode("ascii"))
    body.extend(contents)
    body.extend(f"\r\n--{boundary}--\r\n".encode("ascii"))

    request = Request(
        f"https://api.cloudinary.com/v1_1/{cloud_name}/image/upload",
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("Cloudinary image upload failed; check CLOUDINARY_URL and connectivity.") from exc
    if not isinstance(result, dict):
        raise RuntimeError("Cloudinary returned an invalid image-upload response.")
    image_reference = result.get("secure_url")
    if not isinstance(image_reference, str) or not image_reference.startswith("https://"):
        raise RuntimeError("Cloudinary did not return a secure image URL.")
    return image_reference


@storage_bp.get("/_temporary-media/<path:image_key>")
def temporary_media(image_key):
    if not current_app.config.get("TEMP_FILE_STORAGE"):
        abort(404)
    key_path = PurePosixPath(image_key)
    if (
        len(key_path.parts) != 2
        or key_path.parts[0] not in _ALLOWED_AREAS
        or any(part in {"", ".", ".."} for part in key_path.parts)
        or "\\" in image_key
        or Path(key_path.parts[1]).name != key_path.parts[1]
    ):
        abort(404)

    root = Path(current_app.config["TEMP_STORAGE_ROOT"]).resolve()
    target = (root / Path(*key_path.parts)).resolve()
    if target.parent != root / key_path.parts[0] or not target.is_file():
        abort(404)
    response = send_file(target, conditional=True)
    response.headers["Cache-Control"] = "no-store"
    return response
