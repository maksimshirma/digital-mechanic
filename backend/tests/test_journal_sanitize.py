import base64

from app.config.settings import load_settings
from app.journal.sanitize import SECRET_MASK, sanitize_content, secrets_from_settings

SECRETS = ["sk-or-secret-key", "demo-code", "chief-code"]


def _data_url(size: int, kind: str = "image/jpeg") -> str:
    return f"data:{kind};base64,{base64.b64encode(b'x' * size).decode()}"


def test_secrets_masked_in_nested_fields():
    content = {
        "call": {"args": {"note": "ключ sk-or-secret-key в тексте"}},
        "observation": ["код demo-code", {"deep": ["chief-code"]}],
        "tokens": 12,
    }
    clean = sanitize_content(content, SECRETS)
    assert clean == {
        "call": {"args": {"note": f"ключ {SECRET_MASK} в тексте"}},
        "observation": [f"код {SECRET_MASK}", {"deep": [SECRET_MASK]}],
        "tokens": 12,
    }


def test_secrets_masked_in_keys_and_empty_secret_ignored():
    clean = sanitize_content({"demo-code": "значение"}, ["", "demo-code"])
    assert clean == {SECRET_MASK: "значение"}


def test_longer_secret_masked_before_shorter_one_it_contains():
    clean = sanitize_content("abc-long-secret", ["abc", "abc-long-secret"])
    assert clean == SECRET_MASK


def test_headers_and_config_dropped():
    content = {
        "call": {"headers": {"Authorization": "Bearer x"}, "name": "search"},
        "Config": {"ml": "http://ml"},
        "Authorization": "Bearer y",
    }
    assert sanitize_content(content, SECRETS) == {"call": {"name": "search"}}


def test_image_replaced_with_description_and_path():
    url = _data_url(3000)
    content = {"messages": [{"type": "image_url", "image_url": {"url": url}}]}
    clean = sanitize_content(content, SECRETS, {url: "DS-000001/a.jpg"})
    assert clean["messages"][0]["image_url"]["url"] == "[image: image/jpeg, 3 КБ, DS-000001/a.jpg]"


def test_image_without_photo_record_has_no_path():
    url = _data_url(100, "image/png")
    clean = sanitize_content({"image": url}, SECRETS)
    assert clean == {"image": "[image: image/png, 1 КБ]"}


def test_image_inside_longer_text_replaced():
    clean = sanitize_content(f"фото {_data_url(10)} конец", SECRETS)
    assert clean == "фото [image: image/jpeg, 1 КБ] конец"


def test_plain_values_untouched():
    content = {"model": "m", "tokens": {"in": 1, "out": 2, "cached": 0}, "ok": True, "x": None}
    assert sanitize_content(content, SECRETS) == content


def test_secrets_from_settings(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-secret-key")
    settings = load_settings()
    values = secrets_from_settings(settings)
    assert "sk-or-secret-key" in values
    assert settings.access_code.get_secret_value() in values
    assert settings.chief_access_code.get_secret_value() in values
