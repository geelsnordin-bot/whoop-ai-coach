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
