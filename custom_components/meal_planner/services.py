"""Meal Planner actions."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from typing import Any

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
import homeassistant.helpers.config_validation as cv
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_AISLES,
    ATTR_COMPLETED_ONLY,
    ATTR_DATE,
    ATTR_DAYS,
    ATTR_END,
    ATTR_INGREDIENTS,
    ATTR_ITEMS,
    ATTR_MEAL,
    ATTR_NAME,
    ATTR_NOTES,
    ATTR_QUERY,
    ATTR_REPLACE,
    ATTR_SAVE,
    ATTR_START,
    ATTR_TAGS,
    ATTR_URL,
    DOMAIN,
)
from homeassistant.exceptions import HomeAssistantError

from .images import async_delete_image, async_store_image, is_local
from .recipe_import import async_fetch_image, async_fetch_recipe
from .store import MealPlannerStore

_INGREDIENT = vol.Any(
    cv.string,
    vol.Schema(
        {
            vol.Required("name"): cv.string,
            vol.Optional("quantity"): cv.string,
            vol.Optional("aisle"): cv.string,
            vol.Optional("note"): cv.string,
        }
    ),
)

_MEAL_FIELDS = {
    vol.Required(ATTR_NAME): cv.string,
    vol.Optional(ATTR_INGREDIENTS): vol.All(cv.ensure_list, [_INGREDIENT]),
    vol.Optional(ATTR_URL): cv.string,
    vol.Optional("image"): cv.string,
    vol.Optional(ATTR_NOTES): cv.string,
    vol.Optional(ATTR_TAGS): vol.All(cv.ensure_list, [cv.string]),
}

SCHEMAS = {
    "save_meal": vol.Schema(_MEAL_FIELDS),
    "save_meals": vol.Schema(
        {vol.Required("meals"): vol.All(cv.ensure_list, [vol.Schema(_MEAL_FIELDS)])}
    ),
    "delete_meal": vol.Schema({vol.Required(ATTR_NAME): cv.string}),
    "save_ingredient": vol.Schema(
        {
            vol.Required(ATTR_NAME): cv.string,
            vol.Optional("aisle"): cv.string,
            vol.Optional("aliases"): vol.All(cv.ensure_list, [cv.string]),
            vol.Optional("rename"): cv.string,
        }
    ),
    "get_ingredients": vol.Schema(
        {vol.Optional(ATTR_QUERY): cv.string, vol.Optional("aisle"): cv.string}
    ),
    "merge_ingredients": vol.Schema(
        {vol.Required("source"): cv.string, vol.Required("target"): cv.string}
    ),
    "delete_ingredient": vol.Schema({vol.Required(ATTR_NAME): cv.string}),
    "get_meals": vol.Schema({vol.Optional(ATTR_QUERY): cv.string}),
    "import_recipe": vol.Schema(
        {
            vol.Required(ATTR_URL): cv.string,
            vol.Optional(ATTR_NAME): cv.string,
            vol.Optional(ATTR_TAGS): vol.All(cv.ensure_list, [cv.string]),
            vol.Optional(ATTR_SAVE, default=True): cv.boolean,
        }
    ),
    "link_recipe": vol.Schema(
        {
            vol.Required(ATTR_MEAL): cv.string,
            vol.Required(ATTR_URL): cv.string,
            vol.Optional("image"): cv.string,
        }
    ),
    "set_image": vol.Schema(
        {
            vol.Required(ATTR_MEAL): cv.string,
            vol.Exclusive("image", "source"): cv.string,
            vol.Exclusive("page", "source"): cv.string,
        }
    ),
    "cache_images": vol.Schema({vol.Optional("refresh", default=False): cv.boolean}),
    "set_images": vol.Schema(
        {
            vol.Required("images"): vol.All(
                cv.ensure_list,
                [
                    vol.Schema(
                        {
                            vol.Required(ATTR_MEAL): cv.string,
                            vol.Exclusive("image", "source"): cv.string,
                            vol.Exclusive("page", "source"): cv.string,
                        }
                    )
                ],
            )
        }
    ),
    "plan_meal": vol.Schema(
        {vol.Required(ATTR_DATE): cv.date, vol.Required(ATTR_MEAL): cv.string}
    ),
    "plan_week": vol.Schema(
        {
            vol.Required("plan"): vol.All(
                cv.ensure_list,
                [vol.Schema({vol.Required(ATTR_DATE): cv.date, vol.Required(ATTR_MEAL): cv.string})],
            )
        }
    ),
    "clear_plan": vol.Schema(
        {vol.Required(ATTR_START): cv.date, vol.Optional(ATTR_END): cv.date}
    ),
    "get_plan": vol.Schema(
        {
            vol.Optional(ATTR_START): cv.date,
            vol.Optional(ATTR_DAYS, default=7): vol.All(int, vol.Range(min=1, max=60)),
        }
    ),
    "build_shopping_list": vol.Schema(
        {
            vol.Optional(ATTR_START): cv.date,
            vol.Optional(ATTR_DAYS, default=7): vol.All(int, vol.Range(min=1, max=31)),
            vol.Optional(ATTR_REPLACE, default=True): cv.boolean,
        }
    ),
    "add_meal_to_list": vol.Schema({vol.Required(ATTR_MEAL): cv.string}),
    "add_items": vol.Schema({vol.Required(ATTR_ITEMS): vol.All(cv.ensure_list, [_INGREDIENT])}),
    "get_shopping_list": vol.Schema({}),
    "clear_shopping_list": vol.Schema(
        {vol.Optional(ATTR_COMPLETED_ONLY, default=True): cv.boolean}
    ),
    "set_aisle_order": vol.Schema(
        {vol.Required(ATTR_AISLES): vol.All(cv.ensure_list, [cv.string])}
    ),
}


def _today() -> date:
    return dt_util.now().date()




def async_register_services(hass: HomeAssistant, store: MealPlannerStore) -> None:
    """Register every action."""

    async def keep_image(meal: dict[str, Any], url: str | None, strict: bool) -> dict[str, Any]:
        """Download a web picture onto the HA box and point the meal at it."""
        if not url:
            return meal
        if is_local(url):
            return await store.async_save_meal(meal["name"], image=url)
        try:
            local = await async_store_image(hass, meal["id"], url)
        except HomeAssistantError:
            if strict:
                raise
            return meal
        return await store.async_save_meal(meal["name"], image=local, image_source=url)

    async def save_meal(call: ServiceCall) -> ServiceResponse:
        d = call.data
        meal = await store.async_save_meal(
            d[ATTR_NAME], d.get(ATTR_INGREDIENTS), d.get(ATTR_URL), d.get(ATTR_NOTES), d.get(ATTR_TAGS),
        )
        meal = await keep_image(meal, d.get("image"), strict=True)
        return {"meal": store.meal_view(meal)}

    async def save_meals(call: ServiceCall) -> ServiceResponse:
        names = []
        for d in call.data["meals"]:
            meal = await store.async_save_meal(
                d[ATTR_NAME], d.get(ATTR_INGREDIENTS), d.get(ATTR_URL), d.get(ATTR_NOTES),
                d.get(ATTR_TAGS), save=False,
            )
            names.append(meal["name"])
        await store.async_save()
        for d in call.data["meals"]:
            if d.get("image"):
                await keep_image(store.find_meal(d[ATTR_NAME]), d["image"], strict=False)
        return {"saved": names, "total_meals": len(store.meals)}

    async def delete_meal(call: ServiceCall) -> ServiceResponse:
        meal = store.find_meal(call.data[ATTR_NAME])
        if meal:
            await async_delete_image(hass, meal["id"])
        if not await store.async_delete_meal(call.data[ATTR_NAME]):
            raise ServiceValidationError(f"No meal called {call.data[ATTR_NAME]}")
        return {"deleted": call.data[ATTR_NAME]}

    async def get_meals(call: ServiceCall) -> ServiceResponse:
        return {"meals": [store.meal_view(m) for m in store.search_meals(call.data.get(ATTR_QUERY))]}

    async def save_ingredient(call: ServiceCall) -> ServiceResponse:
        ing = await store.async_save_ingredient(
            call.data[ATTR_NAME], call.data.get("aisle"), call.data.get("aliases"), call.data.get("rename")
        )
        return {"ingredient": {**ing, "used_in": store.ingredient_usage(ing["id"])}}

    async def get_ingredients(call: ServiceCall) -> ServiceResponse:
        return {"ingredients": store.search_ingredients(call.data.get(ATTR_QUERY), call.data.get("aisle"))}

    async def merge_ingredients(call: ServiceCall) -> ServiceResponse:
        try:
            ing = await store.async_merge_ingredients(call.data["source"], call.data["target"])
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        return {"ingredient": ing}

    async def delete_ingredient(call: ServiceCall) -> ServiceResponse:
        try:
            await store.async_delete_ingredient(call.data[ATTR_NAME])
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        return {"deleted": call.data[ATTR_NAME]}

    async def import_recipe(call: ServiceCall) -> ServiceResponse:
        recipe = await async_fetch_recipe(hass, call.data[ATTR_URL])
        name = call.data.get(ATTR_NAME) or recipe["name"] or call.data[ATTR_URL]
        if not call.data[ATTR_SAVE]:
            return {"preview": {"name": name, "image": recipe.get("image"), "ingredients": recipe["ingredients"]}}
        meal = await store.async_save_meal(
            name, recipe["ingredients"], call.data[ATTR_URL], None, call.data.get(ATTR_TAGS),
        )
        meal = await keep_image(meal, recipe.get("image"), strict=False)
        return {"meal": store.meal_view(meal)}

    async def link_recipe(call: ServiceCall) -> ServiceResponse:
        meal = store.find_meal(call.data[ATTR_MEAL])
        if not meal:
            raise ServiceValidationError(f"No meal called {call.data[ATTR_MEAL]}")
        image = call.data.get("image") or await async_fetch_image(hass, call.data[ATTR_URL])
        meal = await store.async_save_meal(meal["name"], url=call.data[ATTR_URL])
        meal = await keep_image(meal, image, strict=False)
        return {"meal": meal["name"], "url": meal["url"], "image": meal.get("image")}

    async def set_image(call: ServiceCall) -> ServiceResponse:
        meal = store.find_meal(call.data[ATTR_MEAL])
        if not meal:
            raise ServiceValidationError(f"No meal called {call.data[ATTR_MEAL]}")
        image = call.data.get("image")
        if not image and call.data.get("page"):
            image = await async_fetch_image(hass, call.data["page"])
            if not image:
                raise ServiceValidationError("No picture found on that page")
        meal = await keep_image(meal, image, strict=True)
        return {"meal": meal["name"], "image": meal.get("image")}

    async def set_images(call: ServiceCall) -> ServiceResponse:
        """One at a time, politely, so image hosts don't rate-limit us."""
        done, failed = [], []
        for row in call.data["images"]:
            meal = store.find_meal(row[ATTR_MEAL])
            if not meal:
                failed.append({"meal": row[ATTR_MEAL], "error": "no such meal"})
                continue
            try:
                image = row.get("image")
                if not image and row.get("page"):
                    image = await async_fetch_image(hass, row["page"])
                if not image:
                    raise HomeAssistantError("no picture found")
                meal = await keep_image(meal, image, strict=True)
                done.append(meal["name"])
            except HomeAssistantError as err:
                failed.append({"meal": meal["name"], "error": str(err)})
            await asyncio.sleep(1.5)
        return {"stored": done, "failed": failed}

    async def cache_images(call: ServiceCall) -> ServiceResponse:
        done, failed = [], []
        for meal in list(store.meals.values()):
            url = meal.get("image")
            if call.data["refresh"] and meal.get("image_source"):
                url = meal["image_source"]
            elif not url or is_local(url):
                continue
            try:
                await keep_image(meal, url, strict=True)
                done.append(meal["name"])
            except HomeAssistantError as err:
                failed.append({"meal": meal["name"], "error": str(err)})
            await asyncio.sleep(1.5)
        return {"stored": done, "failed": failed}

    async def plan_meal(call: ServiceCall) -> ServiceResponse:
        entry = await store.async_plan(call.data[ATTR_DATE], call.data[ATTR_MEAL])
        return {"date": call.data[ATTR_DATE].isoformat(), **entry, "in_library": entry["meal_id"] is not None}

    async def plan_week(call: ServiceCall) -> ServiceResponse:
        out = []
        for row in call.data["plan"]:
            entry = await store.async_plan(row[ATTR_DATE], row[ATTR_MEAL], save=False)
            out.append({"date": row[ATTR_DATE].isoformat(), **entry, "in_library": entry["meal_id"] is not None})
        await store.async_save()
        return {"planned": out}

    async def clear_plan(call: ServiceCall) -> ServiceResponse:
        start = call.data[ATTR_START]
        removed = await store.async_clear_plan(start, call.data.get(ATTR_END, start))
        return {"removed": removed}

    async def get_plan(call: ServiceCall) -> ServiceResponse:
        start = call.data.get(ATTR_START) or _today()
        end = start + timedelta(days=call.data[ATTR_DAYS] - 1)
        return {"start": start.isoformat(), "end": end.isoformat(), "plan": store.plan_between(start, end)}

    async def build_shopping_list(call: ServiceCall) -> ServiceResponse:
        start = call.data.get(ATTR_START) or _today()
        end = start + timedelta(days=call.data[ATTR_DAYS] - 1)
        result = await store.async_build_list(start, end, call.data[ATTR_REPLACE])
        return {**result, "by_aisle": store.shopping_by_aisle()}

    async def add_meal_to_list(call: ServiceCall) -> ServiceResponse:
        meal = await store.async_add_meal_to_list(call.data[ATTR_MEAL])
        if not meal:
            raise ServiceValidationError(f"No meal called {call.data[ATTR_MEAL]}")
        return {"added": meal["name"], "items": len(store.open_items())}

    async def add_items(call: ServiceCall) -> ServiceResponse:
        await store.async_add_items(call.data[ATTR_ITEMS])
        return {"items": len(store.open_items())}

    async def get_shopping_list(call: ServiceCall) -> ServiceResponse:
        return {"by_aisle": store.shopping_by_aisle()}

    async def clear_shopping_list(call: ServiceCall) -> ServiceResponse:
        return {"removed": await store.async_clear_list(call.data[ATTR_COMPLETED_ONLY])}

    async def set_aisle_order(call: ServiceCall) -> ServiceResponse:
        await store.async_set_aisle_order(call.data[ATTR_AISLES])
        return {"aisle_order": store.aisle_order}

    handlers = {
        "save_meal": save_meal,
        "save_meals": save_meals,
        "delete_meal": delete_meal,
        "save_ingredient": save_ingredient,
        "get_ingredients": get_ingredients,
        "merge_ingredients": merge_ingredients,
        "delete_ingredient": delete_ingredient,
        "get_meals": get_meals,
        "import_recipe": import_recipe,
        "link_recipe": link_recipe,
        "set_image": set_image,
        "cache_images": cache_images,
        "set_images": set_images,
        "plan_meal": plan_meal,
        "plan_week": plan_week,
        "clear_plan": clear_plan,
        "get_plan": get_plan,
        "build_shopping_list": build_shopping_list,
        "add_meal_to_list": add_meal_to_list,
        "add_items": add_items,
        "get_shopping_list": get_shopping_list,
        "clear_shopping_list": clear_shopping_list,
        "set_aisle_order": set_aisle_order,
    }
    read_only = {"get_meals", "get_ingredients", "get_plan", "get_shopping_list"}
    for name, handler in handlers.items():
        hass.services.async_register(
            DOMAIN,
            name,
            handler,
            schema=SCHEMAS[name],
            supports_response=SupportsResponse.ONLY if name in read_only else SupportsResponse.OPTIONAL,
        )
