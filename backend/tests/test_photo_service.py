import io

import pytest
from PIL import Image

from services.photo_service import MAX_SIDE, MAX_UPLOAD_BYTES, InvalidPhoto, PhotoStorage, process_image


def make_image(fmt="JPEG", size=(120, 80), mode="RGB", **save_kwargs) -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, (200, 30, 30) if mode == "RGB" else None).save(buf, format=fmt, **save_kwargs)
    return buf.getvalue()


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_real_images_are_accepted_and_always_stored_as_jpeg(fmt):
    out = process_image(make_image(fmt))
    with Image.open(io.BytesIO(out)) as img:
        assert img.format == "JPEG" and img.size == (120, 80)


def test_transparent_png_gets_a_white_background():
    out = process_image(make_image("PNG", mode="RGBA"))
    with Image.open(io.BytesIO(out)) as img:
        assert img.convert("RGB").getpixel((5, 5)) == (255, 255, 255) or sum(img.convert("RGB").getpixel((5, 5))) > 700


def test_hidden_metadata_such_as_gps_is_removed():
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMaker"       # Make
    exif[0x8825] = {1: "N", 2: (12.0, 0.0, 0.0)}  # GPS block
    original = make_image("JPEG", exif=exif.tobytes())
    with Image.open(io.BytesIO(original)) as probe:
        assert probe.getexif().get(0x010F) == "SecretCameraMaker"  # the test image really carries metadata
    cleaned = process_image(original)
    assert b"SecretCameraMaker" not in cleaned
    with Image.open(io.BytesIO(cleaned)) as img:
        assert len(img.getexif()) == 0


def test_large_images_are_shrunk():
    out = process_image(make_image("JPEG", size=(3000, 2000)))
    with Image.open(io.BytesIO(out)) as img:
        assert max(img.size) <= MAX_SIDE


@pytest.mark.parametrize("payload", [
    b"", b"just some text", b"<html><script>alert(1)</script></html>", b"%PDF-1.4 fake",
    b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", b"GIF89a\x01\x00\x01\x00\x00\x00\x00;",
    b"\xff\xd8\xff\xe0" + b"broken jpeg header" * 5, b"MZ\x90\x00 pretend executable",
])
def test_non_images_and_broken_files_are_rejected(payload):
    with pytest.raises(InvalidPhoto) as err:
        process_image(payload)
    assert err.value.status_code in (422, 413) and err.value.code == "invalid_photo"


def test_gif_is_not_an_allowed_format():
    with pytest.raises(InvalidPhoto, match="JPG, PNG or WebP"):
        process_image(make_image("GIF", mode="RGB"))


def test_oversized_upload_is_refused_with_413():
    with pytest.raises(InvalidPhoto) as err:
        process_image(b"\xff\xd8" + b"0" * (MAX_UPLOAD_BYTES + 1))
    assert err.value.status_code == 413


@pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")  # Pillow warns on purpose; we refuse the image
def test_pixel_bomb_is_refused():
    buf = io.BytesIO()
    Image.new("1", (6000, 6000)).save(buf, format="PNG")  # tiny file, 36 million pixels
    assert len(buf.getvalue()) < 100_000
    with pytest.raises(InvalidPhoto, match="too large"):
        process_image(buf.getvalue())


def test_storage_uses_generated_names_and_stays_inside_its_folder(tmp_path):
    storage = PhotoStorage(tmp_path / "photos")
    name = storage.save(b"jpegbytes")
    assert len(name) == 36 and name.endswith(".jpg") and storage.path_for(name).parent == (tmp_path / "photos")
    assert storage.save(b"x") != name


@pytest.mark.parametrize("name", ["../secret.jpg", "..\\secret.jpg", "/etc/passwd", "photo.php", "A" * 32 + ".jpg", "", None,
                                   "0" * 32 + ".jpg.exe", "../" + "0" * 32 + ".jpg"])
def test_names_that_are_not_ours_are_never_resolved(tmp_path, name):
    (tmp_path / "secret.jpg").write_bytes(b"outside")
    storage = PhotoStorage(tmp_path / "photos")
    storage.base_dir.mkdir()
    assert storage.path_for(name) is None


def test_delete_is_safe_for_missing_files_and_bad_names(tmp_path):
    storage = PhotoStorage(tmp_path)
    storage.delete("0" * 32 + ".jpg")
    storage.delete("../../x")
    storage.delete(None)
    name = storage.save(b"x")
    storage.delete(name)
    assert storage.path_for(name) is None


def test_unwritable_storage_is_a_clear_503_and_leaves_no_file(tmp_path):
    from services.photo_service import PhotoStorage, PhotoStorageUnavailable
    blocker = tmp_path / "a-file"
    blocker.write_text("x")                                    # a file where the folder should be
    with pytest.raises(PhotoStorageUnavailable) as err:
        PhotoStorage(blocker / "photos").save(b"jpeg")
    assert err.value.status_code == 503 and str(blocker) not in err.value.message
