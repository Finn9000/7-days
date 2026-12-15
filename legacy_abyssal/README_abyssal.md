# Abyssal Chronicle
Browser RPG prototype using FastAPI, vanilla HTML/CSS/JS, and OpenAI Responses API.

## Setup (Windows PowerShell)
```powershell
cd Abyssal_Chronicle
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```
Add your API key to `.env` (never share or commit it), then run `uvicorn app.main:app --reload` and open http://127.0.0.1:8000. Without a key the app uses mock AI.

## Structure
- `app/main.py`: FastAPI routes and in-memory sessions
- `app/ai.py`: OpenAI character generation and narration
- `app/engine.py`: deterministic combat, HP/MP, inventory and XP
- `app/templates/index.html`: UI
- `app/static/`: styling and browser logic

## Prototype limits
This remains a single-player prototype without account authentication, multiplayer, or party management. Active sessions are cached in memory for fast access, while the latest full expedition snapshot is persisted in SQLite and can be restored after a server restart. Python validates rewards and owns game mechanics.


## Dungeon exploration (expanded)
- Randomized 8-room connected floors with a live minimap and compass movement.
- Enemy rooms: Hollow Warden and Abyss Hound; combat starts on entry.
- Neutral NPC: Mira the Wayfarer, who trades a potion for 10 coins.
- Treasure chests: the Sealed Reliquary and Forgotten Armory.
- Collectible room items: Iron Shard and Moonstone.
- Chest/NPC/item interactions are handled by the Python engine.


## Next milestone features
- Randomized connected room layouts on each generated floor (three floors).
- NPC roles: merchant, healer, guide and mysterious traveler; per-NPC conversation memory.
- Quest tracking and rewards, including first-combat and Moonstone quests.
- Equipment slots for weapons and armor; equipped bonuses affect combat.
- Rarity-based chest loot: common through legendary.
- Enemy scaling by floor and a final boss with a two-phase combat transition.
- Floor descent with a small HP/MP recovery between floors.

The current build remains a single-process prototype with in-memory saves. For production, add SQLite persistence, per-player sessions, API rate limits, upload validation and server-side authentication.


## Persistent memory system
- Long-term memory is stored in SQLite (`app/abyssal_memory.db`) and keyed by a browser-generated player profile ID. It survives new expeditions and server restarts.
- The AI memory curator extracts durable in-world choices, promises, relationships, preferences, quest decisions and continuity facts. It is deliberately conservative and excludes ordinary small talk.
- Without an OpenAI API key, explicit choice phrases (for example "I promise", "I refuse", "I choose", "I spare", "remember that") are stored by a small fallback rule set. Full semantic extraction requires OpenAI.
- Short-term memory is held in the active server session: the latest 12 player/NPC/dungeon exchanges, plus up to 8 per NPC. It is used for casual details and current-scene continuity, then resets with a new expedition or server restart.
- NPC chat uses persistent player memories and recent NPC-specific conversation history. The Memory Archive in the UI allows players to inspect and delete long-term memories.
- The browser stores a random player profile ID and active session ID in localStorage so the same player can return to their memory profile. New Expedition clears only the active session, not the long-term memory profile.

For production, add accounts/authentication and bind the player profile ID to a verified user rather than trusting a browser-generated ID. SQLite is suitable for a single-server prototype; use managed PostgreSQL for multi-instance deployment.

## Milestone 4 — Living World & Persistent Player Profiles
- **Full expedition saves:** SQLite stores the complete player/game state after actions, movement, combat, equipment changes, conversations, floor transitions, portrait uploads and quest acceptance. The browser can resume after a server restart.
- **NPC relationships:** Each NPC has persistent affinity, trust and hostility scores plus a relationship status (`stranger`, `wary`, `friend`, `trusted`, `hostile`). Dialogue receives these scores and adjusts tone; explicit positive and negative language changes relationship values.
- **Character portraits:** Upload PNG/JPG/WEBP portraits (5 MB max). When OpenAI is configured, the vision-capable Responses API produces a short visual description for character continuity. Without an API key, the portrait still uploads and displays.
- **Dynamic quests:** NPCs can offer AI-written side quests personalized using player memories and prior quest history. Generated objectives are restricted to the engine-supported enemy-defeat objective; rewards are validated and bounded.
- **Expanded dungeon:** Floors now include trap and shrine events and the descent limit is extended to five floors.

### Persistence and deployment notes
SQLite saves are suitable for a single-server deployment. The browser-generated player ID is a prototype identifier, not authentication; production must bind saves to authenticated accounts, add CSRF/rate limiting and use shared persistent storage for multi-instance hosting. Portrait files are stored under `app/static/portraits/`. AI visual interpretation and dynamic quest flavor require a valid OpenAI API key. Relationship score changes currently use transparent keyword rules; richer action classification can be added later.

## Milestone 5 — Emergent World Simulation

- The world clock advances with player actions and tracks day, time phase, and abyssal threat.
- Three factions (Gloam Wardens, Drowned Choir, Hollow Market) maintain influence and stances.
- Faction support/opposition choices change influence, player standing, and threat.
- Regional events are recorded in the expedition save; examples include patrols, cult rituals, caravans, and rift surges.
- NPCs have tracked locations and can relocate between eligible rooms on simulation turns.
- World state is embedded in the existing SQLite expedition save, so it resumes with the expedition.

The simulation is turn-based: it advances when the player acts, rather than running a background real-time process. NPC movement and faction drift are intentionally lightweight prototype systems; NPC combat/death, autonomous faction warfare, and offline world progression remain future work.

### Milestone 5 endpoints
- `GET /api/world/{session_id}` — inspect clock, factions, recent events, and NPC locations.
- `POST /api/world/faction` — submit a faction decision using the standard payload, with `action` set to JSON such as `{"faction":"wardens","choice":"support"}`. Choices: `support`, `oppose`, `neutral`.
