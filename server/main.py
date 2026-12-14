"""My WHOOP AI Coach: FastAPI backend + static dashboard."""
import base64
import datetime as dt
import secrets
import json
import re
import os
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

APP_DIR = Path(__file__).resolve().parent.parent


def _load_env(path: Path) -> None:
    """Tiny .env loader (no extra dependency). Real env vars win."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env(APP_DIR / ".env")

from . import analysis, coach, db, demo_data, history, model, nutrition, shopping, whoop  # noqa: E402

from contextlib import asynccontextmanager  # noqa: E402


@asynccontextmanager
async def lifespan(_app):
    db.init_db()
    if not db.rows("SELECT date FROM days LIMIT 1"):
        demo_data.load(dt.date.fromisoformat(today()))
    yield


app = FastAPI(title="My WHOOP AI Coach", lifespan=lifespan)


@app.middleware("http")
async def password_gate(request: Request, call_next):
    """Online the app is protected with one password (APP_PASSWORD).
    The browser asks for it once; any username works."""
    password = os.environ.get("APP_PASSWORD")
    if password and request.url.path != "/healthz":
        ok = False
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("basic "):
            try:
                _user, _, given = base64.b64decode(auth[6:]).decode().partition(":")
                ok = secrets.compare_digest(given.encode(), password.encode())
            except Exception:
                ok = False
        if not ok:
            return Response("Password required", status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="WHOOP AI Coach"'})
    return await call_next(request)


@app.get("/healthz")
def healthz():
    return {"ok": True}
VALID_TAGS = {"rugby", "match", "gym", "cardio", "other"}
VALID_SCHEDULE = {"rugby", "match", "gym", "cardio", "gym+cardio", "free", "rest"}
SEASONS = {"rugby", "offseason"}
TIMEZONES = ["Asia/Seoul", "Europe/Amsterdam", "Europe/London", "UTC"]


def timezone() -> str:
    """Where I am now: the setting in the app wins over APP_TIMEZONE."""
    try:
        saved = db.get_setting("timezone")
    except Exception:
        saved = None
    return saved or os.environ.get("APP_TIMEZONE", "Europe/Amsterdam")


def now_local() -> str:
    """Current time where I am (the app's time zone), e.g. '2026-12-08T15:04:05'."""
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo(timezone())).replace(tzinfo=None).isoformat(timespec="seconds")
    except Exception:
        return dt.datetime.now().isoformat(timespec="seconds")


def today() -> str:
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo(timezone())).date().isoformat()
    except Exception:
        return dt.date.today().isoformat()


# ---- status & settings -------------------------------------------------------

@app.get("/api/status")
def status():
    data = analysis.Data()
    sources = {r["source"] for r in db.rows("SELECT DISTINCT source FROM days")}
    return {
        "mode": "whoop" if "whoop" in sources else "demo",
        "asset_version": ASSET_VERSION,
        "today": today(),
        "latest_date": data.latest_date(),
        "days_count": len(data.days),
        "whoop_configured": whoop.configured(),
        "whoop_connected": whoop.connected(),
        "anthropic_configured": bool(os.environ.get("ANTHROPIC_API_KEY")),
        "model": coach.MODEL,
        "last_sync": db.get_setting("last_sync"),
        "language": db.get_setting("language", "English"),
        "season": db.get_season(),
        "timezone": timezone(),
        "timezones": TIMEZONES,
        "food_regions": FOOD_REGIONS,
        "macro_targets": nutrition.table(routine()["weight_kg"]),
        "routine": routine(),
        "sync_due": sync_due(),
    }


def sync_due(hours: float = 2) -> bool:
    """Connected to WHOOP and the last sync is more than `hours` old."""
    if not whoop.connected():
        return False
    last = db.get_setting("last_sync")
    if not last:
        return True
    try:
        age = dt.datetime.fromisoformat(now_local()) - dt.datetime.fromisoformat(last)
    except ValueError:
        return True
    return age.total_seconds() > hours * 3600


DEFAULT_ROUTINE = {"wake_time": "07:00", "training_time": "18:00", "weight_kg": None,
                   "food_region": None, "food_notes": ""}
FOOD_REGIONS = ["Korea", "Netherlands", "Anywhere"]


def routine() -> dict:
    """My usual day, so the coach can set bed and meal times, and where I eat.
    Food region follows the time zone until I pick one (Asia/Seoul -> Korea)."""
    r = {**DEFAULT_ROUTINE, **(db.get_setting("routine") or {})}
    if not r["food_region"]:
        tz = timezone()
        r["food_region"] = "Korea" if tz == "Asia/Seoul" else "Netherlands" if tz == "Europe/Amsterdam" else "Anywhere"
    return r


class Settings(BaseModel):
    language: Optional[str] = None
    season: Optional[str] = None
    timezone: Optional[str] = None
    wake_time: Optional[str] = None
    training_time: Optional[str] = None
    weight_kg: Optional[float] = None
    food_region: Optional[str] = None
    food_notes: Optional[str] = None


def _check_time(t: str) -> str:
    try:
        return dt.time.fromisoformat(t).strftime("%H:%M")
    except ValueError:
        raise HTTPException(400, "time must be HH:MM")


@app.put("/api/settings")
def put_settings(s: Settings):
    if s.language is not None:
        if s.language not in ("English", "Dutch"):
            raise HTTPException(400, "language must be English or Dutch")
        db.set_setting("language", s.language)
    if s.season is not None:
        if s.season not in SEASONS:
            raise HTTPException(400, f"season must be one of {sorted(SEASONS)}")
        db.set_season(s.season)
    if s.timezone is not None:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(s.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(400, "unknown timezone")
        db.set_setting("timezone", s.timezone)
    r = {**DEFAULT_ROUTINE, **(db.get_setting("routine") or {})}
    if s.food_region is not None:
        if s.food_region not in FOOD_REGIONS:
            raise HTTPException(400, f"food region must be one of {FOOD_REGIONS}")
        r["food_region"] = s.food_region
    if s.food_notes is not None:
        r["food_notes"] = s.food_notes.strip()[:300]
    if s.wake_time is not None:
        r["wake_time"] = _check_time(s.wake_time)
    if s.training_time is not None:
        r["training_time"] = _check_time(s.training_time)
    if s.weight_kg is not None:
        if not 30 <= s.weight_kg <= 200:
            raise HTTPException(400, "weight must be between 30 and 200 kg")
        r["weight_kg"] = round(s.weight_kg, 1)
    if r != (db.get_setting("routine") or {}):
        db.set_setting("routine", r)
    return {"ok": True}


# ---- data --------------------------------------------------------------------

@app.get("/api/days")
def days(n: int = 30, end: Optional[str] = None):
    end = end or analysis.Data().latest_date() or today()
    start = (dt.date.fromisoformat(end) - dt.timedelta(days=n - 1)).isoformat()
    data = analysis.Data()
    out = []
    for r in db.rows("SELECT * FROM days WHERE date BETWEEN ? AND ? ORDER BY date", (start, end)):
        r = analysis._rounded(r)
        r["type"] = data.day_type(r["date"])
        r["zone"] = analysis.zone(r["recovery"])
        out.append(r)
    return out


@app.get("/api/day/{date}")
def day(date: str):
    _check_date(date)
    data = analysis.Data()
    plan = db.rows("SELECT * FROM plans WHERE date = ? ORDER BY id DESC LIMIT 1", (date,))
    return {
        "day": data.day_summary(date),
        "week": [{"date": data.shift(date, i), "weekday": analysis.WEEKDAYS[(dt.date.fromisoformat(date)
                  + dt.timedelta(days=i)).weekday()], "type": data.day_type(data.shift(date, i)),
                  "recovery": (data.days.get(data.shift(date, i)) or {}).get("recovery"),
                  "target": data.target_result(data.shift(date, i))}
                 for i in range(-6, 1)],
        "upcoming": data.upcoming(date),
        "similar_days": data.similar_days(date),
        "after_hard_days": data.after_hard_days(),
        "data_gaps": data.data_gaps(date),
        "plan": _plan_out(plan[0]) if plan else None,
    }


@app.get("/api/strain-summary")
def strain_summary():
    return analysis.Data().strain_summary()


@app.get("/api/workouts")
def workouts(limit: int = 60, date: Optional[str] = None):
    if date:
        _check_date(date)
        return db.rows("SELECT * FROM workouts WHERE date = ? ORDER BY start", (date,))
    return db.rows("SELECT * FROM workouts ORDER BY start DESC LIMIT ?", (limit,))


class ManualWorkout(BaseModel):
    """A session I add myself, e.g. afterwards for a day I forgot to log (or without my WHOOP on)."""
    date: str
    tag: str
    time: Optional[str] = None          # HH:MM it started
    minutes: Optional[int] = None
    strain: Optional[float] = None      # my own guess, 0-21 (optional)
    note: Optional[str] = None
    muscles: Optional[list[str]] = None  # e.g. ["chest", "shoulders"]


@app.post("/api/workouts")
def add_workout(w: ManualWorkout):
    _check_date(w.date)
    if w.date > today():
        raise HTTPException(400, "you can only log days up to today")
    if w.tag not in VALID_TAGS:
        raise HTTPException(400, f"tag must be one of {sorted(VALID_TAGS)}")
    if w.minutes is not None and not 1 <= w.minutes <= 600:
        raise HTTPException(400, "minutes must be 1-600")
    if w.strain is not None and not 0 <= w.strain <= 21:
        raise HTTPException(400, "strain must be 0-21")
    start = dt.datetime.fromisoformat(f"{w.date}T{_check_time(w.time) if w.time else '12:00'}")
    end = start + dt.timedelta(minutes=w.minutes) if w.minutes else None
    names = {"rugby": "Rugby", "match": "Match", "gym": "Weightlifting", "cardio": "Running", "other": "Activity"}
    row = {"id": "manual-" + secrets.token_hex(6), "date": w.date, "start": start.isoformat(),
           "end_time": end.isoformat() if end else None, "sport_name": names[w.tag],
           "strain": round(w.strain, 1) if w.strain is not None else None, "tag": w.tag,
           "note": (w.note or "").strip()[:500] or None, "muscles": _muscles(w.muscles)}
    with db.session() as c:
        c.execute("INSERT INTO workouts(id, date, start, end_time, sport_name, strain, tag, note, muscles, source) "
                  "VALUES (:id, :date, :start, :end_time, :sport_name, :strain, :tag, :note, :muscles, 'manual')", row)
    return db.rows("SELECT * FROM workouts WHERE id = ?", (row["id"],))[0]


@app.delete("/api/workouts/{wid}")
def delete_workout(wid: str):
    """Only sessions I added myself; WHOOP sessions come back on the next sync anyway."""
    rows = db.rows("SELECT source FROM workouts WHERE id = ?", (wid,))
    if not rows:
        raise HTTPException(404, "workout not found")
    if rows[0]["source"] != "manual":
        raise HTTPException(400, "only sessions you added yourself can be deleted")
    with db.session() as c:
        c.execute("DELETE FROM workouts WHERE id = ?", (wid,))
    return {"ok": True}


@app.get("/api/log-status")
def log_status(n: int = 14):
    """The last n days up to today: what I logged (food, training) and what is missing,
    so I can fill in past days quickly."""
    n = max(1, min(n, 60))
    end = dt.date.fromisoformat(today())
    start = (end - dt.timedelta(days=n - 1)).isoformat()
    data = analysis.Data()
    food = {r["date"]: r for r in db.rows(
        "SELECT date, COUNT(*) AS n, SUM(protein) AS p, SUM(carbs) AS c, SUM(fat) AS f FROM food_log "
        "WHERE date >= ? GROUP BY date", (start,))}
    out = []
    for i in range(n):
        d = (end - dt.timedelta(days=i)).isoformat()
        f = food.get(d)
        ws = data.workouts.get(d, [])
        out.append({
            "date": d,
            "weekday": analysis.WEEKDAYS[dt.date.fromisoformat(d).weekday()],
            "food_entries": f["n"] if f else 0,
            "kcal": nutrition.kcal(f["p"] or 0, f["c"] or 0, f["f"] or 0) if f else 0,
            "protein": round(f["p"] or 0) if f else 0,
            "sessions": len(ws),
            "untagged": sum(1 for w in ws if not w.get("tag")),
            "type": data.day_type(d),
            "strain": (data.days.get(d) or {}).get("strain"),
            "has_note": d in data.notes,
        })
    return out


def _muscles(ms: Optional[list[str]]) -> Optional[str]:
    if ms is None:
        return None
    bad = [m for m in ms if m not in history.MUSCLES]
    if bad:
        raise HTTPException(400, f"muscle groups must be among {history.MUSCLES}")
    return ",".join(m for m in history.MUSCLES if m in ms)


class WorkoutPatch(BaseModel):
    tag: Optional[str] = None
    note: Optional[str] = None
    muscles: Optional[list[str]] = None


@app.patch("/api/workouts/{wid}")
def patch_workout(wid: str, p: WorkoutPatch):
    if p.tag is not None and p.tag not in VALID_TAGS:
        raise HTTPException(400, f"tag must be one of {sorted(VALID_TAGS)}")
    with db.session() as c:
        if not c.execute("SELECT 1 FROM workouts WHERE id = ?", (wid,)).fetchone():
            raise HTTPException(404, "workout not found")
        if p.tag is not None:
            c.execute("UPDATE workouts SET tag = ? WHERE id = ?", (p.tag, wid))
        if p.note is not None:
            c.execute("UPDATE workouts SET note = ? WHERE id = ?", (p.note.strip()[:500], wid))
        if p.muscles is not None:
            c.execute("UPDATE workouts SET muscles = ? WHERE id = ?", (_muscles(p.muscles), wid))
    return db.rows("SELECT * FROM workouts WHERE id = ?", (wid,))[0]


# ---- history: what I trained and the recovery that followed --------------------

@app.get("/api/history")
def training_history(n: int = 30, end: Optional[str] = None):
    """Per day, newest first: what I trained (sport, muscle groups, strain, time), the plan
    for that day if there was one, and my recovery the next morning."""
    n = max(1, min(n, 400))
    if end:
        _check_date(end)
    return {"muscles": history.MUSCLES, "days": history.day_rows(min(end or today(), today()), n)}


@app.get("/api/history/effect")
def history_effect():
    """Before vs since I started using the app's plans, and predicted vs actual recovery."""
    return history.effect(today())


class CoachStart(BaseModel):
    date: Optional[str] = None   # empty = use the day of my first plan


@app.put("/api/history/start")
def set_coach_start(b: CoachStart):
    if b.date:
        _check_date(b.date)
        db.set_setting("coach_start", b.date)
    else:
        db.delete_setting("coach_start")
    return history_effect()


class Note(BaseModel):
    note: str


@app.put("/api/notes/{date}")
def put_note(date: str, n: Note):
    _check_date(date)
    with db.session() as c:
        c.execute("INSERT INTO day_notes VALUES (?, ?) ON CONFLICT(date) DO UPDATE SET note = excluded.note",
                  (date, n.note.strip()[:500]))
    return {"ok": True}


@app.get("/api/schedule")
def get_schedule():
    s = db.get_schedule()
    return [{"weekday": i, "name": analysis.WEEKDAYS[i], "activity": s.get(i, "free")} for i in range(7)]


class ScheduleItem(BaseModel):
    weekday: int
    activity: str


@app.put("/api/schedule")
def put_schedule(items: list[ScheduleItem]):
    for it in items:
        if not 0 <= it.weekday <= 6 or it.activity not in VALID_SCHEDULE:
            raise HTTPException(400, "invalid schedule item")
    with db.session() as c:
        c.executemany("INSERT INTO schedule VALUES (?, ?) ON CONFLICT(weekday) DO UPDATE SET activity = excluded.activity", [(i.weekday, i.activity) for i in items])
    return get_schedule()


# ---- coach ---------------------------------------------------------------------

class Target(BaseModel):
    recovery: Optional[int] = None


@app.put("/api/targets/{date}")
def put_target(date: str, t: Target):
    """The recovery % I want to have on a day. Empty (null) removes the target."""
    _check_date(date)
    with db.session() as c:
        if t.recovery is None:
            c.execute("DELETE FROM targets WHERE date = ?", (date,))
        else:
            if not 1 <= t.recovery <= 100:
                raise HTTPException(400, "target recovery must be between 1 and 100")
            c.execute("INSERT INTO targets VALUES (?, ?) ON CONFLICT(date) DO UPDATE SET recovery = excluded.recovery",
                      (date, t.recovery))
    return {"date": date, "recovery": t.recovery}


PROFILE_FIELDS = {"goal": 300, "equipment": 1500, "experience": 800, "injuries": 500, "cardio": 300}


class Profile(BaseModel):
    goal: str = ""
    equipment: str = ""
    experience: str = ""
    injuries: str = ""
    cardio: str = ""
    session_minutes: Optional[int] = None


# My gym in Korea, read from the photos Nordin sent on 10 Dec 2026. Used when the equipment
# field is empty, and offered in Settings with "Use my gym from the photos".
MY_GYM_FROM_PHOTOS = """Free weights: power rack with barbell and plates; several flat bench press stations \
with barbells; dumbbell racks (wide range, light to heavy); small dumbbells and kettlebells; flat benches; \
adjustable incline bench; decline/sit-up bench.
Machines (selectorized, weight stack): seated chest press; pec deck / rear delt fly; lat pulldown; \
seated cable row; cable column; biceps curl machine; leg extension; lying leg curl; hip abductor/adductor; \
dip / knee raise station (assisted, with handles).
Cardio: treadmills.
Not seen in the photos: leg press, hack squat, Smith machine, rower, bike. Use barbell or dumbbell \
squats, lunges, split squats, Romanian deadlifts and hip thrusts for legs."""


def training_profile() -> dict:
    """What the coach needs to write a real gym program: my goal, the equipment in my gym,
    my experience and current lifts, injuries and the cardio I can do."""
    prof = {**Profile().model_dump(), **(db.get_setting("training_profile") or {})}
    if not prof["equipment"].strip():
        prof["equipment"] = MY_GYM_FROM_PHOTOS
    return prof


@app.get("/api/profile")
def get_profile():
    return {**training_profile(), "gym_from_photos": MY_GYM_FROM_PHOTOS}


@app.put("/api/profile")
def put_profile(p: Profile):
    if p.session_minutes is not None and not 15 <= p.session_minutes <= 240:
        raise HTTPException(400, "session length must be 15-240 minutes")
    data = p.model_dump()
    for k, limit in PROFILE_FIELDS.items():
        data[k] = data[k].strip()[:limit]
    db.set_setting("training_profile", data)
    return data


class CoachRequest(BaseModel):
    date: str
    target_tomorrow: Optional[int] = None   # recovery % I want tomorrow morning
    bedtime: Optional[str] = None           # "23:00", tonight
    wake_time: Optional[str] = None         # "07:30", tomorrow


def _plan_out(row: dict) -> dict:
    return {"id": row["id"], "date": row["date"], "created_at": row["created_at"], "model": row["model"],
            "rating": row["rating"], "feedback": row["feedback"], **json.loads(row["plan_json"])}


@app.post("/api/coach")
def make_plan(req: CoachRequest):
    _check_plan_date(req.date)
    return _build_plan(req)


def _check_plan_date(date: str):
    _check_date(date)
    if date not in analysis.Data().days:
        raise HTTPException(400, f"No WHOOP data for {date}.")


# A plan takes Claude 1-3 minutes. Phone browsers (Safari) drop a request that long, so the
# page starts a job and asks every few seconds whether it is done.
_plan_jobs: dict[str, dict] = {}


@app.post("/api/coach/start")
def start_plan(req: CoachRequest):
    _check_plan_date(req.date)
    import threading, uuid
    job = uuid.uuid4().hex
    _plan_jobs[job] = {"status": "working"}

    def run():
        try:
            _plan_jobs[job] = {"status": "done", "plan": _build_plan(req)}
        except HTTPException as e:
            _plan_jobs[job] = {"status": "error", "error": e.detail}
        except Exception as e:  # never leave the page waiting forever
            _plan_jobs[job] = {"status": "error", "error": f"Something went wrong: {e}"}

    threading.Thread(target=run, daemon=True).start()
    return {"job": job}


@app.get("/api/coach/job/{job}")
def plan_job(job: str):
    if job not in _plan_jobs:
        raise HTTPException(404, "The app restarted while making the plan. Press Make my plan again.")
    state = _plan_jobs[job]
    if state["status"] != "working":
        _plan_jobs.pop(job, None)
    return state


_model_cache: dict = {}


def recovery_model(data: "analysis.Data") -> dict | None:
    """My recovery model, refitted only when my data changed."""
    key = (len(data.days), max(data.days, default=None),
           sum((r.get("recovery") or 0) + (r.get("strain") or 0) for r in data.days.values()))
    if _model_cache.get("key") != key:
        _model_cache.update(key=key, model=model.fit(data.days))
    return _model_cache["model"]


def _today_state(data: "analysis.Data", m: dict, day: str) -> tuple[list | None, int | None, str | None]:
    """My five signals (vs normal) and recovery on `day`: measured, or predicted from the day before."""
    devs = model.deviations(data.days, day)
    rec = (data.days.get(day) or {}).get("recovery")
    if devs is not None and rec is not None:
        return devs, round(rec), "measured"
    before = data.shift(day, -1)
    strain = (data.days.get(before) or {}).get("strain")
    p = model.predict_next(m, data.days, before, strain) if strain is not None else None
    if not p:
        return None, None, None
    return [p["signals_vs_normal"][k] for k in model.SIGNALS], p["recovery"], "predicted"


def today_limit(data: "analysis.Data", day: str, target: int | None, m: dict | None) -> dict | None:
    """How hard I can train on `day` to wake up tomorrow with my target recovery."""
    if not m:
        return None
    devs, rec, source = _today_state(data, m, day)
    if devs is None:
        return None
    opts = model.options(m, data.days, day, target, today=devs)
    # The limit comes from my real next mornings (chance of reaching the target), not from the
    # model's average prediction, which sits near my normal recovery and so was far too strict.
    chance = model.strain_limit(data.days, day, rec, target)
    return {"day": day, "recovery_today": rec, "recovery_today_source": source, "target_tomorrow": target,
            "max_strain": chance["max_strain"] if chance else opts["max_strain"],
            "max_strain_source": "my_real_days" if chance else "model",
            "model_max_strain": opts["max_strain"], "chance": chance,
            "strain_table": opts["table"], "typical_error": m["typical_error"],
            "history": model.from_history(data.days, day, rec, target)}


def _check_clock(t: str | None, what: str):
    if t is not None and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
        raise HTTPException(400, f"{what} must look like 23:00")


def _build_plan(req: CoachRequest) -> dict:
    _check_clock(req.bedtime, "Bedtime")
    _check_clock(req.wake_time, "Wake-up time")
    if req.target_tomorrow is not None and not 1 <= req.target_tomorrow <= 99:
        raise HTTPException(400, "Target recovery must be 1-99%")
    data = analysis.Data()
    context = data.coach_context(req.date, start_today=req.date == today())
    plan_day = context["plan_starts"]
    if req.target_tomorrow is not None:  # remember it as my target for tomorrow
        tomorrow = data.shift(plan_day, 1)
        with db.session() as c:
            c.execute("DELETE FROM targets WHERE date = ?", (tomorrow,))
            c.execute("INSERT INTO targets(date, recovery) VALUES (?, ?)", (tomorrow, req.target_tomorrow))
        data.targets[tomorrow] = req.target_tomorrow
    context["my_routine"] = routine()
    context["my_training_profile"] = training_profile()
    rm = recovery_model(data)
    context["my_recovery_model"] = model.public(rm)
    tomorrow = data.shift(plan_day, 1)
    target = req.target_tomorrow if req.target_tomorrow is not None else data.targets.get(tomorrow)
    limit = today_limit(data, plan_day, target, rm)
    context["today_limit"] = limit
    context["my_sleep_plan"] = {"bedtime": req.bedtime, "wake_time": req.wake_time}
    try:
        plan, used_model = coach.make_plan(context, db.get_setting("language", "English"), db.get_season())
    except coach.CoachError as e:
        raise HTTPException(503, str(e))
    # The expected recovery per day comes from my own recovery model, not from Claude.
    plan_json = model.fill_plan(_with_macros(plan.model_dump()), rm, data.days, context["my_recovery_targets"])
    plan_json["plan"] = plan_json["plan"][:1]  # one day
    plan_json["today_limit"] = limit
    if rm and plan_json["plan"] and plan_json["plan"][0].get("target_strain") is not None:
        devs, _, _ = _today_state(data, rm, plan_day)
        p = model.predict_next(rm, data.days, plan_day, plan_json["plan"][0]["target_strain"], today=devs) if devs else None
        if p:
            plan_json["tomorrow"] = {"date": tomorrow, "target": target, "expected_recovery": p["recovery"]}
    with db.session() as c:
        cur = c.execute("INSERT INTO plans(date, created_at, model, plan_json) VALUES (?, ?, ?, ?) RETURNING id",
                        (req.date, now_local(), used_model, json.dumps(plan_json)))
        pid = cur.fetchone()["id"]
    return _plan_out(db.rows("SELECT * FROM plans WHERE id = ?", (pid,))[0])


def _with_macros(plan: dict) -> dict:
    """Put the exact macro targets on each plan day (computed here, not by Claude)."""
    weight = routine()["weight_kg"]
    for day in plan["plan"]:
        day["macros"] = nutrition.targets(weight, day["type"])
    return plan


# ---- food log ------------------------------------------------------------------

@app.get("/api/foods")
def foods():
    return [{"name": k, "piece_g": v.get("piece"), "per100": dict(zip(("protein", "carbs", "fat"), v["per100"]))}
            for k, v in nutrition.all_foods().items()]


class CustomFood(BaseModel):
    name: str
    protein: float     # per 100 g
    carbs: float
    fat: float
    piece_g: Optional[float] = None


@app.post("/api/foods")
def add_custom_food(f: CustomFood):
    """My own product, e.g. from the label of something I buy often."""
    name = f.name.strip()[:60]
    if not name:
        raise HTTPException(400, "give the food a name")
    if any(not 0 <= v <= 100 for v in (f.protein, f.carbs, f.fat)) or f.protein + f.carbs + f.fat > 100:
        raise HTTPException(400, "macros are per 100 g: each 0-100 and together at most 100")
    if f.piece_g is not None and not 1 <= f.piece_g <= 2000:
        raise HTTPException(400, "piece weight must be 1-2000 g")
    custom = db.get_setting("custom_foods") or {}
    custom[name] = {"per100": [f.protein, f.carbs, f.fat], **({"piece": f.piece_g} if f.piece_g else {})}
    db.set_setting("custom_foods", custom)
    return foods()


def _day_type_for_food(date: str) -> str:
    """Which macro target applies. For a past day: what I actually did, when I logged any
    session. Otherwise the type in my latest plan for that day, else my schedule."""
    if date < today():
        actual = analysis.Data().day_type(date)
        if actual != "rest":
            return {"gym (heavy)": "gym", "other": "cardio"}.get(actual, actual)
    for row in db.rows("SELECT plan_json FROM plans ORDER BY id DESC LIMIT 10"):
        for d in json.loads(row["plan_json"]).get("plan", []):
            if d.get("date") == date:
                return d["type"]
    activity = db.get_schedule().get(dt.date.fromisoformat(date).weekday(), "free")
    return {"free": "gym"}.get(activity, activity)


def _food_day(date: str) -> dict:
    entries = db.rows("SELECT * FROM food_log WHERE date = ? ORDER BY COALESCE(time, '99:99'), id", (date,))
    totals = {k: round(sum(e[k] or 0 for e in entries), 1) for k in ("protein", "carbs", "fat")}
    totals["kcal"] = nutrition.kcal(totals["protein"], totals["carbs"], totals["fat"])
    day_type = _day_type_for_food(date)
    target = nutrition.targets(routine()["weight_kg"], day_type)
    remaining = None
    if target:
        remaining = {"protein": max(0, round(target["protein_g"] - totals["protein"])),
                     "carbs": max(0, round(target["carbs_g"] - totals["carbs"])),
                     "fat": max(0, round(target["fat_g"] - totals["fat"]))}
        remaining["kcal"] = nutrition.kcal(remaining["protein"], remaining["carbs"], remaining["fat"])
    return {"date": date, "day_type": day_type, "target": target, "eaten": entries,
            "totals": totals, "remaining": remaining}


@app.get("/api/pantry")
def get_pantry():
    return db.get_setting("pantry") or {"items": {}, "other": ""}


class Pantry(BaseModel):
    items: dict[str, Optional[float]] = {}   # food name -> grams I have (None = some, amount unknown)
    other: str = ""                          # anything else, as text


@app.put("/api/pantry")
def put_pantry(p: Pantry):
    items = {}
    for name, grams in p.items.items():
        if name not in nutrition.all_foods():
            raise HTTPException(400, f"unknown food: {name}")
        if grams is not None and not 0 <= grams <= 20000:
            raise HTTPException(400, "amount must be 0-20000 g")
        items[name] = grams
    data = {"items": items, "other": p.other.strip()[:300]}
    db.set_setting("pantry", data)
    return data


@app.get("/api/shopping")
def shopping_list(budget: Optional[int] = None):
    """What to buy at E-Mart this week for my budget (won), from my macro targets for the next 7 days."""
    if budget is None:
        budget = db.get_setting("shopping_budget") or 100000
    elif not 10000 <= budget <= 2000000:
        raise HTTPException(400, "budget must be between 10,000 and 2,000,000 won")
    else:
        db.set_setting("shopping_budget", budget)
    weight = routine()["weight_kg"]
    if not weight:
        raise HTTPException(400, "Set your weight in Settings first, then the list can match your macros")
    days = shopping.week_days(today(), db.get_schedule(), db.get_season())
    return shopping.make_list(budget, weight, days, get_pantry())


@app.get("/api/food/{date}")
def get_food(date: str):
    _check_date(date)
    return _food_day(date)


class FoodEntry(BaseModel):
    food: Optional[str] = None      # a name from /api/foods
    grams: Optional[float] = None
    text: Optional[str] = None      # or free text, e.g. "2 eggs and a bowl of rice"
    time: Optional[str] = None      # HH:MM I ate it; left empty for a past day = unknown


@app.post("/api/food/{date}")
def add_food(date: str, e: FoodEntry):
    _check_date(date)
    if date > today():
        raise HTTPException(400, "you can only log days up to today")
    time = _check_time(e.time) if e.time else (now_local()[11:16] if date == today() else None)
    if e.food:
        if e.food not in nutrition.all_foods() or not e.grams or not 0 < e.grams <= 3000:
            raise HTTPException(400, "pick a food and an amount between 1 and 3000 g")
        items = [{"name": e.food, "grams": e.grams, **nutrition.food_macros(e.food, e.grams)}]
    elif e.text and e.text.strip():
        try:
            parsed = coach.parse_food(e.text.strip()[:300])
        except coach.CoachError as err:
            raise HTTPException(503, str(err))
        items = [{"name": i.name, "grams": i.grams, "protein": i.protein_g, "carbs": i.carbs_g, "fat": i.fat_g}
                 for i in parsed]
    else:
        raise HTTPException(400, "pick a food or type what you ate")
    with db.session() as c:
        for i in items:
            c.execute("INSERT INTO food_log(date, time, name, grams, protein, carbs, fat) VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (date, time, i["name"], i["grams"], i["protein"], i["carbs"], i["fat"]))
    return _food_day(date)


class FoodPatch(BaseModel):
    grams: Optional[float] = None
    time: Optional[str] = None      # "" clears it


@app.patch("/api/food/entry/{eid}")
def edit_food(eid: int, p: FoodPatch):
    """Fix an entry afterwards: the amount (macros scale with it) or the time."""
    rows = db.rows("SELECT * FROM food_log WHERE id = ?", (eid,))
    if not rows:
        raise HTTPException(404, "entry not found")
    e = rows[0]
    with db.session() as c:
        if p.grams is not None:
            if not 0 < p.grams <= 3000:
                raise HTTPException(400, "amount must be 1-3000 g")
            f = p.grams / e["grams"] if e["grams"] else 1
            c.execute("UPDATE food_log SET grams = ?, protein = ?, carbs = ?, fat = ? WHERE id = ?",
                      (p.grams, round((e["protein"] or 0) * f, 1), round((e["carbs"] or 0) * f, 1),
                       round((e["fat"] or 0) * f, 1), eid))
        if p.time is not None:
            c.execute("UPDATE food_log SET time = ? WHERE id = ?", (_check_time(p.time) if p.time else None, eid))
    return _food_day(e["date"])


class FoodCopy(BaseModel):
    from_date: str


@app.post("/api/food/{date}/copy")
def copy_food(date: str, f: FoodCopy):
    """Same food as another day (handy when I eat the same most days and fill in past days)."""
    _check_date(date)
    _check_date(f.from_date)
    if date > today():
        raise HTTPException(400, "you can only log days up to today")
    src = db.rows("SELECT * FROM food_log WHERE date = ? ORDER BY id", (f.from_date,))
    if not src:
        raise HTTPException(400, f"nothing logged on {f.from_date}")
    with db.session() as c:
        for e in src:
            c.execute("INSERT INTO food_log(date, time, name, grams, protein, carbs, fat) VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (date, e["time"], e["name"], e["grams"], e["protein"], e["carbs"], e["fat"]))
    return _food_day(date)


@app.delete("/api/food/entry/{eid}")
def delete_food(eid: int):
    with db.session() as c:
        c.execute("DELETE FROM food_log WHERE id = ?", (eid,))
    return {"ok": True}


@app.post("/api/food/{date}/suggest")
def suggest_food(date: str):
    _check_date(date)
    day = _food_day(date)
    if not day["remaining"]:
        raise HTTPException(400, "Fill in your weight in Settings first, so the app knows your targets.")
    eaten = [{k: e[k] for k in ("time", "name", "grams")} for e in day["eaten"]]
    try:
        s = coach.suggest_food(day["remaining"], eaten, {**routine(), "food_at_home": nutrition.pantry_list(get_pantry())},
                               now_local()[11:16],
                               db.get_setting("language", "English"))
    except coach.CoachError as err:
        raise HTTPException(503, str(err))
    return s.model_dump()


@app.get("/api/recovery-model/{date}")
def recovery_model_for(date: str, target: Optional[int] = None):
    """My recovery model, how well it does on my history, and how hard I can train today
    for a target recovery tomorrow (the coach card asks this live while I type)."""
    _check_date(date)
    data = analysis.Data()
    m = recovery_model(data)
    plan_day = data.coach_context(date, start_today=date == today())["plan_starts"]
    tomorrow = data.shift(plan_day, 1)
    if target is None:
        target = data.targets.get(tomorrow)
    return {"model": model.public(m), "evidence": model.evidence(data.days), "plan_day": plan_day,
            "tomorrow": tomorrow, "target_tomorrow": target, "limit": today_limit(data, plan_day, target, m)}


@app.get("/api/coach/context/{date}")
def coach_context(date: str):
    """Exactly what Claude receives (handy for the presentation and debugging)."""
    _check_date(date)
    return {**analysis.Data().coach_context(date, start_today=date == today()), "my_routine": routine(),
            "my_training_profile": training_profile(),
            "my_recovery_model": model.public(recovery_model(analysis.Data()))}


@app.get("/api/plans")
def plans(limit: int = 30):
    return [_plan_out(r) for r in db.rows("SELECT * FROM plans ORDER BY id DESC LIMIT ?", (limit,))]


class PlanFeedback(BaseModel):
    rating: Optional[int] = None
    feedback: Optional[str] = None


@app.patch("/api/plans/{pid}")
def plan_feedback(pid: int, f: PlanFeedback):
    if f.rating not in (None, -1, 1):
        raise HTTPException(400, "rating must be 1 or -1")
    with db.session() as c:
        if not c.execute("SELECT 1 FROM plans WHERE id = ?", (pid,)).fetchone():
            raise HTTPException(404, "plan not found")
        c.execute("UPDATE plans SET rating = COALESCE(?, rating), feedback = COALESCE(?, feedback) WHERE id = ?",
                  (f.rating, f.feedback, pid))
    return _plan_out(db.rows("SELECT * FROM plans WHERE id = ?", (pid,))[0])


# ---- WHOOP -------------------------------------------------------------------

@app.get("/auth/whoop/login")
def whoop_login():
    if not whoop.configured():
        raise HTTPException(400, "Set WHOOP_CLIENT_ID and WHOOP_CLIENT_SECRET in .env first.")
    return RedirectResponse(whoop.login_url())


@app.get("/auth/whoop/callback")
def whoop_callback(code: str = "", state: str = "", error: str = ""):
    if error:
        return RedirectResponse(f"/#settings?whoop_error={error}")
    try:
        whoop.exchange_code(code, state)
        whoop.sync()
        db.set_setting("last_sync", now_local()[:16])
    except whoop.WhoopError as e:
        return RedirectResponse(f"/#settings?whoop_error={str(e)[:120]}")
    return RedirectResponse("/#today?synced=1")


@app.post("/api/sync")
def sync():
    if not whoop.connected():
        raise HTTPException(400, "WHOOP is not connected.")
    try:
        result = whoop.sync()
    except whoop.WhoopError as e:
        raise HTTPException(502, str(e))
    db.set_setting("last_sync", now_local()[:16])
    return result


@app.post("/api/whoop/disconnect")
def whoop_disconnect():
    db.delete_setting("whoop_tokens")
    return {"ok": True}


@app.post("/api/demo/reset")
def demo_reset(confirm: bool = False):
    """Back to sample data (also removes synced WHOOP rows).
    With real WHOOP data in the database this deletes my own tags and notes too,
    so it only runs when the request explicitly confirms it."""
    if not confirm and db.rows("SELECT 1 FROM days WHERE source = 'whoop' LIMIT 1"):
        raise HTTPException(409, "This deletes your WHOOP data and your own tags and notes. Confirm to continue.")
    with db.session() as c:
        c.execute("DELETE FROM days")
        c.execute("DELETE FROM workouts WHERE source != 'manual'")
    demo_data.load(dt.date.fromisoformat(today()))
    return {"ok": True}


def _check_date(date: str) -> None:
    try:
        dt.date.fromisoformat(date)
    except ValueError:
        raise HTTPException(400, "date must be YYYY-MM-DD")


# ---- frontend ----------------------------------------------------------------

app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")


def _asset_version() -> str:
    """Changes whenever app.js or style.css changes, so phones and laptops never mix an
    old cached script with a new page (that made the app look or work differently per device)."""
    import hashlib
    h = hashlib.sha1()
    for name in ("app.js", "style.css"):
        h.update((APP_DIR / "static" / name).read_bytes())
    return h.hexdigest()[:10]


ASSET_VERSION = _asset_version()


@app.get("/")
def index():
    html = (APP_DIR / "static" / "index.html").read_text()
    for name in ("app.js", "style.css"):
        html = html.replace(f"/static/{name}\"", f"/static/{name}?v={ASSET_VERSION}\"")
    return Response(html, media_type="text/html", headers={"Cache-Control": "no-cache"})
