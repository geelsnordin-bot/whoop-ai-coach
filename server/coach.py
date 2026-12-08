"""The AI coach: Claude turns my real numbers into a concrete plan."""
import json
import os
from typing import Literal, Optional

import anthropic
from pydantic import BaseModel, Field

MODEL = os.environ.get("COACH_MODEL", "claude-opus-5-5")


class Exercise(BaseModel):
    name: str
    sets: int
    reps: str = Field(description="Reps per set, e.g. '6', '8-10' or '45 s'")
    load: Optional[str] = Field(None, description="e.g. 'RPE 7', '70% 1RM', 'bodyweight'")


class Run(BaseModel):
    distance_km: float
    pace_min_per_km: str = Field(description="e.g. '6:00'")
    max_hr: Optional[int] = Field(None, description="Heart-rate cap in bpm")
    kind: str = Field(description="e.g. 'easy run', 'intervals 6x400 m', 'bike'")


class PlanDay(BaseModel):
    date: str
    weekday: str
    type: Literal["match", "rugby", "gym", "cardio", "rest", "recovery"]
    title: str = Field(description="Short title, e.g. 'Gym, upper body' or 'Easy run'")
    exercises: list[Exercise] = Field(default_factory=list, description="For gym days only")
    run: Optional[Run] = Field(None, description="For cardio days only")
    details: str = Field(description="One or two sentences: how hard, what to watch for")


class CoachPlan(BaseModel):
    readiness: Literal["green", "yellow", "red"]
    headline: str = Field(description="One sentence: what to do tomorrow")
    insight: str = Field(description="What my own past similar days show, quoting the real numbers and dates")
    plan: list[PlanDay] = Field(description="One entry per day for the next 7 days, starting tomorrow")
    target_check: str = Field(
        "", description="For each recovery target in my_recovery_targets: is it realistic, and what the plan "
        "does to reach it, based on my own past days. Empty string if there are no targets.")
    data_gaps: list[str] = Field(description="Data that is missing or uncertain. Empty if none.")


SEASON_TEXT = {
    "rugby": """He is in rugby season. Your job is to balance rugby, gym, cardio and rest, so he is \
fresh for rugby training and the match on the days in his schedule (usually Tuesday and Thursday \
training, Saturday match).""",
    "offseason": """He is in his off-season: he is living abroad without a rugby team, so there is no \
rugby training and no match. He trains gym and cardio on his own. Your job is to make him stronger \
and fitter for when he plays rugby again (strength, power, speed, conditioning), while he still \
recovers well. Do not plan rugby sessions or matches.""",
}

SCHEDULE_RULES = {
    "rugby": """- Fixed rugby training and matches in "my_schedule_next_7_days" stay in the plan as they are. \
Plan gym, cardio and rest around them.
- Avoid heavy lower-body work and hard intervals the day before rugby and two days before a match.""",
    "offseason": """- "my_schedule_next_7_days" shows the days he wants to do gym, cardio or rest ("free" = you decide). \
Keep those session types, but set how hard each one is from his recovery. Only swap a session for an \
easier one or rest when his recovery is red or his notes mention pain.
- Spread the load: no heavy lower-body gym the day before hard intervals, and at least one easy or rest day each week.""",
}

BASE = """You are the personal coach inside "My WHOOP AI Coach", an app used by one person: \
Nordin, a rugby player who also does gym and cardio. {season}

You receive JSON with his real WHOOP data: the selected day, the last 14 days, his most similar \
past days (with what he did next and how he recovered), what happened after his hard days, and \
his schedule for the next 7 days.

Rules:
- Use only the numbers in the data. Never invent a number. When you quote one, it must appear in the data.
- Base the insight on his own similar days and on "after_my_hard_days". Name dates and recovery \
scores. If the comparison is weak (few similar days, mixed results), say so. Past days may be from \
another season (with rugby); say so when that matters.
{schedule_rules}
- Gym days: give concrete exercises with sets and reps (and load as RPE or %1RM). \
Cardio days: give distance, pace per km and a heart-rate cap.
- After a red recovery, keep the next day easy.
- "my_recovery_targets" are the recovery scores he wants to wake up with on those days (usually because \
he wants to train hard then). They come before the schedule: plan the load on the days before so he is \
likely to reach them, using his similar days and "after_my_hard_days" as evidence. If a target looks \
unrealistic from his own data, say so and give the best plan anyway. "my_recent_target_results" shows how \
often recent targets were met; learn from the misses.
- Take notes about knocks or pain seriously: adapt the exercises, and suggest a physio if a note \
mentions pain that keeps coming back. You are not a doctor.
- If data is missing, list it in data_gaps and plan conservatively instead of guessing.
- Keep the text short and direct, like a coach talking to an athlete."""


def system_prompt(season: str = "rugby") -> str:
    season = season if season in SEASON_TEXT else "rugby"
    return BASE.format(season=SEASON_TEXT[season], schedule_rules=SCHEDULE_RULES[season])


class CoachError(Exception):
    pass


def make_plan(context: dict, language: str = "English", season: str = "rugby") -> tuple[CoachPlan, str]:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise CoachError("ANTHROPIC_API_KEY is not set. Add it to the .env file and restart the app.")
    client = anthropic.Anthropic()
    user = (f"Write my plan. Answer in {language}.\n\n"
            f"<whoop_data>\n{json.dumps(context, indent=1, default=str)}\n</whoop_data>")
    try:
        response = client.beta.messages.parse(
            model=MODEL,
            max_tokens=16000,
            system=system_prompt(season),
            output_config={"effort": "high"},
            # If Claude declines for a safety reason, the API retries on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": user}],
            output_format=CoachPlan,
        )
    except anthropic.AuthenticationError as e:
        raise CoachError("The Anthropic API key is invalid.") from e
    except anthropic.RateLimitError as e:
        raise CoachError("Too many requests to Claude right now. Try again in a minute.") from e
    except anthropic.APIStatusError as e:
        raise CoachError(f"Claude API error ({e.status_code}): {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise CoachError("Could not reach the Claude API. Check your internet connection.") from e

    if response.stop_reason == "refusal":
        raise CoachError("Claude declined to answer this request.")
    if response.stop_reason == "max_tokens" or response.parsed_output is None:
        raise CoachError("Claude's answer was cut off. Try again.")
    return response.parsed_output, response.model
