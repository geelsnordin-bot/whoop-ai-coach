"""Realistic sample data so the app works without WHOOP credentials.

It simulates Nordin's weeks (rugby Tue + Thu, match Sat, gym, cardio, rest)
and bakes in the pattern from the proposal: heavy gym on the Monday after a
hard match tends to leave Tuesday's recovery in the red. It ends with the
proposal example: Sat 21 Nov match (strain 18.2), Sun 22 Nov recovery 38%.
"""
import datetime as dt
import random

from . import db

SPORT = {"rugby": "Rugby", "match": "Rugby", "gym": "Weightlifting", "cardio": "Running"}
NOTES_AFTER_MATCH = ["sore shoulder", "lots of contact, 20 tackles", "tight hamstring", "", "", "bruised ribs", ""]


FIXED = {"2026-11-22": None, "2026-11-23": "cardio"}  # proposal: rest Sunday, easy run Monday


def _plan_for(day: dt.date, rnd: random.Random) -> str | None:
    if day.isoformat() in FIXED:
        rnd.random()
        return FIXED[day.isoformat()]
    wd = day.weekday()
    if wd == 0:
        return rnd.choice(["gym_heavy", "gym", "cardio", "cardio", None])
    if wd in (1, 3):
        return "rugby"
    if wd == 2:
        return rnd.choice(["gym", "gym_heavy", "gym"])
    if wd == 4:
        return rnd.choice([None, None, "cardio"])
    if wd == 5:
        return "match"
    return rnd.choice([None, None, "cardio"])


def generate(end: dt.date | None = None, days: int = 120, seed: int = 15) -> tuple[list[dict], list[dict]]:
    rnd = random.Random(seed)
    end = end or dt.date.today()
    start = end - dt.timedelta(days=days - 1)
    day_rows, workouts = [], []
    prev_strain, prev_plan, prev2_plan, prev_rec = 10.0, None, None, 65.0
    days_since_match = 99  # counted at the start of each day

    for i in range(days):
        d = start + dt.timedelta(days=i)
        plan = _plan_for(d, rnd)
        days_since_match = 1 if prev_plan == "match" else days_since_match + 1
        is_today = d == end

        # Sleep (the night before this day). Saturday-night after a match is short.
        sleep = rnd.gauss(7.3, 0.55)
        if prev_plan == "match":
            sleep = rnd.uniform(5.4, 6.6)
        sleep = max(4.5, min(9.3, sleep))

        rec = 66 - 2.6 * (prev_strain - 11) + 6 * (sleep - 7.2) + rnd.gauss(0, 7)
        rec = 0.75 * rec + 0.25 * prev_rec  # fatigue carries over a bit
        if prev_plan == "gym_heavy" and days_since_match <= 3:
            rec -= 24  # the pattern the coach should discover
        if days_since_match <= 3 and prev_plan in (None, "cardio"):
            rec += 5
        rec = max(12, min(98, rec))
        hrv = max(18, 52 + 0.45 * (rec - 60) + rnd.gauss(0, 4))
        rhr = max(42, 56 - 0.12 * (rec - 60) + rnd.gauss(0, 1.5))
        resp = 14.8 - 0.012 * (rec - 60) + rnd.gauss(0, 0.25)
        spo2 = min(99.5, 96.4 + 0.01 * (rec - 60) + rnd.gauss(0, 0.4))
        skin = 33.6 - 0.006 * (rec - 60) + rnd.gauss(0, 0.15)

        if plan is None:
            strain = rnd.uniform(5.5, 8.5)
        elif plan == "cardio":
            strain = rnd.uniform(10.5, 13)
        elif plan == "gym":
            strain = rnd.uniform(10.5, 12.8)
        elif plan == "gym_heavy":
            strain = rnd.uniform(13, 15)
        elif plan == "rugby":
            strain = rnd.uniform(13, 15.5)
        else:  # match
            strain = rnd.uniform(15.8, 19.2)

        day_rows.append({
            "date": d.isoformat(), "recovery": round(rec), "hrv": round(hrv, 1), "rhr": round(rhr),
            "strain": round(strain, 1), "sleep_hours": round(sleep, 2),
            "sleep_performance": round(min(100, sleep / 8.2 * 100)), "source": "demo",
            "respiratory_rate": round(resp, 1), "spo2": round(spo2, 1), "skin_temp": round(skin, 2),
        })

        if plan and not is_today:  # today's session hasn't happened yet
            tag = "gym" if plan.startswith("gym") else plan
            hour = {"rugby": 19, "match": 15, "gym": 18, "cardio": 8}[tag]
            dur = {"rugby": 90, "match": 80, "gym": 70 if plan == "gym_heavy" else 55, "cardio": 35}[tag]
            st = dt.datetime.combine(d, dt.time(hour, 0))
            w_strain = max(4, strain - rnd.uniform(1.5, 3.5))
            note = ""
            if tag == "match":
                note = rnd.choice(NOTES_AFTER_MATCH)
            elif plan == "gym_heavy":
                note = rnd.choice(["heavy legs: squats 5x5", "deadlift PR attempt", "heavy lower body"])
            elif tag == "gym":
                note = rnd.choice(["upper body", "upper body + core", "full body, light"])
            dist = round(rnd.uniform(4, 8) * 1000) if tag == "cardio" else (6500 if tag == "match" else None)
            workouts.append({
                "id": f"demo-{d.isoformat()}", "date": d.isoformat(), "start": st.isoformat(),
                "end_time": (st + dt.timedelta(minutes=dur)).isoformat(), "sport_name": SPORT[tag],
                "strain": round(w_strain, 1), "avg_hr": round(118 + w_strain * 2.6),
                "max_hr": round(150 + w_strain * 2.1), "kilojoule": round(w_strain * 160),
                "distance_m": dist, "tag": tag, "note": note, "source": "demo",
            })

        prev2_plan, prev_plan, prev_strain, prev_rec = prev_plan, plan, strain, rec
        if is_today:
            day_rows[-1]["strain"] = 4.1  # today is still in progress

    _apply_proposal_example(day_rows, workouts, end)
    return day_rows, workouts


def _apply_proposal_example(day_rows, workouts, end):
    """Make the last weekend match the proposal slide (when it is in range)."""
    by_date = {r["date"]: r for r in day_rows}
    sat, sun = "2026-11-21", "2026-11-22"
    if sat in by_date and sun in by_date:
        by_date[sat]["strain"] = 18.2
        recent = [r["hrv"] for r in day_rows if r["date"] < sun][-14:]
        base = sum(recent) / len(recent)
        by_date[sun].update(recovery=38, sleep_hours=5.83, hrv=round(base - 18, 1), sleep_performance=71)
        for w in workouts:
            if w["date"] == sat:
                w.update(strain=17.4, note="sore shoulder, lots of contact")


def load(end: dt.date | None = None) -> None:
    """Replace all demo rows with freshly generated sample data."""
    day_rows, workouts = generate(end)
    with db.session() as c:
        c.execute("DELETE FROM days WHERE source = 'demo'")
        c.execute("DELETE FROM workouts WHERE source = 'demo'")
        c.executemany(
            "INSERT INTO days(date, recovery, hrv, rhr, strain, sleep_hours, sleep_performance, source, "
            "respiratory_rate, spo2, skin_temp) VALUES (:date, :recovery, :hrv, :rhr, :strain, :sleep_hours, "
            ":sleep_performance, :source, :respiratory_rate, :spo2, :skin_temp) ON CONFLICT(date) DO NOTHING",
            day_rows)
        c.executemany(
            "INSERT INTO workouts(id, date, start, end_time, sport_name, strain, avg_hr, max_hr, kilojoule, distance_m, tag, note, source) VALUES (:id, :date, :start, :end_time, :sport_name, :strain, :avg_hr, "
            ":max_hr, :kilojoule, :distance_m, :tag, :note, :source) ON CONFLICT(id) DO NOTHING", workouts)
