"""Pull a recipe from a web page's schema.org Recipe data."""

from __future__ import annotations

import html
import json
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

_LD_JSON = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_OG_IMAGE = re.compile(
    r'<meta[^>]+(?:property|name)=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']'
    r'|<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:image["\']',
    re.IGNORECASE,
)


def _image_of(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and value:
        return _image_of(value[0])
    if isinstance(value, dict):
        return value.get("url") or value.get("contentUrl")
    return None


def og_image(page: str) -> str | None:
    m = _OG_IMAGE.search(page)
    return html.unescape(m.group(1) or m.group(2)) if m else None


def _find_recipe(node: Any) -> dict[str, Any] | None:
    if isinstance(node, list):
        for child in node:
            found = _find_recipe(child)
            if found:
                return found
    elif isinstance(node, dict):
        kind = node.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if "Recipe" in kinds:
            return node
        for key in ("@graph", "mainEntity", "itemListElement"):
            if key in node:
                found = _find_recipe(node[key])
                if found:
                    return found
    return None


def parse_recipe_html(page: str) -> dict[str, Any]:
    """Return {name, ingredients} from a page, or raise."""
    for block in _LD_JSON.findall(page):
        try:
            data = json.loads(html.unescape(block.strip()))
        except ValueError:
            continue
        recipe = _find_recipe(data)
        if recipe:
            ingredients = recipe.get("recipeIngredient") or recipe.get("ingredients") or []
            return {
                "name": html.unescape(str(recipe.get("name", "")).strip()),
                "ingredients": [html.unescape(str(i)).strip() for i in ingredients if str(i).strip()],
                "image": _image_of(recipe.get("image")) or og_image(page),
            }
    title = _TITLE.search(page)
    raise HomeAssistantError(
        "No recipe data found on that page"
        + (f" ({html.unescape(title.group(1)).strip()})" if title else "")
    )


async def async_fetch_page(hass: HomeAssistant, url: str) -> str:
    session = async_get_clientsession(hass)
    try:
        async with session.get(
            url, timeout=20, headers={"User-Agent": "HomeAssistantMealPlanner/0.5 (+https://github.com/mhempstock/ha-meal-planner)"}
        ) as resp:
            resp.raise_for_status()
            page = await resp.text()
    except Exception as err:  # noqa: BLE001
        raise HomeAssistantError(f"Couldn't fetch {url}: {err}") from err
    return page


async def async_fetch_recipe(hass: HomeAssistant, url: str) -> dict[str, Any]:
    return parse_recipe_html(await async_fetch_page(hass, url))


async def async_fetch_image(hass: HomeAssistant, url: str) -> str | None:
    """Picture for a page: recipe image if there is one, else og:image."""
    page = await async_fetch_page(hass, url)
    try:
        return parse_recipe_html(page)["image"]
    except HomeAssistantError:
        return og_image(page)
