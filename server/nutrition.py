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


# Cheap, high-value foods that are easy to buy in Korea (and most places), per 100 g / 100 ml.
# Standard nutrition values, rounded. (protein, carbs, fat); piece = grams of one piece.
FOODS = {
    "Cooked white rice": {"per100": (2.7, 28, 0.3)},
    "Oats (dry)": {"per100": (13, 66, 7)},
    "Egg": {"per100": (12.6, 0.7, 9.5), "piece": 50},
    "Chicken breast (cooked / ready pack)": {"per100": (31, 0, 3.6)},
    "Canned tuna (in water, drained)": {"per100": (25, 0, 1)},
    "Pork loin (cooked, lean)": {"per100": (27, 0, 6)},
    "Tofu (firm)": {"per100": (8.5, 2, 4.5)},
    "Milk": {"per100": (3.3, 4.8, 3.5)},
    "Greek yogurt (plain)": {"per100": (9, 4, 4)},
    "Banana": {"per100": (1.1, 23, 0.3), "piece": 120},
    "Sweet potato (cooked)": {"per100": (2, 20, 0.1)},
    "Frozen mixed vegetables": {"per100": (3, 10, 0.5)},
    "White bread": {"per100": (9, 49, 3.2), "piece": 35},
    "Peanut butter": {"per100": (25, 20, 50)},
    "Whey protein powder": {"per100": (78, 8, 6), "piece": 30},
    "Olive oil": {"per100": (0, 0, 100)},
}


def food_macros(name: str, grams: float) -> dict:
    p, c, f = FOODS[name]["per100"]
    k = grams / 100
    return {"protein": round(p * k, 1), "carbs": round(c * k, 1), "fat": round(f * k, 1)}


def kcal(protein: float, carbs: float, fat: float) -> int:
    return round(4 * protein + 4 * carbs + 9 * fat)
