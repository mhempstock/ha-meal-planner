"""Constants for Meal Planner."""

DOMAIN = "meal_planner"
STORAGE_KEY = "meal_planner"
STORAGE_VERSION = 1

SIGNAL_UPDATED = "meal_planner_updated"

DEFAULT_AISLE_ORDER = [
    "Fruit & veg",
    "Bakery",
    "Meat",
    "Fish",
    "Dairy & eggs",
    "Chilled",
    "Pasta, rice & noodles",
    "Tins & jars",
    "World foods",
    "Herbs, spices & stock",
    "Baking & oils",
    "Snacks & drinks",
    "Frozen",
    "Household",
    "Pets",
    "Other",
]

ATTR_NAME = "name"
ATTR_MEAL = "meal"
ATTR_URL = "url"
ATTR_NOTES = "notes"
ATTR_TAGS = "tags"
ATTR_INGREDIENTS = "ingredients"
ATTR_DATE = "date"
ATTR_START = "start"
ATTR_END = "end"
ATTR_DAYS = "days"
ATTR_ITEMS = "items"
ATTR_REPLACE = "replace"
ATTR_QUERY = "query"
ATTR_AISLES = "aisles"
ATTR_COMPLETED_ONLY = "completed_only"
ATTR_SAVE = "save"


def device_info(entry_id: str):
    """One service device so entity ids read meal_planner_*."""
    from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

    return DeviceInfo(
        identifiers={(DOMAIN, entry_id)},
        name="Meal Planner",
        entry_type=DeviceEntryType.SERVICE,
    )
