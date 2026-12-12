"""Sensors: tonight's dinner and meal count."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_UPDATED, device_info
from .store import MealPlannerStore


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    store: MealPlannerStore = hass.data[DOMAIN]
    async_add_entities([TonightSensor(store, entry), MealCountSensor(store, entry)])


class _Base(SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, store: MealPlannerStore) -> None:
        self._store = store

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self._refresh)
        )
        self.async_on_remove(
            async_track_time_change(self.hass, self._midnight, hour=0, minute=0, second=5)
        )

    @callback
    def _refresh(self) -> None:
        self.async_write_ha_state()

    @callback
    def _midnight(self, _now) -> None:
        self.async_write_ha_state()


class TonightSensor(_Base):
    """What's for dinner tonight."""

    _attr_icon = "mdi:food"

    def __init__(self, store: MealPlannerStore, entry: ConfigEntry) -> None:
        super().__init__(store)
        self._attr_unique_id = f"{entry.entry_id}_tonight"
        self._attr_device_info = device_info(entry.entry_id)
        self._attr_name = "Tonight"

    def _entry(self):
        return self._store.plan.get(dt_util.now().date().isoformat())

    @property
    def native_value(self) -> str | None:
        entry = self._entry()
        return entry["title"] if entry else None

    @property
    def extra_state_attributes(self):
        entry = self._entry()
        meal = self._store.meals.get((entry or {}).get("meal_id") or "")
        if not meal:
            return {}
        return {"url": meal.get("url"), "notes": meal.get("notes"), "tags": meal.get("tags", [])}


class MealCountSensor(_Base):
    """How many meals are in the library."""

    _attr_icon = "mdi:book-open-variant"
    _attr_native_unit_of_measurement = "meals"

    def __init__(self, store: MealPlannerStore, entry: ConfigEntry) -> None:
        super().__init__(store)
        self._attr_unique_id = f"{entry.entry_id}_meal_count"
        self._attr_device_info = device_info(entry.entry_id)
        self._attr_name = "Meal library"

    @property
    def native_value(self) -> int:
        return len(self._store.meals)
