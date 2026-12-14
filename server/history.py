"""My training history next to the recovery that followed, and a before/after
comparison of the time before and since I started using the coach's plans.

WHOOP only tells me the sport (e.g. "Weightlifting"), not which muscles I trained.
So muscle groups are my own tags per session; when I have not tagged a session,
they are guessed from its note or from the coach's plan for that day, and marked
as a guess."""
import datetime as dt
import json
import re
import statistics

from . import analysis, db

MUSCLES = ["chest", "shoulders", "back", "arms", "legs", "core", "full body"]

# Words in a note or exercise name -> muscle group (English + a few Dutch words).
_KEYWORDS = {
    "chest": r"chest|bench|push-?ups?|dips?|fl(y|ies)|pecs?|borst",
    "shoulders": r"shoulders?|ohp|overhead press|military press|lateral raises?|face ?pulls?|delts?|schouders?",
    "back": r"(?<!back )back(?! squat)|rows?|rowing|pull-?ups?|chin-?ups?|lat ?pull ?downs?|lats?|deadlifts?|rug",
    "arms": r"arms?|biceps?|triceps?|curls?|skull ?crushers?|armen",
    "legs": r"legs?|squats?|lunges?|rdl|romanian deadlifts?|leg press|calf|calves|hamstrings?|quads?|glutes?|hip thrusts?|been|benen|lower body",
    "core": r"core|abs|plank|crunch(es)?|sit-?ups?|buik",
    "full body": r"full ?body|total body",
}
_UPPER = r"upper ?body|bovenlichaam|push day|pull day"


def guess_muscles(text: str | None) -> list[str]:
    t = (text or "").lower()
    if not t:
        return []
    # "back" inside "running back" etc. is not a gym word for cardio; caller only guesses gym sessions.
    found = [m for m, pat in _KEYWORDS.items() if re.search(rf"\b({pat})\b", t)]
    if not found and re.search(rf"\b({_UPPER})\b", t):
        found = ["chest", "shoulders", "back"]
    if "full body" in found:
        return ["full body"]
    return found


def parse_muscles(value: str | None) -> list[str]:
    return [m for m in (value or "").split(",") if m in MUSCLES]


def plans_by_day() -> dict[str, dict]:
    """The last plan made for each training day (the day in the plan, not the day it was made)."""
    out = {}
    for row in db.rows("SELECT id, date, plan_json FROM plans ORDER BY id"):
        try:
            p = json.loads(row["plan_json"])
        except ValueError:
            continue
        days = p.get("plan") or []
        day = days[0] if days else {}
        d = day.get("date") or row["date"]
        ex = " ".join(e.get("name", "") for e in day.get("exercises") or [] if isinstance(e, dict))
        out[d] = {"id": row["id"], "title": day.get("title"), "type": day.get("type"),
                  "target_strain": day.get("target_strain"),
                  "expected_recovery": (p.get("tomorrow") or {}).get("expected_recovery"),
                  "target_recovery": (p.get("tomorrow") or {}).get("target"),
                  "text": f"{day.get('title') or ''} {ex}"}
    return out


def first_plan_day(plans: dict | None = None) -> str | None:
    plans = plans_by_day() if plans is None else plans
    return min(plans) if plans else None


def coach_start(plans: dict | None = None) -> tuple[str | None, str]:
    """The day I started training with the app: my own setting, else the day of my first plan."""
    own = db.get_setting("coach_start")
    if own:
        return own, "set by you"
    first = first_plan_day(plans)
    return first, "first plan" if first else "none"


def _minutes(w):
    try:
        return round((dt.datetime.fromisoformat(w["end_time"]) - dt.datetime.fromisoformat(w["start"])).total_seconds() / 60)
    except (TypeError, ValueError, KeyError):
        return None


FOLLOW_MARGIN = 2.0  # strain points around the plan's target that still count as "followed"


def day_rows(end: str, n: int) -> list[dict]:
    data = analysis.Data()
    plans = plans_by_day()
    start, _ = coach_start(plans)
    out = []
    end_d = dt.date.fromisoformat(end)
    for i in range(n):
        d = (end_d - dt.timedelta(days=i)).isoformat()
        nxt = (end_d - dt.timedelta(days=i - 1)).isoformat()
        day = data.days.get(d) or {}
        plan = plans.get(d)
        sessions, muscles = [], []
        for w in data.workouts.get(d, []):
            own = parse_muscles(w.get("muscles"))
            guessed = False
            if not own and (w.get("tag") or "other") in ("gym", "other"):
                own = guess_muscles(w.get("note")) or (guess_muscles(plan["text"]) if plan else [])
                guessed = bool(own)
            for m in own:
                if m not in muscles:
                    muscles.append(m)
            sessions.append({"id": w["id"], "sport_name": w.get("sport_name"), "tag": w.get("tag"),
                             "strain": w.get("strain"), "minutes": _minutes(w), "time": (w.get("start") or "")[11:16],
                             "note": w.get("note") or "", "source": w.get("source"),
                             "muscles": own, "muscles_guessed": guessed})
        strain = day.get("strain")
        followed = None
        if plan and plan.get("target_strain") is not None and strain is not None and d < end:
            followed = abs(strain - plan["target_strain"]) <= FOLLOW_MARGIN
        next_rec = (data.days.get(nxt) or {}).get("recovery") if nxt <= end else None
        out.append({
            "date": d, "weekday": analysis.WEEKDAYS[dt.date.fromisoformat(d).weekday()],
            "type": data.day_type(d), "muscles": muscles, "sessions": sessions,
            "strain": strain, "recovery": day.get("recovery"), "sleep_hours": day.get("sleep_hours"),
            "next_recovery": next_rec,
            "with_app": bool(start and d >= start),
            "plan": {k: plan[k] for k in ("title", "type", "target_strain", "expected_recovery", "target_recovery")}
            if plan else None,
            "followed_plan": followed,
        })
    return out


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.mean(xs), 1) if xs else None


def _period(data: "analysis.Data", start: str, end: str) -> dict:
    rows = [r for d, r in data.days.items() if start <= d <= end]
    rec = [r["recovery"] for r in rows if r.get("recovery") is not None]
    return {"from": start, "to": end, "days": len(rec),
            "recovery": _avg(rec), "hrv": _avg([r.get("hrv") for r in rows]),
            "rhr": _avg([r.get("rhr") for r in rows]), "strain": _avg([r.get("strain") for r in rows]),
            "sleep_hours": _avg([r.get("sleep_hours") for r in rows]),
            "green_pct": round(100 * sum(x >= 67 for x in rec) / len(rec)) if rec else None,
            "red_pct": round(100 * sum(x < 34 for x in rec) / len(rec)) if rec else None}


def effect(end: str) -> dict:
    """Before vs since I started with the app, plus how the plans themselves did."""
    data = analysis.Data()
    plans = plans_by_day()
    start, start_source = coach_start(plans)
    out = {"start": start, "start_source": start_source, "before": None, "after": None,
           "plans": None, "caveat": None}
    if not start:
        out["caveat"] = "No plan made yet, so there is no 'since the app' period to compare."
        return out
    s = dt.date.fromisoformat(start)
    e = dt.date.fromisoformat(end)
    after_days = max((e - s).days + 1, 1)
    window = min(max(after_days, 14), 60)  # compare with the same stretch before, at least 2 weeks
    out["before"] = _period(data, (s - dt.timedelta(days=window)).isoformat(), (s - dt.timedelta(days=1)).isoformat())
    out["after"] = _period(data, start, end)
    b, a = out["before"], out["after"]
    out["change"] = {k: round(a[k] - b[k], 1) for k in ("recovery", "hrv", "rhr", "strain", "sleep_hours",
                                                        "green_pct", "red_pct")
                     if a.get(k) is not None and b.get(k) is not None}

    # The plans: did I follow them, and did the predicted recovery come true?
    rows = [r for r in day_rows(end, after_days) if r["plan"]]
    errors = [abs(r["plan"]["expected_recovery"] - r["next_recovery"]) for r in rows
              if r["plan"].get("expected_recovery") is not None and r["next_recovery"] is not None]
    targets = [r for r in rows if r["plan"].get("target_recovery") is not None and r["next_recovery"] is not None]
    followed = [r["next_recovery"] for r in rows if r["followed_plan"] is True and r["next_recovery"] is not None]
    not_followed = [r["next_recovery"] for r in rows if r["followed_plan"] is False and r["next_recovery"] is not None]
    out["plans"] = {
        "days_with_plan": len(rows),
        "predicted_vs_actual_error": _avg(errors), "predictions_checked": len(errors),
        "targets_checked": len(targets),
        "targets_met": sum(r["next_recovery"] >= r["plan"]["target_recovery"] for r in targets),
        "followed": len(followed), "next_recovery_when_followed": _avg(followed),
        "not_followed": len(not_followed), "next_recovery_when_not_followed": _avg(not_followed),
        "follow_margin": FOLLOW_MARGIN,
    }
    small = a["days"] < 7 or b["days"] < 7
    out["caveat"] = ("Only a few days since you started, so treat this as a first signal, not proof."
                     if small else
                     "Before/after shows a change, not its cause: sleep, travel, illness and training load also move recovery.")
    return out
