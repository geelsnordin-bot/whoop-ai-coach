"""My recovery model, built on the five body signals WHOOP measures every night:
HRV, resting heart rate, respiratory rate, blood oxygen (SpO2) and skin temperature.

WHOOP turns those signals, compared with my own normal, into the recovery score. The model
works in two steps, both fitted on all my history in plain Python:

1. Recovery from the five signals (how WHOOP scores me):
       recovery = a + w1*HRV vs normal + w2*RHR vs normal + w3*resp. rate vs normal
                    + w4*SpO2 vs normal + w5*skin temp vs normal
   "vs normal" = that morning's value minus my average over the 30 days before.

2. Tomorrow's signals from today's signals and today's load:
       signal tomorrow (vs normal) = c + p*signal today + q*strain today + r*average strain last 7 days
   for each of the five signals.

To plan a day the app fills in a strain, predicts tomorrow's five signals (step 2) and scores
them (step 1). That is my AVERAGE tomorrow; the "max strain" itself comes from strain_limit()
below (my chance of reaching the target, learned from my real next mornings).

Both steps are ridge regressions (least squares with a small penalty that keeps the weights
stable); the penalty is picked by rolling cross-validation, where the model is always tested on
days after the ones it learned from. The same test is run for two simple guesses ("same as
today" and "my 30-day average") so I can see whether the model is really better.
"""
from __future__ import annotations

from datetime import date as _date, datetime, timedelta
from statistics import mean, median, pstdev

SIGNALS = ["hrv", "rhr", "respiratory_rate", "spo2", "skin_temp"]
LABELS = {"hrv": "HRV (ms)", "rhr": "resting heart rate (bpm)", "respiratory_rate": "respiratory rate (/min)",
          "spo2": "blood oxygen SpO2 (%)", "skin_temp": "skin temperature (°C)"}
MIN_PAIRS = 30
ASLEEP_SHARE = 0.9
LAMBDAS = [0.3, 1, 3, 10, 30, 100, 300]


def _shift(d: str, n: int) -> str:
    return (_date.fromisoformat(d) + timedelta(days=n)).isoformat()


def _normal(days: dict, d: str, key: str, n: int = 30) -> float | None:
    vals = [days[k][key] for k in (_shift(d, -i) for i in range(1, n + 1))
            if k in days and days[k].get(key) is not None]
    # median, not mean: one night out (HRV -30 ms) should not move my "normal" for a month
    return median(vals) if len(vals) >= 7 else None


def deviations(days: dict, d: str) -> list[float] | None:
    """The five signals on day d minus my 30-day normal (0 for a signal I do not have, e.g.
    SpO2 and skin temperature before WHOOP 4.0). None if HRV or RHR is missing."""
    row = days.get(d) or {}
    out = []
    for key in SIGNALS:
        v, base = row.get(key), _normal(days, d, key)
        if v is None or base is None:
            if key in ("hrv", "rhr"):
                return None
            out.append(0.0)
        else:
            out.append(float(v) - base)
    return out


def _strain7(days: dict, d: str, strain: float) -> float:
    s = [strain] + [days[k]["strain"] for k in (_shift(d, -i) for i in range(1, 7))
                    if k in days and days[k].get("strain") is not None]
    return mean(s)


# ---- ridge regression in plain Python ------------------------------------------------------

def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[piv] = m[piv], m[col]
        if abs(m[col][col]) < 1e-12:
            raise ValueError("singular")
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                m[r] = [vr - f * vc for vr, vc in zip(m[r], m[col])]
    return [m[i][n] / m[i][i] for i in range(n)]


def _ridge(xs: list[list[float]], ys: list[float], lam: float) -> dict:
    k = len(xs[0])
    mu = [mean(x[j] for x in xs) for j in range(k)]
    sd = [pstdev([x[j] for x in xs]) or 1.0 for j in range(k)]
    z = [[(x[j] - mu[j]) / sd[j] for j in range(k)] for x in xs]
    ym = mean(ys)
    a = [[sum(r[i] * r[j] for r in z) + (lam if i == j else 0.0) for j in range(k)] for i in range(k)]
    b = [sum(r[i] * (y - ym) for r, y in zip(z, ys)) for i in range(k)]
    w = _solve(a, b)
    coef = [w[j] / sd[j] for j in range(k)]
    return {"b": ym - sum(c * m for c, m in zip(coef, mu)), "w": coef}


def _lin(f: dict, x: list[float]) -> float:
    return f["b"] + sum(c * v for c, v in zip(f["w"], x))


def _score(f: dict, dev: list[float]) -> float:
    return max(1.0, min(99.0, _lin(f, dev)))


def _folds(n: int, k: int = 5):
    """Expanding window: learn from everything before a block of days, test on that block."""
    start = max(20, n // (k + 1))
    size = max(1, (n - start) // k)
    for i in range(k):
        lo, hi = start + i * size, (n if i == k - 1 else start + (i + 1) * size)
        if lo < hi:
            yield lo, hi


# ---- data ----------------------------------------------------------------------------------

def score_rows(days: dict) -> list[tuple[str, list[float], float]]:
    """(date, five deviations, recovery) for step 1."""
    out = []
    for d in sorted(days):
        rec = days[d].get("recovery")
        dev = deviations(days, d) if rec is not None else None
        if dev is not None:
            out.append((d, dev, float(rec)))
    return out


def next_rows(days: dict) -> list[dict]:
    """Pairs of days for step 2 and for the honest test of the whole chain."""
    out = []
    for d in sorted(days):
        row, nxt = days[d], days.get(_shift(d, 1))
        if not nxt or nxt.get("recovery") is None or row.get("recovery") is None:
            continue
        strain = row.get("strain")
        if strain is None or strain < 2:  # strap (mostly) not worn
            continue
        today, tomorrow = deviations(days, d), deviations(days, _shift(d, 1))
        if today is None or tomorrow is None:
            continue
        out.append({"date": d, "today": today, "tomorrow": tomorrow, "strain": float(strain),
                    "strain7": _strain7(days, d, float(strain)), "rec_today": float(row["recovery"]),
                    "rec_tomorrow": float(nxt["recovery"]), "rec_30d": _normal(days, d, "recovery")})
    return out


CLIPS = [1.0, 1.5, 2.5, None]  # how far (in SD) an extreme day may count for tomorrow; picked by testing


def _clip(v: float, lim: float) -> float:
    return max(-lim, min(lim, v))


def _fit_all(scores: list, nexts: list, lam: float, clip_sd: float | None = 1.5) -> dict:
    """Step 1: five signals -> recovery. Step 2, per signal: tomorrow's deviation from today's
    deviation, strain today and strain over 7 days. Today's deviation can be capped (clip_sd):
    a one-off night (alcohol, 1% recovery) bounces back, so an extreme day must not drag
    tomorrow down with it. The cap is chosen by testing on my own history.
    Recovery itself is never an input for tomorrow."""
    step1 = _ridge([x for _, x, _ in scores], [y for _, _, y in scores], lam)
    step2, clip = {}, {}
    for j, key in enumerate(SIGNALS):
        vals = [r["today"][j] for r in nexts]
        sd = pstdev(vals) if len(vals) > 1 else 0.0
        clip[key] = (clip_sd * sd if clip_sd else 0.0) or 1e9
        xs = [[_clip(r["today"][j], clip[key]), r["strain"], r["strain7"]] for r in nexts]
        ys = [r["tomorrow"][j] for r in nexts]
        step2[key] = _ridge(xs, ys, lam) if any(ys) else {"b": 0.0, "w": [0.0, 0.0, 0.0]}
    return {"step1": step1, "step2": step2, "clip": clip}


def _chain(fits: dict, today: list[float], strain: float, strain7: float) -> tuple[list[float], float]:
    dev = [_lin(fits["step2"][k], [_clip(today[j], fits["clip"][k]), strain, strain7])
           for j, k in enumerate(SIGNALS)]
    return dev, _score(fits["step1"], dev)


def fit(days: dict) -> dict | None:
    scores, nexts = score_rows(days), next_rows(days)
    if len(nexts) < MIN_PAIRS or len(scores) < MIN_PAIRS:
        return None
    try:
        # pick the penalty on the whole chain, tested on later days only
        cv, rows_err = {}, {}
        for lam in LAMBDAS:
            for c in CLIPS:
                errs = []
                for lo, hi in _folds(len(nexts)):
                    cut = nexts[lo]["date"]
                    f = _fit_all([s for s in scores if s[0] <= cut], nexts[:lo], lam, c)
                    errs += [(r, _chain(f, r["today"], r["strain"], r["strain7"])[1]) for r in nexts[lo:hi]]
                cv[(lam, c)] = mean(abs(p - r["rec_tomorrow"]) for r, p in errs)
                rows_err[(lam, c)] = errs
        best = min(cv, key=cv.get)
        lam, clip_sd = best
        # the day after a red day (< 34%, e.g. a night out): does the model expect the bounce back?
        red = [(r, p) for r, p in rows_err[best] if r["rec_today"] < 34]
        after_red = ({"days": len(red), "actual": round(mean(r["rec_tomorrow"] for r, _ in red)),
                      "model": round(mean(p for _, p in red)),
                      "model_error": round(mean(abs(p - r["rec_tomorrow"]) for r, p in red), 1),
                      "same_as_today_error": round(mean(abs(r["rec_today"] - r["rec_tomorrow"]) for r, _ in red), 1)}
                     if red else None)
        # step 1 on its own: how well do the five signals explain the recovery score?
        s1 = []
        for lo, hi in _folds(len(scores)):
            f1 = _ridge([x for _, x, _ in scores[:lo]], [y for _, _, y in scores[:lo]], lam)
            s1 += [abs(_score(f1, x) - y) for _, x, y in scores[lo:hi]]
        fits = _fit_all(scores, nexts, lam, clip_sd)
    except ValueError:
        return None
    same, avg30 = [], []
    for lo, hi in _folds(len(nexts)):
        for r in nexts[lo:hi]:
            same.append(abs(r["rec_today"] - r["rec_tomorrow"]))
            if r["rec_30d"] is not None:
                avg30.append(abs(r["rec_30d"] - r["rec_tomorrow"]))
    err = round(cv[best], 1)
    base = {"same_as_today": round(mean(same), 1), "my_30d_average": round(mean(avg30), 1) if avg30 else None}
    has = {k: any(s[1][j] != 0 for s in scores) for j, k in enumerate(SIGNALS)}
    st = {k: round(fits["step2"][k]["w"][1], 3) for k in SIGNALS}  # change per point of strain today
    w1 = {k: round(v, 3) for k, v in zip(SIGNALS, fits["step1"]["w"])}
    per_strain = sum(w1[k] * st[k] for k in SIGNALS)
    return {
        "step1": {"intercept": round(fits["step1"]["b"], 2), "weights": w1,
                  "typical_error": round(mean(s1), 1)},
        "step2": {k: {"intercept": round(v["b"], 3), "today": round(v["w"][0], 3), "strain": round(v["w"][1], 3),
                      "strain_7d": round(v["w"][2], 3)} for k, v in fits["step2"].items()},
        "_fits": fits, "labels": LABELS, "signals_available": has, "penalty": lam, "extreme_day_cap_sd": clip_sd,
        "pairs": len(nexts), "first_day": nexts[0]["date"], "last_day": nexts[-1]["date"],
        "typical_error": err, "baselines": base,
        "per_strain_point": round(per_strain, 2), "after_red_days": after_red,
        "in_words": (f"The five signals explain my recovery score to within ±{mean(s1):.0f}% on average. "
                     f"Predicting tomorrow is harder: tested on {len(nexts)} later days the model is off by "
                     f"±{err:.0f}% (\"same as today\": ±{base['same_as_today']:.0f}%"
                     + (f", \"my 30-day average\": ±{base['my_30d_average']:.0f}%" if base["my_30d_average"] else "")
                     + f"). Each extra point of strain today changes tomorrow's recovery by {per_strain:+.1f}%."
                     + (f" After {after_red['days']} red days my recovery the next day was {after_red['actual']}% on "
                        f"average; the model expected {after_red['model']}%." if after_red else "")),
    }


def public(m: dict | None) -> dict | None:
    """The model without its internal fit objects (for JSON and for Claude)."""
    return None if m is None else {k: v for k, v in m.items() if not k.startswith("_")}


def predict_next(m: dict, days: dict, d: str, strain: float, today: list[float] | None = None) -> dict | None:
    """Tomorrow's five signals and recovery if I do `strain` on day d."""
    today = today if today is not None else deviations(days, d)
    if today is None or strain is None:
        return None
    dev, rec = _chain(m["_fits"], today, strain, _strain7(days, d, strain))
    return {"recovery": round(rec), "signals_vs_normal": {k: round(v, 2) for k, v in zip(SIGNALS, dev)}}


def options(m: dict, days: dict, d: str, target: float | None = None, today: list[float] | None = None) -> dict:
    """Expected recovery tomorrow for a range of strains, and the highest strain (steps of 0.5)
    that still reaches the target. Gradual: tomorrow's recovery falls smoothly with strain."""
    table = []
    for s in (4, 6, 8, 10, 12, 14, 16, 18, 20):
        p = predict_next(m, days, d, s, today)
        table.append({"strain": s, "expected": p and p["recovery"]})
    best = None
    if target is not None:
        for i in range(0, 43):
            p = predict_next(m, days, d, i / 2, today)
            if p is not None and p["recovery"] >= target:
                best = i / 2
    return {"table": table, "max_strain": best}


def from_history(days: dict, d: str, rec_today: float | None, target: float | None) -> dict | None:
    """No model, just my own past: days that started like today (recovery within ±10%), and how
    hard I trained on the ones where I still woke up with the target the next morning."""
    if rec_today is None or target is None:
        return None
    rows = [r for r in next_rows(days) if r["date"] < d]
    similar = [r for r in rows if abs(r["rec_today"] - rec_today) <= 10]
    scope = "similar"
    if len(similar) < 15:
        similar, scope = rows, "all"
    if not similar:
        return None
    hit = sorted(r["strain"] for r in similar if r["rec_tomorrow"] >= target)

    def q(xs, f):
        return round(xs[min(len(xs) - 1, int(f * len(xs)))], 1) if xs else None

    bands = []
    for lo, hi in [(0, 10), (10, 14), (14, 22)]:
        sel = [r for r in similar if lo <= r["strain"] < hi]
        bands.append({"strain": f"{lo}-{hi if hi < 22 else 21}", "days": len(sel),
                      "reached": sum(r["rec_tomorrow"] >= target for r in sel)})
    return {"scope": scope, "range": [round(rec_today - 10), round(rec_today + 10)], "days": len(similar),
            "reached": len(hit), "strain_median": q(hit, 0.5), "strain_high": q(hit, 0.75), "bands": bands}


# ---- the strain limit from what really happened ---------------------------------------------
#
# Why not simply invert the model above? The model predicts my AVERAGE tomorrow. Real recovery
# jumps around that average by ±15-20% from night to night (sleep, stress, alcohol...), so the
# average sits close to my normal recovery. Asking "at which strain is my average tomorrow still
# green?" then says: almost none. But on a normal day I wake up green quite often anyway. The
# question that matters is: how much does strain today lower my CHANCE of waking up green?

DROP = 0.15       # OK if my chance stays within 15 points of an easy day's chance...
MOST_DAYS = 0.50  # ...or if I still wake up with the target on at least half of such days
HALF_LIFE = 45    # days: recent weeks count more (how I train and sleep now), old days keep
MIN_WEIGHT = 0.25 # at least a quarter weight, so all my history still counts
RECENT = 21       # days: what I really did lately overrides the fit (my own proof)
MIN_DAYS = 30


def _sig(z: float) -> float:
    return 1 / (1 + 2.718281828459045 ** -max(-30.0, min(30.0, z)))


def _logistic(xs: list[list[float]], ys: list[int], lam: float = 1.0, ws: list[float] | None = None) -> dict:
    """Logistic regression (Newton's method, small penalty, optional weight per day), in plain Python."""
    ws = ws or [1.0] * len(ys)
    k = len(xs[0])
    mu = [mean(x[j] for x in xs) for j in range(k)]
    sd = [pstdev([x[j] for x in xs]) or 1.0 for j in range(k)]
    z = [[1.0] + [(x[j] - mu[j]) / sd[j] for j in range(k)] for x in xs]
    w = [0.0] * (k + 1)
    for _ in range(30):
        p = [_sig(sum(a * b for a, b in zip(w, r))) for r in z]
        g = [sum(wt * (pi - y) * r[i] for pi, y, r, wt in zip(p, ys, z, ws)) + (lam * w[i] if i else 0.0)
             for i in range(k + 1)]
        h = [[sum(wt * pi * (1 - pi) * r[i] * r[j] for pi, r, wt in zip(p, z, ws)) + (lam if i == j and i else 0.0) + 1e-9
              for j in range(k + 1)] for i in range(k + 1)]
        step = _solve(h, g)
        w = [a - b for a, b in zip(w, step)]
        if max(abs(v) for v in step) < 1e-6:
            break
    coef = [w[j + 1] / sd[j] for j in range(k)]
    return {"b": w[0] - sum(c * m for c, m in zip(coef, mu)), "w": coef}


def _start(rec_today: float) -> float:
    # how today started counts, but a red morning (a night out) is counted as 34%: it bounces back
    return max(34.0, min(95.0, float(rec_today)))


def _pct(xs: list[float], f: float) -> float:
    return xs[min(len(xs) - 1, int(f * len(xs)))]


def strain_limit(days: dict, d: str, rec_today: float | None, target: float | None) -> dict | None:
    """The highest strain today that does not really hurt my chance of waking up with `target`
    tomorrow, learned from all my own days: chance(tomorrow >= target) from strain today and how
    today started (logistic regression). Never beyond the strains I actually did often enough."""
    if target is None:
        return None
    rows = [r for r in next_rows(days) if r["date"] < d]
    if len(rows) < MIN_DAYS:
        return None
    hit = [int(r["rec_tomorrow"] >= target) for r in rows]
    if not 0 < sum(hit) < len(hit):
        return None
    xs = [[r["strain"], _start(r["rec_today"])] for r in rows]
    age = [(_date.fromisoformat(d) - _date.fromisoformat(r["date"])).days for r in rows]
    ws = [max(MIN_WEIGHT, 0.5 ** (a / HALF_LIFE)) for a in age]
    try:
        f = _logistic(xs, hit, ws=ws)
    except ValueError:
        return None
    start = _start(rec_today if rec_today is not None else median(r["rec_today"] for r in rows))

    def chance(s: float) -> float:
        return _sig(f["b"] + f["w"][0] * s + f["w"][1] * start)

    strains = sorted(r["strain"] for r in rows)
    easy, top = round(_pct(strains, 0.1) * 2) / 2, int(_pct(strains, 0.95) * 2) / 2  # p10 / p95, steps of 0.5
    ref = chance(easy)
    limit = easy
    s = easy
    while s <= top + 1e-9:
        if chance(s) >= ref - DROP or chance(s) >= MOST_DAYS:
            limit = s
        s += 0.5
    fitted = limit
    # my own proof: the last 3 weeks, strains after which I really woke up with the target.
    # Twice is enough (once can be luck): the limit is at least the 2nd-hardest such day.
    proof = sorted((r["strain"] for r, h, a in zip(rows, hit, age) if h and a <= RECENT), reverse=True)
    proven = int(proof[1] * 2) / 2 if len(proof) >= 2 else None
    if proven is not None and proven > limit:
        limit = proven
    # honest test: on later days, is this better than always guessing my usual chance?
    brier_m, brier_0 = [], []
    for lo, hi in _folds(len(rows)):
        try:
            fk = _logistic(xs[:lo], hit[:lo])
        except ValueError:
            continue
        base = mean(hit[:lo])
        for x, y in zip(xs[lo:hi], hit[lo:hi]):
            brier_m.append((_sig(fk["b"] + fk["w"][0] * x[0] + fk["w"][1] * x[1]) - y) ** 2)
            brier_0.append((base - y) ** 2)
    bands = []
    for lo, hi in [(0, 8), (8, 11), (11, 14), (14, 17), (17, 22)]:
        sel = [h for r, h in zip(rows, hit) if lo <= r["strain"] < hi]
        bands.append({"strain": f"{lo}-{hi if hi < 22 else 21}", "days": len(sel), "reached": sum(sel),
                      "share": round(100 * sum(sel) / len(sel)) if sel else None})
    per_point = (chance(min(top, easy + 1)) - ref) / max(0.5, min(top, easy + 1) - easy)
    at_top = limit >= top
    return {
        "max_strain": limit, "target": target, "start": round(start), "days": len(rows),
        "usual_chance": round(100 * mean(hit)), "chance_easy": round(100 * ref), "easy_strain": easy,
        "chance_at_max": round(100 * chance(limit)), "top_strain": top, "no_drop_seen": at_top,
        "chance_per_point": round(100 * per_point, 1), "fitted_max_strain": fitted, "proven_strain": proven,
        "recent_hits": [{"date": r["date"], "strain": r["strain"], "next": round(r["rec_tomorrow"])}
                        for r, h, a in zip(rows, hit, age) if h and a <= RECENT][-8:],
        "recent_days": sum(a <= RECENT for a in age), "half_life_days": HALF_LIFE,
        "table": [{"strain": s, "chance": round(100 * chance(s))} for s in (6, 8, 10, 12, 14, 16, 18) if s <= top + 2],
        "bands": bands,
        "test": {"days": len(brier_m), "model": round(mean(brier_m), 3) if brier_m else None,
                 "usual_chance": round(mean(brier_0), 3) if brier_0 else None},
    }


def evidence(days: dict) -> list[dict]:
    """What really happened: next-morning recovery after each strain range, all my history."""
    rows = next_rows(days)
    out = []
    for lo, hi in [(0, 8), (8, 11), (11, 14), (14, 17), (17, 22)]:
        sel = [r for r in rows if lo <= r["strain"] < hi]
        ys = [r["rec_tomorrow"] for r in sel]
        out.append({"strain": f"{lo}-{hi if hi < 22 else 21}", "days": len(sel),
                    "avg_next_recovery": round(mean(ys)) if ys else None,
                    "avg_change": round(mean(r["rec_tomorrow"] - r["rec_today"] for r in sel)) if sel else None,
                    "share_green_next": round(100 * sum(y >= 67 for y in ys) / len(ys)) if ys else None})
    return out


def hours_in_bed(bedtime: str | None, wake_time: str | None) -> float | None:
    try:
        b = datetime.strptime(bedtime, "%H:%M")
        w = datetime.strptime(wake_time, "%H:%M")
    except (TypeError, ValueError):
        return None
    h = (w - b).total_seconds() / 3600
    return h + 24 if h <= 0 else h


def fill_plan(plan: dict, m: dict | None, days: dict, targets: dict | None = None) -> dict:
    """Expected recovery on each plan day: measured when it exists, else predicted from the
    day before with its planned strain."""
    plan["recovery_model"] = public(m)
    for day in plan.get("plan", []):
        d = day["date"]
        actual = (days.get(d) or {}).get("recovery")
        if actual is not None:
            day["expected_recovery"], day["recovery_source"] = round(actual), "measured"
        else:
            before = _shift(d, -1)
            strain = (days.get(before) or {}).get("strain")
            p = predict_next(m, days, before, strain) if m and strain is not None else None
            day["expected_recovery"], day["recovery_source"] = (p["recovery"], "model") if p else (None, None)
        if targets and d in targets:
            day["target_recovery"] = targets[d]
    return plan
