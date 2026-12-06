from concurrent.futures import Future, ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
import uuid

from PIL import Image
from sqlalchemy.exc import SQLAlchemyError

from models import Product, db


_CUTOUT_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="product-cutout")
_MAX_CUTOUT_BYTES = 300 * 1024
_MAX_CUTOUT_DIMENSION = 1200


def schedule_product_cutout(app, product_id, source_image):
    if not source_image:
        return
    future = _CUTOUT_EXECUTOR.submit(
        _create_product_cutout, app, product_id, source_image
    )
    future.add_done_callback(lambda task: _log_worker_failure(app, product_id, task))


def remove_product_cutout(app, cutout_image):
    if not cutout_image:
        return
    cutout_dir = (Path(app.static_folder) / "uploads" / "cutouts").resolve()
    path = (Path(app.static_folder) / cutout_image).resolve()
    if path.parent == cutout_dir:
        path.unlink(missing_ok=True)


def _log_worker_failure(app, product_id, future):
    error = future.exception()
    if error is not None:
        app.logger.error(
            "Background cut-out processing failed for product %s: %s",
            product_id,
            error,
            exc_info=(type(error), error, error.__traceback__),
        )


def _create_product_cutout(app, product_id, source_image):
    source_path = Path(app.config["UPLOAD_FOLDER"]) / Path(source_image).name
    if not source_path.is_file():
        app.logger.warning("Product %s source image is missing; skipping cut-out.", product_id)
        return

    try:
        from rembg import remove
    except ImportError:
        app.logger.debug("rembg is unavailable; product %s will use its original photo.", product_id)
        return

    try:
        with Image.open(source_path) as source:
            result = remove(source.convert("RGBA"))
        cutout = _as_rgba_image(result)
        alpha_bounds = cutout.getchannel("A").getbbox()
        if not alpha_bounds:
            raise ValueError("background removal produced an empty image")
        cutout = cutout.crop(alpha_bounds)
        cutout.thumbnail(
            (_MAX_CUTOUT_DIMENSION, _MAX_CUTOUT_DIMENSION),
            Image.Resampling.LANCZOS,
        )
        contents = _encode_cutout(cutout)
    except (OSError, RuntimeError, TypeError, ValueError) as error:
        app.logger.warning(
            "Could not create product cut-out for %s: %s", product_id, error
        )
        return

    output_dir = Path(app.config["UPLOAD_FOLDER"]) / "cutouts"
    output_path = output_dir / f"{uuid.uuid4().hex}.png"
    try:
        static_relative_path = output_path.resolve().relative_to(
            Path(app.static_folder).resolve()
        )
    except ValueError:
        app.logger.error(
            "Cut-out folder for product %s is outside the static directory.", product_id
        )
        return

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(contents)
    except OSError:
        app.logger.exception("Could not save product cut-out for %s.", product_id)
        return

    with app.app_context():
        product = db.session.get(Product, product_id)
        if product is None or product.image != source_image:
            output_path.unlink(missing_ok=True)
            return
        product.cutout_image = static_relative_path.as_posix()
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            output_path.unlink(missing_ok=True)
            app.logger.exception("Could not link product cut-out for %s.", product_id)


def _as_rgba_image(result):
    if isinstance(result, bytes):
        with Image.open(BytesIO(result)) as decoded:
            return decoded.convert("RGBA")
    if isinstance(result, Image.Image):
        return result.convert("RGBA")
    try:
        return Image.fromarray(result).convert("RGBA")
    except (TypeError, ValueError) as error:
        raise TypeError("background remover returned an unsupported image type") from error


def _encode_cutout(image):
    output = BytesIO()
    image.save(output, format="PNG", optimize=True, compress_level=9)
    if output.tell() <= _MAX_CUTOUT_BYTES:
        return output.getvalue()

    for colors in (256, 192, 128, 96):
        output.seek(0)
        output.truncate()
        quantized = image.quantize(
            colors=colors,
            method=Image.Quantize.FASTOCTREE,
            dither=Image.Dither.NONE,
        )
        quantized.save(output, format="PNG", optimize=True, compress_level=9)
        if output.tell() <= _MAX_CUTOUT_BYTES:
            return output.getvalue()
    raise ValueError("optimized cut-out exceeds the 300 KiB size limit")
