# Meal Planner for Home Assistant

A small meal library, weekly meal plan and aisle-sorted shopping list that lives inside Home Assistant.

## What you get

- **Ingredients**: one record each, with an aisle and aliases ("onion", "brown onions" are the same thing). Change an aisle once and it moves everywhere.
- **Meals**: name, recipe link, picture, notes, tags, and ingredient lines (ingredient + quantity + optional note). Pictures come from the recipe page automatically.
- **Meal plan**: `calendar.meal_planner_meal_plan`, one all-day event per dinner. Add or delete events from the HA calendar too.
- **Shopping list**: `todo.meal_planner_shopping_list`, built from the plan, duplicates merged, quantities added up, sorted in the order you walk the shop. Works with the normal to-do card, Assist and the companion app.
- **Sensors**: `sensor.meal_planner_tonight` (tonight's dinner with its picture), `sensor.meal_planner_this_week` (next 7 days in `days`) and `sensor.meal_planner_meal_library` (all meals in `meals`), handy for dashboards.

Data is kept in HA's own storage (`.storage/meal_planner`) and goes in your normal HA backups.

## The card

The integration ships its own dashboard card, no extra install:

```yaml
type: custom:meal-planner-card
view: week      # week | library | shop
days: 7         # week view only
```

- **week**: the next few days with pictures. Tap a day to pick a meal from the library (search and tag filters) or type anything, like "Takeaway". One button builds the shopping list for those days.
- **library**: every meal as a picture tile. Tap one for its ingredients by aisle, recipe link, "Plan it" on any date and "Add to list".
- **shop**: the shopping list under aisle headings with big tick boxes. Ticked items drop to "In the trolley".

## Install

1. HACS → three dots → Custom repositories → add `mhempstock/ha-meal-planner` as an Integration.
2. Download **Meal Planner**, restart Home Assistant.
3. Settings → Devices & services → Add integration → **Meal Planner**.

## Actions

| Action | What it does |
|---|---|
| `meal_planner.save_meal` / `save_meals` | Create or update meals. Ingredients as text (`"500g beef mince"`, `"Frozen: peas"`) or `{name, quantity, aisle, note}` |
| `meal_planner.get_meals` | List meals with expanded ingredients and when each was last planned |
| `meal_planner.delete_meal` | Remove a meal |
| `meal_planner.import_recipe` | Pull ingredients and picture from a recipe web page (schema.org Recipe data) |
| `meal_planner.set_image` | Give a meal a picture, from a picture URL or any web page |
| `meal_planner.set_images` | Set pictures for many meals in one go (fetched one at a time) |
| `meal_planner.cache_images` | Download any web pictures onto HA |
| `meal_planner.link_recipe` | Attach a recipe link and its picture to a meal, keeping its ingredients |
| `meal_planner.save_ingredient` | Set an ingredient's aisle, aliases or name |
| `meal_planner.get_ingredients` | List ingredients, their aisle and which meals use them |
| `meal_planner.merge_ingredients` | Fold one ingredient into another everywhere |
| `meal_planner.delete_ingredient` | Delete an unused ingredient |
| `meal_planner.plan_meal` / `plan_week` | Put meals (or any text, like "Takeaway") on days |
| `meal_planner.get_plan` / `clear_plan` | Read or clear the plan |
| `meal_planner.build_shopping_list` | Fill the list from the plan (keeps one-off items) |
| `meal_planner.add_meal_to_list` | Add one meal's ingredients |
| `meal_planner.add_items` | Add one-off items |
| `meal_planner.get_shopping_list` | Open items grouped by aisle |
| `meal_planner.clear_shopping_list` | Remove ticked items (or everything) |
| `meal_planner.set_aisle_order` | Set the order you walk the shop |

Default aisle order: Fruit & veg, Bakery, Meat, Fish, Dairy & eggs, Chilled, Pasta rice & noodles, Tins & jars, World foods, Herbs spices & stock, Baking & oils, Snacks & drinks, Frozen, Household, Pets, Other.

## Example

```yaml
action: meal_planner.plan_week
data:
  plan:
    - {date: "2026-12-14", meal: Spaghetti Bolognese}
    - {date: "2026-12-15", meal: Lasagne}
---
action: meal_planner.build_shopping_list
data: {days: 7}
```
