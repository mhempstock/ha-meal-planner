"""Keep meal pictures on the Home Assistant box."""

from __future__ import annotations

import io
import logging
from pathlib import Path
import time

from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

_LOGGER = logging.getLogger(__name__)

URL_PATH = "/meal_planner/images"
MAX_SIDE = 600
SHRINK_ABOVE = 150 * 1024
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


def shrink(data: bytes) -> tuple[bytes, str] | None:
    """Resize to a dashboard-friendly JPEG. None if Pillow can't read it."""
    try:
        from PIL import Image  # Pillow ships with Home Assistant
    except ImportError:
        return None
    try:
        with Image.open(io.BytesIO(data)) as img:
            img = img.convert("RGB")
            img.thumbnail((MAX_SIDE, MAX_SIDE))
            out = io.BytesIO()
            img.save(out, "JPEG", quality=80, optimize=True, progressive=True)
            return out.getvalue(), "jpg"
    except Exception:  # noqa: BLE001
        return None


def _too_big(path: Path) -> bool:
    if path.stat().st_size > SHRINK_ABOVE:
        return True
    try:
        from PIL import Image

        with Image.open(path) as img:
            return max(img.size) > MAX_SIDE
    except Exception:  # noqa: BLE001
        return False


def _shrink_existing(folder: Path) -> int:
    done = 0
    for path in folder.glob("*.*"):
        if not _too_big(path):
            continue
        result = shrink(path.read_bytes())
        if not result:
            continue
        data, ext = result
        target = path.with_suffix(f".{ext}")
        target.write_bytes(data)
        if target != path:
            path.unlink()
        done += 1
    return done


async def async_register_static(hass: HomeAssistant) -> None:
    folder = image_dir(hass)
    await hass.async_add_executor_job(lambda: folder.mkdir(parents=True, exist_ok=True))
    await hass.http.async_register_static_paths(
        [StaticPathConfig(URL_PATH, str(folder), cache_headers=True)]
    )
    shrunk = await hass.async_add_executor_job(_shrink_existing, folder)
    if shrunk:
        _LOGGER.info("Shrunk %s meal pictures", shrunk)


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
            if int(resp.headers.get("Content-Length") or 0) > MAX_BYTES:
                raise HomeAssistantError("Picture is bigger than 8 MB")
            chunks, size = [], 0
            async for chunk in resp.content.iter_chunked(65536):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HomeAssistantError("Picture is bigger than 8 MB")
                chunks.append(chunk)
            data = b"".join(chunks)
    except HomeAssistantError:
        raise
    except Exception as err:  # noqa: BLE001
        raise HomeAssistantError(f"Couldn't download picture: {err}") from err
    if len(data) > MAX_BYTES:
        raise HomeAssistantError("Picture is bigger than 8 MB")
    ext = _EXT[kind]
    small = await hass.async_add_executor_job(shrink, data)
    if small:
        data, ext = small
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


def fix_image_paths(hass: HomeAssistant, meals: dict) -> bool:
    """Point meals at their picture file if shrinking changed its extension."""
    folder = image_dir(hass)
    changed = False
    for meal in meals.values():
        url = meal.get("image")
        if not is_local(url):
            continue
        name = url.split("/")[-1].split("?")[0]
        if (folder / name).exists():
            continue
        found = sorted(folder.glob(f"{meal['id']}.*"))
        if found:
            meal["image"] = f"{URL_PATH}/{found[0].name}?v={int(time.time())}"
            changed = True
    return changed
