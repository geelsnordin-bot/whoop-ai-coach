# My WHOOP AI Coach

Nordin Geels · G20260447 · Data & AI final project

A personal dashboard that pulls my WHOOP data, lets me tag sessions as rugby, gym or
cardio, compares a day with my own similar past days, and asks Claude for a concrete
plan: exercises with sets and reps, run distance and pace, rest days, all around my
rugby schedule (training Tue + Thu, match Sat).

**Two seasons.** In *rugby season* the coach plans around fixed training and matches. In
*off-season / abroad* (right now I live in Korea without a rugby team) I set my own gym and
cardio days and the coach builds strength and fitness for when I play again. Switch in
**Settings → Season and place**; each season keeps its own week. The time zone is set there too.

**Filling in past days.** The **Log** tab lists the last 7, 14 or 30 days with what is logged
(training, kcal, protein) and what is missing. Tap a day to add the food and training for that
date afterwards: sessions without the WHOOP on, a meal time, a corrected amount, or one tap to
copy the previous day's food. Macro targets and the day type follow the chosen date.

Without keys the app runs on **demo data** (120 realistic days, including the example
from the proposal: Sat 21 Nov match with strain 18.2, Sun 22 Nov recovery 38%).

![Today screen](docs/screenshot-today.png)

*(Demo data. The plan in the screenshot is an example layout; real plans come from Claude.)*

---

## Online zetten met Render (aanbevolen)

De code staat op GitHub en Render draait hem gratis online. Je opent de app daarna
gewoon via een link, ook op je telefoon. Je hoeft niets te installeren.

1. Ga naar <https://render.com> en kies **Get Started → GitHub** om in te loggen met je
   GitHub-account. Geef Render toegang tot de repo `whoop-ai-coach`.
2. Kies **New → Blueprint** en selecteer `whoop-ai-coach`. Render leest `render.yaml` en
   maakt een web service plus een gratis Postgres-database aan.
3. Render vraagt om vier waarden:
   - `APP_PASSWORD`: een wachtwoord dat je zelf kiest. De app vraagt hierom bij het openen
     (gebruikersnaam maakt niet uit).
   - `ANTHROPIC_API_KEY`: zie Sleutel 1 hieronder.
   - `WHOOP_CLIENT_ID` en `WHOOP_CLIENT_SECRET`: zie Sleutel 2 hieronder. Heb je die nog
     niet, vul dan tijdelijk `x` in; de app draait dan op demodata.
4. Klik **Apply**. Na een paar minuten staat je app op een adres als
   `https://whoop-ai-coach.onrender.com` (het precieze adres staat bovenaan de service).
5. Zet dat adres plus `/auth/whoop/callback` als Redirect URL in je WHOOP developer app,
   bijvoorbeeld `https://whoop-ai-coach.onrender.com/auth/whoop/callback`.
6. Sleutels later aanpassen: Render → je service → **Environment**. De app start dan
   vanzelf opnieuw.

Goed om te weten over het gratis plan:
- Na 15 minuten zonder bezoek gaat de app slapen. De eerste keer openen duurt dan
  ongeveer een minuut.
- De gratis Postgres-database verloopt 30 dagen na het aanmaken. Dat is ruim genoeg tot
  15 december. Daarna kun je upgraden of de data opnieuw syncen vanuit WHOOP.
- Elke push naar GitHub zet automatisch een nieuwe versie online.

## Lokaal draaien (optioneel)

Je hebt Python 3.10 of nieuwer nodig.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
uvicorn server.main:app --reload --port 8000
```

Open daarna <http://localhost:8000>. Lokaal gebruikt de app een SQLite-bestand
(`data/coach.db`) en is de Redirect URL `http://localhost:8000/auth/whoop/callback`.

## Sleutel 1: Anthropic API key (voor de coach)

1. Ga naar <https://console.anthropic.com>, log in en zet wat tegoed op je account.
2. Kies **API Keys → Create Key** en kopieer de sleutel.
3. Zet hem in Render (of lokaal in `.env`) als `ANTHROPIC_API_KEY`.

## Sleutel 2: WHOOP developer app (voor je echte data)

1. Ga naar <https://developer-dashboard.whoop.com> en log in met je WHOOP-account.
2. Maak een team aan (als dat gevraagd wordt) en daarna **Create App**.
3. Vul in:
   - **Redirect URL:** `https://<jouw-app>.onrender.com/auth/whoop/callback`
     (lokaal: `http://localhost:8000/auth/whoop/callback`)
   - **Scopes:** `read:recovery`, `read:cycles`, `read:sleep`, `read:workout`, `read:profile` (en `offline` als het ertussen staat)
4. Zet **Client ID** en **Client Secret** in Render als `WHOOP_CLIENT_ID` en
   `WHOOP_CLIENT_SECRET` (lokaal: in `.env`).
5. Open de app en ga naar **Settings → Connect WHOOP**. De eerste sync haalt 120 dagen op en
   vervangt de demodata. Daarna: **Sync now** wanneer je wilt.

Zet sleutels nooit in de code of op GitHub. `.env` staat in `.gitignore`.

---

## How it works

```
WHOOP API ──► SQLite (days, workouts, my tags + notes, my week per season)
                 │
                 ├─► Dashboard: recovery, strain, sleep, HRV vs my 14-day baseline, trends
                 │
                 └─► analysis.py (plain Python, no AI)
                       • similar past days (recovery, HRV vs baseline, yesterday's strain,
                         sleep, day after a match) and what happened next
                       • after my hard days (strain ≥ 17): what I did 1 and 2 days later,
                         and my recovery the next morning
                       • data gaps
                            │
                            ▼
                     Claude API (claude-opus-5-5, structured output)
                       → readiness, headline, insight with real dates and numbers,
                         7-day plan (exercises/sets/reps, km/pace/HR cap), data gaps
```

Claude only gets my real numbers and is told never to invent one. If data is missing,
it lists it under "data gaps" and plans conservatively. The exact input is visible at
`/api/coach/context/<date>` (useful for the presentation).

Each plan can be rated 👍/👎 with a note. The **Plans** tab is the improvement log:
use it daily until 15 Dec and fix the worst problem each week.

### History: did the app help?

The **History** tab lists every day with what I trained (sport, strain and time from WHOOP)
and my recovery the next morning. WHOOP only knows the sport ("Weightlifting"), not the
muscles, so I tag muscle groups per session (chest, shoulders, back, arms, legs, core,
full body). Untagged gym sessions get a guess from the note or that day's plan, shown as a
dashed tag. The coach sees these tags in `last_14_days` to balance the week.

At the top it compares the time **before** I started with the app (same number of days,
at least 14) with the time **since** (start = my first plan, or a date I set): average
recovery, green/red days, HRV, resting HR, strain and sleep. For the plan days it shows how
far the predicted recovery was from the real one, how often I reached my recovery goal,
and the next-morning recovery on days I followed the plan (strain within ±2 of the target)
versus days I did not. This shows a change, not its cause. API: `/api/history`,
`/api/history/effect`.

The coach request turns on Anthropic's server-side fallback (`fallbacks: "default"`): if
the model declines a request for a safety reason, the API retries it on a fallback model.

### My recovery model

`server/model.py` is built on the five body signals WHOOP measures each night and uses for
the recovery score: **HRV, resting heart rate, respiratory rate, SpO2 and skin temperature**,
each compared with my own 30-day normal. Two steps, both fitted on **all** my history:

1. *Signals → recovery*: `recovery = a + w1·HRV + w2·RHR + w3·resp + w4·SpO2 + w5·skin temp` (vs normal).
2. *Today → tomorrow*: for each signal, `tomorrow = c + p·today + q·strain today + r·avg strain 7 days`.

The model gives tomorrow's *average* recovery for each strain today (shown as background).

**Max strain (14 Dec): from my real mornings, not from the average.** Taking the highest strain
whose *average* prediction still reaches the target was far too strict: night-to-night noise
(sleep, stress) is ±15–20%, so the average sits near my normal recovery and a green target looked
"out of reach even with a rest day", while I still wake up green on plenty of hard days. Now
`model.strain_limit` fits, on all my days, the **chance** of waking up with the target from strain
today and how today started (logistic regression, a red morning counted as 34% so a night out does
not carry over). Max strain = the hardest day where that chance is still 50%+ or at most 15 points
below an easy day (my 10th-percentile strain), never above strains I did often enough (95th
percentile). It is tested on later days against "always my usual chance", and the card shows how
many days I really reached the target per strain range.
15 Dec: recent weeks weigh more (half-life 45 days, old days keep at least 25%), and my own
proof wins: if in the last 3 weeks I woke up with the target twice after strain X or higher, the
limit is at least X.

Both steps are ridge regressions in plain Python; the penalty is chosen by rolling
cross-validation (always tested on later days). Trends → *My recovery model* shows the
test error next to two simple guesses ("same as today", "my 30-day average") and what really
happened after each strain range.

**One bad day does not carry over.** Recovery itself is never an input for tomorrow, only the
signals. The "normal" is the 30-day *median*, so one night out does not shift it, and today's
deviation can be capped (1, 1.5 or 2.5 SD, or no cap) before it predicts tomorrow; the cap is
picked by the same cross-validation. The card also shows the day after every red day (< 34%):
what really happened, what the model expected, and the "same as today" guess. SpO2 and skin temperature only exist from WHOOP 4.0 on;
before that they count as "normal".

### Science behind the coach

The coach prompt has a short block of evidence-based defaults. Nordin's own WHOOP data comes
first when it clearly disagrees. Each plan shows which principles it used under
"🔬 Why this plan (research)".

| Topic | Guideline in the prompt | Source |
|---|---|---|
| Training volume | ~10–20 hard sets per muscle per week, ≥ 2 sessions per muscle | Schoenfeld, Ogborn & Krieger (2017), *J Sports Sci* 35(11); ACSM (2009) Progression models, *Med Sci Sports Exerc* 41(3):687–708 |
| Intensity | Strength 3–6 reps ~80–90% 1RM, muscle 6–12 reps, 1–3 reps in reserve | ACSM (2009); Helms et al. (2016), *Strength Cond J* 38(4) |
| Deload | Lighter week every 4–6 weeks or when recovery stays low | Bell et al. (2023), *Sports Med Open* 9:87 (Delphi consensus) |
| Gym + cardio same day | Compatible for strength/muscle, interference mainly on explosive power; key session first, ~6 h between hard legs and intervals | Schumann et al. (2022), *Sports Med* 52:601–612; Robineau et al. (2016), *J Strength Cond Res* 30(3) |
| HRV-guided training | Lower intensity when HRV is clearly below baseline | Plews et al. (2013), *Sports Med* 43:773–781; Javaloyes et al. (2019), *Int J Sports Physiol Perform* 14(1) |
| Sleep | 7–9 h, regular times, more before/after hard days | Walsh et al. (2021), *Br J Sports Med* 55:356–368 |
| Protein | 1.6–2.2 g/kg/day, 20–40 g every 3–4 h | Jäger et al. (2017), *J Int Soc Sports Nutr* 14:20; Kerksick et al. (2017), *J Int Soc Sports Nutr* 14:33 |
| Carbohydrates | 3–5 g/kg light days, 5–7 g/kg hard days | Thomas, Erdman & Burke (2016), *Med Sci Sports Exerc* 48(3):543–568 |

The coach gives general training and food advice; it is not a doctor or dietitian.

### Project structure

| Path | What |
|---|---|
| `server/main.py` | FastAPI routes and the static dashboard |
| `server/db.py` | Schema and helpers: SQLite locally, Postgres when `DATABASE_URL` is set |
| `server/whoop.py` | WHOOP OAuth, token refresh, v2 API sync, auto-tagging |
| `server/analysis.py` | Baselines, similar days, after-hard-days pattern, data gaps |
| `server/history.py` | Training history per day, muscle-group tags, before/after the app |
| `server/coach.py` | Claude prompt and output schema |
| `server/demo_data.py` | Sample data generator |
| `static/` | Dashboard (HTML/CSS/JS, Chart.js vendored, works offline) |
| `tests/` | `python -m pytest` (set `TEST_DATABASE_URL` to also test on Postgres); runs on GitHub Actions |
| `render.yaml` | Render Blueprint: free web service + free Postgres |

### Settings (`.env`)

| Variable | Default |
|---|---|
| `ANTHROPIC_API_KEY` | none (coach disabled) |
| `COACH_MODEL` | `claude-opus-5-5` |
| `WHOOP_CLIENT_ID`, `WHOOP_CLIENT_SECRET` | none (demo data) |
| `WHOOP_REDIRECT_URI` | `<RENDER_EXTERNAL_URL>/auth/whoop/callback` on Render, else `http://localhost:8000/auth/whoop/callback` |
| `APP_PASSWORD` | none (no password; always set one online) |
| `DATABASE_URL` | none (SQLite) |
| `APP_TIMEZONE` | `Europe/Amsterdam` (render.yaml: `Asia/Seoul`); the time zone picked in Settings wins |
| `DB_PATH` | `data/coach.db` |
