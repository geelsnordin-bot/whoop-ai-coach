"""Weekly E-Mart shopping list for a budget (Korean won).

How it works, in plain steps (no AI, so it is the same every time and easy to explain):
1. Add up my macro targets for the next 7 days (protein, carbs, fat per day type from nutrition.py).
2. Take off what I already have at home (Food at home, only items with grams).
3. Fruit and vegetables first: about 2 kg vegetables and 1.5 kg fruit a week, cheapest per kg.
4. Protein: buy the packs with the lowest price per gram of protein until protein is covered.
5. Carbohydrates: same, lowest price per gram of carbs.
6. Fat: top up with the cheapest fat per gram if still short.
Protein is cut last when the budget is small. Every pack has a maximum per week so the list stays varied (not 6 kg of tofu).
If the list costs more than the budget, the targets are scaled down step by step until it fits,
and the app says how much of my needs the list covers.

Prices are ESTIMATES of regular E-Mart prices in December 2026, from emart.ssg.com / ssg.com
listings and news about E-Mart prices. Real prices change every week (sales, 1+1 deals).
"""
from . import nutrition

PRICE_NOTE = ("Prices are estimates of regular E-Mart prices (Dec 2026, from emart.ssg.com and news). "
              "Sales and 1+1 deals change them every week.")

# One row per pack you can put in the cart.
# food = name in nutrition.FOODS, grams = edible/cooked grams of that food the pack gives,
# max = most packs per week (variety), group = protein / carbs / veg / fruit / fat.
PACKS = [
    # protein
    {"name": "Eggs, 30 pack (특란 30구)", "food": "Egg", "grams": 1500, "price": 7980, "max": 2, "group": "protein"},
    {"name": "Frozen chicken breast 2 kg (냉동 닭가슴살)", "food": "Chicken breast (cooked / ready pack)", "grams": 1500, "price": 17980, "max": 1, "group": "protein"},
    {"name": "Fresh chicken breast 500 g (닭가슴살)", "food": "Chicken breast (cooked / ready pack)", "grams": 375, "price": 8480, "max": 2, "group": "protein"},
    {"name": "Tofu 400 g (두부)", "food": "Tofu (firm)", "grams": 400, "price": 980, "max": 4, "group": "protein"},
    {"name": "Milk 2.3 L (우유)", "food": "Milk (whole)", "grams": 2300, "price": 6280, "max": 2, "group": "protein"},
    {"name": "Pork front leg 1 kg (앞다리살)", "food": "Pork front leg (apdari, cooked)", "grams": 750, "price": 17800, "max": 1, "group": "protein"},
    {"name": "Canned tuna 150 g x 4 (참치캔)", "food": "Canned tuna (in oil, drained)", "grams": 440, "price": 10980, "max": 1, "group": "protein"},
    {"name": "Greek yogurt 400 g (그릭요거트)", "food": "Greek yogurt (plain)", "grams": 400, "price": 5980, "max": 2, "group": "protein"},
    # carbohydrates
    {"name": "Rice 4 kg (쌀)", "food": "Cooked white rice", "grams": 10800, "price": 16980, "max": 1, "group": "carbs", "keeps": True},
    {"name": "Oatmeal 800 g (오트밀)", "food": "Oats (dry)", "grams": 800, "price": 6480, "max": 2, "group": "carbs", "keeps": True},
    {"name": "Pasta 500 g (No Brand)", "food": "Pasta (cooked)", "grams": 1150, "price": 1980, "max": 3, "group": "carbs"},
    {"name": "Sweet potatoes 1.5 kg (고구마)", "food": "Sweet potato (cooked)", "grams": 1350, "price": 8980, "max": 1, "group": "carbs"},
    {"name": "Potatoes 1 kg (감자)", "food": "Potato (boiled)", "grams": 900, "price": 4980, "max": 1, "group": "carbs"},
    {"name": "Bread 400 g (식빵)", "food": "White bread", "grams": 400, "price": 2980, "max": 1, "group": "carbs"},
    {"name": "Instant rice 210 g x 12 (햇반)", "food": "Instant rice bowl (hetbahn, 210 g)", "grams": 2520, "price": 13980, "max": 1, "group": "carbs"},
    # vegetables
    {"name": "Frozen mixed vegetables 1 kg", "food": "Frozen mixed vegetables", "grams": 1000, "price": 5980, "max": 2, "group": "veg"},
    {"name": "Onions 1.5 kg (양파)", "food": "Onion", "grams": 1400, "price": 4480, "max": 1, "group": "veg"},
    {"name": "Broccoli, 1 head (브로콜리)", "food": "Broccoli", "grams": 300, "price": 2980, "max": 2, "group": "veg"},
    {"name": "Carrots 1 kg (당근)", "food": "Carrot", "grams": 900, "price": 3980, "max": 1, "group": "veg"},
    {"name": "Spinach 300 g (시금치)", "food": "Spinach", "grams": 280, "price": 2480, "max": 1, "group": "veg"},
    # fruit
    {"name": "Bananas, 1 bunch ~1.2 kg (바나나)", "food": "Banana", "grams": 800, "price": 4980, "max": 2, "group": "fruit"},
    {"name": "Mandarins 1.5 kg (감귤)", "food": "Orange / mandarin", "grams": 1200, "price": 9980, "max": 1, "group": "fruit"},
    {"name": "Apples 1.5 kg (사과)", "food": "Apple", "grams": 1300, "price": 14980, "max": 1, "group": "fruit"},
    {"name": "Frozen berries 1 kg", "food": "Berries (frozen)", "grams": 1000, "price": 11980, "max": 1, "group": "fruit"},
    # fat
    {"name": "Peanut butter 462 g", "food": "Peanut butter", "grams": 462, "price": 7480, "max": 1, "group": "fat", "keeps": True},
    {"name": "Olive oil 500 ml", "food": "Olive oil", "grams": 460, "price": 9980, "max": 1, "group": "fat", "keeps": True},
    {"name": "Mixed nuts 400 g", "food": "Mixed nuts", "grams": 400, "price": 9980, "max": 1, "group": "fat", "keeps": True},
]

VEG_G, FRUIT_G = 2000, 1500   # per week, at full budget
MACROS = ("protein", "carbs", "fat")
_IDX = {"protein": 0, "carbs": 1, "fat": 2}


def _macros(pack: dict) -> tuple[float, float, float]:
    p, c, f = nutrition.FOODS[pack["food"]]["per100"]
    k = pack["grams"] / 100
    return p * k, c * k, f * k


def week_days(start: str, schedule: dict[int, str], season: str) -> list[dict]:
    """The next 7 days with their day type, from my weekly schedule.
    A 'free' day counts as gym+cardio in the off-season (that is what I usually do) and gym otherwise."""
    import datetime as dt
    d0 = dt.date.fromisoformat(start)
    out = []
    for i in range(7):
        d = d0 + dt.timedelta(days=i)
        t = schedule.get(d.weekday(), "free")
        if t == "free":
            t = "gym+cardio" if season == "offseason" else "gym"
        if season == "offseason" and t in ("rugby", "match"):
            t = "gym+cardio"
        out.append({"date": d.isoformat(), "type": t})
    return out


def weekly_need(weight_kg: float, days: list[dict]) -> dict:
    need = {m: 0.0 for m in MACROS}
    for d in days:
        t = nutrition.targets(weight_kg, d["type"])
        for m in MACROS:
            need[m] += t[f"{m}_g"]
    return need


def _fill(need: dict, have: dict, scale: float) -> list[dict]:
    """Greedy cart for `scale` x the weekly need. Returns [{pack, n}]."""
    cart: dict[str, int] = {}
    got = dict(have)

    def add(pack):
        cart[pack["name"]] = cart.get(pack["name"], 0) + 1
        for m, v in zip(MACROS, _macros(pack)):
            got[m] += v

    def room(pack):
        return cart.get(pack["name"], 0) < pack["max"]

    # fruit and vegetables: cheapest per kg, at least two kinds each
    for group, grams in (("veg", VEG_G * scale), ("fruit", FRUIT_G * scale)):
        packs = sorted((p for p in PACKS if p["group"] == group), key=lambda p: p["price"] / p["grams"])
        bought, kinds = 0, set()
        while bought < grams or len(kinds) < 2:
            # a new kind first while we have fewer than two, then cheapest with room
            options = [p for p in packs if room(p) and (len(kinds) >= 2 or p["name"] not in kinds)]
            if not options:
                break
            p = options[0]
            add(p)
            bought += p["grams"]
            kinds.add(p["name"])
            if bought >= grams and len(kinds) >= 2:
                break

    # carbs first (rice and pasta also bring some protein), then protein, then fat:
    # each time the pack with the lowest price per gram of that macro
    # on a small budget protein is cut last (it matters most for strength and muscle)
    goal = {"protein": need["protein"] * min(1.0, scale + 0.25), "carbs": need["carbs"] * scale,
            "fat": need["fat"] * scale * 0.9}
    for macro in ("carbs", "protein", "fat"):
        i = _IDX[macro]
        packs = sorted((p for p in PACKS if p["group"] == macro),
                       key=lambda p: p["price"] / max(_macros(p)[i], 0.1))
        while got[macro] < goal[macro]:
            options = [p for p in packs if room(p)]
            if not options:
                break
            add(options[0])

    # trim: drop the most expensive packs we do not need (big packs can overshoot)
    by_price = sorted((p for p in PACKS if p["group"] in MACROS), key=lambda p: -p["price"])
    for p in by_price:
        while cart.get(p["name"]):
            after = {m: got[m] - v for m, v in zip(MACROS, _macros(p))}
            if any(after[m] < goal[m] for m in MACROS):
                break
            cart[p["name"]] -= 1
            got = after
            if not cart[p["name"]]:
                del cart[p["name"]]
    return [{"pack": p, "n": cart[p["name"]]} for p in PACKS if p["name"] in cart]


def make_list(budget: int, weight_kg: float, days: list[dict], pantry: dict | None = None) -> dict:
    need = weekly_need(weight_kg, days)
    # what I already have at home counts toward the week
    have = {m: 0.0 for m in MACROS}
    at_home = []
    home = (pantry or {}).get("items") or {}
    foods = nutrition.all_foods() if home else {}
    for name, grams in home.items():
        if grams and name in foods:
            mac = nutrition.food_macros(name, grams)
            for m in MACROS:
                have[m] += mac[m]
            at_home.append({"food": name, "grams": grams})

    scale, cart = 1.0, _fill(need, have, 1.0)
    while sum(c["pack"]["price"] * c["n"] for c in cart) > budget and scale > 0.3:
        scale = round(scale - 0.05, 2)
        cart = _fill(need, have, scale)

    items, total = [], 0
    got = dict(have)
    for c in cart:
        p, n = c["pack"], c["n"]
        mac = _macros(p)
        cost = p["price"] * n
        total += cost
        for m, v in zip(MACROS, mac):
            got[m] += v * n
        items.append({"name": p["name"], "group": p["group"], "count": n, "price": p["price"], "cost": cost,
                      "protein": round(mac[0] * n), "carbs": round(mac[1] * n), "fat": round(mac[2] * n),
                      "keeps": bool(p.get("keeps")), "won_per_g_protein": round(p["price"] / mac[0]) if mac[0] >= 5 else None})
    order = {"protein": 0, "carbs": 1, "veg": 2, "fruit": 3, "fat": 4}
    items.sort(key=lambda it: (order[it["group"]], -it["cost"]))

    coverage = {m: round(100 * got[m] / need[m]) if need[m] else 100 for m in MACROS}
    fits = total <= budget
    return {
        "budget": budget, "total": total, "left": budget - total, "fits": fits,
        "scale": scale, "days": days,
        "need_week": {m: round(need[m]) for m in MACROS},
        "need_day": {m: round(need[m] / 7) for m in MACROS},
        "list_gives": {m: round(got[m]) for m in MACROS},
        "coverage": coverage, "at_home": at_home, "items": items,
        "extras": _extras(budget - total, cart, protein_first=scale < 1) if fits else [],
        "min_budget_full": None if scale == 1.0 else _cost(_fill(need, have, 1.0)),
        "price_note": PRICE_NOTE,
    }


def _cost(cart: list[dict]) -> int:
    return sum(c["pack"]["price"] * c["n"] for c in cart)


def _extras(left: int, cart: list[dict], protein_first: bool = False) -> list[dict]:
    """Money left: good extras, cheapest first, that still fit in the budget.
    When the list could not cover everything, protein comes first."""
    count = {c["pack"]["name"]: c["n"] for c in cart}
    names = ["Broccoli, 1 head (브로콜리)", "Spinach 300 g (시금치)", "Greek yogurt 400 g (그릭요거트)",
             "Frozen berries 1 kg", "Mixed nuts 400 g", "Canned tuna 150 g x 4 (참치캔)", "Apples 1.5 kg (사과)"]
    if protein_first:
        names = ["Tofu 400 g (두부)", "Eggs, 30 pack (특란 30구)", "Milk 2.3 L (우유)", "Canned tuna 150 g x 4 (참치캔)",
                 "Fresh chicken breast 500 g (닭가슴살)"] + names
    out = []
    for name in names:
        p = next(p for p in PACKS if p["name"] == name)
        if count.get(name, 0) < p["max"] and p["price"] <= left:
            out.append({"name": name, "price": p["price"]})
            count[name] = count.get(name, 0) + 1
            left -= p["price"]
    return out
