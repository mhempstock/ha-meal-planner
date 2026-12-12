"""Sensors: tonight's dinner and meal count."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util
from datetime import timedelta

from .const import DOMAIN, SIGNAL_UPDATED, device_info
from .store import MealPlannerStore


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    store: MealPlannerStore = hass.data[DOMAIN]
    async_add_entities(
        [TonightSensor(store, entry), WeekSensor(store, entry), MealCountSensor(store, entry)]
    )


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
        view = self._store.meal_view(meal)
        return {
            "url": view.get("url"),
            "image": view.get("image"),
            "notes": view.get("notes"),
            "tags": view.get("tags", []),
            "ingredients": [f"{i['name']} {i['quantity']}".strip() for i in view["ingredients"]],
        }

    @property
    def entity_picture(self) -> str | None:
        entry = self._entry()
        meal = self._store.meals.get((entry or {}).get("meal_id") or "")
        return meal.get("image") or None if meal else None


class WeekSensor(_Base):
    """The next 7 days of dinners, for dashboards."""

    _attr_icon = "mdi:calendar-week"

    def __init__(self, store: MealPlannerStore, entry: ConfigEntry) -> None:
        super().__init__(store)
        self._attr_unique_id = f"{entry.entry_id}_week"
        self._attr_name = "This week"
        self._attr_device_info = device_info(entry.entry_id)

    def _days(self):
        today = dt_util.now().date()
        planned = {p["date"]: p for p in self._store.plan_between(today, today + timedelta(days=6))}
        out = []
        for n in range(7):
            day = today + timedelta(days=n)
            p = planned.get(day.isoformat(), {})
            out.append(
                {
                    "date": day.isoformat(),
                    "day": "Tonight" if n == 0 else day.strftime("%a %-d %b"),
                    "title": p.get("title"),
                    "image": p.get("image"),
                    "url": p.get("url"),
                }
            )
        return out

    @property
    def native_value(self) -> int:
        return sum(1 for d in self._days() if d["title"])

    @property
    def extra_state_attributes(self):
        return {"days": self._days()}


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

    @property
    def extra_state_attributes(self):
        return {"meals": self._store.library_summary()}
