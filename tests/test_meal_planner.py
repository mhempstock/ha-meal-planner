"""End-to-end tests against a real Home Assistant core."""

from datetime import date, timedelta

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.meal_planner.aisles import merge_quantities, parse_ingredient
from custom_components.meal_planner.const import DOMAIN
from custom_components.meal_planner.recipe_import import parse_recipe_html

TODO = "todo.meal_planner_shopping_list"
CAL = "calendar.meal_planner_meal_plan"
TONIGHT = "sensor.meal_planner_tonight"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="Meal Planner", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _call(hass, service, data=None, response=True):
    return await hass.services.async_call(
        DOMAIN, service, data or {}, blocking=True, return_response=response
    )


def test_parsing():
    assert parse_ingredient("500g beef mince") == {"name": "beef mince", "quantity": "500g", "aisle": "Meat"}
    assert parse_ingredient("onions x2")["quantity"] == "x2"
    assert parse_ingredient("Frozen: peas")["aisle"] == "Frozen"
    assert parse_ingredient("bunch of spring onions")["aisle"] == "Fruit & veg"
    assert merge_quantities(["x2", "x1"]) == "x3"
    assert merge_quantities(["500g", "1kg"]) == "1.5kg"


def test_recipe_html():
    page = """<html><script type="application/ld+json">
    {"@context":"https://schema.org","@graph":[{"@type":"WebPage"},
     {"@type":"Recipe","name":"Beef ragu","recipeIngredient":["1kg beef shin","2 carrots"]}]}
    </script></html>"""
    assert parse_recipe_html(page) == {"name": "Beef ragu", "ingredients": ["1kg beef shin", "2 carrots"], "image": None}


async def test_full_flow(hass: HomeAssistant) -> None:
    await _setup(hass)
    assert hass.states.get(TODO) is not None
    assert hass.states.get(CAL) is not None

    await _call(hass, "save_meals", {"meals": [
        {"name": "Spaghetti Bolognese", "url": "https://example.com/bol",
         "ingredients": ["500g beef mince", "onions x2", "Tins & jars: chopped tomatoes x2", "spaghetti"]},
        {"name": "Lasagne", "tags": ["beef"],
         "ingredients": ["500g beef mince", "onion", "lasagne sheets", {"name": "parmesan", "aisle": "Dairy"}]},
    ]})

    ings = (await _call(hass, "get_ingredients"))["ingredients"]
    names = [i["name"] for i in ings]
    assert names.count("beef mince") == 1  # shared record, not duplicated
    mince = next(i for i in ings if i["name"] == "beef mince")
    assert sorted(mince["used_in"]) == ["Lasagne", "Spaghetti Bolognese"]
    assert next(i for i in ings if i["name"] == "parmesan")["aisle"] == "Dairy & eggs"

    # 'onion' and 'onions' resolve to the same ingredient
    assert len([n for n in names if n.startswith("onion")]) == 1

    today = dt_util.now().date()
    await _call(hass, "plan_week", {"plan": [
        {"date": today.isoformat(), "meal": "Spaghetti Bolognese"},
        {"date": (today + timedelta(days=1)).isoformat(), "meal": "Lasagne"},
        {"date": (today + timedelta(days=2)).isoformat(), "meal": "Takeaway"},
    ]})
    await hass.async_block_till_done()
    assert hass.states.get(TONIGHT).state == "Spaghetti Bolognese"

    await _call(hass, "add_items", {"items": ["bin bags"]})
    result = await _call(hass, "build_shopping_list", {"days": 7})
    assert result["meals"] == ["Spaghetti Bolognese", "Lasagne"]
    assert result["not_in_library"] == ["Takeaway"]

    by_aisle = result["by_aisle"]
    aisles = [g["aisle"] for g in by_aisle]
    assert aisles.index("Fruit & veg") < aisles.index("Meat") < aisles.index("Household")
    meat = next(g for g in by_aisle if g["aisle"] == "Meat")["items"]
    from custom_components.meal_planner.store import short_date
    assert meat == [{"name": "beef mince", "quantity": "1kg", "for": [
        f"Spaghetti Bolognese · {short_date(today)}", f"Lasagne · {short_date(today + timedelta(days=1))}"]}]
    assert hass.states.get(TODO).attributes["covers"] == f"{short_date(today)} - {short_date(today + timedelta(days=1))}"
    veg = next(g for g in by_aisle if g["aisle"] == "Fruit & veg")["items"]
    assert veg[0]["quantity"] == "x3"
    assert any(i["name"] == "bin bags" for g in by_aisle for i in g["items"])  # one-offs kept

    # Moving an ingredient's aisle moves it on the list too
    await _call(hass, "save_ingredient", {"name": "spaghetti", "aisle": "Frozen"}, response=False)
    groups = (await _call(hass, "get_shopping_list"))["by_aisle"]
    assert "spaghetti" in [i["name"] for i in next(g for g in groups if g["aisle"] == "Frozen")["items"]]

    # To-do entity works with HA's own todo actions
    items = await hass.services.async_call(
        "todo", "get_items", {}, target={"entity_id": TODO}, blocking=True, return_response=True
    )
    todo_items = items[TODO]["items"]
    assert todo_items[0]["summary"].startswith("onion")
    await hass.services.async_call(
        "todo", "add_item", {"item": "milk"}, target={"entity_id": TODO}, blocking=True
    )
    await hass.services.async_call(
        "todo", "update_item", {"item": todo_items[0]["uid"], "status": "completed"},
        target={"entity_id": TODO}, blocking=True,
    )
    await hass.async_block_till_done()
    assert int(hass.states.get(TODO).state) == len(todo_items)  # +milk, -ticked onion

    # Calendar shows the plan with ingredients in the description
    events = await hass.services.async_call(
        "calendar", "get_events",
        {"start_date_time": f"{today}T00:00:00", "end_date_time": f"{today + timedelta(days=3)}T00:00:00"},
        target={"entity_id": CAL}, blocking=True, return_response=True,
    )
    evs = events[CAL]["events"]
    assert [e["summary"] for e in evs] == ["Spaghetti Bolognese", "Lasagne", "Takeaway"]
    assert "https://example.com/bol" in evs[0]["description"]

    # Merge ingredients
    await _call(hass, "save_meal", {"name": "Chilli", "ingredients": ["minced beef 500g"]})
    await _call(hass, "merge_ingredients", {"source": "minced beef", "target": "beef mince"})
    chilli = (await _call(hass, "get_meals", {"query": "chilli"}))["meals"][0]
    assert chilli["ingredients"][0]["name"] == "beef mince"

    # Clear ticked items
    removed = (await _call(hass, "clear_shopping_list"))["removed"]
    assert removed == 1


async def test_persists_across_reload(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    await _call(hass, "save_meal", {"name": "Toad in the hole", "ingredients": ["sausages"]})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    meals = (await _call(hass, "get_meals"))["meals"]
    assert [m["name"] for m in meals] == ["Toad in the hole"]


async def test_week_and_images(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get("https://example.com/ragu.jpg", content=b"\xff\xd8jpeg" * 50000, headers={"Content-Type": "image/jpeg"})
    aioclient_mock.get("https://example.com/page.html", text='<meta property="og:image" content="https://example.com/ragu.jpg">', headers={"Content-Type": "text/html"})
    aioclient_mock.get("https://example.com/not-a-picture", text="hello", headers={"Content-Type": "text/html"})
    await _setup(hass)
    await _call(hass, "save_meal", {"name": "Ragu", "image": "https://example.com/ragu.jpg", "ingredients": ["1kg beef shin"]})
    today = dt_util.now().date()
    await _call(hass, "plan_meal", {"date": today.isoformat(), "meal": "Ragu"})
    await hass.async_block_till_done()
    tonight = hass.states.get(TONIGHT)
    pic = tonight.attributes["entity_picture"]
    assert pic.startswith("/meal_planner/images/ragu.jpg?v=")
    stored = hass.config.path("meal_planner", "images", "ragu.jpg")
    assert open(stored, "rb").read() == b"\xff\xd8jpeg" * 50000  # whole file, not just the first chunk
    week = hass.states.get("sensor.meal_planner_this_week")
    assert week.state == "1"
    assert week.attributes["days"][0]["image"] == pic
    meal = (await _call(hass, "get_meals", {"query": "Ragu"}))["meals"][0]
    assert meal["image"] == pic

    # From a page's og:image
    await _call(hass, "save_meal", {"name": "Pie"})
    res = await _call(hass, "set_image", {"meal": "Pie", "page": "https://example.com/page.html"})
    assert res["image"].startswith("/meal_planner/images/pie.jpg")

    # Not a picture -> clear error, nothing stored
    import pytest as _pt
    from homeassistant.exceptions import HomeAssistantError
    with _pt.raises(HomeAssistantError):
        await _call(hass, "set_image", {"meal": "Pie", "image": "https://example.com/not-a-picture"})
    assert len(week.attributes["days"]) == 7
    lib = hass.states.get("sensor.meal_planner_meal_library")
    assert "Ragu" in [m["name"] for m in lib.attributes["meals"]]


def test_og_image():
    from custom_components.meal_planner.recipe_import import og_image
    assert og_image('<meta property="og:image" content="https://x/y.jpg">') == "https://x/y.jpg"


def test_shrink_big_picture(tmp_path):
    import io
    from PIL import Image
    from custom_components.meal_planner.images import _shrink_existing, shrink

    buf = io.BytesIO()
    Image.effect_noise((2400, 1600), 80).convert("RGB").save(buf, "PNG")
    big = buf.getvalue()
    data, ext = shrink(big)
    assert ext == "jpg" and len(data) < len(big) / 5
    with Image.open(io.BytesIO(data)) as img:
        assert max(img.size) == 600

    (tmp_path / "pie.png").write_bytes(big)
    assert _shrink_existing(tmp_path) == 1
    assert (tmp_path / "pie.jpg").exists() and not (tmp_path / "pie.png").exists()
