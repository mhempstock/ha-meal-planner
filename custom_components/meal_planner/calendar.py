"""Meal plan as a calendar entity."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.calendar import (
    CalendarEntity,
    CalendarEntityFeature,
    CalendarEvent,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_UPDATED, device_info
from .store import MealPlannerStore


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    store: MealPlannerStore = hass.data[DOMAIN]
    async_add_entities([MealPlanCalendar(store, entry)])


def _to_date(value: date | datetime) -> date:
    if isinstance(value, datetime):
        return dt_util.as_local(value).date()
    return value


class MealPlanCalendar(CalendarEntity):
    """One all-day event per planned dinner."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:silverware-fork-knife"
    _attr_supported_features = (
        CalendarEntityFeature.CREATE_EVENT | CalendarEntityFeature.DELETE_EVENT
    )

    def __init__(self, store: MealPlannerStore, entry: ConfigEntry) -> None:
        self._store = store
        self._attr_unique_id = f"{entry.entry_id}_plan"
        self._attr_device_info = device_info(entry.entry_id)
        self._attr_name = "Meal plan"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self._refresh)
        )

    @callback
    def _refresh(self) -> None:
        self.async_write_ha_state()

    def _event(self, day: str, entry: dict[str, Any]) -> CalendarEvent:
        start = date.fromisoformat(day)
        meal = self._store.meals.get(entry.get("meal_id") or "")
        lines = []
        if meal:
            view = self._store.meal_view(meal)
            if view.get("url"):
                lines.append(view["url"])
            if view.get("notes"):
                lines.append(view["notes"])
            lines += [f"{i['name']} {i['quantity']}".strip() for i in view["ingredients"]]
        return CalendarEvent(
            start=start,
            end=start + timedelta(days=1),
            summary=entry["title"],
            description="\n".join(lines) or None,
            uid=day,
        )

    @property
    def event(self) -> CalendarEvent | None:
        today = dt_util.now().date()
        for day in sorted(self._store.plan):
            if day >= today.isoformat():
                return self._event(day, self._store.plan[day])
        return None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        start, end = _to_date(start_date), _to_date(end_date)
        return [
            self._event(day, entry)
            for day, entry in sorted(self._store.plan.items())
            if start.isoformat() <= day <= end.isoformat()
        ]

    async def async_create_event(self, **kwargs: Any) -> None:
        start = _to_date(kwargs["dtstart"])
        await self._store.async_plan(start, kwargs["summary"])

    async def async_delete_event(
        self,
        uid: str,
        recurrence_id: str | None = None,
        recurrence_range: str | None = None,
    ) -> None:
        day = date.fromisoformat(uid)
        await self._store.async_clear_plan(day, day)
