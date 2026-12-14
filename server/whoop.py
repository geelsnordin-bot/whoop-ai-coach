"""Official WHOOP API (v2): OAuth login and syncing my data into SQLite.

Docs: https://developer.whoop.com/api
"""
import datetime as dt
import os
import secrets
import time
from urllib.parse import urlencode

import httpx

from . import db

AUTH_URL = "https://api.prod.whoop.com/oauth/oauth2/auth"
TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"
API = "https://api.prod.whoop.com/developer"
SCOPES = "offline read:recovery read:cycles read:sleep read:workout read:profile"


class WhoopError(Exception):
    pass


def configured() -> bool:
    # Placeholders like "x" (allowed in the Render setup) count as not configured.
    return len(os.environ.get("WHOOP_CLIENT_ID", "")) > 4 and len(os.environ.get("WHOOP_CLIENT_SECRET", "")) > 4


def connected() -> bool:
    return bool(db.get_setting("whoop_tokens"))


def redirect_uri() -> str:
    if os.environ.get("WHOOP_REDIRECT_URI"):
        return os.environ["WHOOP_REDIRECT_URI"]
    # On Render the public address is known, so the redirect URL follows it.
    base = os.environ.get("RENDER_EXTERNAL_URL", "http://localhost:8000").rstrip("/")
    return base + "/auth/whoop/callback"


def login_url() -> str:
    state = secrets.token_urlsafe(16)
    db.set_setting("whoop_oauth_state", state)
    return AUTH_URL + "?" + urlencode({
        "response_type": "code",
        "client_id": os.environ["WHOOP_CLIENT_ID"],
        "redirect_uri": redirect_uri(),
        "scope": SCOPES,
        "state": state,
    })


def _save_tokens(data: dict) -> None:
    old = db.get_setting("whoop_tokens") or {}
    db.set_setting("whoop_tokens", {
        "access_token": data["access_token"],
        "refresh_token": data.get("refresh_token") or old.get("refresh_token"),
        "expires_at": time.time() + int(data.get("expires_in", 3600)) - 60,
    })


def exchange_code(code: str, state: str) -> None:
    if not state or state != db.get_setting("whoop_oauth_state"):
        raise WhoopError("Login state does not match. Start the WHOOP login again.")
    r = httpx.post(TOKEN_URL, data={
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri(),
        "client_id": os.environ["WHOOP_CLIENT_ID"],
        "client_secret": os.environ["WHOOP_CLIENT_SECRET"],
    }, timeout=30)
    if r.status_code != 200:
        raise WhoopError(f"WHOOP login failed ({r.status_code}): {r.text[:200]}")
    _save_tokens(r.json())
    db.delete_setting("whoop_oauth_state")


def _refresh(tokens: dict) -> dict:
    if not tokens.get("refresh_token"):
        raise WhoopError("WHOOP session expired. Connect WHOOP again.")
    r = httpx.post(TOKEN_URL, data={
        "grant_type": "refresh_token",
        "refresh_token": tokens["refresh_token"],
        "client_id": os.environ["WHOOP_CLIENT_ID"],
        "client_secret": os.environ["WHOOP_CLIENT_SECRET"],
        "scope": "offline",
    }, timeout=30)
    if r.status_code != 200:
        db.delete_setting("whoop_tokens")
        raise WhoopError("WHOOP session expired. Connect WHOOP again.")
    _save_tokens(r.json())
    return db.get_setting("whoop_tokens")


def _token() -> str:
    tokens = db.get_setting("whoop_tokens")
    if not tokens:
        raise WhoopError("WHOOP is not connected.")
    if time.time() >= tokens.get("expires_at", 0):
        tokens = _refresh(tokens)
    return tokens["access_token"]


def _get_all(path: str, start: dt.datetime) -> list[dict]:
    """GET a paginated collection from `start` until now."""
    records, next_token, refreshed = [], None, False
    with httpx.Client(timeout=30) as client:
        for _ in range(2000):  # safety stop (years of history at 25 records per page)
            params = {"limit": 25, "start": start.strftime("%Y-%m-%dT%H:%M:%S.000Z")}
            if next_token:
                params["nextToken"] = next_token
            r = client.get(API + path, params=params, headers={"Authorization": f"Bearer {_token()}"})
            if r.status_code == 401:
                if refreshed:  # a fresh token was also refused: stop instead of looping
                    raise WhoopError("WHOOP refused access. Connect WHOOP again.")
                _refresh(db.get_setting("whoop_tokens") or {})
                refreshed = True
                continue
            if r.status_code == 429:
                time.sleep(int(r.headers.get("Retry-After", "5")))
                continue
            if r.status_code != 200:
                raise WhoopError(f"WHOOP API error on {path} ({r.status_code}): {r.text[:200]}")
            body = r.json()
            records += body.get("records", [])
            next_token = body.get("next_token")
            if not next_token:
                break
    return records


# ---- mapping WHOOP records to my tables ------------------------------------

def _local(ts: str | None, offset: str | None) -> dt.datetime | None:
    if not ts:
        return None
    t = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if offset:
        sign = -1 if offset.startswith("-") else 1
        hh, mm = offset.lstrip("+-").split(":")
        t = t.astimezone(dt.timezone(sign * dt.timedelta(hours=int(hh), minutes=int(mm))))
    return t


def cycle_date(cycle: dict) -> str:
    """A WHOOP cycle starts when I fall asleep (often the evening before).
    Shift by 6 hours so the cycle lands on the day I actually lived."""
    start = _local(cycle["start"], cycle.get("timezone_offset"))
    return (start + dt.timedelta(hours=6)).date().isoformat()


def guess_tag(sport_name: str | None) -> str:
    s = (sport_name or "").lower()
    if "rugby" in s:
        return "rugby"
    if any(k in s for k in ("weight", "strength", "functional", "powerlifting", "crossfit", "gym")):
        return "gym"
    if any(k in s for k in ("run", "cycl", "bike", "spin", "row", "swim", "elliptical", "walk", "hik")):
        return "cardio"
    return "other"


def map_records(cycles, recoveries, sleeps, workouts) -> tuple[dict, list]:
    days: dict[str, dict] = {}
    cycle_dates = {}
    for c in cycles:
        d = cycle_date(c)
        cycle_dates[c["id"]] = d
        score = c.get("score") or {}
        days.setdefault(d, {"date": d})["strain"] = score.get("strain")
    for r in recoveries:
        d = cycle_dates.get(r.get("cycle_id"))
        score = r.get("score") or {}
        if not d or r.get("score_state") != "SCORED":
            continue
        days.setdefault(d, {"date": d}).update(
            recovery=score.get("recovery_score"), hrv=score.get("hrv_rmssd_milli"),
            rhr=score.get("resting_heart_rate"), spo2=score.get("spo2_percentage"),
            skin_temp=score.get("skin_temp_celsius"))
    for s in sleeps:
        if s.get("nap") or s.get("score_state") != "SCORED":
            continue
        d = cycle_dates.get(s.get("cycle_id"))
        if not d:
            end = _local(s.get("end"), s.get("timezone_offset"))
            d = end.date().isoformat() if end else None
        if not d:
            continue
        score = s.get("score") or {}
        st = score.get("stage_summary") or {}
        asleep = (st.get("total_in_bed_time_milli") or 0) - (st.get("total_awake_time_milli") or 0)
        days.setdefault(d, {"date": d}).update(
            sleep_hours=round(asleep / 3_600_000, 2) if asleep > 0 else None,
            sleep_performance=score.get("sleep_performance_percentage"),
            respiratory_rate=score.get("respiratory_rate"))
    out_w = []
    for w in workouts:
        if w.get("score_state") != "SCORED":
            continue
        start = _local(w.get("start"), w.get("timezone_offset"))
        end = _local(w.get("end"), w.get("timezone_offset"))
        score = w.get("score") or {}
        name = w.get("sport_name") or str(w.get("sport_id", ""))
        out_w.append({
            "id": str(w["id"]), "date": start.date().isoformat(),
            "start": start.isoformat(), "end_time": end.isoformat() if end else None,
            "sport_name": name, "strain": score.get("strain"),
            "avg_hr": score.get("average_heart_rate"), "max_hr": score.get("max_heart_rate"),
            "kilojoule": score.get("kilojoule"), "distance_m": score.get("distance_meter"),
            "tag": guess_tag(name), "note": "", "source": "whoop",
        })
    return days, out_w


HISTORY_START = dt.datetime(2015, 1, 1, tzinfo=dt.timezone.utc)  # before any WHOOP strap existed


def sync(days_back: int | None = None) -> dict:
    """First sync: my whole WHOOP history. After that only the last 30 days (fast),
    which also picks up scores WHOOP finished later and my edits."""
    # "history_v2": full history once more, to also fetch respiratory rate, SpO2 and skin temp
    full = days_back is None and not db.get_setting("history_v2_synced")
    if full:
        start = HISTORY_START
    else:
        start = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days_back or 30)
    cycles = _get_all("/v2/cycle", start)
    recoveries = _get_all("/v2/recovery", start)
    sleeps = _get_all("/v2/activity/sleep", start)
    workouts = _get_all("/v2/activity/workout", start)
    days, out_w = map_records(cycles, recoveries, sleeps, workouts)
    _store(days, out_w)
    if full:
        db.set_setting("history_synced", True)
        db.set_setting("history_v2_synced", True)
    return {"days": len(days), "workouts": len(out_w), "cycles": len(cycles), "full_history": full}


def _store(days: dict, out_w: list) -> None:
    cols = ["recovery", "hrv", "rhr", "strain", "sleep_hours", "sleep_performance",
            "respiratory_rate", "spo2", "skin_temp"]
    with db.session() as c:
        # The first real sync replaces the demo data.
        c.execute("DELETE FROM days WHERE source = 'demo'")
        c.execute("DELETE FROM workouts WHERE source = 'demo'")
        for d in days.values():
            c.execute(
                "INSERT INTO days(date, " + ", ".join(cols) + ", source) "
                "VALUES (?, " + ", ".join("?" for _ in cols) + ", 'whoop') ON CONFLICT(date) DO UPDATE SET "
                + ", ".join(f"{k} = COALESCE(excluded.{k}, days.{k})" for k in cols) + ", source = 'whoop'",
                [d["date"]] + [d.get(k) for k in cols])
        for w in out_w:
            # Keep my own tag and note when a workout is synced again.
            c.execute(
                "INSERT INTO workouts(id, date, start, end_time, sport_name, strain, avg_hr, max_hr, kilojoule, distance_m, tag, note, source) VALUES (:id, :date, :start, :end_time, :sport_name, :strain, :avg_hr, :max_hr, "
                ":kilojoule, :distance_m, :tag, :note, :source) ON CONFLICT(id) DO UPDATE SET "
                "strain = excluded.strain, avg_hr = excluded.avg_hr, max_hr = excluded.max_hr, "
                "kilojoule = excluded.kilojoule, distance_m = excluded.distance_m, end_time = excluded.end_time", w)
