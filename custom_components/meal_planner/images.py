"""Keep meal pictures on the Home Assistant box."""

from __future__ import annotations

from pathlib import Path
import time

from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

URL_PATH = "/meal_planner/images"
MAX_BYTES = 8 * 1024 * 1024
_EXT = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
    "image/avif": "avif",
}


def image_dir(hass: HomeAssistant) -> Path:
    return Path(hass.config.path("meal_planner", "images"))


async def async_register_static(hass: HomeAssistant) -> None:
    folder = image_dir(hass)
    await hass.async_add_executor_job(lambda: folder.mkdir(parents=True, exist_ok=True))
    await hass.http.async_register_static_paths(
        [StaticPathConfig(URL_PATH, str(folder), cache_headers=False)]
    )


def is_local(url: str | None) -> bool:
    return bool(url) and url.startswith(URL_PATH)


async def async_store_image(hass: HomeAssistant, meal_id: str, url: str) -> str:
    """Download a picture and keep it. Returns the local URL."""
    session = async_get_clientsession(hass)
    try:
        async with session.get(
            url, timeout=30, headers={"User-Agent": "HomeAssistantMealPlanner/0.5 (+https://github.com/mhempstock/ha-meal-planner)"}
        ) as resp:
            resp.raise_for_status()
            kind = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
            if kind not in _EXT:
                raise HomeAssistantError(f"That link isn't a picture ({kind or 'unknown type'})")
            data = await resp.content.read(MAX_BYTES + 1)
    except HomeAssistantError:
        raise
    except Exception as err:  # noqa: BLE001
        raise HomeAssistantError(f"Couldn't download picture: {err}") from err
    if len(data) > MAX_BYTES:
        raise HomeAssistantError("Picture is bigger than 8 MB")
    ext = _EXT[kind]
    folder = image_dir(hass)

    def _write() -> None:
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob(f"{meal_id}.*"):
            old.unlink()
        (folder / f"{meal_id}.{ext}").write_bytes(data)

    await hass.async_add_executor_job(_write)
    return f"{URL_PATH}/{meal_id}.{ext}?v={int(time.time())}"


async def async_delete_image(hass: HomeAssistant, meal_id: str) -> None:
    folder = image_dir(hass)

    def _rm() -> None:
        for old in folder.glob(f"{meal_id}.*"):
            old.unlink()

    await hass.async_add_executor_job(_rm)
