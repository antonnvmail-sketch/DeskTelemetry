"""The title and logo shown in the dashboard header."""
from base64 import b64decode
from binascii import Error
from dataclasses import dataclass
from struct import unpack_from


LOGO_WIDTH = 34
LOGO_HEIGHT = 41
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_LOGO_BYTES = 8192


@dataclass(frozen=True)
class Appearance:
    title: str
    logo: str
    png: bytes | None = None


def dashboard_appearance(config: dict) -> Appearance:
    dashboard = config.get("dashboard", {})
    settings = config.get("settings", {})
    if not isinstance(settings, dict):
        raise ValueError("settings должен быть словарём")
    overrides = settings.get("appearance", {})
    if not isinstance(dashboard, dict) or not isinstance(overrides, dict):
        raise ValueError("dashboard и settings.appearance должны быть словарями")
    title = overrides.get("title", dashboard.get("title", "DeskTelemetry"))
    if (not isinstance(title, str) or not title.strip() or len(title.strip()) > 64
            or not title.isprintable() or "$" in title):
        raise ValueError("Название должно содержать от 1 до 64 печатных символов. Символ $ недоступен.")
    logo = overrides.get("logo", dashboard.get("logo", "none"))
    if logo not in ("none", "custom"):
        raise ValueError("Выберите свой логотип или заголовок без логотипа.")
    if logo != "custom":
        return Appearance(title.strip(), logo)

    encoded = overrides.get("logo_png")
    if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_LOGO_BYTES + 2) // 3):
        raise ValueError("Загрузите свой логотип заново.")
    try:
        png = b64decode(encoded, validate=True)
        header = PNG_SIGNATURE + b"\x00\x00\x00\x0dIHDR"
        if (not 33 <= len(png) <= MAX_LOGO_BYTES or not png.startswith(header)
                or unpack_from(">II", png, 16) != (LOGO_WIDTH, LOGO_HEIGHT)
                or not png.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")):
            raise ValueError
    except (Error, ValueError):
        raise ValueError("Логотип повреждён. Загрузите изображение заново.") from None
    return Appearance(title.strip(), logo, png)
