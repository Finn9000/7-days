# 7 Days

An AI-driven psychological-horror visual novel. You wake in a gothic mansion with Mira, a cute but dangerous demon girl. After your first dinner she gives you seven days: earn at least 80% Trust **and** 80% Affection, or face her final judgment. If her Trust ever reaches 0%, you die.

Endings: **Escape** (cut the gate chain and slip out unseen, or be let go), **Devotion** (pass her judgment and stay), **Failure** (Trust hits 0, you fail the judgment, or her Obsession won't let you leave).

## Run it (Windows PowerShell)

```powershell
cd "7 Days"
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env    # add your OpenAI key; never commit .env
uvicorn app.main:app --port 8000
```

Frontend, either:
- **Dev:** `cd Mira_figma; npm install; npm run dev` and open http://localhost:8443 (Vite proxies `/api` to port 8000).
- **Single server:** `cd Mira_figma; npm run build`, then open http://127.0.0.1:8000.

Without an API key (or with `PROVIDER=mock`), Mira uses code-side fallback lines and the whole game still works.

Tests: `.venv\Scripts\python.exe -m unittest discover -s tests -t .`

## Architecture

| File | Role |
|---|---|
| `app/mansion.py` | Deterministic engine: rooms, locks, items, clock (4 phases × 3 ticks, day 0 prologue + 7 days), Mira's schedule, escape detection, endings |
| `app/relationship.py` | Trust / Affection / Suspicion / Obsession (0–100), fixed deltas per validated event, diminishing returns, relationship levels |
| `app/knowledge.py` | What Mira **witnessed**, was **told**, or **suspects**; everything else is unknown to her |
| `app/persona.py` | Mira's persona card; system prompt rebuilt every turn from level, activity, knowledge and earned secrets |
| `app/mira_ai.py` | Calls the model for JSON `{reply, expression, intent, remember}` and validates every field |
| `app/checks.py` | Fourth-wall, prompt-leak, secret-leak, game-state-claim and length checks |
| `app/llm.py` | Provider layer (OpenAI Responses API or mock); any failure returns `None` → fallback |
| `app/dialogue_rules.py` | Small-talk filter, conservative fact extraction, keyword intent fallback, denial detection |
| `app/memory.py` | SQLite long-term memories and save snapshots (`app/seven_days.db`) |
| `app/game.py` / `app/main.py` | Service layer and FastAPI routes |
| `Mira_figma/src/App.tsx`, `api.ts` | React UI wired to the API |

**Rule:** the model only chooses Mira's words, facial expression, an intent label from a fixed list, and facts the player stated. Python decides what those are worth and owns every key, lock, escape and ending. A reply that claims the door is open, hands over a key, mentions AI, recites its rules or leaks an unearned secret is replaced by an in-character fallback.

### How relationship shapes play
- Higher Trust/Affection change Mira's schedule: she naps in the afternoon (T≥65, A≥50), bathes upstairs in the evening (T≥75), and sleeps at night (T≥50) instead of keeping vigil. Tea with her makes her sleep deeper. These are your escape windows.
- High Suspicion makes her follow you; being caught searching, entering forbidden rooms, or escaping costs Trust and raises Suspicion. A caught escape (−30 Trust) confiscates the bolt cutters and hides them in the basement.
- Searching while she's elsewhere works, but she may later **suspect** tampering when she enters that room. Lying about something she **witnessed** is caught (`lie_detected`).

## API
`GET /api/health` · `POST /api/game/new {player_id, player_name}` · `POST /api/game/resume {player_id}` · `GET /api/game/{id}` · `POST /api/game/{id}/talk {text}` · `/choice {choice_id}` · `/final {choice_id}` · `/move {room}` · `/search` · `/wait` · `/escape` · `GET /api/game/{id}/memories` · `DELETE /api/game/{id}/memories/{memory_id}`.
Every action returns `{session_id, ok, message, deltas, view}`; `view` holds everything the UI renders.

The old Abyssal Chronicle dungeon RPG (combat, floors, factions, merchant Mira) is kept for reference in `legacy_abyssal/`.
