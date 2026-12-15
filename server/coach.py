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
    type: Literal["match", "rugby", "gym", "cardio", "gym+cardio", "rest", "recovery"]
    title: str = Field(description="Short title, e.g. 'Gym, upper body' or 'Easy run'")
    exercises: list[Exercise] = Field(default_factory=list, description="For gym and gym+cardio days")
    run: Optional[Run] = Field(None, description="For cardio and gym+cardio days")
    details: str = Field(description="One short sentence (max ~15 words): the one thing to watch today")
    bedtime: str = Field(description="When to go to bed the evening of this day, e.g. '22:45'")
    wake_time: str = Field(description="When to get up this day, e.g. '07:00'")
    target_strain: Optional[float] = Field(
        None, description="WHOOP day strain (0-21) to aim for on this day, e.g. 14.5")
    expected_recovery: Optional[int] = Field(
        None, description="Leave empty: the app fills it in with his recovery model")


class CoachPlan(BaseModel):
    readiness: Literal["green", "yellow", "red"]
    headline: str = Field(description="One sentence: what to do on the first plan day")
    insight: str = Field(description="What my own past similar days show, quoting the real numbers and dates")
    plan: list[PlanDay] = Field(description="Exactly one entry: the training for the day in plan_starts")
    target_check: str = Field(
        "", description="For each recovery target in my_recovery_targets: is it realistic, and what the plan "
        "does to reach it, based on my own past days. Empty string if there are no targets.")
    principles: list[str] = Field(
        default_factory=list, description="2-4 training or recovery principles from the research guidelines "
        "that shaped today's plan, each as 'what I did and why (source)', e.g. 'Gym before the run "
        "on gym+cardio days (Schumann 2022)'")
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
    "offseason": """- "my_schedule_next_7_days" shows the days he wants to do gym, cardio, gym+cardio or rest ("free" = you decide). \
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
- Plan ONE day only: the day in "plan_starts" (usually today). The schedule and targets for the coming \
days are context, but write out only that one day.
- "today_limit" comes from his own recovery model (built on his five WHOOP signals: HRV, resting HR, \
respiratory rate, SpO2 and skin temperature, fitted on all his history). It gives the recovery he wants \
tomorrow, "strain_table" (the model's AVERAGE expected recovery tomorrow for each strain today) and "max_strain". \
"max_strain" comes from "today_limit.chance": learned from his real next mornings, his chance of waking up with \
the target after each strain (chance.table), compared with an easy day (chance_easy). max_strain is the highest \
strain where that chance stays within 15 points of an easy day or is still 50%+ (recent weeks weigh more), and \
never lower than "proven_strain": the 2nd-hardest strain after which he really woke up with the target in the \
last 3 weeks ("recent_hits"). When proven_strain set the limit, say that his own recent days show it. Tomorrow's recovery depends far \
more on sleep than on strain, so do not treat the average in strain_table as a hard limit; when you explain the \
limit, quote the chance (e.g. "about 45% chance of green, 50% on a rest day"). Keep target_strain at or below max_strain (aim a little under it) \
and choose the session so it fits: about strain 6-9 is easy cardio or light technique, 10-13 a normal gym \
session, 14-16 a hard gym session or gym + easy run, 17+ a very hard day. If max_strain is null or very low \
(under about 6), plan rest or mobility and say the target is ambitious. "today_limit.history" is not a \
model but his own past: days that started with a recovery like today, how many of them still reached the \
target the next morning, and the strain on those days (strain_median, strain_high). If today_limit is null, use his \
recovery and the schedule. Use "my_sleep_plan" (bedtime and wake-up time) as given when it is filled in.
- Use only the numbers in the data. Never invent a number. When you quote one, it must appear in the data.
- Base the insight on his own similar days and on "after_my_hard_days". Name dates and recovery \
scores. If the comparison is weak (few similar days, mixed results), say so. Past days may be from \
another season (with rugby); say so when that matters.
{schedule_rules}
- Gym days: give concrete exercises with sets and reps (and load as RPE or %1RM). \
Cardio days: give distance, pace per km and a heart-rate cap.
- "my_training_profile" is his goal, the equipment in his gym, his experience and current lifts, \
injuries and the cardio he can do. Only plan exercises that his equipment allows: name the exact \
station or machine from the list (e.g. "power rack: back squat", "lat pulldown machine") and never \
prescribe a machine that is not in it (if a leg press is not listed, use squats or lunges instead). If the \
equipment list is empty, use common gym equipment and say in data_gaps that it is missing. Set loads from his \
current lifts when given, fit each gym session in "session_minutes", and work around his injuries. \
Think in a weekly program (balance push, pull, legs and core; look at last_14_days (muscles_trained per day, his own tags) and earlier \
sessions to see what is due) and progress instead of starting over, but write out only today.
- He often does gym AND cardio on the same day ("gym+cardio" in his schedule): give both the \
exercises and the run, say which comes first (usually gym first, then cardio, unless the cardio is \
the key session), and count both in the day's load. Keep the cardio easy after heavy legs, and keep \
the gym short or light when the cardio is intervals.
- The plan starts on "plan_starts". When that is the selected day itself, it is today: he has \
this morning's recovery and has not trained yet, unless "selected_day.workouts" already lists a \
session, so plan the rest of today.
- After a red recovery, keep the next day easy.
- "my_recovery_targets" are the recovery scores he wants to wake up with on those days (usually because \
he wants to train hard then). They come before the schedule: plan the load on the days before so he is \
likely to reach them, using his similar days and "after_my_hard_days" as evidence. If a target looks \
unrealistic from his own data, say so and give the best plan anyway. "my_recent_target_results" shows how \
often recent targets were met; learn from the misses.
- Take notes about knocks or pain seriously: adapt the exercises, and suggest a physio if a note \
mentions pain that keeps coming back. You are not a doctor.
- Sleep: give each day a bedtime and wake-up time. Start from "my_routine" (usual wake-up time) and \
his real sleep hours; look in his own data for how much sleep came before his green days. Go to bed \
earlier before recovery targets and hard sessions, and keep the times regular (within about 30 minutes).
- Strain: give the day a "target_strain" (WHOOP day strain, 0-21) that fits the session. Leave \
"expected_recovery" empty: the app fills it in from "my_recovery_model" ("in_words" explains it in one \
sentence; quote it if it helps). If the model is null (too little data), say so in data_gaps.
- This is a training plan only. Do NOT give meals, macros, a shopping list or food advice: he logs \
his food separately in the app.
- If data is missing, list it in data_gaps and plan conservatively instead of guessing.
- Keep the text short and direct, like a coach talking to an athlete.

Research guidelines (use these as defaults; his own data comes first when it clearly disagrees, \
and say so). In "principles", name the 2-4 that shaped today, with the short source:
- Volume: about 10-20 hard sets per muscle group per week, spread over at least 2 sessions per \
muscle (Schoenfeld, Ogborn & Krieger 2017; ACSM 2009 progression models).
- Intensity: strength work mostly 3-6 reps at about 80-90% of 1RM, muscle work 6-12 reps, most sets \
stopped 1-3 reps before failure (RIR 1-3); use his 1RMs to give kilos (ACSM 2009; Helms et al. 2016).
- Progression: add a little load or reps week to week when the last session went well; plan a lighter \
week (about half the sets) every 4-6 weeks or when recovery stays low for several days \
(Bell et al. 2023 deload consensus).
- Gym + cardio: they combine fine for strength and muscle; the interference is mainly on explosive \
power and with lots of running. Do the key session first, keep easy runs easy, and when possible keep \
about 6 hours or more between hard legs and hard intervals, or put them on different days \
(Schumann et al. 2022; Robineau et al. 2016).
- Cardio: most running easy (can talk, about 70-80% of max HR), 1-2 harder interval sessions a week.
- HRV and recovery: if HRV is clearly below his own baseline and recovery is low, lower the intensity \
that day instead of skipping everything; train hard on days with normal or high HRV \
(Plews et al. 2013; Javaloyes et al. 2019).
- Sleep: aim for 7-9 hours, regular times, more before hard days and after hard matches or sessions \
(Walsh et al. 2021 sleep and the athlete consensus)."""


def system_prompt(season: str = "rugby") -> str:
    season = season if season in SEASON_TEXT else "rugby"
    return BASE.format(season=SEASON_TEXT[season], schedule_rules=SCHEDULE_RULES[season])


class CoachError(Exception):
    pass


def _ask(system: str, user: str, output_format, effort: str, max_tokens: int = 16000):
    """One structured call to Claude; turns API problems into a readable CoachError.

    Streams the answer: a full week plan (with Claude's thinking) can need tens of thousands
    of tokens, and streaming keeps such a long request from timing out."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise CoachError("ANTHROPIC_API_KEY is not set. Add it to the .env file and restart the app.")
    client = anthropic.Anthropic()
    try:
        with client.beta.messages.stream(
            model=MODEL,
            max_tokens=max_tokens,
            system=system,
            output_config={"effort": effort},
            # If Claude declines for a safety reason, the API retries on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": user}],
            output_format=output_format,
        ) as stream:
            response = stream.get_final_message()
            parsed = response.parsed_output if response.stop_reason != "max_tokens" else None
    except anthropic.AuthenticationError as e:
        raise CoachError("The Anthropic API key is invalid.") from e
    except anthropic.RateLimitError as e:
        raise CoachError("Too many requests to Claude right now. Try again in a minute.") from e
    except anthropic.APIStatusError as e:
        raise CoachError(f"Claude API error ({e.status_code}): {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise CoachError("Could not reach the Claude API. Check your internet connection.") from e
    except ValueError as e:  # pydantic ValidationError: the JSON was cut off or malformed
        raise CoachError("Claude's answer was cut off or incomplete. Try again.") from e

    if response.stop_reason == "refusal":
        raise CoachError("Claude declined to answer this request.")
    if response.stop_reason == "max_tokens" or parsed is None:
        raise CoachError("Claude's answer was cut off. Try again.")
    return parsed, response.model


def make_plan(context: dict, language: str = "English", season: str = "rugby") -> tuple[CoachPlan, str]:
    user = (f"Write my plan. Answer in {language}.\n\n"
            f"<whoop_data>\n{json.dumps(context, indent=1, default=str)}\n</whoop_data>")
    return _ask(system_prompt(season), user, CoachPlan, effort="high", max_tokens=64000)


# ---- food log -------------------------------------------------------------------

class FoodItem(BaseModel):
    name: str = Field(description="Short name, e.g. 'Eggs' or 'Cooked white rice'")
    grams: float = Field(description="Estimated amount in grams (or ml for drinks)")
    protein_g: float
    carbs_g: float
    fat_g: float


class FoodParse(BaseModel):
    items: list[FoodItem]


FOOD_SYSTEM = """You turn a short description of what someone ate into food items with \
estimated grams and macros (protein, carbs, fat in grams). Use normal nutrition values for \
the food as sold in Korea when it matters (e.g. a convenience-store chicken breast pack is \
about 100 g, a bowl of cooked rice (hetbahn) about 210 g, an egg about 50 g). When an amount \
is not given, use one normal portion. Round to whole grams. Use USDA FoodData Central values. \
When the cut or type matters and is not given (steak, beef, pork, fish, yogurt, milk), assume the \
common lean version (e.g. steak = sirloin, about 30 g protein and 6 g fat per 100 g cooked) and \
put that assumption in the name, e.g. 'Steak (assumed lean sirloin)'."""


def parse_food(text: str) -> list[FoodItem]:
    parsed, _ = _ask(FOOD_SYSTEM, f"I ate: {text}", FoodParse, effort="low", max_tokens=4000)
    return parsed.items


class FoodSuggestion(BaseModel):
    time: str = Field(description="When to eat it, e.g. '15:30' or 'after training'")
    what: str = Field(description="Concrete food with amounts, e.g. '200 g chicken breast + 300 g cooked rice'")
    protein_g: float
    carbs_g: float
    fat_g: float


class FoodSuggestions(BaseModel):
    suggestions: list[FoodSuggestion] = Field(description="2-4 meals or snacks for the rest of today")
    note: str = Field(description="One short sentence, e.g. what to watch for")


def suggest_food(remaining: dict, eaten: list[dict], routine: dict, now: str, language: str) -> FoodSuggestions:
    system = ("You are the nutrition side of a personal training coach for Nordin, who trains gym and "
              "cardio for strength, muscle and conditioning. You get the macros he still needs today, "
              "what he already ate and his routine (training time, food region, food notes). "
              "Suggest what he should still eat today to reach his remaining macros. "
              "Use cheap, simple foods he can buy where he lives (food_region): in Korea no Korean dishes, "
              "but budget groceries from Coupang, E-mart or Homeplus and convenience stores (GS25, CU, "
              "7-Eleven). Respect food_notes. Use what he has at home first (food_at_home in my_routine). "
              "Give concrete amounts in grams so the totals come close "
              "to the remaining macros; if almost nothing is left, suggest a small snack or nothing.")
    user = (f"Answer in {language}. Time now: {now}.\n"
            + json.dumps({"remaining_today": remaining, "eaten_today": eaten, "my_routine": routine},
                         indent=1, default=str))
    parsed, _ = _ask(system, user, FoodSuggestions, effort="low", max_tokens=4000)
    return parsed
