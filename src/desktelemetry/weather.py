import json
from math import isfinite
from urllib.parse import urlencode
from urllib.request import urlopen


API = "https://api.open-meteo.com/v1/forecast"
MAX_LOCATIONS = 5


def weather_collector(config: dict):
    index, module = next(
        (index, module) for index, module in enumerate(config["modules"]) if module["id"] == "weather"
    )
    field = f"modules[{index}].locations"
    locations = module.get("locations", [])
    if not isinstance(locations, list) or len(locations) > MAX_LOCATIONS:
        raise ValueError(f"{field}: ожидается список из 0–{MAX_LOCATIONS} населённых пунктов")

    points = []
    names = set()
    for index, entry in enumerate(locations):
        item = f"{field}[{index}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{item} должен быть словарём")
        enabled = entry.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError(f"{item}.enabled должен быть true или false")
        if not enabled:
            continue
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip() or not name.isprintable() or name.strip() in names:
            raise ValueError(f"{item}.name: укажите уникальное имя")
        name = name.strip()
        names.add(name)
        latitude = entry.get("latitude")
        longitude = entry.get("longitude")
        if type(latitude) not in (int, float) or not -90 <= latitude <= 90:
            raise ValueError(f"{item}.latitude: ожидается число от -90 до 90")
        if type(longitude) not in (int, float) or not -180 <= longitude <= 180:
            raise ValueError(f"{item}.longitude: ожидается число от -180 до 180")
        points.append((name, latitude, longitude))

    if not points:
        return None

    def collect():
        return {"locations": [sample(*point) for point in points]}

    return collect


def sample(name: str, latitude: float, longitude: float) -> dict:
    query = urlencode({
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,weather_code,is_day",
        "daily": "temperature_2m_min,temperature_2m_max",
        "timezone": "auto",
        "forecast_days": 2,
    })
    try:
        with urlopen(f"{API}?{query}", timeout=4) as response:
            data = json.load(response)
        current = data["current"]
        daily = data["daily"]
        temperature = current["temperature_2m"]
        low = daily["temperature_2m_min"][1]
        high = daily["temperature_2m_max"][1]
        if any(type(value) not in (int, float) or not isfinite(value) for value in (temperature, low, high)):
            raise ValueError("temperature")
        date = daily["time"][1]
        code = current["weather_code"]
        if not isinstance(date, str) or type(code) is not int or low > high:
            raise ValueError("forecast")
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return {"name": name, "status": "unavailable"}

    return {
        "name": name,
        "status": "ok",
        "temperature_celsius": temperature,
        "weather_code": code,
        "is_day": current.get("is_day") == 1,
        "tomorrow_date": date,
        "tomorrow_min_celsius": low,
        "tomorrow_max_celsius": high,
    }
