import io
import re
import uuid
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from core.errors import AppError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 25_000_000
MAX_SIDE = 1600
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
STORED_NAME = re.compile(r"^[0-9a-f]{32}\.jpg$")

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class InvalidPhoto(AppError):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(status_code, "invalid_photo", message)


def process_image(data: bytes) -> bytes:
    if not data:
        raise InvalidPhoto("The photo file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise InvalidPhoto(f"The photo must be smaller than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.", 413)
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.format not in ALLOWED_FORMATS:
                raise InvalidPhoto("Choose a JPG, PNG or WebP image.")
            if img.width * img.height > MAX_PIXELS:
                raise InvalidPhoto("That image is too large (too many pixels).")
            img.load()
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                background = Image.new("RGB", img.size, (255, 255, 255))
                background.paste(img, mask=img.getchannel("A"))
                img = background
            else:
                img = img.convert("RGB")
            img.thumbnail((MAX_SIDE, MAX_SIDE))
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=85, optimize=True)
            return out.getvalue()
    except InvalidPhoto:
        raise
    except Image.DecompressionBombError:
        raise InvalidPhoto("That image is too large (too many pixels).") from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise InvalidPhoto("That file is not a valid JPG, PNG or WebP image.") from None


class PhotoStorageUnavailable(AppError):
    def __init__(self):
        super().__init__(
            503,
            "photo_storage_unavailable",
            "Photos can't be saved right now. Your report is unchanged. Please try again later.",
        )


class PhotoStorage:
    def __init__(self, base_dir: Path):
        self.base_dir = Path(base_dir)

    def save(self, jpeg_bytes: bytes) -> str:
        name = f"{uuid.uuid4().hex}.jpg"
        try:
            self.base_dir.mkdir(parents=True, exist_ok=True)
            (self.base_dir / name).write_bytes(jpeg_bytes)
        except OSError:
            (self.base_dir / name).unlink(missing_ok=True) if self.base_dir.is_dir() else None
            raise PhotoStorageUnavailable() from None
        return name

    def path_for(self, name: str | None) -> Path | None:
        if not name or not STORED_NAME.match(name):
            return None
        path = self.base_dir / name
        return path if path.is_file() else None

    def delete(self, name: str | None) -> None:
        path = self.path_for(name)
        if path is not None:
            path.unlink(missing_ok=True)
