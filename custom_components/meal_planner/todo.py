"""Shopping list as a to-do entity, kept in aisle order."""

from __future__ import annotations

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_UPDATED, device_info
from .store import MealPlannerStore


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    store: MealPlannerStore = hass.data[DOMAIN]
    async_add_entities([ShoppingListEntity(store, entry)])


def _summary(view: dict) -> str:
    return f"{view['name']} {view['quantity']}".strip()


def _description(view: dict) -> str:
    text = view["aisle"]
    if view.get("meals"):
        text += " · for " + ", ".join(view["meals"])
    return text


class ShoppingListEntity(TodoListEntity):
    """The shopping list, sorted by aisle."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:cart"
    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
        | TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM
    )

    def __init__(self, store: MealPlannerStore, entry: ConfigEntry) -> None:
        self._store = store
        self._attr_unique_id = f"{entry.entry_id}_shopping"
        self._attr_device_info = device_info(entry.entry_id)
        self._attr_name = "Shopping list"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self._refresh)
        )

    @callback
    def _refresh(self) -> None:
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self):
        return {"covers": self._store.list_covers()}

    @property
    def todo_items(self) -> list[TodoItem]:
        views = [self._store.item_view(i) for i in self._store.shopping]
        return [
            TodoItem(
                uid=v["uid"],
                summary=_summary(v),
                description=_description(v),
                status=TodoItemStatus.COMPLETED
                if v["status"] == "completed"
                else TodoItemStatus.NEEDS_ACTION,
            )
            for v in views
        ]

    async def async_create_todo_item(self, item: TodoItem) -> None:
        await self._store.async_add_items([item.summary or ""])

    async def async_update_todo_item(self, item: TodoItem) -> None:
        current = next((i for i in self._store.shopping if i["uid"] == item.uid), None)
        text = None
        if current and item.summary and item.summary != _summary(self._store.item_view(current)):
            text = item.summary
        await self._store.async_update_item(
            item.uid,
            text=text,
            status="completed" if item.status == TodoItemStatus.COMPLETED else "needs_action",
        )

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        await self._store.async_remove_items(uids)
