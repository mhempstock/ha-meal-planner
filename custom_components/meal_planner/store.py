"""Data store for Meal Planner.

Schema (saved in .storage/meal_planner):
  ingredients: {id: {id, name, aisle, aliases: [str]}}
  meals:       {id: {id, name, url, image, notes, tags: [str],
                     ingredients: [{ingredient_id, quantity, note}]}}
  plan:        {"YYYY-MM-DD": {meal_id | None, title}}
  shopping:    [{uid, ingredient_id, quantities: [str], meals: [str], status}]
  aisle_order: [str]
"""

from __future__ import annotations

from datetime import date, timedelta
import re
import unicodedata
from typing import Any
import uuid

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .aisles import guess_aisle, merge_quantities, normalise, parse_ingredient
from .const import DEFAULT_AISLE_ORDER, SIGNAL_UPDATED, STORAGE_KEY, STORAGE_VERSION

_AISLE_ALIASES = {
    "veg": "Fruit & veg",
    "fruit": "Fruit & veg",
    "fruit and veg": "Fruit & veg",
    "fresh fruit & veg": "Fruit & veg",
    "dairy": "Dairy & eggs",
    "dairy, milk & eggs": "Dairy & eggs",
    "eggs": "Dairy & eggs",
    "meat & poultry": "Meat",
    "meat and poultry": "Meat",
    "fish & seafood": "Fish",
    "pasta & rice": "Pasta, rice & noodles",
    "tins": "Tins & jars",
    "tinned & canned": "Tins & jars",
    "condiments": "Tins & jars",
    "spices": "Herbs, spices & stock",
    "herbs, spices & seasonings": "Herbs, spices & stock",
    "baking": "Baking & oils",
    "cooking oils & vinegars": "Baking & oils",
    "drinks": "Snacks & drinks",
    "snacks": "Snacks & drinks",
}


def short_date(day: date) -> str:
    """1 Sep style."""
    return f"{day.day} {day.strftime('%b')}"


def slugify(name: str) -> str:
    """Stable id from a name."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")


class MealPlannerStore:
    """Holds everything and saves it."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.ingredients: dict[str, dict[str, Any]] = {}
        self.meals: dict[str, dict[str, Any]] = {}
        self.plan: dict[str, dict[str, Any]] = {}
        self.shopping: list[dict[str, Any]] = []
        self.aisle_order: list[str] = list(DEFAULT_AISLE_ORDER)
        self._index: dict[str, str] = {}

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.ingredients = data.get("ingredients", {})
        self.meals = data.get("meals", {})
        self.plan = data.get("plan", {})
        self.shopping = data.get("shopping", [])
        self.aisle_order = data.get("aisle_order", list(DEFAULT_AISLE_ORDER))
        self._reindex()

    async def async_save(self) -> None:
        await self._store.async_save(
            {
                "ingredients": self.ingredients,
                "meals": self.meals,
                "plan": self.plan,
                "shopping": self.shopping,
                "aisle_order": self.aisle_order,
            }
        )
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)

    # ---------------- aisles ----------------

    def canonical_aisle(self, aisle: str | None, item_name: str = "") -> str:
        if not aisle:
            return guess_aisle(item_name)
        low = aisle.strip().lower()
        for known in self.aisle_order:
            if known.lower() == low:
                return known
        return _AISLE_ALIASES.get(low, aisle.strip())

    def aisle_rank(self, aisle: str) -> int:
        try:
            return self.aisle_order.index(aisle)
        except ValueError:
            return len(self.aisle_order)

    async def async_set_aisle_order(self, aisles: list[str]) -> None:
        aisles = [self.canonical_aisle(a) for a in aisles]
        self.aisle_order = aisles + [a for a in self.aisle_order if a not in aisles]
        self._sort_shopping()
        await self.async_save()

    # ---------------- ingredients ----------------

    def _reindex(self) -> None:
        self._index = {}
        for ing in self.ingredients.values():
            self._index[normalise(ing["name"])] = ing["id"]
            for alias in ing.get("aliases", []):
                self._index[normalise(alias)] = ing["id"]

    def find_ingredient(self, name_or_id: str) -> dict[str, Any] | None:
        if name_or_id in self.ingredients:
            return self.ingredients[name_or_id]
        found = self._index.get(normalise(name_or_id))
        return self.ingredients.get(found) if found else None

    def resolve_ingredient(self, name: str, aisle: str | None = None) -> dict[str, Any]:
        """Find an ingredient by name/alias, or create it. An explicit aisle wins."""
        ing = self.find_ingredient(name)
        if ing:
            if aisle:
                ing["aisle"] = self.canonical_aisle(aisle, name)
            return ing
        base = slugify(name) or uuid.uuid4().hex[:8]
        ing_id, n = base, 2
        while ing_id in self.ingredients:
            ing_id, n = f"{base}_{n}", n + 1
        ing = {
            "id": ing_id,
            "name": name.strip(),
            "aisle": self.canonical_aisle(aisle, name),
            "aliases": [],
        }
        self.ingredients[ing_id] = ing
        self._index[normalise(name)] = ing_id
        return ing

    async def async_save_ingredient(
        self, name: str, aisle: str | None = None, aliases: list[str] | None = None,
        rename: str | None = None,
    ) -> dict[str, Any]:
        ing = self.resolve_ingredient(name, aisle)
        if rename:
            ing["name"] = rename.strip()
            if normalise(name) != normalise(rename) and name not in ing["aliases"]:
                ing["aliases"].append(name)
        if aliases is not None:
            ing["aliases"] = sorted({a.strip() for a in aliases if a.strip()} | set(ing["aliases"]))
        self._reindex()
        self._sort_shopping()
        await self.async_save()
        return ing

    async def async_merge_ingredients(self, source: str, target: str) -> dict[str, Any]:
        src, dst = self.find_ingredient(source), self.find_ingredient(target)
        if not src or not dst or src["id"] == dst["id"]:
            raise ValueError("Need two different, existing ingredients")
        for meal in self.meals.values():
            for line in meal["ingredients"]:
                if line["ingredient_id"] == src["id"]:
                    line["ingredient_id"] = dst["id"]
        for item in self.shopping:
            if item["ingredient_id"] == src["id"]:
                item["ingredient_id"] = dst["id"]
        dst["aliases"] = sorted(set(dst["aliases"]) | set(src["aliases"]) | {src["name"]})
        del self.ingredients[src["id"]]
        self._merge_duplicate_items()
        self._reindex()
        await self.async_save()
        return dst

    def ingredient_usage(self, ing_id: str) -> list[str]:
        return [
            m["name"] for m in self.meals.values()
            if any(line["ingredient_id"] == ing_id for line in m["ingredients"])
        ]

    async def async_delete_ingredient(self, name: str) -> None:
        ing = self.find_ingredient(name)
        if not ing:
            raise ValueError(f"No ingredient called {name}")
        used = self.ingredient_usage(ing["id"])
        if used:
            raise ValueError(f"{ing['name']} is used in: {', '.join(used)}")
        self.shopping = [i for i in self.shopping if i["ingredient_id"] != ing["id"]]
        del self.ingredients[ing["id"]]
        self._reindex()
        await self.async_save()

    def search_ingredients(self, query: str | None = None, aisle: str | None = None) -> list[dict]:
        out = []
        for ing in sorted(self.ingredients.values(), key=lambda i: (self.aisle_rank(i["aisle"]), i["name"].lower())):
            if aisle and ing["aisle"].lower() != self.canonical_aisle(aisle).lower():
                continue
            if query and query.lower() not in ing["name"].lower() and not any(
                query.lower() in a.lower() for a in ing["aliases"]
            ):
                continue
            out.append({**ing, "used_in": self.ingredient_usage(ing["id"])})
        return out

    # ---------------- meals ----------------

    def find_meal(self, name_or_id: str) -> dict[str, Any] | None:
        if name_or_id in self.meals:
            return self.meals[name_or_id]
        key = slugify(name_or_id)
        if key in self.meals:
            return self.meals[key]
        low = name_or_id.strip().lower()
        matches = [m for m in self.meals.values() if low in m["name"].lower()]
        return matches[0] if len(matches) == 1 else None

    def _meal_line(self, raw: Any) -> dict[str, str]:
        parsed = parse_ingredient(raw)
        explicit_aisle = None
        if isinstance(raw, dict):
            explicit_aisle = raw.get("aisle")
        elif ":" in str(raw) and len(str(raw).split(":", 1)[0]) <= 30:
            explicit_aisle = parsed["aisle"]
        ing = self.resolve_ingredient(parsed["name"], explicit_aisle)
        line = {"ingredient_id": ing["id"], "quantity": parsed["quantity"]}
        if isinstance(raw, dict) and raw.get("note"):
            line["note"] = str(raw["note"])
        return line

    async def async_save_meal(
        self,
        name: str,
        ingredients: list[Any] | None = None,
        url: str | None = None,
        notes: str | None = None,
        tags: list[str] | None = None,
        save: bool = True,
        image: str | None = None,
        image_source: str | None = None,
    ) -> dict[str, Any]:
        existing = self.meals.get(slugify(name)) or next(
            (m for m in self.meals.values() if m["name"].lower() == name.strip().lower()), None
        )
        meal = existing or {"id": slugify(name), "name": name.strip(), "ingredients": [], "tags": []}
        meal["name"] = name.strip()
        if ingredients is not None:
            meal["ingredients"] = [self._meal_line(i) for i in ingredients if str(i).strip()]
        if url is not None:
            meal["url"] = url
        if notes is not None:
            meal["notes"] = notes
        if image is not None:
            meal["image"] = image
        if image_source is not None:
            meal["image_source"] = image_source
        if tags is not None:
            meal["tags"] = [t.strip() for t in tags if t.strip()]
        self.meals[meal["id"]] = meal
        if save:
            await self.async_save()
        return meal

    async def async_delete_meal(self, name: str) -> bool:
        meal = self.find_meal(name)
        if not meal:
            return False
        del self.meals[meal["id"]]
        await self.async_save()
        return True

    def meal_view(self, meal: dict[str, Any]) -> dict[str, Any]:
        """A meal with its ingredient lines expanded."""
        lines = []
        for line in meal["ingredients"]:
            ing = self.ingredients.get(line["ingredient_id"], {})
            lines.append(
                {
                    "name": ing.get("name", line["ingredient_id"]),
                    "quantity": line.get("quantity", ""),
                    "aisle": ing.get("aisle", "Other"),
                    **({"note": line["note"]} if line.get("note") else {}),
                }
            )
        lines.sort(key=lambda i: self.aisle_rank(i["aisle"]))
        return {
            "id": meal["id"],
            "name": meal["name"],
            "url": meal.get("url"),
            "image": meal.get("image"),
            "notes": meal.get("notes"),
            "tags": meal.get("tags", []),
            "ingredients": lines,
            "last_planned": self.last_planned(meal["id"]),
        }

    def search_meals(self, query: str | None = None) -> list[dict[str, Any]]:
        meals = sorted(self.meals.values(), key=lambda m: m["name"].lower())
        if not query:
            return meals
        q = query.lower()
        return [
            m for m in meals
            if q in m["name"].lower()
            or any(q in t.lower() for t in m.get("tags", []))
            or any(
                q in self.ingredients.get(line["ingredient_id"], {}).get("name", "").lower()
                for line in m["ingredients"]
            )
        ]

    def last_planned(self, meal_id: str) -> str | None:
        days = [d for d, e in self.plan.items() if e.get("meal_id") == meal_id]
        return max(days) if days else None

    # ---------------- plan ----------------

    async def async_plan(self, day: date, meal_or_text: str, save: bool = True) -> dict[str, Any]:
        meal = self.find_meal(meal_or_text)
        entry = {
            "title": meal["name"] if meal else meal_or_text.strip(),
            "meal_id": meal["id"] if meal else None,
        }
        self.plan[day.isoformat()] = entry
        if save:
            await self.async_save()
        return entry

    async def async_clear_plan(self, start: date, end: date) -> int:
        keys = [k for k in self.plan if start.isoformat() <= k <= end.isoformat()]
        for key in keys:
            del self.plan[key]
        await self.async_save()
        return len(keys)

    def plan_between(self, start: date, end: date) -> list[dict[str, Any]]:
        out, day = [], start
        while day <= end:
            entry = self.plan.get(day.isoformat())
            if entry:
                meal = self.meals.get(entry.get("meal_id") or "")
                out.append(
                    {
                        "date": day.isoformat(),
                        "title": entry["title"],
                        "meal_id": entry.get("meal_id"),
                        "url": meal.get("url") if meal else None,
                        "image": meal.get("image") if meal else None,
                    }
                )
            day += timedelta(days=1)
        return out

    # ---------------- shopping list ----------------

    def next_date_for(self, meal_name: str) -> date | None:
        """The next day (from today) a meal is planned, if any."""
        today = dt_util.now().date().isoformat()
        days = sorted(d for d, e in self.plan.items() if d >= today and e.get("title") == meal_name)
        return date.fromisoformat(days[0]) if days else None

    def item_view(self, item: dict[str, Any]) -> dict[str, Any]:
        ing = self.ingredients.get(item["ingredient_id"], {})
        meals = []
        for name in item["meals"]:
            when = self.next_date_for(name)
            meals.append(f"{name} · {short_date(when)}" if when else name)
        return {
            "uid": item["uid"],
            "name": ing.get("name", item["ingredient_id"]),
            "quantity": merge_quantities(item["quantities"]),
            "aisle": ing.get("aisle", "Other"),
            "meals": meals,
            "status": item["status"],
        }

    def list_covers(self) -> str | None:
        """Date span of the planned meals on the open list, e.g. '12 Dec - 18 Dec'."""
        dates = sorted(
            {d for i in self.open_items() for name in i["meals"] if (d := self.next_date_for(name))}
        )
        if not dates:
            return None
        if dates[0] == dates[-1]:
            return short_date(dates[0])
        return f"{short_date(dates[0])} - {short_date(dates[-1])}"

    def _sort_shopping(self) -> None:
        def key(item):
            v = self.item_view(item)
            return (v["status"] == "completed", self.aisle_rank(v["aisle"]), v["name"].lower())

        self.shopping.sort(key=key)

    def _merge_duplicate_items(self) -> None:
        merged: dict[str, dict[str, Any]] = {}
        out = []
        for item in self.shopping:
            if item["status"] == "completed":
                out.append(item)
                continue
            keep = merged.get(item["ingredient_id"])
            if keep:
                keep["quantities"] += item["quantities"]
                keep["meals"] += [m for m in item["meals"] if m not in keep["meals"]]
            else:
                merged[item["ingredient_id"]] = item
                out.append(item)
        self.shopping = out

    def _add_line(self, ing_id: str, quantity: str, meal_name: str | None) -> None:
        for item in self.shopping:
            if item["ingredient_id"] == ing_id and item["status"] != "completed":
                item["quantities"].append(quantity)
                if meal_name and meal_name not in item["meals"]:
                    item["meals"].append(meal_name)
                return
        self.shopping.append(
            {
                "uid": uuid.uuid4().hex,
                "ingredient_id": ing_id,
                "quantities": [quantity],
                "meals": [meal_name] if meal_name else [],
                "status": "needs_action",
            }
        )

    async def async_add_items(self, items: list[Any]) -> int:
        count = 0
        for raw in items:
            if not str(raw).strip():
                continue
            line = self._meal_line(raw)
            self._add_line(line["ingredient_id"], line["quantity"], None)
            count += 1
        self._sort_shopping()
        await self.async_save()
        return count

    def _add_meal(self, meal: dict[str, Any]) -> None:
        for line in meal["ingredients"]:
            self._add_line(line["ingredient_id"], line.get("quantity", ""), meal["name"])

    async def async_add_meal_to_list(self, name: str) -> dict[str, Any] | None:
        meal = self.find_meal(name)
        if not meal:
            return None
        self._add_meal(meal)
        self._sort_shopping()
        await self.async_save()
        return meal

    async def async_build_list(self, start: date, end: date, replace: bool) -> dict[str, Any]:
        if replace:
            # keep one-off items that are still open, drop everything else
            self.shopping = [i for i in self.shopping if not i["meals"] and i["status"] != "completed"]
        used, missing = [], []
        for entry in self.plan_between(start, end):
            meal = self.meals.get(entry["meal_id"] or "")
            if not meal:
                missing.append(entry["title"])
                continue
            self._add_meal(meal)
            used.append(meal["name"])
        self._sort_shopping()
        await self.async_save()
        return {"meals": used, "not_in_library": missing, "items": len(self.open_items())}

    def open_items(self) -> list[dict[str, Any]]:
        return [i for i in self.shopping if i["status"] != "completed"]

    async def async_update_item(
        self, uid: str, text: str | None = None, status: str | None = None
    ) -> None:
        for item in self.shopping:
            if item["uid"] != uid:
                continue
            if text:
                line = self._meal_line(text)
                item["ingredient_id"] = line["ingredient_id"]
                item["quantities"] = [line["quantity"]]
            if status:
                item["status"] = status
            break
        self._merge_duplicate_items()
        self._sort_shopping()
        await self.async_save()

    async def async_remove_items(self, uids: list[str]) -> None:
        self.shopping = [i for i in self.shopping if i["uid"] not in uids]
        await self.async_save()

    async def async_clear_list(self, completed_only: bool) -> int:
        before = len(self.shopping)
        self.shopping = self.open_items() if completed_only else []
        await self.async_save()
        return before - len(self.shopping)

    def shopping_by_aisle(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for item in self.open_items():
            v = self.item_view(item)
            if not out or out[-1]["aisle"] != v["aisle"]:
                out.append({"aisle": v["aisle"], "items": []})
            out[-1]["items"].append({"name": v["name"], "quantity": v["quantity"], "for": v["meals"]})
        return out

    def library_summary(self) -> list[dict[str, Any]]:
        return [
            {
                "name": m["name"],
                "image": m.get("image"),
                "url": m.get("url"),
                "tags": m.get("tags", []),
                "last_planned": self.last_planned(m["id"]),
            }
            for m in sorted(self.meals.values(), key=lambda m: m["name"].lower())
        ]
