import os

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    # Runs on SQLite by default; set TEST_DATABASE_URL to run the same tests on Postgres.
    pg = os.environ.get("TEST_DATABASE_URL")
    if pg:
        import psycopg
        with psycopg.connect(pg, autocommit=True) as c:
            c.execute("DROP TABLE IF EXISTS days, workouts, day_notes, schedule, plans, settings, targets, food_log")
        monkeypatch.setenv("DATABASE_URL", pg)
    else:
        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from server import main
    monkeypatch.setattr(main, "today", lambda: "2026-11-24")
    with TestClient(main.app) as c:
        yield c


def test_demo_matches_proposal(client):
    s = client.get("/api/status").json()
    assert s["mode"] == "demo" and s["latest_date"] == "2026-11-24"
    d = client.get("/api/day/2026-11-22").json()
    assert d["day"]["recovery"] == 38
    assert d["day"]["zone"] == "yellow"
    assert d["day"]["yesterday"]["type"] == "match"
    assert d["day"]["yesterday"]["strain"] == 18.2
    assert d["day"]["hrv_vs_baseline"] == pytest.approx(-18, abs=0.2)


def test_similar_days_are_in_the_past_with_outcomes(client):
    d = client.get("/api/day/2026-11-22").json()
    sims = d["similar_days"]
    assert len(sims) == 6
    assert all(s["date"] < "2026-11-20" for s in sims)
    assert all(s["recovery_2_days_later"] is not None for s in sims)
    # Most similar days to "day after a match" are days after a match too.
    assert sum(s["yesterday_type"] == "match" for s in sims) >= 4


def test_hard_day_pattern_is_visible(client):
    after = client.get("/api/day/2026-11-22").json()["after_hard_days"]["2_days_after"]
    assert "gym (heavy)" in after
    others = [v["avg_recovery_next_morning"] for k, v in after.items() if k != "gym (heavy)"]
    assert after["gym (heavy)"]["avg_recovery_next_morning"] < min(others)


def test_tag_and_note_workout(client):
    w = client.get("/api/workouts").json()[0]
    r = client.patch(f"/api/workouts/{w['id']}", json={"tag": "gym", "note": "sore shoulder"})
    assert r.status_code == 200 and r.json()["note"] == "sore shoulder"
    assert client.patch(f"/api/workouts/{w['id']}", json={"tag": "golf"}).status_code == 400


def test_schedule_roundtrip(client):
    s = client.get("/api/schedule").json()
    assert [x["activity"] for x in s] == ["free", "rugby", "free", "rugby", "free", "match", "free"]
    r = client.put("/api/schedule", json=[{"weekday": 2, "activity": "rugby"}])
    assert r.json()[2]["activity"] == "rugby"


def test_coach_without_key_explains(client):
    r = client.post("/api/coach", json={"date": "2026-11-22"})
    assert r.status_code == 503
    assert "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_coach_context_has_everything(client):
    ctx = client.get("/api/coach/context/2026-11-22").json()
    assert set(ctx) >= {"selected_day", "last_14_days", "similar_past_days", "after_my_hard_days",
                        "my_schedule_next_7_days", "season", "data_gaps"}
    assert ctx["my_schedule_next_7_days"][-2]["fixed"] == "match"
    assert ctx["season"] == "rugby"


def test_coach_saves_plan(client, monkeypatch):
    from server import coach, main
    fake = coach.CoachPlan(readiness="yellow", headline="Easy run tomorrow", insight="x", data_gaps=[],
                           plan=[coach.PlanDay(date="2026-11-23", weekday="Mon", type="cardio", title="Easy run",
                                               run=coach.Run(distance_km=5, pace_min_per_km="6:00", max_hr=145,
                                                             kind="easy run"), details="Easy.",
                                               bedtime="22:45", wake_time="07:00",
                                               target_strain=9.5, expected_recovery=70)])
    monkeypatch.setattr(main.coach, "make_plan", lambda ctx, lang, season: (fake, "claude-opus-5-5"))
    p = client.post("/api/coach", json={"date": "2026-11-22"}).json()
    assert p["headline"] == "Easy run tomorrow" and p["plan"][0]["run"]["distance_km"] == 5
    assert p["plan"][0]["bedtime"] == "22:45" and p["plan"][0]["target_strain"] == 9.5
    assert p["plan"][0]["recovery_source"] in ("measured", "model") and p["recovery_model"]["pairs"] >= 30
    client.patch(f"/api/plans/{p['id']}", json={"rating": -1, "feedback": "too easy"})
    assert client.get("/api/day/2026-11-22").json()["plan"]["feedback"] == "too easy"


def test_password_gate(client, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "scrum-half")
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/status", auth=("nordin", "wrong")).status_code == 401
    assert client.get("/api/status", auth=("nordin", "scrum-half")).status_code == 200
    assert client.get("/healthz").status_code == 200


def test_whoop_sync_upsert_keeps_my_tags(client):
    from server import db, whoop
    days = {"2026-11-22": {"date": "2026-11-22", "recovery": 40, "strain": 9.0}}
    w = [{"id": "w1", "date": "2026-11-21", "start": "2026-11-21T15:00:00+01:00", "end_time": None,
          "sport_name": "Rugby", "strain": 17.0, "avg_hr": 160, "max_hr": 190, "kilojoule": 3000,
          "distance_m": None, "tag": "rugby", "note": "", "source": "whoop"}]
    whoop._store(days, w)
    client.patch("/api/workouts/w1", json={"tag": "match", "note": "sore shoulder"})
    days["2026-11-22"]["recovery"] = None  # not scored yet: keep the old value
    whoop._store(days, w)
    assert db.rows("SELECT recovery, source FROM days WHERE date = '2026-11-22'")[0] == {"recovery": 40, "source": "whoop"}
    assert db.rows("SELECT tag, note FROM workouts WHERE id = 'w1'")[0] == {"tag": "match", "note": "sore shoulder"}
    assert not db.rows("SELECT 1 FROM days WHERE source = 'demo'")


def test_offseason_mode_keeps_rugby_week(client):
    client.put("/api/schedule", json=[{"weekday": 0, "activity": "rest"}])
    assert client.put("/api/settings", json={"season": "offseason"}).status_code == 200
    week = {d["name"]: d["activity"] for d in client.get("/api/schedule").json()}
    assert "rugby" not in week.values() and "match" not in week.values()
    assert week["Mon"] == "gym" and week["Tue"] == "cardio"
    client.put("/api/schedule", json=[{"weekday": 3, "activity": "cardio"}])
    ctx = client.get("/api/coach/context/2026-11-22").json()
    assert ctx["season"] == "offseason"
    assert ctx["my_schedule_next_7_days"][3]["fixed"] == "cardio"  # Thu 26 Nov
    # Back to rugby: my own rugby week comes back, then off-season keeps my change.
    client.put("/api/settings", json={"season": "rugby"})
    week = {d["name"]: d["activity"] for d in client.get("/api/schedule").json()}
    assert week["Mon"] == "rest" and week["Tue"] == "rugby" and week["Sat"] == "match"
    client.put("/api/settings", json={"season": "offseason"})
    assert {d["name"]: d["activity"] for d in client.get("/api/schedule").json()}["Thu"] == "cardio"
    assert client.put("/api/settings", json={"season": "winter"}).status_code == 400


def test_coach_prompt_follows_season():
    from server import coach
    off = coach.system_prompt("offseason")
    assert "no rugby training" in off and "Do not plan rugby" in off
    assert "match" in coach.system_prompt("rugby") and "Do not plan rugby" not in coach.system_prompt("rugby")


def test_timezone_setting(client):
    from server import main
    assert client.put("/api/settings", json={"timezone": "Mars/Base"}).status_code == 400
    assert client.put("/api/settings", json={"timezone": "Asia/Seoul"}).status_code == 200
    assert main.timezone() == "Asia/Seoul"
    assert client.get("/api/status").json()["timezone"] == "Asia/Seoul"


def test_demo_reset_needs_confirm_with_real_data(client):
    from server import db, whoop
    whoop._store({"2026-11-24": {"date": "2026-11-24", "recovery": 70, "strain": 9.0}}, [])
    r = client.post("/api/demo/reset")
    assert r.status_code == 409
    assert db.rows("SELECT 1 FROM days WHERE source = 'whoop'")
    assert client.post("/api/demo/reset?confirm=true").status_code == 200
    assert not db.rows("SELECT 1 FROM days WHERE source = 'whoop'")
    # Demo data alone can be reset without confirming.
    assert client.post("/api/demo/reset").status_code == 200


def test_plan_time_is_in_my_time_zone(client, monkeypatch):
    import datetime as dt
    from zoneinfo import ZoneInfo
    from server import main
    client.put("/api/settings", json={"timezone": "Asia/Seoul"})
    stamp = main.now_local()
    seoul = dt.datetime.now(ZoneInfo("Asia/Seoul")).replace(tzinfo=None)
    assert abs((dt.datetime.fromisoformat(stamp) - seoul).total_seconds()) < 60


def test_recovery_targets(client):
    # A target for a coming day reaches the coach; a past target shows met / missed.
    assert client.put("/api/targets/2026-11-28", json={"recovery": 70}).status_code == 200
    assert client.put("/api/targets/2026-11-22", json={"recovery": 60}).status_code == 200  # demo: 38%
    assert client.put("/api/targets/2026-11-28", json={"recovery": 150}).status_code == 400
    ctx = client.get("/api/coach/context/2026-11-24").json()
    assert ctx["my_recovery_targets"] == {"2026-11-28": 70}
    assert ctx["my_recent_target_results"]["targets_checked"] == 1
    assert ctx["my_recent_target_results"]["met"] == 0
    week = client.get("/api/day/2026-11-24").json()["week"]
    sat = next(w for w in week if w["date"] == "2026-11-22")
    assert sat["target"] == {"target": 60, "actual": 38, "met": False}
    up = client.get("/api/day/2026-11-24").json()["upcoming"]
    assert next(u for u in up if u["date"] == "2026-11-28")["target_recovery"] == 70
    # Empty removes it.
    client.put("/api/targets/2026-11-28", json={"recovery": None})
    assert client.get("/api/coach/context/2026-11-24").json()["my_recovery_targets"] == {}


def test_routine_for_sleep_and_meals(client):
    assert client.put("/api/settings", json={"wake_time": "6:30", "weight_kg": 92}).status_code == 400
    assert client.put("/api/settings", json={"wake_time": "06:30", "training_time": "17:00", "weight_kg": 92}).status_code == 200
    assert client.put("/api/settings", json={"weight_kg": 5}).status_code == 400
    r = client.get("/api/status").json()["routine"]
    assert {k: r[k] for k in ("wake_time", "training_time", "weight_kg")} == {"wake_time": "06:30", "training_time": "17:00", "weight_kg": 92}
    assert client.get("/api/coach/context/2026-11-24").json()["my_routine"]["wake_time"] == "06:30"
    from server import coach
    prompt = coach.system_prompt("offseason")
    assert "bedtime" in prompt and "Do NOT give meals" in prompt


def test_plan_starts_today_for_today(client):
    # The test "today" is 2026-11-24: in the morning I want a plan for today, for older days from the day after.
    assert client.get("/api/coach/context/2026-11-24").json()["plan_starts"] == "2026-11-24"
    ctx = client.get("/api/coach/context/2026-11-22").json()
    assert ctx["plan_starts"] == "2026-11-23"
    assert ctx["my_schedule_next_7_days"][0]["date"] == "2026-11-23"


def test_sync_due_only_when_connected_and_old(client, monkeypatch):
    from server import db, main
    assert main.sync_due() is False
    db.set_setting("whoop_tokens", {"access_token": "x", "refresh_token": "y", "expires_at": 0})
    assert main.sync_due() is True
    db.set_setting("last_sync", main.now_local()[:16])
    assert main.sync_due() is False


def test_gym_and_cardio_on_one_day(client):
    from server import coach, whoop
    r = client.put("/api/schedule", json=[{"weekday": 0, "activity": "gym+cardio"}])
    assert r.status_code == 200 and r.json()[0]["activity"] == "gym+cardio"
    whoop._store({"2026-11-25": {"date": "2026-11-25", "recovery": 60, "strain": 14.0}}, [
        {"id": "g1", "date": "2026-11-25", "start": "2026-11-25T17:00:00", "end_time": None, "sport_name": "Weightlifting",
         "strain": 9.0, "avg_hr": 120, "max_hr": 160, "kilojoule": None, "distance_m": None, "tag": "gym", "note": "", "source": "whoop"},
        {"id": "c1", "date": "2026-11-25", "start": "2026-11-25T18:15:00", "end_time": None, "sport_name": "Running",
         "strain": 8.0, "avg_hr": 150, "max_hr": 170, "kilojoule": None, "distance_m": 5000, "tag": "cardio", "note": "", "source": "whoop"}])
    assert client.get("/api/day/2026-11-25").json()["day"]["type"] == "gym+cardio"
    day = coach.PlanDay(date="2026-11-30", weekday="Mon", type="gym+cardio", title="Gym + easy run", details="Gym first.",
                        exercises=[coach.Exercise(name="Squat", sets=3, reps="5")],
                        run=coach.Run(distance_km=4, pace_min_per_km="6:15", kind="easy run"),
                        bedtime="22:30", wake_time="07:00")
    assert day.run and day.exercises


def test_training_profile_reaches_the_coach(client):
    assert "power rack" in client.get("/api/profile").json()["equipment"]  # default: my gym from the photos
    body = {"goal": "stronger for rugby", "equipment": "squat rack, dumbbells", "experience": "squat 140x5",
            "injuries": "", "cardio": "treadmill", "session_minutes": 75}
    assert client.put("/api/profile", json=body).status_code == 200
    assert client.put("/api/profile", json={**body, "session_minutes": 5}).status_code == 400
    ctx = client.get("/api/coach/context/2026-11-24").json()
    assert ctx["my_training_profile"]["equipment"] == "squat rack, dumbbells"
    assert ctx["my_training_profile"]["session_minutes"] == 75


def test_page_always_loads_the_current_script(client):
    r = client.get("/")
    assert r.headers["cache-control"] == "no-cache"
    from server import main
    assert f"/static/app.js?v={main.ASSET_VERSION}" in r.text
    assert f"/static/style.css?v={main.ASSET_VERSION}" in r.text


def test_hard_days_show_the_mornings_they_are_based_on(client):
    h = client.get("/api/day/2026-11-24").json()["after_hard_days"]
    rows = [v for label in ("1_day_after", "2_days_after") for v in h[label].values()]
    assert rows and all(len(v["mornings"]) == min(v["times"], 5) for v in rows)
    m = rows[0]["mornings"][0]
    assert set(m) == {"date", "recovery"}


def test_first_sync_gets_whole_history_then_only_recent(client, monkeypatch):
    from server import db, whoop
    starts = []
    monkeypatch.setattr(whoop, "_get_all", lambda path, start: starts.append(start) or [])
    assert whoop.sync()["full_history"] is True
    assert min(starts).year == 2015
    starts.clear()
    assert whoop.sync()["full_history"] is False
    assert min(starts).year >= 2026


def test_strain_summary_counts_hard_days(client):
    s = client.get("/api/strain-summary").json()
    assert s["days_with_strain"] > 100
    assert s["at_least"]["15"] >= s["at_least"]["16"] >= s["at_least"]["17"] > 0


def test_meals_follow_where_i_live(client):
    # Until I choose, the food region follows the time zone: Seoul -> Korea.
    client.put("/api/settings", json={"timezone": "Asia/Seoul"})
    assert client.get("/api/status").json()["routine"]["food_region"] == "Korea"
    client.put("/api/settings", json={"timezone": "Europe/Amsterdam"})
    assert client.get("/api/status").json()["routine"]["food_region"] == "Netherlands"
    assert client.put("/api/settings", json={"food_region": "Mars"}).status_code == 400
    client.put("/api/settings", json={"food_region": "Korea", "food_notes": "no fish"})
    ctx = client.get("/api/coach/context/2026-11-24").json()["my_routine"]
    assert ctx["food_region"] == "Korea" and ctx["food_notes"] == "no fish"
    from server import coach
    prompt = coach.system_prompt("offseason")
    # food is no longer part of the plan; it is in the Food card ("What should I still eat?")
    assert "training plan only" in prompt and "Coupang" not in prompt and "target_strain" in prompt


def test_macro_targets_from_weight_and_day_type(client, monkeypatch):
    from server import coach, main, nutrition
    assert client.get("/api/status").json()["macro_targets"] == {}
    client.put("/api/settings", json={"weight_kg": 90})
    t = client.get("/api/status").json()["macro_targets"]
    assert t["gym"] == {"protein_g": 180, "carbs_g": 405, "fat_g": 81, "kcal": 3070}
    assert t["rest"]["carbs_g"] < t["gym"]["carbs_g"] < t["gym+cardio"]["carbs_g"]
    # Every saved plan day gets the exact targets for its type, computed by the app.
    fake = coach.CoachPlan(readiness="green", headline="h", insight="i", data_gaps=[],
                           plan=[coach.PlanDay(date="2026-11-25", weekday="Wed", type="rest", title="Rest", details="d",
                                               bedtime="22:30", wake_time="07:00")])
    monkeypatch.setattr(main.coach, "make_plan", lambda ctx, lang, season: (fake, "claude-opus-5-5"))
    p = client.post("/api/coach", json={"date": "2026-11-24"}).json()
    assert p["plan"][0]["macros"] == nutrition.targets(90, "rest")
    assert "shopping_list" not in p and "food_at_home" not in client.get("/api/coach/context/2026-11-24").json()


def test_food_log_shows_what_is_left_today(client, monkeypatch):
    from server import coach, main
    client.put("/api/settings", json={"weight_kg": 90})
    client.put("/api/schedule", json=[{"weekday": 1, "activity": "gym"}])  # 2026-11-24 is a Tuesday
    day = client.get("/api/food/2026-11-24").json()
    assert day["day_type"] == "gym" and day["remaining"]["protein"] == 180
    day = client.post("/api/food/2026-11-24", json={"food": "Chicken breast (cooked / ready pack)", "grams": 200}).json()
    assert day["totals"]["protein"] == 62 and day["remaining"]["protein"] == 118
    assert client.post("/api/food/2026-11-24", json={"food": "Pizza", "grams": 100}).status_code == 400
    # Free text goes through Claude (mocked here).
    monkeypatch.setattr(main.coach, "parse_food", lambda text: [
        coach.FoodItem(name="Eggs", grams=100, protein_g=12.6, carbs_g=0.7, fat_g=9.5)])
    day = client.post("/api/food/2026-11-24", json={"text": "2 eggs"}).json()
    assert len(day["eaten"]) == 2 and day["remaining"]["protein"] == 105
    client.delete(f"/api/food/entry/{day['eaten'][0]['id']}")
    assert len(client.get("/api/food/2026-11-24").json()["eaten"]) == 1
    monkeypatch.setattr(main.coach, "suggest_food", lambda *a: coach.FoodSuggestions(
        suggestions=[coach.FoodSuggestion(time="19:00", what="300 g rice + 150 g tuna", protein_g=45, carbs_g=84, fat_g=2)],
        note="ok"))
    assert client.post("/api/food/2026-11-24/suggest").json()["suggestions"][0]["time"] == "19:00"


def test_food_at_home_reaches_the_coach(client):
    assert client.get("/api/pantry").json() == {"items": {}, "other": ""}
    body = {"items": {"Chicken breast (cooked / ready pack)": 800, "White fish (cooked, e.g. cod, pollock)": None},
            "other": "kimchi"}
    assert client.put("/api/pantry", json=body).status_code == 200
    assert client.put("/api/pantry", json={"items": {"Pizza": 100}}).status_code == 400
    from server import main, nutrition
    home = nutrition.pantry_list(main.get_pantry())  # goes to "What should I still eat?"
    assert {"food": "Chicken breast (cooked / ready pack)", "grams": 800} in home
    assert {"food": "kimchi", "grams": None} in home


def test_whoop_numbers_are_rounded(client):
    from server import whoop
    whoop._store({"2026-11-25": {"date": "2026-11-25", "recovery": 61.7, "strain": 14.512912, "hrv": 55.4321}}, [])
    d = client.get("/api/day/2026-11-26").json()["day"]["yesterday"]
    assert d["strain"] == 14.5


def test_many_foods_and_my_own_product(client):
    foods = client.get("/api/foods").json()
    assert len(foods) >= 80 and any("Salmon" in f["name"] for f in foods)
    r = client.post("/api/foods", json={"name": "CU spicy chicken breast", "protein": 23, "carbs": 3, "fat": 2, "piece_g": 100})
    assert r.status_code == 200 and any(f["name"] == "CU spicy chicken breast" for f in r.json())
    assert client.post("/api/foods", json={"name": "Bad", "protein": 80, "carbs": 30, "fat": 10}).status_code == 400
    day = client.post("/api/food/2026-11-24", json={"food": "CU spicy chicken breast", "grams": 200}).json()
    assert day["totals"]["protein"] == 46


def test_coach_prompt_has_research_guidelines():
    from server import coach
    for season in ("rugby", "offseason"):
        text = coach.system_prompt(season)
        assert "Research guidelines" in text and "Schoenfeld" in text
    assert "principles" in coach.CoachPlan.model_fields


def test_status_has_asset_version_and_steak_cuts(client):
    st = client.get("/api/status").json()
    assert st["asset_version"] and f"app.js?v={st['asset_version']}" in client.get("/").text
    from server import nutrition
    lean = nutrition.FOODS["Steak, lean (sirloin / biefstuk, cooked)"]["per100"]
    assert lean[2] < nutrition.FOODS["Steak, ribeye (cooked, with fat)"]["per100"][2]


def test_gym_from_photos_is_used_when_equipment_empty(client):
    prof = client.get("/api/profile").json()
    assert "power rack" in prof["equipment"] and prof["gym_from_photos"] == prof["equipment"]
    client.put("/api/profile", json={"equipment": "only dumbbells"})
    prof = client.get("/api/profile").json()
    assert prof["equipment"] == "only dumbbells" and "power rack" in prof["gym_from_photos"]


def test_plan_runs_as_a_job_so_phones_do_not_time_out(client, monkeypatch):
    import time
    from server import coach, main
    fake = coach.CoachPlan(readiness="green", headline="Gym today", insight="x", data_gaps=[], plan=[])
    monkeypatch.setattr(main.coach, "make_plan", lambda ctx, lang, season: (fake, "claude-opus-5-5"))
    job = client.post("/api/coach/start", json={"date": "2026-11-22"}).json()["job"]
    for _ in range(50):
        st = client.get(f"/api/coach/job/{job}").json()
        if st["status"] != "working":
            break
        time.sleep(0.05)
    assert st["status"] == "done" and st["plan"]["headline"] == "Gym today"
    assert client.get(f"/api/coach/job/{job}").status_code == 404  # result handed out once

    monkeypatch.setattr(main.coach, "make_plan", lambda *a: (_ for _ in ()).throw(coach.CoachError("no key")))
    job = client.post("/api/coach/start", json={"date": "2026-11-22"}).json()["job"]
    for _ in range(50):
        st = client.get(f"/api/coach/job/{job}").json()
        if st["status"] != "working":
            break
        time.sleep(0.05)
    assert st == {"status": "error", "error": "no key"}
    assert client.post("/api/coach/start", json={"date": "1999-01-01"}).status_code == 400


def test_cut_off_answer_gives_a_readable_error(monkeypatch):
    import pytest
    from server import coach
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")

    class Final:
        def __init__(self, stop, bad=False):
            self.stop_reason, self.model, self._bad = stop, "claude-opus-5-5", bad

        @property
        def parsed_output(self):
            if self._bad:
                coach.CoachPlan.model_validate_json('{"readiness": "gre')  # raises ValidationError
            return "ok"

    def fake_client(final):
        class Stream:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def get_final_message(self): return final

        class Client:
            class beta:
                class messages:
                    @staticmethod
                    def stream(**kw):
                        assert kw["max_tokens"] == 64000
                        return Stream()
        return lambda: Client()

    for final in (Final("end_turn", bad=True), Final("max_tokens")):
        monkeypatch.setattr(coach.anthropic, "Anthropic", fake_client(final))
        with pytest.raises(coach.CoachError, match="cut off"):
            coach.make_plan({}, "English", "offseason")
    monkeypatch.setattr(coach.anthropic, "Anthropic", fake_client(Final("end_turn")))
    assert coach.make_plan({}, "English", "offseason") == ("ok", "claude-opus-5-5")


def _synthetic_whoop(n=600, seed=1, nights_out=0.0):
    """A known world: WHOOP scores recovery from the five signals vs normal; the signals
    tomorrow depend on today's signals and today's strain. SpO2/skin temp only in the 2nd half
    (like getting a WHOOP 4.0)."""
    import datetime as dt
    import random
    rnd = random.Random(seed)
    d0, days = dt.date(2024, 1, 1), {}
    hrv, rhr, resp, spo2, skin = 60.0, 52.0, 15.0, 96.5, 33.5
    hist = []
    for i in range(n):
        strain = rnd.uniform(4, 19)
        out = rnd.random() < nights_out  # a night out: awful numbers for one day, then back to normal
        shock = (-35, 9, 1.2, -0.5, 0.5) if out else (0, 0, 0, 0, 0)
        hrv, rhr, resp, spo2, skin = (v + s for v, s in zip((hrv, rhr, resp, spo2, skin), shock))
        hist.append((hrv, rhr, resp, spo2, skin))
        # like WHOOP: each signal compared with my own normal (30 days before)
        prev = hist[-31:-1] or hist[-1:]
        norm = [sum(h[j] for h in prev) / len(prev) for j in range(5)]
        rec = (58 + 1.2 * (hrv - norm[0]) - 1.5 * (rhr - norm[1]) - 6 * (resp - norm[2])
               + 2 * (spo2 - norm[3]) - 8 * (skin - norm[4]))
        days[(d0 + dt.timedelta(days=i)).isoformat()] = {
            "recovery": max(1, min(99, round(rec + rnd.gauss(0, 2)))), "strain": round(strain, 1),
            "hrv": round(hrv, 1), "rhr": round(rhr, 1), "respiratory_rate": round(resp, 2),
            "spo2": round(spo2, 1) if i >= n // 2 else None, "skin_temp": round(skin, 2) if i >= n // 2 else None,
            "sleep_hours": 7.5}
        hrv, rhr, resp, spo2, skin = (v - s for v, s in zip((hrv, rhr, resp, spo2, skin), shock))
        hrv = 60 + 0.5 * (hrv - 60) - 0.9 * (strain - 11) + rnd.gauss(0, 4)
        rhr = 52 + 0.5 * (rhr - 52) + 0.3 * (strain - 11) + rnd.gauss(0, 1)
        resp = 15 + 0.5 * (resp - 15) + 0.03 * (strain - 11) + rnd.gauss(0, 0.2)
        spo2 = 96.5 + rnd.gauss(0, 0.3)
        skin = 33.5 + 0.4 * (skin - 33.5) + 0.02 * (strain - 11) + rnd.gauss(0, 0.1)
    return days


def test_recovery_model_on_five_signals_is_tested_and_gradual():
    from server import model
    days = _synthetic_whoop()
    m = model.fit(days)
    assert m["first_day"].startswith("2024-01") and m["pairs"] > 500        # all history
    assert m["step1"]["typical_error"] < 4                                  # signals explain the score
    assert m["step1"]["weights"]["hrv"] > 0 and m["step1"]["weights"]["rhr"] < 0
    assert m["typical_error"] < m["baselines"]["same_as_today"]              # better than a simple guess
    assert m["per_strain_point"] < 0
    assert m["signals_available"]["skin_temp"] and m["signals_available"]["spo2"]
    last = max(days)
    table = model.options(m, days, last)["table"]
    exp = [r["expected"] for r in table]
    assert exp == sorted(exp, reverse=True) and exp[0] > exp[-1]            # more strain, lower recovery
    # gradual: one point more target recovery never moves the max strain by more than ~1.5
    prev = None
    for target in range(exp[-1] + 1, exp[0]):
        ms = model.options(m, days, last, target)["max_strain"]
        if prev is not None and ms is not None:
            assert 0 <= prev - ms <= 1.5
        prev = ms
    assert model.fit({k: days[k] for k in list(days)[:25]}) is None         # too little data
    assert "_fits" not in model.public(m)


def test_a_red_day_bounces_back_and_does_not_drag_tomorrow_down():
    """Like Nordin: 1% recovery after a night out, 88% the day after."""
    from server import model
    days = _synthetic_whoop(nights_out=0.05, seed=3)
    m = model.fit(days)
    red = m["after_red_days"]
    assert red["days"] >= 10 and red["actual"] > 50
    assert red["model"] > 45                                   # expects the bounce back
    assert red["model_error"] < red["same_as_today_error"] / 2
    assert m["typical_error"] < m["baselines"]["same_as_today"]
    assert "red days" in m["in_words"]
    last = max(days)
    h = model.from_history(days, last, days[last]["recovery"], 70)
    assert h["days"] >= 15 and 0 <= h["reached"] <= h["days"] and len(h["bands"]) == 3
    assert h["reached"] == 0 or h["strain_median"] <= h["strain_high"]
    assert all(r["date"] < last for r in model.next_rows(days)[:1])


def _noisy_whoop(n=500, seed=2, per_point=-0.8):
    """Like real WHOOP data: next-day recovery jumps around ±17% (sleep, stress...), strain
    today only moves it a little (per_point per strain point)."""
    import random
    days = _synthetic_whoop(n, seed)
    rnd, keys = random.Random(seed), sorted(days)
    for k in keys:
        days[k]["strain"] = round(min(20, max(3, rnd.gauss(12, 3.5))), 1)
    for prev, k in zip(keys, keys[1:]):
        days[k]["recovery"] = max(1, min(99, round(58 + per_point * (days[prev]["strain"] - 12) + rnd.gauss(0, 17))))
    return days


def test_strain_limit_comes_from_real_mornings_not_the_average():
    """Nordin: the max strain for a green morning was far too strict. Inverting the average
    prediction said 'out of reach even with a rest day', while he still wakes up green on about
    a third of his days, hard or easy."""
    from server import model
    days = _noisy_whoop()
    last = max(days)
    m = model.fit(days)
    old = model.options(m, days, last, 67)["max_strain"]
    new = model.strain_limit(days, last, 60, 67)
    assert old is None or old < 8
    assert new["max_strain"] >= 12 and new["easy_strain"] <= new["max_strain"] <= new["top_strain"]
    assert (new["chance_easy"] - new["chance_at_max"] <= 15 or new["chance_at_max"] >= 50
            or new["max_strain"] == new["proven_strain"])
    assert sum(b["days"] for b in new["bands"]) == new["days"]
    assert all(b["reached"] <= b["days"] for b in new["bands"])
    # a lower target never gives a lower limit
    assert model.strain_limit(days, last, 60, 50)["max_strain"] >= new["max_strain"] - 0.5
    # where strain really hurts, the limit stays honest and low
    strong = model.strain_limit(_synthetic_whoop(), max(_synthetic_whoop()), 60, 67)
    assert strong["max_strain"] < 10 and strong["test"]["model"] < strong["test"]["usual_chance"]
    assert model.strain_limit({k: days[k] for k in sorted(days)[:20]}, last, 60, 67) is None


def test_my_recent_green_mornings_after_hard_days_raise_the_limit():
    """Nordin (15 Dec): green this week after high strain, yet the card said max 7.5 for 75%.
    What he really did in the last 3 weeks counts as proof (twice, so not one lucky day)."""
    from server import model
    days = _synthetic_whoop()                      # a world where strain really hurts
    keys = sorted(days)
    last = keys[-1]
    before = model.strain_limit(days, last, 70, 75)
    for k, strain in zip(keys[-6:-1:2], (15.2, 14.1, 16.0)):    # 3 hard days, green the next morning
        days[k]["strain"] = strain
        days[model._shift(k, 1)]["recovery"] = 82
    after = model.strain_limit(days, last, 70, 75)
    assert after["proven_strain"] == 15.0 and after["max_strain"] >= 15.0 > before["max_strain"]
    assert len(after["recent_hits"]) >= 3 and after["fitted_max_strain"] < after["max_strain"]


def test_daily_plan_uses_the_model_and_target(client, monkeypatch):
    from server import coach, main
    seen = {}
    day = coach.PlanDay(date="2026-11-24", weekday="Tue", type="gym", title="Upper", details="d",
                        bedtime="22:30", wake_time="07:30", target_strain=10)
    fake = coach.CoachPlan(readiness="green", headline="h", insight="i", data_gaps=[], plan=[day, day])
    monkeypatch.setattr(main.coach, "make_plan", lambda ctx, lang, season: (seen.update(ctx) or fake, "claude-opus-5-5"))
    body = {"date": "2026-11-24", "target_tomorrow": 70, "bedtime": "22:30", "wake_time": "07:30"}
    assert client.post("/api/coach", json={**body, "bedtime": "10pm"}).status_code == 400
    p = client.post("/api/coach", json=body).json()
    lim = seen["today_limit"]
    assert lim["target_tomorrow"] == 70 and lim["recovery_today_source"] == "measured"
    assert lim["history"] and lim["history"]["days"] > 0
    assert [r["strain"] for r in lim["strain_table"]][:2] == [4, 6]
    assert lim["max_strain_source"] == "my_real_days" and lim["max_strain"] == lim["chance"]["max_strain"]
    assert seen["my_sleep_plan"] == {"bedtime": "22:30", "wake_time": "07:30"} and "_fits" not in seen["my_recovery_model"]
    assert len(p["plan"]) == 1 and p["tomorrow"]["date"] == "2026-11-25"
    rm = client.get("/api/recovery-model/2026-11-24?target=60").json()
    assert rm["target_tomorrow"] == 60 and rm["limit"]["target_tomorrow"] == 60 and len(rm["evidence"]) == 5
    assert client.get("/api/recovery-model/2026-11-24").json()["target_tomorrow"] == 70  # saved for tomorrow


def test_old_database_gets_the_new_signal_columns(tmp_path, monkeypatch):
    import sqlite3
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE days (date TEXT PRIMARY KEY, recovery REAL, hrv REAL, rhr REAL, strain REAL, "
                  "sleep_hours REAL, sleep_performance REAL, source TEXT NOT NULL DEFAULT 'demo')")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DB_PATH", str(path))
    from server import db
    db.init_db()
    db.init_db()  # twice is fine
    with sqlite3.connect(path) as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(days)")}
    assert {"respiratory_rate", "spo2", "skin_temp"} <= cols


def test_log_past_food_afterwards(client):
    # 2026-11-24 is "today" in the tests: fill in a day I forgot.
    chicken = "Chicken breast (cooked / ready pack)"
    day = client.post("/api/food/2026-11-20", json={"food": chicken, "grams": 200, "time": "13:15"}).json()
    assert day["date"] == "2026-11-20" and day["eaten"][0]["time"] == "13:15"
    day = client.post("/api/food/2026-11-20", json={"food": chicken, "grams": 100}).json()
    assert day["eaten"][1]["time"] is None   # a past day without a time: unknown, not "now"
    assert client.get("/api/food/2026-11-24").json()["eaten"] == []
    assert client.post("/api/food/2026-11-25", json={"food": chicken, "grams": 100}).status_code == 400
    # fix the amount afterwards: macros scale with it
    e = day["eaten"][0]
    day = client.patch(f"/api/food/entry/{e['id']}", json={"grams": 100, "time": "12:30"}).json()
    assert day["totals"]["protein"] == 62 and day["eaten"][0]["time"] == "12:30"
    # same food as that day on another day, in one tap
    day = client.post("/api/food/2026-11-21/copy", json={"from_date": "2026-11-20"}).json()
    assert len(day["eaten"]) == 2 and day["totals"]["protein"] == 62
    assert client.post("/api/food/2026-11-22/copy", json={"from_date": "2026-11-01"}).status_code == 400


def test_log_past_training_afterwards(client):
    w = client.post("/api/workouts", json={"date": "2026-11-23", "tag": "gym", "time": "18:00", "minutes": 75,
                                           "note": "bench 100x5"}).json()
    assert w["source"] == "manual" and w["start"] == "2026-11-23T18:00:00" and w["end_time"] == "2026-11-23T19:15:00"
    assert any(x["id"] == w["id"] for x in client.get("/api/workouts?date=2026-11-23").json())
    assert client.get("/api/day/2026-11-23").json()["day"]["type"].startswith("gym")
    # the food target for that past day follows what I did
    client.put("/api/settings", json={"weight_kg": 90})
    assert client.get("/api/food/2026-11-23").json()["day_type"] in ("gym", "gym+cardio")
    st = {d["date"]: d for d in client.get("/api/log-status?n=7").json()}
    assert st["2026-11-23"]["sessions"] >= 1 and st["2026-11-18"]["food_entries"] == 0 and "2026-11-25" not in st
    assert client.post("/api/workouts", json={"date": "2026-11-23", "tag": "golf"}).status_code == 400
    assert client.post("/api/workouts", json={"date": "2026-11-30", "tag": "gym"}).status_code == 400
    # only my own sessions can be deleted; demo reset keeps them
    whoop_id = next(x["id"] for x in client.get("/api/workouts").json() if x["source"] != "manual")
    assert client.delete(f"/api/workouts/{whoop_id}").status_code == 400
    client.post("/api/demo/reset")
    assert any(x["id"] == w["id"] for x in client.get("/api/workouts?date=2026-11-23").json())
    assert client.delete(f"/api/workouts/{w['id']}").status_code == 200
    assert not any(x["id"] == w["id"] for x in client.get("/api/workouts?date=2026-11-23").json())


def _add_plan(date, title, target_strain, expected, target=None):
    import json as _json
    from server import db
    p = {"headline": "x", "plan": [{"date": date, "title": title, "type": "gym", "target_strain": target_strain,
                                     "exercises": [{"name": "Bench press"}, {"name": "Overhead press"}]}],
         "tomorrow": {"date": "x", "target": target, "expected_recovery": expected}}
    with db.session() as c:
        c.execute("INSERT INTO plans(date, created_at, model, plan_json) VALUES (?, ?, ?, ?)",
                  (date, date + "T08:00", "test", _json.dumps(p)))


def test_guess_muscles():
    from server.history import guess_muscles
    assert guess_muscles("bench 5x5 100 kg + OHP") == ["chest", "shoulders"]
    assert guess_muscles("heavy legs: squats 5x5") == ["legs"]
    assert guess_muscles("back squat 5x5") == ["legs"]
    assert guess_muscles("upper body") == ["chest", "shoulders", "back"]
    assert guess_muscles("full body, light") == ["full body"]
    assert guess_muscles("") == []


def test_history_shows_training_and_next_recovery(client):
    h = client.get("/api/history?n=10").json()
    assert "chest" in h["muscles"]
    days = h["days"]
    assert days[0]["date"] == "2026-11-24" and len(days) == 10
    sat = next(d for d in days if d["date"] == "2026-11-21")
    assert sat["type"] == "match" and sat["strain"] == 18.2 and sat["next_recovery"] == 38
    assert days[0]["next_recovery"] is None  # tomorrow has not happened yet


def test_muscle_tags_survive_and_are_used(client):
    w = client.post("/api/workouts", json={"date": "2026-11-23", "tag": "gym", "note": "bench",
                                           "muscles": ["shoulders", "chest"]}).json()
    assert w["muscles"] == "chest,shoulders"
    assert client.patch(f"/api/workouts/{w['id']}", json={"muscles": ["knees"]}).status_code == 400
    day = next(d for d in client.get("/api/history?n=3").json()["days"] if d["date"] == "2026-11-23")
    s = next(s for s in day["sessions"] if s["id"] == w["id"])
    assert s["muscles"] == ["chest", "shoulders"] and not s["muscles_guessed"]
    # Without my own tag, a gym session is guessed from the plan for that day.
    w2 = client.post("/api/workouts", json={"date": "2026-11-22", "tag": "gym"}).json()
    _add_plan("2026-11-22", "Gym, push", 12, 60, target=55)
    day = next(d for d in client.get("/api/history?n=3").json()["days"] if d["date"] == "2026-11-22")
    s = next(s for s in day["sessions"] if s["id"] == w2["id"])
    assert s["muscles"] == ["chest", "shoulders"] and s["muscles_guessed"]
    assert day["plan"]["expected_recovery"] == 60


def test_effect_before_and_after(client):
    e = client.get("/api/history/effect").json()
    assert e["start"] is None and e["caveat"]
    _add_plan("2026-11-20", "Gym", 12, 50, target=40)
    e = client.get("/api/history/effect").json()
    assert e["start"] == "2026-11-20" and e["start_source"] == "first plan"
    assert e["before"]["to"] == "2026-11-19" and e["after"]["from"] == "2026-11-20"
    assert e["plans"]["days_with_plan"] == 1 and e["plans"]["predictions_checked"] == 1
    assert "recovery" in e["change"]
    e = client.put("/api/history/start", json={"date": "2026-11-10"}).json()
    assert e["start"] == "2026-11-10" and e["start_source"] == "set by you"
    assert client.put("/api/history/start", json={}).json()["start"] == "2026-11-20"

def test_weekly_emart_list_fits_budget_and_macros(client):
    assert client.get("/api/shopping?budget=100000").status_code == 400  # no weight yet
    client.put("/api/settings", json={"weight_kg": 90})
    r = client.get("/api/shopping?budget=150000").json()
    assert r["fits"] and r["total"] <= 150000 and r["scale"] == 1.0
    assert all(r["coverage"][m] >= 100 for m in ("protein", "carbs"))
    assert {it["group"] for it in r["items"]} >= {"protein", "carbs", "veg", "fruit"}
    assert sum(it["cost"] for it in r["items"]) == r["total"]
    assert client.get("/api/shopping").json()["budget"] == 150000  # budget is remembered
    # small budget: list shrinks, protein is kept higher than carbs, and it says what the full list costs
    small = client.get("/api/shopping?budget=60000").json()
    assert small["scale"] < 1 and small["min_budget_full"] > 60000
    assert small["coverage"]["protein"] > small["coverage"]["carbs"]
    assert client.get("/api/shopping?budget=500").status_code == 400
    # food at home makes the list cheaper
    client.put("/api/pantry", json={"items": {"Chicken breast (cooked / ready pack)": 1500}, "other": ""})
    assert client.get("/api/shopping?budget=150000").json()["total"] < r["total"]
