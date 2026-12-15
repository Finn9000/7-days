import os, uuid, json, re, shutil
from dotenv import load_dotenv
from fastapi import FastAPI, Request, Form, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from .ai import character, narrate, npc_dialogue, extract_long_term_memories, describe_portrait
from .engine import new_state, act, move, interact, map_data, equip, descend, current_room, use_potion
from .world import initialize_world, advance_world, world_summary, resolve_faction_choice
from .memory import init_db, save_long_memory, get_long_memories, list_long_memories, delete_long_memory, save_expedition, load_expedition, adjust_relationship, get_relationship, list_relationships, delete_expedition

load_dotenv()
BASE=os.path.dirname(__file__)
app=FastAPI(title="Abyssal Chronicle")
app.mount("/static",StaticFiles(directory=os.path.join(BASE,"static")),name="static")
templates=Jinja2Templates(directory=os.path.join(BASE,"templates"))
SESSIONS={}
init_db()
PORTRAIT_DIR=os.path.join(BASE,"static","portraits")
os.makedirs(PORTRAIT_DIR,exist_ok=True)

@app.get("/",response_class=HTMLResponse)
def home(request:Request):
    return templates.TemplateResponse(
    request=request,
    name="index.html",
    context={}
)

@app.get("/api/health")
def health():
    return {"ok":True,"ai_provider":"openai" if os.getenv("OPENAI_API_KEY") else "mock","memory":"sqlite-long-term-and-expedition-saves/session-short-term"}

@app.post("/api/character")
def create(name:str=Form(...),description:str=Form(...),player_id:str=Form(...)):
    name=name.strip()[:32]; description=description.strip()[:1200]
    player_id=player_id.strip()[:80]
    if not name or not description: raise HTTPException(400,"Name and description are required.")
    if not player_id: raise HTTPException(400,"Player memory profile is missing. Refresh and try again.")
    try: char=character(name,description)
    except Exception as e: raise HTTPException(502,f"Character generation failed: {str(e)[:180]}")
    sid=uuid.uuid4().hex
    state=new_state(name,char)
    state["player_id"]=player_id
    initialize_world(state)
    state["short_term_memory"]=[]
    state["short_term_npc_memory"]={}
    state["relationships"]={r["npc_name"]:r for r in list_relationships(player_id)}
    state["portrait_url"]=None
    SESSIONS[sid]=state
    save_expedition(player_id,sid,state)
    return {"session_id":sid,"state":state,"map":map_data(state),
            "memories":list_long_memories(player_id,30)}

class Payload(BaseModel):
    session_id:str
    action:str=Field(default="",max_length=700)
    skill_index:int|None=None

def _parse_roleplay_command(raw):
    text=raw.strip()
    match=re.fullmatch(r"\*\s*(.*?)\s*\*",text,re.S)
    return (match.group(1).strip() if match else None)

@app.post("/api/turn")
def unified_turn(p:Payload):
    state=get_session(p.session_id)
    command=_parse_roleplay_command(p.action)
    is_action=command is not None
    if not is_action:
        command=p.action.strip()
        if not command:
            raise HTTPException(400,"Type a message or an action.")
    cmd=command.lower().strip()
    before=len(state["log"])
    result_type="story"
    reply=""
    events=[]
    if state["combat"]:
        if cmd in ("attack","basic attack","strike"):
            act(state,"attack")
            result_type="combat"
        elif cmd in ("guard","defend","block"):
            act(state,"guard")
            result_type="combat"
        elif cmd in ("meditate","recover mp","focus"):
            act(state,"meditate")
            result_type="combat"
        elif cmd in ("use potion","drink potion","use small potion","drink small potion","use greater potion","drink greater potion"):
            act(state,"potion")
            result_type="combat"
        elif cmd.startswith("use skill"):
            skills=state["char"]["skills"]
            target=cmd.partition(":")[2].strip()
            idx=None
            if target.isdigit():
                idx=int(target)
            else:
                idx=next((i for i,x in enumerate(skills) if x["name"].lower()==target),None)
            if idx is None:
                raise HTTPException(400,"Choose a skill from the battle action cards.")
            act(state,"skill",idx)
            result_type="combat"
        else:
            raise HTTPException(400,"Combat is turn-based. Choose Attack, Guard, Meditate, a potion, or one of your skills from the action cards.")
        events=state["log"][before:]
        reply=" ".join(events[-3:]) if events else "Your action has no effect."
    else:
        if not is_action:
            npc=current_room(state).get("npc")
            if npc:
                npc_name=npc["name"]
                memories=get_long_memories(state["player_id"],25,npc_name=npc_name)
                history=state.get("short_term_npc_memory",{}).get(npc_name,[])
                reply=npc_dialogue(state["name"],state["char"],npc,command,memories,history)
                add_short_term(state,"player",command,npc_name);add_short_term(state,"npc",reply,npc_name)
                remember_exchange(state,npc_name,command,reply)
                events=[reply];result_type="dialogue"
            else:
                add_short_term(state,"player",command)
                reply=narrate(state["name"],state["char"],command,state["scene"],[],get_long_memories(state["player_id"],15),state.get("short_term_memory",[]))
                add_short_term(state,"dungeon",reply)
        else:
            direction=next((d for d in ("north","south","east","west") if re.search(r"\b"+d+r"\b",cmd)),None)
            if direction and any(w in cmd for w in ("move","go","walk","travel","head","north","south","east","west")):
                move(state,direction); result_type="movement"
            elif cmd in ("interact","search","search room","open chest","collect item","talk","talk to npc"):
                interact(state); result_type="interaction"
            elif "potion" in cmd and any(w in cmd for w in ("use","drink")):
                potion_name="Greater Potion" if "greater" in cmd else "Small Potion"
                use_potion(state,potion_name); result_type="item"
            elif cmd.startswith("talk:") or cmd.startswith("say:") or cmd.startswith("tell "):
                npc=current_room(state).get("npc")
                if not npc:
                    raise HTTPException(400,"There is no NPC in this room. Explore until you meet someone.")
                message=command.split(":",1)[1].strip() if ":" in command else command[5:].strip()
                if not message: raise HTTPException(400,"Write what you want to say after *talk:*.")
                npc_name=npc["name"]
                memories=get_long_memories(state["player_id"],25,npc_name=npc_name)
                history=state.get("short_term_npc_memory",{}).get(npc_name,[])
                reply=npc_dialogue(state["name"],state["char"],npc,message,memories,history)
                add_short_term(state,"player",message,npc_name);add_short_term(state,"npc",reply,npc_name)
                remember_exchange(state,npc_name,message,reply)
                events=[reply];result_type="dialogue"
            elif cmd.startswith("equip:"):
                item_name=command.split(":",1)[1].strip()
                if not equip(state,item_name): raise HTTPException(400,"That equipment is not in your inventory.")
                result_type="item"
            elif cmd=="descend":
                if not descend(state): raise HTTPException(400,"You must clear the floor guardian or reach an unlocked stairwell before descending.")
                result_type="movement"
            elif cmd=="rest":
                if current_room(state).get("rested"): raise HTTPException(400,"You have already rested in this room.")
                current_room(state)["rested"]=True
                healed=min(8,state["max_hp"]-state["hp"]);restored=min(5,state["max_mp"]-state["mp"])
                state["hp"]+=healed;state["mp"]+=restored
                state["log"].append(f"You rest briefly, recovering {healed} HP and {restored} MP.")
                result_type="item"
            elif cmd in ("look","look around","inspect","examine","observe"):
                reply=narrate(state["name"],state["char"],command,state["scene"],[],get_long_memories(state["player_id"],15),state.get("short_term_memory",[]))
            else:
                add_short_term(state,"player",command)
                reply=narrate(state["name"],state["char"],command,state["scene"],[],get_long_memories(state["player_id"],15),state.get("short_term_memory",[]))
                add_short_term(state,"dungeon",reply)
        if result_type not in ("dialogue",):
            events=state["log"][before:]
        if not reply:
            reply=" ".join(events[-3:]) if events else "The dungeon acknowledges your action."
    if result_type not in ("dialogue",):
        world_result=advance_world(state)
        events += [e["text"] for e in world_result["events"]]
    save_expedition(state["player_id"],p.session_id,state)
    return {"state":state,"reply":reply,"events":events,"map":map_data(state),"world":world_summary(state),"result_type":result_type}

def get_session(sid):
    state=SESSIONS.get(sid)
    if not state: raise HTTPException(404,"Session not found. Start a new expedition.")
    initialize_world(state)
    return state

def add_short_term(state, role, text, npc=None):
    item={"role":role,"text":str(text)[:700],"npc":npc}
    state.setdefault("short_term_memory",[]).append(item)
    state["short_term_memory"]=state["short_term_memory"][-12:]
    if npc:
        history=state.setdefault("short_term_npc_memory",{}).setdefault(npc,[])
        history.append(item)
        state["short_term_npc_memory"][npc]=history[-8:]

def heuristic_choice_memory(message):
    text=message.strip()
    low=text.lower()
    triggers=("i choose","i chose","i promise","i refuse","i accept","i reject","i spare","i betray","i trust","i forgive","i will help","i won't help","i prefer","remember that")
    sensitive=("password","secret key","credit card","phone number","home address","diagnosis","medication")
    if any(t in low for t in triggers) and not any(t in low for t in sensitive):
        return {"category":"choice","content":text[:300],"importance":4}
    return None

def remember_exchange(state, npc_name, player_message, reply):
    try:
        candidates=extract_long_term_memories(state["name"],npc_name,player_message,reply,state.get("short_term_memory",[]))
    except Exception:
        candidates=[]
    fallback=heuristic_choice_memory(player_message)
    if not candidates and fallback:
        candidates=[fallback]
    for m in candidates:
        save_long_memory(state["player_id"],m["category"],m["content"],m["importance"],npc_name)


def remember_action(state, action, events, narration):
    # The AI curator only saves durable explicit choices, never ordinary small talk.
    try:
        candidates=extract_long_term_memories(state["name"],"Dungeon Chronicle",action,
                    narration+" Events: "+"; ".join(events[-4:]),state.get("short_term_memory",[]))
    except Exception:
        candidates=[]
    fallback=heuristic_choice_memory(action)
    if not candidates and fallback:
        candidates=[fallback]
    for m in candidates:
        save_long_memory(state["player_id"],m["category"],m["content"],m["importance"],None)

@app.post("/api/action")
def explore(p:Payload):
    state=get_session(p.session_id); action=p.action.strip()
    if not action: raise HTTPException(400,"Enter an action.")
    before=len(state["log"])
    words=action.lower().split()
    direction=next((d for d in ("north","south","east","west") if d in words),None)
    low=action.lower().replace("*", " ").strip()
    if any(token in low for token in ("use small potion","drink small potion","use potion","drink potion","use greater potion","drink greater potion")):
        potion_name="Greater Potion" if "greater" in low else "Small Potion"
        use_potion(state,potion_name)
    elif direction and any(w in words for w in ("go","move","walk","travel","head")):
        move(state,direction)
    elif any(w in low for w in ("open chest","open the chest","search chest","loot chest","interact","talk","speak","collect","pick up")):
        interact(state)
    add_short_term(state,"player",action)
    memories=get_long_memories(state["player_id"],20)
    story=narrate(state["name"],state["char"],action,state["scene"],state["log"],memories,state["short_term_memory"])
    add_short_term(state,"dungeon",story)
    events=state["log"][before:]
    remember_action(state,action,events,story)
    world_result=advance_world(state)
    save_expedition(state["player_id"],p.session_id,state)
    return {"state":state,"narration":story,"events":events+ [e["text"] for e in world_result["events"]],"map":map_data(state),"world":world_summary(state)}

@app.post("/api/talk")
def talk(p:Payload):
    state=get_session(p.session_id)
    if state["combat"]: raise HTTPException(400,"You cannot talk during combat.")
    npc=current_room(state).get("npc")
    if not npc: raise HTTPException(400,"There is no NPC in this room.")
    message=p.action.strip()
    if not message: raise HTTPException(400,"Write something to say.")
    npc_name=npc["name"]
    long_memories=get_long_memories(state["player_id"],25,npc_name=npc_name)
    short_history=state.get("short_term_npc_memory",{}).get(npc_name,[])
    relationship=get_relationship(state["player_id"],npc_name)
    npc["relationship"]=relationship
    add_short_term(state,"player",message,npc_name)
    reply=npc_dialogue(state["name"],state["char"],npc,message,long_memories,short_history)
    low=message.lower()
    positive=("thank", "trust you", "help you", "spare", "forgive", "sorry", "friend", "promise")
    negative=("betray", "threaten", "hate", "kill you", "steal", "lie", "attack")
    if any(w in low for w in negative): rel=adjust_relationship(state["player_id"],npc_name,affinity=-8,trust=-12,hostility=18,note=message)
    elif any(w in low for w in positive): rel=adjust_relationship(state["player_id"],npc_name,affinity=8,trust=10,hostility=-3,note=message)
    else: rel=adjust_relationship(state["player_id"],npc_name,affinity=1,note=message)
    state.setdefault("relationships",{})[npc_name]=rel
    add_short_term(state,"npc",reply,npc_name)
    remember_exchange(state,npc_name,message,reply)
    # NPC mechanical actions remain engine-controlled and are not fabricated by dialogue.
    advance_world(state)
    save_expedition(state["player_id"],p.session_id,state)
    return {"state":state,"npc":npc_name,"reply":reply,"relationship":rel,"memories":list_long_memories(state["player_id"],30)}

@app.post("/api/move")
def move_api(p:Payload):
    state=get_session(p.session_id); move(state,p.action.lower()); advance_world(state)
    save_expedition(state["player_id"],p.session_id,state)
    return {"state":state,"map":map_data(state)}

@app.post("/api/interact")
def interact_api(p:Payload):
    state=get_session(p.session_id); interact(state); advance_world(state)
    # Record deterministic game outcomes as long-term continuity.
    recent=state["log"][-1]
    if any(term in recent.lower() for term in ("quest accepted","quest complete","defeated","equipped","chest opened")):
        save_long_memory(state["player_id"],"quest" if "quest" in recent.lower() else "choice",recent,4)
    save_expedition(state["player_id"],p.session_id,state)
    return {"state":state,"map":map_data(state)}

@app.post("/api/combat")
def combat(p:Payload):
    state=get_session(p.session_id)
    if not state["combat"]: raise HTTPException(400,"You are not in combat.")
    before=len(state["log"]);act(state,p.action,p.skill_index)
    for event in state["log"][before:]:
        if "defeated" in event.lower() or "level" in event.lower():
            save_long_memory(state["player_id"],"quest",event,4)
    advance_world(state)
    save_expedition(state["player_id"],p.session_id,state)
    return {"state":state,"map":map_data(state),"world":world_summary(state)}

@app.get("/api/state/{sid}")
def get_state(sid:str):
    state=get_session(sid)
    return {"state":state,"map":map_data(state),"world":world_summary(state)}

@app.get("/api/world/{sid}")
def world_api(sid:str):
    return world_summary(get_session(sid))

@app.post("/api/world/faction")
def faction_choice(p:Payload):
    state=get_session(p.session_id)
    try: data=json.loads(p.action)
    except Exception: raise HTTPException(400,"Faction choice must include faction and choice.")
    if not resolve_faction_choice(state,data.get("faction"),data.get("choice")): raise HTTPException(400,"Invalid faction or choice.")
    advance_world(state)
    save_expedition(state["player_id"],p.session_id,state)
    return {"state":state,"world":world_summary(state)}

@app.post("/api/equip")
def equip_api(p:Payload):
    state=get_session(p.session_id)
    if not equip(state,p.action): raise HTTPException(400,"That item cannot be equipped.")
    save_long_memory(state["player_id"],"preference",f"The player equipped {p.action}.",2)
    save_expedition(state["player_id"],p.session_id,state)
    return {"state":state,"map":map_data(state)}

@app.post("/api/descend")
def descend_api(p:Payload):
    state=get_session(p.session_id)
    if not descend(state): raise HTTPException(400,"You must clear the floor guardian or reach an unlocked stairwell before descending.")
    save_expedition(state["player_id"],p.session_id,state)
    return {"state":state,"map":map_data(state)}

@app.get("/api/memories/{sid}")
def memories_api(sid:str):
    state=get_session(sid)
    return {"relationships":list_relationships(state["player_id"]),"long_term":list_long_memories(state["player_id"],50),
            "short_term":state.get("short_term_memory",[]),
            "short_term_count":len(state.get("short_term_memory",[]))}

@app.delete("/api/memories/{sid}/{memory_id}")
def delete_memory_api(sid:str,memory_id:str):
    state=get_session(sid)
    if not delete_long_memory(state["player_id"],memory_id):
        raise HTTPException(404,"Memory not found.")
    return {"ok":True,"memories":list_long_memories(state["player_id"],50)}

@app.get("/api/quest/{sid}")
def quest_api(sid:str):
    state=get_session(sid)
    return {"quest":state["quest"],"history":state["quest_history"]}


@app.post("/api/resume/{player_id}")
def resume(player_id:str):
    found=load_expedition(player_id)
    if not found: raise HTTPException(404,"No saved expedition for this player.")
    sid,state=found; state["relationships"]={r["npc_name"]:r for r in list_relationships(player_id)}; SESSIONS[sid]=state
    return {"session_id":sid,"state":state,"map":map_data(state)}

@app.post("/api/portrait/{sid}")
async def upload_portrait(sid:str, portrait:UploadFile=File(...)):
    state=get_session(sid)
    if portrait.content_type not in {"image/png","image/jpeg","image/webp"}: raise HTTPException(400,"Use PNG, JPG, or WEBP.")
    data=await portrait.read(5*1024*1024+1)
    if len(data)>5*1024*1024: raise HTTPException(413,"Portrait must be 5 MB or smaller.")
    ext={"image/png":"png","image/jpeg":"jpg","image/webp":"webp"}[portrait.content_type]
    filename=f"{state['player_id']}.{ext}"; path=os.path.join(PORTRAIT_DIR,filename)
    with open(path,"wb") as f:f.write(data)
    state["portrait_url"]="/static/portraits/"+filename
    state["char"]["portrait_description"]=describe_portrait(data,portrait.content_type)
    save_expedition(state["player_id"],sid,state)
    return {"portrait_url":state["portrait_url"],"state":state}

@app.post("/api/quest/generate")
def generate_quest(p:Payload):
    state=get_session(p.session_id)
    from .ai import generate_quest_offer
    npc=current_room(state).get("npc")
    if not npc: raise HTTPException(400,"A quest-giving NPC must be in this room.")
    offer=generate_quest_offer(state["name"],state["char"],npc,get_long_memories(state["player_id"],12,npc_name=npc["name"]),state.get("quest_history",[]),state["floor"])
    # Only engine-supported objectives are accepted; rewards and IDs are bounded.
    offer["id"]="ai_"+uuid.uuid4().hex[:8];offer["status"]="active";offer["progress"]=0
    state["quest"]=offer;state.setdefault("quest_history",[]).append({"title":offer["title"],"status":"accepted","source":npc["name"]})
    save_long_memory(state["player_id"],"quest",f"Accepted quest: {offer['title']} — {offer['description']}",4,npc["name"])
    save_expedition(state["player_id"],p.session_id,state)
    return {"quest":offer,"state":state}


@app.delete("/api/save/{player_id}")
def delete_save(player_id:str):
    delete_expedition(player_id)
    return {"ok":True}
