"""Ingredient parsing, aisle guessing and quantity merging."""

from __future__ import annotations

import re

# Ordered: first match wins, so more specific words come before general ones.
_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("Frozen", ("frozen", "oven chips", "chips", "curly fries", "fish fingers", "scampi",
                "peas", "sweetcorn", "ice cream", "ice lolly", "ice lollies", "hash brown",
                "kiev", "party food", "vol-au-vent", "vol au vent", "yorkshire")),
    ("Pets", ("dog food", "cat food", "cat litter", "poo bags", "dog poo", "cat biscuits", "dog treats")),
    ("Household", ("toilet", "bin bag", "kitchen spray", "washing", "detergent", "fabric",
                   "softener", "bleach", "sponge", "hand soap", "shampoo", "conditioner",
                   "toothpaste", "toothbrush", "mouthwash", "razor", "firelighter", "fire starter",
                   "matches", "foil", "cling", "dishwasher", "bubble bath", "deodorant", "pads")),
    ("World foods", ("fajita", "taco", "curry paste", "soy sauce", "sesame oil", "sweet chilli",
                     "poppadom", "salsa", "nori", "bamboo", "fish sauce", "hoisin",
                     "oyster sauce", "teriyaki", "tortilla chips", "nachos", "mirin")),
    ("Herbs, spices & stock", ("stock", "oxo", "gravy", "paprika", "cumin", "coriander seed",
                               "ground coriander", "cinnamon", "turmeric", "curry powder",
                               "chilli flakes", "chilli powder", "seasoning", "bay leaves",
                               "mixed herbs", "dried", "oregano", "thyme dried", "pepper corn",
                               "black pepper", "salt")),
    ("Baking & oils", ("flour", "suet", "sugar", "baking powder", "yeast", "olive oil", "vegetable oil",
                       "oil", "vinegar", "pizza dough", "cocoa", "vanilla", "syrup", "honey")),
    ("Pasta, rice & noodles", ("spaghetti", "pasta", "rigatoni", "penne", "tagliatelle", "lasagne sheet",
                               "macaroni", "orzo", "noodle", "vermicelli", "rice", "couscous",
                               "pappardelle", "fusilli", "linguine")),
    ("Tins & jars", ("tin", "tinned", "chopped tomatoes", "passata", "tomato purée", "tomato puree", "tomato paste", "beans", "lentils",
                     "chickpea", "kidney bean", "white sauce", "lasagne sauce", "pasta sauce",
                     "peppercorn sauce", "bbq sauce", "ketchup", "mayo", "mustard", "tartare",
                     "pesto", "jam", "gherkin", "stuffing", "peanut butter", "coconut milk", "sauce")),
    ("Fish", ("salmon", "prawn", "cod", "haddock", "tuna", "fish", "crayfish", "mackerel", "seafood")),
    ("Meat", ("mince", "steak", "chicken", "beef", "lamb", "pork", "sausage", "gammon", "ham joint",
              "bacon", "ribs", "turkey", "bratwurst", "joint", "meatball", "duck", "brisket", "shin", "chuck")),
    ("Chilled", ("chorizo", "pepperoni", "ham", "salami", "quiche", "puff pastry", "pastry",
                 "quorn", "tofu", "hummus", "dip", "coleslaw", "fresh pasta", "pizza base",
                 "cooked meat", "prosciutto")),
    ("Dairy & eggs", ("milk", "butter", "cheese", "cheddar", "mozzarella", "parmesan", "feta",
                      "cream", "crème fraîche", "creme fraiche", "crème", "creme", "yogurt", "yoghurt", "egg", "mascarpone",
                      "ricotta", "halloumi")),
    ("Bakery", ("bread", "wrap", "tortilla", "pitta", "bun", "bap", "baguette", "bagel",
                "crumpet", "roll", "croissant", "brioche")),
    ("Snacks & drinks", ("crisps", "biscuit", "chocolate", "juice", "squash", "pop", "lemonade",
                         "coffee", "tea bags", "beer", "wine", "cider", "prosecco", "vodka", "gin",
                         "nuts", "peanuts", "cereal", "snack", "sweets", "water")),
    ("Fruit & veg", ("onion", "garlic", "pepper", "carrot", "potato", "tomato", "mushroom",
                     "broccoli", "lettuce", "cucumber", "leek", "celery", "courgette", "spinach",
                     "cabbage", "asparagus", "parsnip", "swede", "lemon", "lime", "apple",
                     "banana", "grape", "strawberry", "strawberries", "berries", "avocado", "ginger", "chilli",
                     "spring onion", "shallot", "basil", "parsley", "coriander", "rosemary",
                     "thyme", "mint", "salad", "beansprout", "bean sprout", "pak choi",
                     "sugar snap", "green beans", "kale", "squash", "veg", "fruit", "herbs",
                     "pineapple", "orange", "melon", "pear", "rocket", "sweet potato")),
]

_LEADING_QTY = re.compile(
    r"^\s*(?P<qty>\d+(?:[.,]\d+)?\s*(?:kg|g|ml|l|ltr|litres?|x|tbsp|tsp)?|½|¼)\s*(?:x\s+|of\s+)?(?P<rest>.+)$",
    re.IGNORECASE,
)
_TRAILING_QTY = re.compile(r"^(?P<rest>.+?)\s+(?P<qty>(?:x\s*\d+)|(?:\d+(?:[.,]\d+)?\s*(?:kg|g|ml|l)))\s*$",
                           re.IGNORECASE)
_NUM_UNIT = re.compile(r"^(\d+(?:[.,]\d+)?)\s*(kg|g|ml|l|x)?$", re.IGNORECASE)


_OVERRIDES: list[tuple[str, str]] = [
    ("sugar snap", "Fruit & veg"),
    ("sweet potato", "Fruit & veg"),
    ("green beans", "Fruit & veg"),
    ("tenderstem", "Fruit & veg"),
    ("stir fry veg", "Fruit & veg"),
    ("stew veg", "Fruit & veg"),
    ("roast veg", "Fruit & veg"),
    ("pizza veg", "Fruit & veg"),
    ("tortilla chips", "Snacks & drinks"),
    ("black pepper", "Herbs, spices & stock"),
    ("stock cube", "Herbs, spices & stock"),
    ("frozen", "Frozen"),
    ("chinese leaf", "Fruit & veg"),
    ("casserole mix", "Tins & jars"),
    ("pies", "Chilled"),
    ("naan", "Bakery"),
    ("00 flour", "Baking & oils"),
]


def _has(word: str, text: str) -> bool:
    return re.search(r"\b" + re.escape(word) + r"(?:s|es)?\b", text) is not None


def guess_aisle(name: str) -> str:
    """Guess the supermarket aisle for an ingredient name."""
    low = name.lower()
    for word, aisle in _OVERRIDES:
        if _has(word, low):
            return aisle
    for aisle, words in _KEYWORDS:
        for word in words:
            if _has(word, low):
                return aisle
    return "Other"


def parse_ingredient(value: str | dict) -> dict:
    """Turn 'Aisle: 500g beef mince' / '2 onions' / dict into {name, quantity, aisle}."""
    if isinstance(value, dict):
        name = str(value.get("name", "")).strip()
        qty = str(value.get("quantity", "") or "").strip()
        aisle = str(value.get("aisle", "") or "").strip()
        if name and not qty:
            name, qty = _split_qty(name)
        return {"name": name, "quantity": qty, "aisle": aisle or guess_aisle(name)}

    text = str(value).strip()
    aisle = ""
    if ":" in text:
        head, tail = text.split(":", 1)
        if len(head) <= 30:
            aisle, text = head.strip(), tail.strip()
    name, qty = _split_qty(text)
    return {"name": name, "quantity": qty, "aisle": aisle or guess_aisle(name)}


def _split_qty(text: str) -> tuple[str, str]:
    m = _TRAILING_QTY.match(text)
    if m:
        return m.group("rest").strip(), m.group("qty").replace(" ", "")
    m = _LEADING_QTY.match(text)
    if m and not m.group("rest").lower().startswith(("x ",)):
        qty = m.group("qty").replace(" ", "")
        if qty.lower().endswith("x"):
            qty = "x" + qty[:-1]
        elif qty.isdigit():
            qty = "x" + qty
        return m.group("rest").strip(), qty
    return text.strip(), ""


def normalise(name: str) -> str:
    """Key used to merge the same ingredient across meals."""
    low = re.sub(r"\(.*?\)", "", name.lower())
    low = re.sub(r"[^a-z0-9 ]", " ", low)
    words = [w for w in low.split() if w not in {"fresh", "large", "small", "big", "medium"}]
    words = [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]
    return " ".join(words)


def merge_quantities(quantities: list[str]) -> str:
    """Add up quantities where the units agree, otherwise list them."""
    blanks = sum(1 for q in quantities if not q)
    quantities = [q for q in quantities if q]
    if not quantities:
        return ""
    totals: dict[str, float] = {}
    leftovers: list[str] = []
    for q in quantities:
        q2 = q.lower().replace(",", ".")
        if q2.startswith("x"):
            q2 = q2[1:] + "x"
        m = _NUM_UNIT.match(q2)
        if not m:
            leftovers.append(q)
            continue
        num, unit = float(m.group(1)), (m.group(2) or "x").lower()
        if unit == "kg":
            num, unit = num * 1000, "g"
        if unit == "l":
            num, unit = num * 1000, "ml"
        totals[unit] = totals.get(unit, 0) + num
    if "x" in totals:
        totals["x"] += blanks  # "onion" alongside "onions x2" means three
    parts = []
    for unit, num in totals.items():
        n = int(num) if num == int(num) else round(num, 1)
        if unit == "g" and num >= 1000:
            parts.append(f"{num / 1000:g}kg")
        elif unit == "ml" and num >= 1000:
            parts.append(f"{num / 1000:g}l")
        elif unit == "x":
            parts.append(f"x{n}")
        else:
            parts.append(f"{n}{unit}")
    return " + ".join(parts + leftovers)
