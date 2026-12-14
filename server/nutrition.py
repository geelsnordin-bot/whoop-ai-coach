"""Daily macro targets (protein, carbs, fat) from my weight and the type of day.

Plain, fixed rules so the numbers are the same every time and easy to explain:
protein about 2 g per kg every day (strength + muscle), fat about 0.9-1 g per kg,
and carbohydrates that go up with how hard the day is. General sports-nutrition
guidance, not advice from a dietitian.
"""

# grams per kg body weight: (protein, carbs, fat)
PER_KG = {
    "rest": (2.0, 3.0, 1.0),
    "recovery": (2.0, 3.0, 1.0),
    "cardio": (2.0, 4.5, 0.9),
    "gym": (2.0, 4.5, 0.9),
    "gym+cardio": (2.0, 5.5, 0.9),
    "rugby": (2.0, 5.5, 0.9),
    "match": (2.0, 7.0, 0.9),
}


def targets(weight_kg: float | None, day_type: str) -> dict | None:
    if not weight_kg:
        return None
    p, c, f = PER_KG.get(day_type, PER_KG["gym"])
    protein, carbs, fat = round(p * weight_kg), round(c * weight_kg), round(f * weight_kg)
    return {"protein_g": protein, "carbs_g": carbs, "fat_g": fat,
            "kcal": round((4 * protein + 4 * carbs + 9 * fat) / 10) * 10}


def table(weight_kg: float | None) -> dict:
    """Targets for every kind of day, for the settings page and for the coach."""
    if not weight_kg:
        return {}
    return {t: targets(weight_kg, t) for t in ("rest", "cardio", "gym", "gym+cardio", "rugby", "match")}


# Common foods, easy to buy in Korea (and most places), per 100 g / 100 ml.
# Standard nutrition values, rounded, based on USDA FoodData Central (fdc.nal.usda.gov). (protein, carbs, fat); piece = grams of one piece.
FOODS = {
    # grains, bread, potatoes
    "Cooked white rice": {"per100": (2.7, 28, 0.3)},
    "Cooked brown rice": {"per100": (2.6, 23, 0.9)},
    "Instant rice bowl (hetbahn, 210 g)": {"per100": (2.5, 33, 0.4), "piece": 210},
    "Oats (dry)": {"per100": (13, 66, 7)},
    "Granola": {"per100": (10, 64, 15)},
    "Cornflakes": {"per100": (7, 84, 0.9)},
    "White bread": {"per100": (9, 49, 3.2), "piece": 35},
    "Whole wheat bread": {"per100": (13, 41, 3.4), "piece": 35},
    "Bagel": {"per100": (10, 53, 1.7), "piece": 100},
    "Tortilla wrap": {"per100": (8, 50, 7), "piece": 60},
    "Pasta (cooked)": {"per100": (5.8, 31, 0.9)},
    "Noodles (cooked)": {"per100": (4.5, 25, 2)},
    "Ramyeon (instant noodles, 1 pack)": {"per100": (9, 62, 16), "piece": 120},
    "Potato (boiled)": {"per100": (1.9, 20, 0.1)},
    "Sweet potato (cooked)": {"per100": (2, 20, 0.1)},
    "Rice cakes (puffed)": {"per100": (8, 80, 3), "piece": 9},
    # meat and fish (cooked weight)
    "Chicken breast (cooked / ready pack)": {"per100": (31, 0, 3.6)},
    "Chicken thigh (cooked, no skin)": {"per100": (26, 0, 10.9)},
    "Turkey breast (cooked)": {"per100": (29, 0, 2)},
    "Lean beef (cooked)": {"per100": (26, 0, 10)},
    # steaks, cooked, from USDA FoodData Central (rounded): the cut matters a lot for fat
    "Steak, lean (sirloin / biefstuk, cooked)": {"per100": (30, 0, 6)},
    "Steak, tenderloin (cooked)": {"per100": (29, 0, 8)},
    "Steak, ribeye (cooked, with fat)": {"per100": (24, 0, 20)},
    "Beef mince 10% fat (cooked)": {"per100": (26, 0, 11)},
    "Pork loin (cooked, lean)": {"per100": (27, 0, 6)},
    "Pork front leg (apdari, cooked)": {"per100": (24, 0, 14)},
    "Pork belly (cooked)": {"per100": (14, 0, 53)},
    "Ham (sliced)": {"per100": (18, 1.5, 4)},
    "Canned tuna (in water, drained)": {"per100": (25, 0, 1)},
    "Canned tuna (in oil, drained)": {"per100": (26, 0, 8)},
    "White fish (cooked, e.g. cod, pollock)": {"per100": (23, 0, 1)},
    "Salmon (cooked)": {"per100": (22, 0, 12)},
    "Mackerel (cooked)": {"per100": (24, 0, 14)},
    "Shrimp (cooked)": {"per100": (24, 0.2, 0.3)},
    "Squid (cooked)": {"per100": (18, 3, 1.5)},
    # eggs, dairy, soy
    "Egg": {"per100": (12.6, 0.7, 9.5), "piece": 50},
    "Egg white": {"per100": (11, 0.7, 0.2), "piece": 33},
    "Milk (whole)": {"per100": (3.3, 4.8, 3.5)},
    "Milk (low fat)": {"per100": (3.4, 5, 1)},
    "Soy milk": {"per100": (3.3, 6, 1.8)},
    "Greek yogurt (plain)": {"per100": (9, 4, 4)},
    "Yogurt (plain, regular)": {"per100": (3.5, 4.7, 3.3)},
    "Cottage cheese": {"per100": (11, 3.4, 4.3)},
    "Cheese slice": {"per100": (18, 6, 26), "piece": 20},
    "Mozzarella": {"per100": (22, 2.2, 22)},
    "Tofu (firm)": {"per100": (8.5, 2, 4.5)},
    "Tofu (soft)": {"per100": (5, 2, 3)},
    "Edamame": {"per100": (11, 9, 5)},
    "Protein drink (ready to drink, 250 ml)": {"per100": (8, 2, 0.5), "piece": 250},
    "Whey protein powder": {"per100": (78, 8, 6), "piece": 30},
    # fruit
    "Banana": {"per100": (1.1, 23, 0.3), "piece": 120},
    "Apple": {"per100": (0.3, 14, 0.2), "piece": 180},
    "Orange / mandarin": {"per100": (0.9, 12, 0.1), "piece": 100},
    "Berries (frozen)": {"per100": (0.8, 12, 0.4)},
    "Grapes": {"per100": (0.7, 18, 0.2)},
    "Kiwi": {"per100": (1.1, 15, 0.5), "piece": 75},
    "Dried fruit (raisins, dates)": {"per100": (2.5, 75, 0.4)},
    # vegetables and legumes
    "Frozen mixed vegetables": {"per100": (3, 10, 0.5)},
    "Broccoli": {"per100": (2.8, 7, 0.4)},
    "Spinach": {"per100": (2.9, 3.6, 0.4)},
    "Salad / lettuce": {"per100": (1.4, 3, 0.2)},
    "Tomato": {"per100": (0.9, 3.9, 0.2), "piece": 120},
    "Cucumber": {"per100": (0.7, 3.6, 0.1)},
    "Carrot": {"per100": (0.9, 10, 0.2), "piece": 70},
    "Onion": {"per100": (1.1, 9, 0.1)},
    "Mushrooms": {"per100": (3.1, 3.3, 0.3)},
    "Kimchi": {"per100": (1.1, 2.4, 0.5)},
    "Chickpeas (canned, drained)": {"per100": (7, 23, 2.6)},
    "Kidney beans (canned, drained)": {"per100": (8, 22, 0.5)},
    "Lentils (cooked)": {"per100": (9, 20, 0.4)},
    # nuts, fats, sauces
    "Peanut butter": {"per100": (25, 20, 50)},
    "Almonds": {"per100": (21, 22, 50)},
    "Mixed nuts": {"per100": (20, 21, 54)},
    "Avocado": {"per100": (2, 9, 15), "piece": 150},
    "Olive oil": {"per100": (0, 0, 100)},
    "Butter": {"per100": (0.9, 0.1, 81)},
    "Honey": {"per100": (0.3, 82, 0)},
    "Jam": {"per100": (0.4, 60, 0.1)},
    "Ketchup": {"per100": (1.2, 26, 0.1)},
    "Mayonnaise": {"per100": (1, 0.6, 75)},
    "Gochujang": {"per100": (4, 47, 2)},
    "Soy sauce": {"per100": (8, 5, 0.1)},
    # snacks and drinks
    "Protein bar": {"per100": (33, 40, 15), "piece": 60},
    "Dark chocolate": {"per100": (8, 46, 43)},
    "Chips / crisps": {"per100": (6.6, 53, 34)},
    "Cookies / biscuits": {"per100": (6, 66, 22)},
    "Orange juice": {"per100": (0.7, 10, 0.2)},
    "Sports drink": {"per100": (0, 6, 0)},
    "Cola": {"per100": (0, 11, 0)},
    "Beer": {"per100": (0.5, 3.6, 0)},
}


def all_foods() -> dict:
    """The built-in foods plus the ones I added myself."""
    from . import db
    return {**FOODS, **(db.get_setting("custom_foods") or {})}


def food_macros(name: str, grams: float) -> dict:
    p, c, f = all_foods()[name]["per100"]
    k = grams / 100
    return {"protein": round(p * k, 1), "carbs": round(c * k, 1), "fat": round(f * k, 1)}


def kcal(protein: float, carbs: float, fat: float) -> int:
    return round(4 * protein + 4 * carbs + 9 * fat)


def pantry_list(pantry: dict) -> list[dict]:
    """What I have at home, for the coach: [{"food": ..., "grams": ...}] (grams may be unknown)."""
    items = [{"food": k, "grams": v} for k, v in (pantry.get("items") or {}).items()]
    if pantry.get("other"):
        items.append({"food": pantry["other"], "grams": None})
    return items
