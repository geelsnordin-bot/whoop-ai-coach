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



def test_recovery_model_uses_all_history_and_chains_the_plan():
    from server import model
    days = {}
    import datetime as dt
    d0 = dt.date(2025, 1, 1)
    # a known world: recovery tomorrow = 30 + 0.3 x recovery - 2 x strain + 5 x sleep (+ small noise)
    rec = 60.0
    for i in range(400):
        d = (d0 + dt.timedelta(days=i)).isoformat()
        strain, sleep = 6 + (i * 7) % 12, 6 + (i % 5) * 0.5
        days[d] = {"recovery": round(rec, 1), "strain": strain, "sleep_hours": sleep}
        nxt_sleep = 6 + ((i + 1) % 5) * 0.5
        rec = 30 + 0.3 * rec - 2 * strain + 5 * nxt_sleep + ((i * 13) % 5 - 2) * 0.5
    m = model.fit(days)
    assert m["pairs"] == 399 and m["first_day"] == "2025-01-01"  # whole history, not the last weeks
    assert abs(m["c"] + 2) < 0.2 and abs(m["d"] - 5) < 0.6 and m["typical_error"] < 3
    assert model.predict(m, 60, 18, 7) < model.predict(m, 60, 8, 7) < model.predict(m, 60, 8, 8.5)
    last = max(days)
    nxt = (dt.date.fromisoformat(last) + dt.timedelta(days=1)).isoformat()
    nxt2 = (dt.date.fromisoformat(last) + dt.timedelta(days=2)).isoformat()
    plan = {"plan": [{"date": nxt, "target_strain": 18, "bedtime": "22:00", "wake_time": "07:00"},
                     {"date": nxt2, "target_strain": 6, "bedtime": "22:00", "wake_time": "07:00"}]}
    out = model.fill_plan(plan, m, days)
    a, b = out["plan"]
    assert a["recovery_source"] == "model" and b["recovery_source"] == "model"
    assert b["expected_recovery"] == model.predict(m, a["expected_recovery"], 18, 9 * model.ASLEEP_SHARE)
    assert model.fit({k: days[k] for k in list(days)[:20]}) is None  # too little data


def test_recovery_target_gives_max_strain_day_before(client, monkeypatch):
    from server import model, coach, main
    m = {"a": 30.0, "b": 0.3, "c": -2.0, "d": 5.0, "usual_sleep_hours": 7.0}
    # 70 = 30 + 0.3*60 - 2*s + 5*8  ->  s = 9
    assert model.max_strain(m, 70, 60, 8) == 9.0
    assert model.max_strain(m, 99, 20, 5) == 0.0  # not reachable: rest
    lim = model.strain_limits(m, {"2026-12-12": 70}, {"2026-12-11": {"recovery": 60}})
    assert lim[0]["day_before"] == "2026-12-11" and lim[0]["max_strain_day_before"] == 9.0
    plan = {"plan": [{"date": "2026-12-11", "weekday": "Fri", "target_strain": 8, "bedtime": "22:00", "wake_time": "07:00"},
                     {"date": "2026-12-12", "weekday": "Sat", "target_strain": 6, "bedtime": "22:00", "wake_time": "07:00"}]}
    out = model.fill_plan(plan, m, {"2026-12-10": {"recovery": 60, "strain": 10}}, {"2026-12-12": 70})
    fri, sat = out["plan"]
    assert sat["target_recovery"] == 70 and fri["max_strain_for_target"]["target"] == 70
    assert fri["max_strain_for_target"]["max_strain"] == model.max_strain(m, 70, fri["expected_recovery"], 9 * model.ASLEEP_SHARE)



def test_daily_plan_from_target_and_planned_sleep(client, monkeypatch):
    from server import coach, main, model
    # the test "today" is 2026-11-24, so the plan is for today and the target is for 25 Nov
    seen = {}
    day = coach.PlanDay(date="2026-11-24", weekday="Tue", type="gym", title="Upper", details="d",
                        bedtime="22:30", wake_time="07:30", target_strain=10)
    fake = coach.CoachPlan(readiness="green", headline="h", insight="i", data_gaps=[], plan=[day, day])
    monkeypatch.setattr(main.coach, "make_plan", lambda ctx, lang, season: (seen.update(ctx) or fake, "claude-opus-5-5"))
    body = {"date": "2026-11-24", "target_tomorrow": 70, "bedtime": "22:30", "wake_time": "07:30"}
    assert client.post("/api/coach", json={**body, "bedtime": "10pm"}).status_code == 400
    p = client.post("/api/coach", json=body).json()
    lim = seen["today_limit"]
    assert lim["target_tomorrow"] == 70 and lim["planned_sleep_hours"] == round(9 * model.ASLEEP_SHARE, 1)
    m = seen["my_recovery_model"]
    assert lim["max_strain"] == model.max_strain(m, 70, lim["recovery_today"], lim["planned_sleep_hours"])
    assert len(p["plan"]) == 1 and p["today_limit"] == lim and p["tomorrow"]["date"] == "2026-11-25"
    assert client.get("/api/day/2026-11-24").json() is not None
    rm = client.get("/api/recovery-model/2026-11-24").json()
    assert rm["target_tomorrow"] == 70 and rm["plan_day"] == "2026-11-24" and len(rm["evidence"]) == 5
