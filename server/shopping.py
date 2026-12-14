"""Weekly E-Mart shopping list for a budget (Korean won).

How it works, in plain steps (no AI, so it is the same every time and easy to explain):
1. Add up my macro targets for the next 7 days (protein, carbs, fat per day type from nutrition.py).
2. Take off what I already have at home (Food at home, only items with grams).
3. Fruit and vegetables first: about 2 kg vegetables and 1.5 kg fruit a week, cheapest per kg.
4. Protein: buy the packs with the lowest price per gram of protein until protein is covered.
5. Carbohydrates: same, lowest price per gram of carbs. When one pack is enough to close
   the last gap, the cheapest such pack is taken instead.
6. Fat: top up with the cheapest fat per gram if still short.
Protein is cut last when the budget is small. Every pack has a maximum per week so the list stays varied (not 6 kg of tofu).
If the list costs more than the budget, the targets are scaled down step by step until it fits,
and the app says how much of my needs the list covers.

Prices come from the E-Mart online mall (emart.ssg.com), one link and check date per pack.
Real prices change every week (sales, 1+1 deals), so update PACKS now and then.
"""
from . import nutrition

PRICE_NOTE = ("Prices are from the E-Mart online mall (emart.ssg.com); tap an item to see its page and the date it was "
              "checked. Store prices, sales and 1+1 deals can differ from week to week.")

# One row per pack you can put in the cart.
# food = name in nutrition.FOODS, grams = edible/cooked grams of that food the pack gives,
# max = most packs per week (variety), group = protein / carbs / veg / fruit / fat.
# Each price was looked up on the E-Mart online mall (emart.ssg.com) on the date in "checked":
# url = the product page or the E-Mart category page where the price is listed.
# Two items come from SSG.COM (E-Mart's parent online shop) because the E-Mart page would not load.
# food = name in nutrition.FOODS, grams = edible/cooked grams of that food the pack gives,
# max = most packs per week (variety), group = protein / carbs / veg / fruit / fat.
PACKS = [
    # protein
    {"name": "No Brand frozen chicken breast 1 kg (닭가슴살)", "food": "Chicken breast (cooked / ready pack)", "grams": 750, "price": 7980, "max": 2, "group": "protein",
     "url": "E1000018651130", "checked": "2026-12-10"},
    {"name": "Eggs, 30 pack XL (파머스픽 특란 30구)", "food": "Egg", "grams": 1500, "price": 9980, "max": 2, "group": "protein",
     "url": "E1000220072503", "checked": "2026-12-14", "sale": "7,984 on sale"},
    {"name": "Tofu 400 g (5K프라이스 맛있는 두부)", "food": "Tofu (firm)", "grams": 400, "price": 980, "max": 4, "group": "protein",
     "url": "C6000213169", "checked": "2026-09-19"},
    {"name": "Milk 2.3 L (피코크 에이클래스 우유)", "food": "Milk (whole)", "grams": 2300, "price": 6280, "max": 2, "group": "protein",
     "url": "C6000213536", "checked": "2026-12-14"},
    {"name": "Plain yogurt 450 g (No Brand)", "food": "Yogurt (plain, regular)", "grams": 450, "price": 2480, "max": 2, "group": "protein",
     "url": "E1000028430818", "checked": "2026-11-25"},
    {"name": "Canned tuna 150 g x 3 (동원 라이트스탠다드)", "food": "Canned tuna (in oil, drained)", "grams": 330, "price": 7980, "max": 1, "group": "protein",
     "url": "E0000008380625", "checked": "2026-11-02"},
    {"name": "Pork front leg 500 g (앞다리살 제육용)", "food": "Pork front leg (apdari, cooked)", "grams": 375, "price": 9900, "max": 1, "group": "protein",
     "url": "https://www.ssg.com/item/itemView.ssg?itemId=1000026777703", "checked": "2026-12-14"},
    # carbohydrates
    {"name": "Rice 5 kg (새청무쌀)", "food": "Cooked white rice", "grams": 13500, "price": 20060, "max": 1, "group": "carbs", "keeps": True,
     "url": "C6000215156", "checked": "2026-12-14"},
    {"name": "Quaker oatmeal 1 kg (퀘이커 오트밀)", "food": "Oats (dry)", "grams": 1000, "price": 9000, "max": 1, "group": "carbs", "keeps": True,
     "url": "E2097000937748", "checked": "2026-12-08"},
    {"name": "No Brand pasta (linguine) 500 g", "food": "Pasta (cooked)", "grams": 1150, "price": 1580, "max": 3, "group": "carbs",
     "url": "E1000042865867", "checked": "2026-11-03"},
    {"name": "Sweet potatoes 1.5 kg (친환경 고구마)", "food": "Sweet potato (cooked)", "grams": 1350, "price": 6980, "max": 1, "group": "carbs",
     "url": "C6000213172", "checked": "2026-12-14"},
    {"name": "Potatoes 1.5 kg (감자 박스)", "food": "Potato (boiled)", "grams": 1350, "price": 4980, "max": 1, "group": "carbs",
     "url": "C6000213172", "checked": "2026-12-14"},
    {"name": "Hetbahn instant rice 210 g x 12 (햇반)", "food": "Instant rice bowl (hetbahn, 210 g)", "grams": 2520, "price": 14280, "max": 1, "group": "carbs",
     "url": "E1000011940006", "checked": "2026-11-26"},
    # vegetables
    {"name": "Frozen broccoli 1 kg (팜피아)", "food": "Broccoli", "grams": 1000, "price": 4400, "max": 2, "group": "veg",
     "url": "C6000213207", "checked": "2026-10-05"},
    {"name": "Onions 1.8 kg net (양파)", "food": "Onion", "grams": 1700, "price": 3980, "max": 1, "group": "veg",
     "url": "C6000213175", "checked": "2026-10-03"},
    {"name": "Carrots 1 kg (흙당근)", "food": "Carrot", "grams": 900, "price": 4680, "max": 1, "group": "veg",
     "url": "C6000213215", "checked": "2026-10-03"},
    {"name": "Broccoli, 1 head (브로콜리)", "food": "Broccoli", "grams": 300, "price": 3480, "max": 2, "group": "veg",
     "url": "C6000213207", "checked": "2026-10-05"},
    # fruit
    {"name": "Bananas 1.2 kg (필리핀산 바나나)", "food": "Banana", "grams": 800, "price": 4480, "max": 2, "group": "fruit",
     "url": "C6000213139", "checked": "2026-09-24"},
    {"name": "Jeju mandarins 5 kg box (노지감귤)", "food": "Orange / mandarin", "grams": 4000, "price": 10000, "max": 1, "group": "fruit", "keeps": True,
     "url": "C6000213119", "checked": "2026-10-14"},
    {"name": "Mini apples 1.5 kg (미니 사과)", "food": "Apple", "grams": 1300, "price": 6980, "max": 1, "group": "fruit",
     "url": "C6000213116", "checked": "2026-10-07"},
    {"name": "No Brand frozen blueberries 1.3 kg", "food": "Berries (frozen)", "grams": 1300, "price": 8980, "max": 1, "group": "fruit", "keeps": True,
     "url": "https://emart.ssg.com/item/itemDtl.ssg?itemId=1000020992610", "checked": "2026-12-14"},
    # fat
    {"name": "No Brand peanut butter 340 g", "food": "Peanut butter", "grams": 340, "price": 3480, "max": 1, "group": "fat", "keeps": True,
     "url": "E1000020024794", "checked": "2026-12-14"},
    {"name": "No Brand olive oil 1 L", "food": "Olive oil", "grams": 920, "price": 13980, "max": 1, "group": "fat", "keeps": True,
     "url": "C6000215346", "checked": "2026-10-16"},
    {"name": "No Brand mixed nuts 800 g", "food": "Mixed nuts", "grams": 800, "price": 9980, "max": 1, "group": "fat", "keeps": True,
     "url": "E1000014595969", "checked": "2026-12-14"},
]
for _p in PACKS:  # short codes above: E = E-Mart product page, C = E-Mart category page
    if _p["url"][0] == "E":
        _p["url"] = "https://emart.ssg.com/item/itemView.ssg?itemId=" + _p["url"][1:]
    elif _p["url"][0] == "C":
        _p["url"] = "https://emart.ssg.com/disp/category.ssg?dispCtgId=" + _p["url"][1:]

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
            # if one pack closes the gap, take the cheapest such pack (no 1 L oil for a 150 g gap)
            gap = goal[macro] - got[macro]
            closing = [p for p in options if _macros(p)[i] >= gap]
            add(min(closing, key=lambda p: p["price"]) if closing else options[0])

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
                      "keeps": bool(p.get("keeps")), "url": p["url"], "checked": p["checked"], "sale": p.get("sale"), "won_per_g_protein": round(p["price"] / mac[0]) if mac[0] >= 5 else None})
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
    names = ["Broccoli, 1 head (브로콜리)", "Plain yogurt 450 g (No Brand)", "Mini apples 1.5 kg (미니 사과)",
             "No Brand frozen blueberries 1.3 kg", "No Brand mixed nuts 800 g", "Canned tuna 150 g x 3 (동원 라이트스탠다드)"]
    if protein_first:
        names = ["Tofu 400 g (5K프라이스 맛있는 두부)", "Eggs, 30 pack XL (파머스픽 특란 30구)", "Milk 2.3 L (피코크 에이클래스 우유)",
                 "No Brand frozen chicken breast 1 kg (닭가슴살)"] + names
    out = []
    for name in names:
        p = next(p for p in PACKS if p["name"] == name)
        if count.get(name, 0) < p["max"] and p["price"] <= left:
            out.append({"name": name, "price": p["price"], "url": p["url"]})
            count[name] = count.get(name, 0) + 1
            left -= p["price"]
    return out
