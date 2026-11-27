from sqlalchemy import select

from app.db.models import Photo, PhotoKind
from tests.mechanic_fixtures import CAR, mechanic  # noqa: F401

JPEG = ("stand.jpg", b"\xff\xd8jpeg", "image/jpeg")


def start(env, tmp_path) -> str:
    env.app.state.uploads_dir = tmp_path / "uploads"
    return env.client.post("/api/sessions", json={"vehicle_id": CAR}).json()["session_id"]


def test_stand_photo_is_saved_as_stand(mechanic, tmp_path):  # noqa: F811
    sid = start(mechanic, tmp_path)

    response = mechanic.client.post(f"/api/sessions/{sid}/stand-photo", files={"photo": JPEG})

    assert response.status_code == 201
    with mechanic.factory() as db:
        (photo,) = db.scalars(select(Photo)).all()
    assert photo.kind is PhotoKind.STAND
    assert (tmp_path / "uploads" / photo.path).read_bytes() == b"\xff\xd8jpeg"


def test_retake_adds_a_new_stand_photo(mechanic, tmp_path):  # noqa: F811
    sid = start(mechanic, tmp_path)
    url = f"/api/sessions/{sid}/stand-photo"

    mechanic.client.post(url, files={"photo": JPEG})
    mechanic.client.post(url, files={"photo": JPEG})

    with mechanic.factory() as db:
        assert len(db.scalars(select(Photo)).all()) == 2


def test_stand_photo_in_completed_session_is_409(mechanic, tmp_path):  # noqa: F811
    sid = start(mechanic, tmp_path)
    mechanic.client.post(f"/api/sessions/{sid}/complete")

    response = mechanic.client.post(f"/api/sessions/{sid}/stand-photo", files={"photo": JPEG})

    assert response.status_code == 409


def test_stand_photo_unknown_session_is_404(mechanic, tmp_path):  # noqa: F811
    mechanic.app.state.uploads_dir = tmp_path / "uploads"

    response = mechanic.client.post("/api/sessions/DS-999999/stand-photo", files={"photo": JPEG})

    assert response.status_code == 404


def test_stand_photo_must_be_an_image(mechanic, tmp_path):  # noqa: F811
    sid = start(mechanic, tmp_path)
    text = ("notes.txt", b"hello", "text/plain")

    response = mechanic.client.post(f"/api/sessions/{sid}/stand-photo", files={"photo": text})

    assert response.status_code == 422
