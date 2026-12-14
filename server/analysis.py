"""Deterministic analysis: baselines, day types, and "find my similar days".

Everything here is plain Python on my own data. Claude only gets the result,
so the numbers it quotes are always real numbers from the database.
"""
import datetime as dt
from statistics import mean

from . import db

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
TYPE_PRIORITY = ["match", "rugby", "gym", "cardio", "other"]
HEAVY_STRAIN = 13.0   # a gym day with day strain above this counts as heavy
HARD_DAY = 17.0       # "hard" match / day strain


def zone(recovery):
    if recovery is None:
        return None
    return "green" if recovery >= 67 else "yellow" if recovery >= 34 else "red"


def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def _r(x, n=1):
    return None if x is None else round(x, n)


ROUNDING = {"recovery": 0, "strain": 1, "hrv": 1, "rhr": 0, "sleep_hours": 2, "sleep_performance": 0,
            "respiratory_rate": 1, "spo2": 1, "skin_temp": 2}


def _rounded(row: dict) -> dict:
    """WHOOP sends e.g. strain 14.512912; show and send it as 14.5."""
    for k, n in ROUNDING.items():
        if row.get(k) is not None:
            row[k] = round(row[k], n) if n else int(round(row[k]))
    return row


class Data:
    """All days + workouts loaded once per request."""

    def __init__(self):
        self.days = {r["date"]: _rounded(r) for r in db.rows("SELECT * FROM days ORDER BY date")}
        self.workouts: dict[str, list[dict]] = {}
        for w in db.rows("SELECT * FROM workouts ORDER BY start"):
            self.workouts.setdefault(w["date"], []).append(w)
        self.notes = {r["date"]: r["note"] for r in db.rows("SELECT * FROM day_notes") if r["note"]}
        self.schedule = db.get_schedule()
        self.targets = {r["date"]: r["recovery"] for r in db.rows("SELECT * FROM targets")
                        if r["recovery"] is not None}

    def target_result(self, date: str) -> dict | None:
        """My recovery target for a day and, once the day has data, whether I reached it."""
        if date not in self.targets:
            return None
        rec = (self.days.get(date) or {}).get("recovery")
        return {"target": self.targets[date], "actual": rec,
                "met": None if rec is None else rec >= self.targets[date]}

    def latest_date(self) -> str | None:
        return max(self.days) if self.days else None

    def day_type(self, date: str) -> str:
        """What I actually did that day (from tagged workouts), or 'rest'."""
        tags = {w["tag"] or "other" for w in self.workouts.get(date, [])}
        if {"gym", "cardio"} <= tags and not tags & {"match", "rugby"}:
            return "gym+cardio"
        for t in TYPE_PRIORITY:
            if t in tags:
                if t == "gym":
                    strain = (self.days.get(date) or {}).get("strain")
                    return "gym (heavy)" if strain is not None and strain >= HEAVY_STRAIN else "gym"
                return t
        return "rest"

    def baseline(self, date: str, n: int = 14) -> dict:
        prev = [r for d, r in self.days.items() if d < date][-n:]

        def avg(key):
            vals = [r[key] for r in prev if r[key] is not None]
            return _r(mean(vals)) if vals else None

        return {"days_used": len(prev), "recovery": avg("recovery"), "hrv": avg("hrv"),
                "rhr": avg("rhr"), "sleep_hours": avg("sleep_hours"), "strain": avg("strain")}

    def shift(self, date: str, n: int) -> str:
        return (_d(date) + dt.timedelta(days=n)).isoformat()

    def day_summary(self, date: str) -> dict:
        r = self.days.get(date) or {}
        base = self.baseline(date)
        hrv_delta = None
        if r.get("hrv") is not None and base["hrv"] is not None:
            hrv_delta = _r(r["hrv"] - base["hrv"])
        yesterday = self.shift(date, -1)
        return {
            "date": date,
            "weekday": WEEKDAYS[_d(date).weekday()],
            "recovery": r.get("recovery"),
            "zone": zone(r.get("recovery")),
            "hrv": r.get("hrv"),
            "hrv_vs_baseline": hrv_delta,
            "rhr": r.get("rhr"),
            "sleep_hours": r.get("sleep_hours"),
            "sleep_performance": r.get("sleep_performance"),
            "strain": r.get("strain"),
            "type": self.day_type(date),
            "workouts": [
                {k: w[k] for k in ("sport_name", "tag", "strain", "avg_hr", "max_hr", "distance_m", "note", "start")}
                for w in self.workouts.get(date, [])
            ],
            "note": self.notes.get(date),
            "yesterday": {
                "date": yesterday,
                "type": self.day_type(yesterday),
                "strain": (self.days.get(yesterday) or {}).get("strain"),
            },
            "baseline_14d": base,
            "source": r.get("source"),
        }

    # ---- similar days -------------------------------------------------
    def _features(self, date: str):
        r = self.days.get(date)
        y = self.days.get(self.shift(date, -1))
        if not r or r.get("recovery") is None or not y or y.get("strain") is None:
            return None
        base = self.baseline(date)
        hrv_delta = (r["hrv"] - base["hrv"]) if r.get("hrv") is not None and base["hrv"] else 0.0
        return {
            "recovery": r["recovery"],
            "hrv_delta": hrv_delta,
            "prev_strain": y["strain"],
            "sleep": r.get("sleep_hours") or 7.0,
            "after_match": self.day_type(self.shift(date, -1)) == "match",
        }

    def similar_days(self, date: str, k: int = 6) -> list[dict]:
        target = self._features(date)
        if not target:
            return []
        scored = []
        for d in self.days:
            # Only past days where we already know what happened the 2 days after.
            if d >= self.shift(date, -2):
                continue
            f = self._features(d)
            if not f or self.days.get(self.shift(d, 2)) is None:
                continue
            dist = (abs(f["recovery"] - target["recovery"]) / 15
                    + abs(f["hrv_delta"] - target["hrv_delta"]) / 10
                    + abs(f["prev_strain"] - target["prev_strain"]) / 3
                    + abs(f["sleep"] - target["sleep"]) / 1.0
                    + (1.5 if f["after_match"] != target["after_match"] else 0))
            scored.append((dist, d))
        scored.sort()
        out = []
        for dist, d in scored[:k]:
            nxt, nxt2 = self.shift(d, 1), self.shift(d, 2)
            out.append({
                "date": d,
                "weekday": WEEKDAYS[_d(d).weekday()],
                "similarity": round(max(0.0, 1 - dist / 6), 2),
                "recovery": self.days[d]["recovery"],
                "yesterday_type": self.day_type(self.shift(d, -1)),
                "yesterday_strain": self.days[self.shift(d, -1)]["strain"],
                "sleep_hours": self.days[d]["sleep_hours"],
                "what_i_did": self.day_type(d),
                "strain_that_day": self.days[d]["strain"],
                "next_day_recovery": (self.days.get(nxt) or {}).get("recovery"),
                "next_day_type": self.day_type(nxt),
                "recovery_2_days_later": (self.days.get(nxt2) or {}).get("recovery"),
                "notes": [w["note"] for w in self.workouts.get(d, []) if w.get("note")],
            })
        return out

    def strain_summary(self) -> dict:
        """How many of all my days reached a day strain of 15, 16 and 17+ (whole history)."""
        strains = [r["strain"] for r in self.days.values() if r.get("strain") is not None]
        return {
            "first_date": min(self.days) if self.days else None,
            "last_date": max(self.days) if self.days else None,
            "days_with_strain": len(strains),
            "at_least": {str(t): sum(1 for s in strains if s >= t) for t in (15, 16, 17)},
            "max_strain": max(strains) if strains else None,
        }

    def after_hard_days(self, limit: int = 12) -> dict:
        """After my hard days (strain >= 17, usually matches): what did I do
        1 and 2 days later, and what was my recovery the morning after that choice?"""
        hard = [d for d, r in self.days.items() if (r.get("strain") or 0) >= HARD_DAY][-limit:]
        out = {}
        for offset, label in [(1, "1_day_after"), (2, "2_days_after")]:
            groups: dict[str, list] = {}
            for d in hard:
                choice_day, check_day = self.shift(d, offset), self.shift(d, offset + 1)
                rec = (self.days.get(check_day) or {}).get("recovery")
                if rec is not None and choice_day in self.days:
                    groups.setdefault(self.day_type(choice_day), []).append((check_day, rec))
            out[label] = {
                choice: {
                    "times": len(v),
                    "avg_recovery_next_morning": _r(mean(r for _, r in v), 0),
                    "red_mornings": sum(1 for _, r in v if r < 34),
                    "mornings": [{"date": d, "recovery": r} for d, r in v][-5:],
                }
                for choice, v in sorted(groups.items())
            }
        out["hard_days_counted"] = len(hard)
        return out

    def upcoming(self, date: str, n: int = 7, first: int = 1) -> list[dict]:
        out = []
        for i in range(first, first + n):
            d = _d(date) + dt.timedelta(days=i)
            out.append({"date": d.isoformat(), "weekday": WEEKDAYS[d.weekday()],
                        "fixed": self.schedule.get(d.weekday(), "free"),
                        "target_recovery": self.targets.get(d.isoformat())})
        return out

    def recent_table(self, date: str, n: int = 14) -> list[dict]:
        out = []
        for i in range(n, 0, -1):
            d = self.shift(date, -i)
            r = self.days.get(d)
            out.append({"date": d, "weekday": WEEKDAYS[_d(d).weekday()],
                        "recovery": r and r["recovery"], "hrv": r and r["hrv"],
                        "strain": r and r["strain"], "sleep_hours": r and r["sleep_hours"],
                        "type": self.day_type(d),
                        "target_recovery": self.targets.get(d),
                        "muscles_trained": sorted({m for w in self.workouts.get(d, [])
                                                   for m in (w.get("muscles") or "").split(",") if m}),
                        "notes": [w["note"] for w in self.workouts.get(d, []) if w.get("note")]
                        + ([self.notes[d]] if d in self.notes else [])})
        return out

    def data_gaps(self, date: str) -> list[str]:
        gaps = []
        r = self.days.get(date)
        if not r:
            gaps.append(f"No WHOOP data for {date}.")
        else:
            for key, label in [("recovery", "recovery"), ("hrv", "HRV"), ("sleep_hours", "sleep")]:
                if r.get(key) is None:
                    gaps.append(f"No {label} score for {date} (WHOOP may still be scoring it).")
        missing = [x["date"] for x in self.recent_table(date) if x["recovery"] is None]
        if missing:
            gaps.append(f"{len(missing)} of the last 14 days have no recovery data: {', '.join(missing[:5])}"
                        + ("..." if len(missing) > 5 else ""))
        untagged = [w for d in list(self.workouts)[-30:] for w in self.workouts[d]
                    if not w.get("tag") or w["tag"] == "other"]
        if untagged:
            gaps.append(f"{len(untagged)} recent workout(s) are not tagged as rugby, gym or cardio.")
        if len(self.days) < 21:
            gaps.append(f"Only {len(self.days)} days of history, so comparisons with similar days are weak.")
        return gaps

    def target_history(self, date: str, n: int = 28) -> dict:
        """How often I reached my recovery targets in the last n days (shows if the coach's plans work)."""
        res = [self.target_result(self.shift(date, -i)) for i in range(n)]
        res = [r for r in res if r and r["met"] is not None]
        return {"targets_checked": len(res), "met": sum(1 for r in res if r["met"]),
                "missed": [r for r in res if not r["met"]][:5]}

    def coach_context(self, date: str, start_today: bool = False) -> dict:
        """start_today: the selected day is today, so the plan starts today (I check
        my recovery in the morning and want to know what to do today)."""
        first = 0 if start_today else 1
        upcoming = self.upcoming(date, first=first)
        return {
            "plan_starts": upcoming[0]["date"],
            "my_recovery_targets": {u["date"]: u["target_recovery"] for u in upcoming
                                    if u["target_recovery"] is not None},
            "my_recent_target_results": self.target_history(date),
            "selected_day": self.day_summary(date),
            "last_14_days": self.recent_table(date),
            "similar_past_days": self.similar_days(date),
            "after_my_hard_days": self.after_hard_days(),
            "season": db.get_season(),
            "my_schedule_next_7_days": upcoming,
            "data_gaps": self.data_gaps(date),
            "recovery_zones": "green >= 67%, yellow 34-66%, red < 34%",
        }
