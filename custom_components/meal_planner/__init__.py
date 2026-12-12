"""Meal Planner: meals, a weekly plan and an aisle-sorted shopping list."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .images import async_register_static, fix_image_paths
from .services import async_register_services
from .store import MealPlannerStore

PLATFORMS = [Platform.CALENDAR, Platform.SENSOR, Platform.TODO]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    store = MealPlannerStore(hass)
    await store.async_load()
    hass.data[DOMAIN] = store
    if not hass.data.get(f"{DOMAIN}_static"):
        await async_register_static(hass)
        hass.data[f"{DOMAIN}_static"] = True
    if await hass.async_add_executor_job(fix_image_paths, hass, store.meals):
        await store.async_save()
    async_register_services(hass, store)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        for service in list(hass.services.async_services_for_domain(DOMAIN)):
            hass.services.async_remove(DOMAIN, service)
        hass.data.pop(DOMAIN, None)
    return ok
