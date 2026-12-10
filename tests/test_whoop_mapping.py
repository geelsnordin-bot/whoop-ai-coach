from server import whoop


def test_map_records_v2_shapes():
    cycles = [{"id": 1, "start": "2026-11-21T22:30:00.000Z", "end": "2026-11-22T22:00:00.000Z",
               "timezone_offset": "+01:00", "score_state": "SCORED", "score": {"strain": 9.3}}]
    recs = [{"cycle_id": 1, "sleep_id": "abc", "score_state": "SCORED",
             "score": {"recovery_score": 38, "resting_heart_rate": 60, "hrv_rmssd_milli": 31.2,
                       "spo2_percentage": 96.1, "skin_temp_celsius": 33.4}}]
    sleeps = [{"id": "abc", "cycle_id": 1, "nap": False, "score_state": "SCORED", "end": "2026-11-22T06:00:00.000Z",
               "timezone_offset": "+01:00",
               "score": {"sleep_performance_percentage": 71, "respiratory_rate": 15.2,
                         "stage_summary": {"total_in_bed_time_milli": 23_400_000, "total_awake_time_milli": 2_400_000}}}]
    wos = [{"id": "w1", "start": "2026-11-21T14:00:00.000Z", "end": "2026-11-21T15:30:00.000Z",
            "timezone_offset": "+01:00", "sport_name": "rugby", "score_state": "SCORED",
            "score": {"strain": 17.4, "average_heart_rate": 160, "max_heart_rate": 190, "kilojoule": 3000}}]
    days, w = whoop.map_records(cycles, recs, sleeps, wos)
    assert days["2026-11-22"] == {"date": "2026-11-22", "strain": 9.3, "recovery": 38, "hrv": 31.2, "rhr": 60,
                                  "sleep_hours": 5.83, "sleep_performance": 71,
                                  "spo2": 96.1, "skin_temp": 33.4, "respiratory_rate": 15.2}
    assert w[0]["date"] == "2026-11-21" and w[0]["tag"] == "rugby"


def test_guess_tag():
    assert whoop.guess_tag("Weightlifting") == "gym"
    assert whoop.guess_tag("Running") == "cardio"
    assert whoop.guess_tag("Rugby") == "rugby"
    assert whoop.guess_tag("Yoga") == "other"
