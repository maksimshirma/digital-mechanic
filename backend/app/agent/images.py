import base64
import binascii
import re

ALLOWED_TYPES = ("image/jpeg", "image/png")
MAX_IMAGES = 3
# Клиент сжимает фото до отправки; сервер лишь не пускает слишком большое
MAX_IMAGE_BYTES = 4 * 1024 * 1024

_DATA_URL = re.compile(r"^data:(?P<type>[\w/+.-]+);base64,(?P<data>[A-Za-z0-9+/=\s]+)$")


class InvalidImage(ValueError):
    """Фото не годится для запроса к модели."""


def validate_images(images: list[str]) -> list[str]:
    """Фото чата — data URL в JPEG или PNG; возвращает их же, если всё в порядке."""
    if len(images) > MAX_IMAGES:
        raise InvalidImage(f"не больше {MAX_IMAGES} фото в сообщении")
    for url in images:
        match = _DATA_URL.match(url)
        if match is None:
            raise InvalidImage("фото должно быть data URL в base64")
        if match["type"] not in ALLOWED_TYPES:
            raise InvalidImage("допустимы только JPEG и PNG")
        try:
            size = len(base64.b64decode(match["data"], validate=False))
        except (binascii.Error, ValueError):
            raise InvalidImage("фото не читается как base64") from None
        if size == 0:
            raise InvalidImage("пустое фото")
        if size > MAX_IMAGE_BYTES:
            raise InvalidImage(f"фото больше {MAX_IMAGE_BYTES // (1024 * 1024)} МБ")
    return images
