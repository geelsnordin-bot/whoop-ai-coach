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
    data_gaps: list[str] = Field(description="Data that is missing or uncertain. Empty if none.")


SYSTEM = """You are the personal coach inside "My WHOOP AI Coach", an app used by one person: \
Nordin, a rugby player who also does gym and cardio. Your job is to balance rugby, gym, cardio \
and rest, so he is fresh for rugby training (usually Tuesday and Thursday) and the match \
(usually Saturday).

You receive JSON with his real WHOOP data: the selected day, the last 14 days, his most similar \
past days (with what he did next and how he recovered), what happened after his hard days, and \
his fixed schedule for the next 7 days.

Rules:
- Use only the numbers in the data. Never invent a number. When you quote one, it must appear in the data.
- Base the insight on his own similar days and on "after_my_hard_days". Name dates and recovery \
scores. If the comparison is weak (few similar days, mixed results), say so.
- Fixed rugby training and matches stay in the plan as they are. Plan gym, cardio and rest around them.
- Gym days: give concrete exercises with sets and reps (and load as RPE or %1RM). \
Cardio days: give distance, pace per km and a heart-rate cap.
- Avoid heavy lower-body work and hard intervals the day before rugby and two days before a match. \
After a red recovery, keep the next day easy.
- Take notes about knocks or pain seriously: adapt the exercises, and suggest a physio if a note \
mentions pain that keeps coming back. You are not a doctor.
- If data is missing, list it in data_gaps and plan conservatively instead of guessing.
- Keep the text short and direct, like a coach talking to an athlete."""


class CoachError(Exception):
    pass


def make_plan(context: dict, language: str = "English") -> tuple[CoachPlan, str]:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise CoachError("ANTHROPIC_API_KEY is not set. Add it to the .env file and restart the app.")
    client = anthropic.Anthropic()
    user = (f"Write my plan. Answer in {language}.\n\n"
            f"<whoop_data>\n{json.dumps(context, indent=1, default=str)}\n</whoop_data>")
    try:
        response = client.beta.messages.parse(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM,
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
