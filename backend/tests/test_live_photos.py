"""Photo uploads against the REAL backend and a REAL MySQL (only the upload folder is a temporary directory per test).
Each test creates its own accounts/reports and removes them afterwards."""
import io
import re
import struct
from datetime import date

import pytest
from PIL import Image

from live_helpers import make_live_fixture

pytestmark = pytest.mark.live_db
live = make_live_fixture()
BODY = {"report_type": "lost", "title": "Live photo calculator", "category": "Electronics", "description": "Blue scientific calculator.",
        "location": "Library", "event_date": date.today().isoformat()}
NAME = re.compile(r"^[0-9a-f]{32}\.jpg$")


def image_bytes(fmt="JPEG", size=(300, 200), color=(200, 30, 30), exif=None, mode="RGB"):
    out = io.BytesIO()
    img = Image.new(mode, size, color if mode == "RGB" else None)
    kwargs = {"exif": exif} if exif is not None else {}
    img.save(out, format=fmt, **kwargs)
    return out.getvalue()


def gps_exif():
    ex = Image.Exif()
    ex[0x010F] = "SecretCameraMaker"                      # Make
    ex[0x0132] = "2026:01:01 10:00:00"                    # DateTime
    ex[0x8825] = {1: "N", 2: (12.0, 34.0, 56.0), 3: "E", 4: (77.0, 12.0, 30.0)}   # GPS IFD
    return ex.tobytes()


def upload(client, rid, data, name="photo.jpg", ctype="image/jpeg"):
    return client.post(f"/api/reports/{rid}/photo", files={"file": (name, data, ctype)})


def new_report(client):
    r = client.post("/api/reports", json=BODY)
    assert r.status_code == 201
    return r.json()["data"]["report"]["id"]


def stored_name(live, rid):
    with live.db.connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT photo_path FROM reports WHERE id = %s", (rid,))
        return cur.fetchone()[0]


def test_valid_upload_is_shown_on_the_right_report_and_survives_reload_and_fresh_login(live):
    a, b = live.user("Asha"), live.user("Ben")
    r1, r2 = new_report(a), new_report(a)
    up = upload(a, r1, image_bytes())
    assert up.status_code == 200 and up.json()["data"]["report"]["has_photo"] is True
    assert a.get(f"/api/reports/{r2}").json()["data"]["report"]["has_photo"] is False              # only the right report
    assert a.get(f"/api/reports/{r2}/photo").status_code == 404
    img = a.get(f"/api/reports/{r1}/photo")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg" and img.headers["x-content-type-options"] == "nosniff"
    assert Image.open(io.BytesIO(img.content)).format == "JPEG"
    fresh, login = live.login(a.email)                                                              # brand-new app + fresh login
    assert login.status_code == 200
    assert fresh.get(f"/api/reports/{r1}").json()["data"]["report"]["has_photo"] is True
    assert fresh.get(f"/api/reports/{r1}/photo").content == img.content
    assert live.anon().get(f"/api/reports/{r1}/photo").status_code == 200                           # photos of open reports are public
    assert b.get(f"/api/reports/{r1}/photo").status_code == 200


def test_stored_file_has_a_safe_generated_name_and_no_metadata(live):
    a = live.user()
    rid = new_report(a)
    up = upload(a, rid, image_bytes(exif=gps_exif()), name="../../evil name.php.jpg")
    assert up.status_code == 200
    name = stored_name(live, rid)
    assert NAME.match(name)                                                                         # random name, not the client's
    files = list(live.photos_dir.iterdir())
    assert [f.name for f in files] == [name] and "evil" not in name
    raw = (live.photos_dir / name).read_bytes()
    saved = Image.open(io.BytesIO(raw))
    assert saved.format == "JPEG" and len(saved.getexif()) == 0
    for needle in (b"GPS", b"SecretCameraMaker", b"Exif", b"2026:01:01"):
        assert needle not in raw
    assert "photo_path" not in up.text and name not in up.text                                      # the file name is never exposed


def test_rotation_is_applied_and_large_images_are_shrunk(live):
    a = live.user()
    rid = new_report(a)
    ex = Image.Exif()
    ex[0x0112] = 6                                                                                  # "rotate 90 degrees"
    assert upload(a, rid, image_bytes(size=(3000, 1000), exif=ex.tobytes())).status_code == 200
    img = Image.open(io.BytesIO(a.get(f"/api/reports/{rid}/photo").content))
    assert max(img.size) <= 1600 and img.height > img.width                                         # rotated upright, then shrunk


def test_png_and_webp_are_accepted_and_converted_to_jpeg(live):
    a = live.user()
    for fmt in ("PNG", "WEBP"):
        rid = new_report(a)
        assert upload(a, rid, image_bytes(fmt=fmt), name=f"p.{fmt.lower()}", ctype=f"image/{fmt.lower()}").status_code == 200
        assert Image.open(io.BytesIO(a.get(f"/api/reports/{rid}/photo").content)).format == "JPEG"
    rid = new_report(a)
    rgba = io.BytesIO()
    Image.new("RGBA", (50, 50), (0, 0, 0, 0)).save(rgba, format="PNG")                              # transparent PNG
    assert upload(a, rid, rgba.getvalue(), name="t.png", ctype="image/png").status_code == 200


def test_replace_and_remove_delete_the_old_file(live):
    a = live.user()
    rid = new_report(a)
    upload(a, rid, image_bytes(color=(255, 0, 0)))
    first = stored_name(live, rid)
    first_bytes = a.get(f"/api/reports/{rid}/photo").content
    assert upload(a, rid, image_bytes(color=(0, 0, 255))).status_code == 200
    second = stored_name(live, rid)
    assert second != first and not (live.photos_dir / first).exists() and (live.photos_dir / second).exists()
    assert a.get(f"/api/reports/{rid}/photo").content != first_bytes
    removed = a.delete(f"/api/reports/{rid}/photo")
    assert removed.status_code == 200 and removed.json()["data"]["report"]["has_photo"] is False
    assert stored_name(live, rid) is None and list(live.photos_dir.iterdir()) == []
    assert a.get(f"/api/reports/{rid}/photo").status_code == 404
    assert a.delete(f"/api/reports/{rid}/photo").status_code in (200, 404, 409)                     # repeating is safe, never a 500


def files(live):
    return list(live.photos_dir.iterdir()) if live.photos_dir.exists() else []


@pytest.mark.parametrize("label,data,name,ctype,status", [
    ("empty file", b"", "e.jpg", "image/jpeg", 422),
    ("text pretending to be jpg", b"this is not an image at all", "a.jpg", "image/jpeg", 422),
    ("php script", b"<?php echo 1; ?>", "shell.php", "application/x-php", 422),
    ("svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "x.svg", "image/svg+xml", 422),
    ("gif (unsupported format)", image_bytes(fmt="GIF", mode="RGB"), "a.gif", "image/gif", 422),
    ("bmp (unsupported format)", image_bytes(fmt="BMP"), "a.bmp", "image/bmp", 422),
    ("truncated jpeg", image_bytes()[:200], "t.jpg", "image/jpeg", 422),
    ("jpeg header then garbage", b"\xff\xd8\xff\xe0" + b"\x00" * 64, "g.jpg", "image/jpeg", 422),
], ids=["empty", "text-as-jpg", "php", "svg", "gif", "bmp", "truncated-jpeg", "jpeg-garbage"])
def test_bad_uploads_are_rejected_clearly_and_change_nothing(live, label, data, name, ctype, status):
    a = live.user()
    rid = new_report(a)
    r = upload(a, rid, data, name=name, ctype=ctype)
    assert r.status_code == status, label
    body = r.json()
    assert body["ok"] is False and body["error"]["code"] == "invalid_photo" and body["error"]["message"]
    assert "Traceback" not in r.text and stored_name(live, rid) is None and files(live) == []


def test_oversized_and_decompression_bomb_uploads_are_rejected(live):
    a = live.user()
    rid = new_report(a)
    r = upload(a, rid, b"\xff\xd8\xff" + b"0" * (5 * 1024 * 1024 + 10))
    assert r.status_code == 413 and r.json()["error"]["code"] == "invalid_photo"
    bomb = io.BytesIO()
    Image.new("L", (6000, 5000), 0).save(bomb, format="PNG")                                        # 30 million pixels, tiny file
    assert len(bomb.getvalue()) < 1024 * 1024
    r = upload(a, rid, bomb.getvalue(), name="b.png", ctype="image/png")
    assert r.status_code == 422 and "too large" in r.json()["error"]["message"].lower()
    assert stored_name(live, rid) is None
    assert a.post(f"/api/reports/{rid}/photo").status_code == 422                                   # no file part at all


def test_a_failed_replacement_keeps_the_existing_photo(live):
    a = live.user()
    rid = new_report(a)
    upload(a, rid, image_bytes())
    before = stored_name(live, rid)
    assert upload(a, rid, b"garbage").status_code == 422
    assert stored_name(live, rid) == before and (live.photos_dir / before).exists()
    assert a.get(f"/api/reports/{rid}/photo").status_code == 200


def test_other_users_and_visitors_cannot_change_a_photo(live):
    a, b = live.user("Asha"), live.user("Ben")
    rid = new_report(a)
    upload(a, rid, image_bytes())
    name = stored_name(live, rid)
    assert upload(b, rid, image_bytes(color=(0, 0, 255))).status_code == 403
    assert b.delete(f"/api/reports/{rid}/photo").status_code == 403
    assert upload(live.anon(), rid, image_bytes()).status_code == 401
    assert live.anon().delete(f"/api/reports/{rid}/photo").status_code == 401
    assert stored_name(live, rid) == name and (live.photos_dir / name).exists()
    assert upload(a, 999999999, image_bytes()).status_code == 404


def test_closed_report_photo_is_hidden_from_others_but_not_the_owner(live):
    a, b = live.user("Asha"), live.user("Ben")
    rid = new_report(a)
    upload(a, rid, image_bytes())
    a.post(f"/api/reports/{rid}/status", json={"status": "closed"})
    assert b.get(f"/api/reports/{rid}/photo").status_code == 404 and live.anon().get(f"/api/reports/{rid}/photo").status_code == 404
    assert a.get(f"/api/reports/{rid}/photo").status_code == 200


def test_a_missing_file_gives_a_clear_404_not_a_crash(live):
    a = live.user()
    rid = new_report(a)
    upload(a, rid, image_bytes())
    (live.photos_dir / stored_name(live, rid)).unlink()                                             # simulate a lost file
    r = a.get(f"/api/reports/{rid}/photo")
    assert r.status_code == 404 and r.json()["ok"] is False and "Traceback" not in r.text
    assert a.get(f"/api/reports/{rid}").status_code == 200                                          # the report itself still loads


def test_unwritable_storage_gives_a_clear_error_and_no_half_saved_state(live, tmp_path):
    a = live.user()
    rid = new_report(a)
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x")                                                                          # a FILE where the folder should be
    from dataclasses import replace
    from core.config import load_settings
    from main import create_app
    app = create_app(replace(load_settings(), upload_dir=blocker / "photos"), database=live.db)
    c, login = live.login(a.email, app)
    assert login.status_code == 200
    try:
        r = upload(c, rid, image_bytes())
    except Exception as exc:                                                                         # an unhandled error would surface here
        pytest.fail(f"upload failure escaped as an exception: {type(exc).__name__}")
    assert r.status_code == 503 and r.json()["error"]["code"] == "photo_storage_unavailable" and str(blocker) not in r.text
    assert stored_name(live, rid) is None
