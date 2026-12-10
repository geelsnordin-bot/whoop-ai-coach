"""My recovery model: predicts tomorrow's WHOOP recovery from my own history.

    recovery tomorrow = a + b * recovery today + c * strain today + d * sleep tonight (hours)

Fitted with ordinary least squares on every pair of consecutive days in my data (plain
Python, no AI). The coach picks the training (strain) and bedtimes; the app then uses this
model to work out the expected recovery for each plan day, so that number is not a guess.
"""
from __future__ import annotations

from datetime import date as _date, datetime, timedelta

FEATURES = ("recovery_today", "strain_today", "sleep_tonight")
MIN_PAIRS = 30
ASLEEP_SHARE = 0.9  # hours asleep / hours in bed, when the plan gives bed and wake times


def _next(d: str) -> str:
    return (_date.fromisoformat(d) + timedelta(days=1)).isoformat()


def pairs(days: dict) -> list[tuple[list[float], float]]:
    """([recovery today, strain today, sleep that night], recovery the next morning)."""
    out = []
    for d, row in days.items():
        nxt = days.get(_next(d))
        if not nxt:
            continue
        x = [row.get("recovery"), row.get("strain"), nxt.get("sleep_hours")]
        y = nxt.get("recovery")
        if None not in x and y is not None:
            out.append(([float(v) for v in x], float(y)))
    return out


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination for a small linear system."""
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


def _fit(data: list[tuple[list[float], float]], ridge: float = 1e-3) -> list[float]:
    rows = [[1.0] + x for x, _ in data]
    k = len(rows[0])
    xtx = [[sum(r[i] * r[j] for r in rows) + (ridge if i == j and i > 0 else 0) for j in range(k)] for i in range(k)]
    xty = [sum(r[i] * y for r, (_, y) in zip(rows, data)) for i in range(k)]
    return _solve(xtx, xty)


def _predict(coef: list[float], x: list[float]) -> float:
    return max(1.0, min(99.0, coef[0] + sum(c * v for c, v in zip(coef[1:], x))))


def fit(days: dict) -> dict | None:
    """The fitted model, or None when there are fewer than MIN_PAIRS usable day pairs.
    The typical error is measured honestly: fit on the oldest 80%, test on the newest 20%."""
    data = pairs(days)
    if len(data) < MIN_PAIRS:
        return None
    try:
        cut = int(len(data) * 0.8)
        test_coef = _fit(data[:cut])
        mae = sum(abs(_predict(test_coef, x) - y) for x, y in data[cut:]) / (len(data) - cut)
        coef = _fit(data)
    except ValueError:
        return None
    avg_sleep = sum(x[2] for x, _ in data) / len(data)  # all history, not just recent weeks
    return {
        "formula": "recovery tomorrow = a + b x recovery today + c x strain today + d x hours of sleep tonight",
        "a": round(coef[0], 2), "b": round(coef[1], 3), "c": round(coef[2], 2), "d": round(coef[3], 2),
        "pairs": len(data),
        "typical_error": round(mae, 1),
        "usual_sleep_hours": round(avg_sleep, 1),
        "first_day": min(days), "last_day": max(days),
        "in_words": (f"Each extra point of strain changes next-day recovery by {coef[2]:+.1f}%, each extra "
                     f"hour of sleep by {coef[3]:+.1f}%. Fitted on all {len(data)} day pairs in my history; typical error "
                     f"±{mae:.0f}% on the newest days."),
    }


def predict(m: dict, recovery_today: float, strain_today: float, sleep_tonight: float) -> int:
    return round(_predict([m["a"], m["b"], m["c"], m["d"]], [recovery_today, strain_today, sleep_tonight]))


def hours_in_bed(bedtime: str | None, wake_time: str | None) -> float | None:
    try:
        b = datetime.strptime(bedtime, "%H:%M")
        w = datetime.strptime(wake_time, "%H:%M")
    except (TypeError, ValueError):
        return None
    h = (w - b).total_seconds() / 3600
    return h + 24 if h <= 0 else h


def fill_plan(plan: dict, m: dict | None, days: dict) -> dict:
    """Put the model's expected recovery on each plan day, chaining day after day:
    the morning of each day follows from the day before (its recovery, its planned strain)
    and the planned night (bedtime the evening before, wake-up time that morning)."""
    plan["recovery_model"] = m
    prev = None  # (recovery, strain, bedtime) of the day before
    for day in plan.get("plan", []):
        actual = (days.get(day["date"]) or {}).get("recovery")
        if actual is not None:
            day["expected_recovery"], day["recovery_source"] = round(actual), "measured"
        elif m is None:
            day["expected_recovery"], day["recovery_source"] = None, None
        else:
            if prev is None:  # the plan starts after the selected day: use its real numbers
                before = days.get((_date.fromisoformat(day["date"]) - timedelta(days=1)).isoformat()) or {}
                prev = (before.get("recovery"), before.get("strain"), None)
            in_bed = hours_in_bed(prev[2], day.get("wake_time"))
            sleep = in_bed * ASLEEP_SHARE if in_bed else m["usual_sleep_hours"]
            if prev[0] is None or prev[1] is None:
                day["expected_recovery"], day["recovery_source"] = None, None
            else:
                day["expected_recovery"] = predict(m, prev[0], prev[1], sleep)
                day["recovery_source"] = "model"
        strain = day.get("target_strain")
        if strain is None:
            strain = (days.get(day["date"]) or {}).get("strain")
        prev = (day["expected_recovery"], strain, day.get("bedtime"))
    return plan
