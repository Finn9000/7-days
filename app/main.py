"""7 Days: FastAPI backend. Python owns the game state; the model only voices Mira."""
import os
import uuid
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from . import game, llm  # noqa: E402  (load .env first)
from . import mansion as M  # noqa: E402
from .memory import (adopt_legacy_memories, delete_expedition, forget_in_run, init_db,  # noqa: E402
                     list_long_memories, load_expedition, load_save_by_session, save_expedition)
from .migrations import LEGACY_RUN, migrate_state  # noqa: E402

app = FastAPI(title="7 Days")
init_db()
SESSIONS = {}  # session_id -> {"player_id", "state"}; SQLite holds the durable copy
DIST = Path(__file__).resolve().parent.parent / "Mira_figma" / "dist"


class NewGame(BaseModel):
    player_id: str = Field(min_length=4, max_length=80)
    player_name: str = Field(default="Guest", max_length=24)


class Resume(BaseModel):
    player_id: str = Field(min_length=4, max_length=80)


class Talk(BaseModel):
    text: str = Field(min_length=1, max_length=400)


class Choice(BaseModel):
    choice_id: str = Field(max_length=40)


class Move(BaseModel):
    room: str = Field(max_length=40)


def _prepare(player_id, state):
    """Upgrade a loaded save to the current schema (idempotent) and scope its memories."""
    migrate_state(state)
    if state.get("run_id") == LEGACY_RUN:
        adopt_legacy_memories(player_id, LEGACY_RUN)
    return state


def _session(sid):
    entry = SESSIONS.get(sid)
    if not entry:
        found = load_save_by_session(sid)
        if not found:
            raise HTTPException(404, "Game not found. Start a new game.")
        entry = SESSIONS[sid] = {"player_id": found[0], "state": _prepare(found[0], found[1])}
    return entry


def _save(sid, entry, out):
    save_expedition(entry["player_id"], sid, entry["state"])
    return {"session_id": sid, **out}


@app.get("/api/health")
def health():
    return {"ok": True, "game": "7 Days", "ai": llm.status()}


@app.post("/api/game/new")
def new_game(body: NewGame):
    sid = uuid.uuid4().hex
    state = game.new_game(body.player_id.strip(), body.player_name)
    entry = SESSIONS[sid] = {"player_id": body.player_id.strip(), "state": state}
    return _save(sid, entry, {"ok": True, "view": M.view(state)})


@app.post("/api/game/resume")
def resume(body: Resume):
    found = load_expedition(body.player_id.strip())
    if not found or not isinstance(found[1], dict) or "clock" not in found[1]:
        raise HTTPException(404, "No saved game for this player.")
    sid, state = found
    SESSIONS[sid] = {"player_id": body.player_id.strip(), "state": _prepare(body.player_id.strip(), state)}
    return {"session_id": sid, "ok": True, "view": M.view(state)}


@app.get("/api/game/{sid}")
def get_game(sid: str):
    return {"session_id": sid, "ok": True, "view": M.view(_session(sid)["state"])}


@app.post("/api/game/{sid}/talk")
def talk(sid: str, body: Talk):
    e = _session(sid)
    return _save(sid, e, game.talk(e["state"], e["player_id"], body.text))


@app.post("/api/game/{sid}/choice")
def choice(sid: str, body: Choice):
    e = _session(sid)
    return _save(sid, e, game.choice(e["state"], e["player_id"], body.choice_id))


@app.post("/api/game/{sid}/final")
def final(sid: str, body: Choice):
    e = _session(sid)
    return _save(sid, e, game.choice(e["state"], e["player_id"], body.choice_id))


@app.post("/api/game/{sid}/move")
def move(sid: str, body: Move):
    e = _session(sid)
    return _save(sid, e, game.move(e["state"], e["player_id"], body.room))


@app.post("/api/game/{sid}/search")
def search(sid: str):
    e = _session(sid)
    return _save(sid, e, game.search(e["state"], e["player_id"]))


class Examine(BaseModel):
    feature: str = Field(min_length=1, max_length=40)


@app.post("/api/game/{sid}/examine")
def examine(sid: str, body: Examine):
    e = _session(sid)
    return _save(sid, e, game.examine(e["state"], e["player_id"], body.feature))


@app.post("/api/game/{sid}/wait")
def wait(sid: str):
    e = _session(sid)
    return _save(sid, e, game.wait(e["state"], e["player_id"]))


@app.post("/api/game/{sid}/escape")
def escape(sid: str):
    e = _session(sid)
    return _save(sid, e, game.escape(e["state"], e["player_id"]))


@app.post("/api/game/{sid}/ending/presented")
def ending_presented(sid: str):
    """The ending cinematic reached its final screen. A reload after this goes to the title; before it,
    a reload shows the final screen (never the cinematic again)."""
    e = _session(sid)
    return _save(sid, e, {**M.mark_ending_presented(e["state"]), "view": M.view(e["state"])})


@app.get("/api/game/{sid}/memories")
def memories(sid: str):
    e = _session(sid)
    return {"long_term": list_long_memories(e["player_id"], 50, run_id=e["state"].get("run_id")),
            "short_term": e["state"]["history"], "knowledge": e["state"]["knowledge"]}


@app.delete("/api/game/{sid}/memories/{memory_id}")
def forget(sid: str, memory_id: str):
    e = _session(sid)
    run_id = e["state"].get("run_id")
    if not forget_in_run(e["player_id"], memory_id, run_id):
        raise HTTPException(404, "Memory not found.")
    return {"ok": True, "long_term": list_long_memories(e["player_id"], 50, run_id=run_id)}


@app.get("/api/save/{player_id}")
def save_status(player_id: str):
    """Lets the title screen decide whether Continue is available without a 404 for new players."""
    found = load_expedition(player_id.strip())
    valid = bool(found) and isinstance(found[1], dict) and "clock" in found[1]
    ending = found[1].get("ending") if valid else None
    return {"exists": valid, "ended": bool(ending), "ending_presented": bool(ending and ending.get("presented"))}


@app.delete("/api/save/{player_id}")
def delete_save(player_id: str):
    delete_expedition(player_id)
    return {"ok": True}


class Speak(BaseModel):
    session_id: str = Field(min_length=4, max_length=80)
    line_id: str = Field(min_length=4, max_length=40)


class Preview(BaseModel):
    preset: str = Field(default="neutral", max_length=20)


def _voice_answer(make):
    """Audio stream, or a small JSON failure the game shows as 'voice unavailable' (never an exception)."""
    from . import voice
    try:
        chunks, ctype, cache = make()
    except voice.VoiceError as e:
        return JSONResponse({"ok": False, "error": e.kind}, status_code=503 if e.kind != "empty" else 422,
                            headers={"Cache-Control": "no-store"})
    return StreamingResponse(chunks, media_type=ctype, headers={"Cache-Control": "no-store", "X-Voice-Cache": cache})


@app.get("/api/voice/status")
def voice_status():
    from . import voice
    return voice.status()


@app.post("/api/voice/speak")
def voice_speak(req: Speak):
    """Speak Mira's current line. The browser names the line; the server supplies its text and voice settings,
    so only approved Mira dialogue is ever sent to the voice service (never the player's words, never endings)."""
    from . import voice
    line = (_session(req.session_id)["state"].get("last_line") or {})
    if (line.get("line_id") != req.line_id or line.get("speaker") != "Mira" or line.get("ending")
            or not line.get("voice")):
        return JSONResponse({"ok": False, "error": "not_speakable"}, status_code=409)
    v = line["voice"]
    return _voice_answer(lambda: voice.speak(line["text"], v["preset"], v["settings"]))


@app.post("/api/voice/preview")
def voice_preview(req: Preview):
    """The settings test button: a fixed sample line in one of the allowed presets."""
    from . import voice, voice_presets as VP
    preset = req.preset if req.preset in voice.PREVIEW_LINES else "neutral"
    p = VP.PRESETS[preset]
    settings = {"stability": p[0], "similarity_boost": p[1], "style": p[2], "speed": p[3]}
    return _voice_answer(lambda: voice.speak(voice.PREVIEW_LINES[preset], preset, settings))


@app.get("/api/dev/expressions", include_in_schema=False)
def dev_expressions():
    """Expression preview data for developers. 404 unless SEVEN_DAYS_DEV=1 (players never see it)."""
    from . import devtools
    if not devtools.enabled():
        raise HTTPException(404, "Not found")
    return devtools.expressions()


# Serve the built React app (npm run build in Mira_figma) from the same origin.
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        target = (DIST / path).resolve()
        if path and target.is_file() and DIST.resolve() in target.parents:
            return FileResponse(target)
        # index.html must never be cached: it names the hashed bundle, and a stale copy after
        # `npm run build` points at files that no longer exist (blank page).
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
else:
    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def home():
        return ("<h1>7 Days API</h1><p>Run the React app with <code>npm run dev</code> in Mira_figma, "
                "or build it with <code>npm run build</code> to serve it here.</p>")
