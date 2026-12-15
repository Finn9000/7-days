import random
from copy import deepcopy

DIRECTIONS={"north":(0,-1),"south":(0,1),"east":(1,0),"west":(-1,0)}
OPPOSITE={"north":"south","south":"north","east":"west","west":"east"}

NPC_POOL=[
 {"name":"Mira the Wayfarer","role":"merchant","dialogue":"The deeper floors are hungry. I trade supplies, not promises."},
 {"name":"Brother Cael","role":"healer","dialogue":"The light has not abandoned this place. Sit, traveler."},
 {"name":"Neris the Cartographer","role":"guide","dialogue":"Every corridor is a memory. Mark your path carefully."},
 {"name":"The Ashen Knight","role":"mysterious","dialogue":"I once sought the heart too. Do not mistake survival for victory."}
]
ENEMIES=[
 {"name":"Hollow Warden","hp":75,"attack":13,"defense":4,"xp":60},
 {"name":"Abyss Hound","hp":95,"attack":16,"defense":5,"xp":75},
 {"name":"Crypt Stalker","hp":82,"attack":15,"defense":3,"xp":70},
 {"name":"Gloom Archer","hp":68,"attack":18,"defense":2,"xp":70}
]
BOSS={"name":"The Bound Monarch","hp":260,"attack":24,"defense":8,"xp":250,"boss":True}

ITEMS=[
 {"name":"Iron Shard","type":"material","desc":"A sharp fragment of ancient iron."},
 {"name":"Moonstone","type":"quest","desc":"A cool stone humming with faint magic."},
 {"name":"Small Potion","type":"consumable","desc":"Restore up to 35 HP."},
 {"name":"Greater Potion","type":"consumable","desc":"Restore up to 70 HP."}
]
GEAR=[
 {"name":"Warden's Buckler","slot":"armor","rarity":"uncommon","defense":2,"attack":0,"desc":"A battered shield."},
 {"name":"Moonsteel Blade","slot":"weapon","rarity":"rare","defense":0,"attack":5,"desc":"A blade that catches pale light."},
 {"name":"Abyssweave Mantle","slot":"armor","rarity":"epic","defense":5,"attack":0,"desc":"A mantle stitched with shadow."},
 {"name":"Monarch's Edge","slot":"weapon","rarity":"legendary","defense":0,"attack":10,"desc":"A weapon forged for the final descent."}
]

def _new_floor(floor):
    # A connected, randomized route through a 5x5 grid.
    route=[(0,2),(1,2),(1,1),(2,1),(2,2),(3,2),(3,3),(4,3)]
    rng=random.Random()
    rooms={}
    for i,(x,y) in enumerate(route):
        rid=f"f{floor}_r{i}"
        if i==0: kind="start"
        elif i==len(route)-1: kind="boss" if floor>=3 else "exit"
        else: kind=rng.choice(["hall","enemy","chest","item","npc","enemy","trap","shrine","hall"])
        exits=[]
        for j,(xx,yy) in enumerate(route):
            if abs(xx-x)+abs(yy-y)==1: exits.append(next((d for d,(dx,dy) in DIRECTIONS.items() if (x+dx,y+dy)==(xx,yy)),None))
        exits=[e for e in exits if e]
        room={"id":rid,"x":x,"y":y,"name":f"Floor {floor} · "+rng.choice(["Echo Hall","Forgotten Gallery","Ashen Crossing","Silent Vault","Veiled Chamber","Broken Cloister"]),
              "kind":kind,"description":"Cold dust drifts through a chamber shaped by forgotten hands.","exits":exits,"visited":i==0}
        if kind=="enemy":
            base=deepcopy(rng.choice(ENEMIES)); scale=1+(floor-1)*0.35
            base["hp"]=int(base["hp"]*scale);base["max_hp"]=base["hp"];base["attack"]=int(base["attack"]*scale);base["defense"]+=floor-1;base["defeated"]=False
            room["enemy"]=base
        elif kind=="chest":
            room["chest"]={"opened":False,"loot":[_roll_loot(floor)]}
        elif kind=="item":
            room["item"]=dict(rng.choice(ITEMS),qty=1)
        elif kind=="npc":
            room["npc"]=dict(rng.choice(NPC_POOL),memory=[],traded=False,quest_given=False)
        elif kind=="trap":
            room["trap"]={"triggered":False,"damage":8+floor*3}
            room["description"]="Hairline runes cross the floor. The stone beneath them seems loose."
        elif kind=="shrine":
            room["shrine"]={"used":False}
            room["description"]="A weathered shrine hums with a faint restorative light."
        elif kind=="boss":
            b=deepcopy(BOSS);b["hp"]+=floor*35;b["max_hp"]=b["hp"];b["attack"]+=floor*3;b["defeated"]=False;b["phase"]=1
            room["enemy"]=b
        elif kind=="exit":
            room["description"]="A stairwell descends into the next layer of the dungeon."
        rooms[rid]=room
    # Guarantee at least one discoverable NPC on every floor.
    if not any(room.get("npc") for room in rooms.values()):
        candidates=[room for room in rooms.values() if room["kind"]=="hall"]
        if candidates:
            room=random.choice(candidates)
            room["kind"]="npc"
            npc=deepcopy(random.choice(NPC_POOL))
            npc.update(memory=[],traded=False,quest_given=False)
            room["npc"]=npc
    # Ensure adjacency is bidirectional and only links to route cells.
    return rooms,next(iter(rooms))

def _roll_loot(floor):
    roll=random.random()
    if roll<0.48: rarity="common"
    elif roll<0.76: rarity="uncommon"
    elif roll<0.93: rarity="rare"
    elif roll<0.99: rarity="epic"
    else: rarity="legendary"
    candidates=[g for g in GEAR if g["rarity"]==rarity]
    if candidates:
        item=dict(random.choice(candidates));item.update(type="equipment",qty=1)
        return item
    potion=dict(random.choice(ITEMS[2:]));potion.update(type="consumable",qty=1,rarity="common")
    return potion

def current_room(s): return s["rooms"][s["room_id"]]
def map_data(s):
    return [dict(id=k,x=r["x"],y=r["y"],name=r["name"],kind=r["kind"],current=k==s["room_id"],
                 visited=r.get("visited",False),cleared=r.get("enemy",{}).get("defeated",False),
                 chest_open=r.get("chest",{}).get("opened",False)) for k,r in s["rooms"].items()]

def _add_item(s,item):
    old=next((x for x in s["inventory"] if x["name"]==item["name"]),None)
    if old: old["qty"]+=item.get("qty",1)
    else: s["inventory"].append(dict(item))

def new_state(name,char):
    stats=char["stats"];rooms,start=_new_floor(1)
    return {"name":name,"char":char,"level":1,"xp":0,"xp_next":100,"hp":stats["hp"],"max_hp":stats["hp"],
      "mp":stats["mp"],"max_mp":stats["mp"],"coins":35,"inventory":[{"name":"Small Potion","type":"consumable","qty":2,"desc":"Restore up to 35 HP."}],
      "equipment":{"weapon":None,"armor":None},"room_id":start,"rooms":rooms,"scene":rooms[start]["name"],"floor":1,
      "combat":False,"enemy":None,"guarding":False,"dead":False,"log":["You enter the Forgotten Dungeon."],
      "quest":{"id":"first_blood","title":"Clear the First Threat","description":"Defeat any enemy on the first floor.","status":"active","progress":0,"goal":1,"reward_xp":35,"reward_coins":20},
      "quest_history":[],"npc_memory":{},"bosses_defeated":[]}

def move(s,d):
    if s["combat"]: s["log"].append("You cannot move while in combat.");return s
    room=current_room(s)
    if d not in room["exits"]: s["log"].append("A collapsed wall blocks that direction.");return s
    dx,dy=DIRECTIONS[d];target=next((k for k,r in s["rooms"].items() if (r["x"],r["y"])==(room["x"]+dx,room["y"]+dy)),None)
    if not target:s["log"].append("There is no passage that way.");return s
    s["room_id"]=target;r=current_room(s);r["visited"]=True;s["scene"]=r["name"];s["log"].append(f"You enter {r['name']}.")
    if r.get("trap") and not r["trap"].get("triggered"):
        r["trap"]["triggered"]=True;s["hp"]=max(1,s["hp"]-r["trap"]["damage"]);s["log"].append(f"A hidden rune trap deals {r['trap']['damage']} damage!")
    if r.get("shrine") and not r["shrine"].get("used"):
        r["shrine"]["used"]=True;heal=min(22,s["max_hp"]-s["hp"]);s["hp"]+=heal;restore=min(12,s["max_mp"]-s["mp"]);s["mp"]+=restore;s["log"].append(f"The shrine restores {heal} HP and {restore} MP.")
    enemy=r.get("enemy")
    if enemy and not enemy["defeated"]:
        s["combat"]=True;s["enemy"]=enemy;s["log"].append(f"{enemy['name']} attacks. Combat begins!")
    return s

def interact(s):
    r=current_room(s)
    if s["combat"]:s["log"].append("You cannot interact during combat.");return s
    if r.get("chest"):
        c=r["chest"]
        if c["opened"]:s["log"].append("The chest is empty.")
        else:
            c["opened"]=True
            for it in c["loot"]:
                if it.get("type")=="currency":s["coins"]+=it["qty"]
                else:_add_item(s,it)
            s["log"].append("Chest opened: "+", ".join(i["name"] for i in c["loot"])+".")
        return s
    if r.get("item") and not r.get("item_taken"):
        _add_item(s,r["item"]);r["item_taken"]=True;s["log"].append(f"You collect {r['item']['name']}.")
        if r["item"]["name"]=="Moonstone" and s["quest"]["id"]=="moonstone" and s["quest"]["status"]=="active":
            q=s["quest"];q["progress"]=1;q["status"]="complete";s["xp"]+=q["reward_xp"];s["coins"]+=q["reward_coins"]
            s["log"].append(f"Quest complete: {q['title']}. You receive {q['reward_xp']} XP and {q['reward_coins']} coins.")
        return s
    n=r.get("npc")
    if n:
        mem=s["npc_memory"].setdefault(n["name"],[])
        greeting=n["dialogue"] if not mem else f"{n['name']} recognizes you. Last time, you discussed: {mem[-1]}"
        if n["role"]=="merchant" and not n["traded"] and s["coins"]>=10:
            s["coins"]-=10;_add_item(s,{"name":"Small Potion","type":"consumable","qty":1,"desc":"Restore up to 35 HP."});n["traded"]=True
            response=greeting+" A potion changes hands for 10 coins."
        elif n["role"]=="healer":
            heal=min(30,s["max_hp"]-s["hp"]);s["hp"]+=heal;response=greeting+f" You recover {heal} HP."
        elif n["role"]=="guide" and not n["quest_given"]:
            n["quest_given"]=True;s["quest"]={"id":"moonstone","title":"A Cartographer's Request","description":"Find a Moonstone in this floor.","status":"active","progress":0,"goal":1,"reward_xp":55,"reward_coins":30};response=greeting+" Quest accepted: find a Moonstone."
        else:response=greeting
        mem.append(response);n["memory"]=mem[-5:];s["log"].append(response);return s
    s["log"].append("You find nothing useful here.");return s

def use_potion(s, potion_name=None):
    """Use a healing potion outside combat (for example after a trap)."""
    if s.get("dead"):
        s["log"].append("You cannot use items while incapacitated.")
        return False
    potion=next((i for i in s["inventory"] if i.get("type")=="consumable" and "potion" in i.get("name","").lower() and i.get("qty",0)>0 and (not potion_name or potion_name.lower() in i["name"].lower())),None)
    if not potion:
        s["log"].append("You do not have that potion.")
        return False
    amount=70 if "greater" in potion["name"].lower() else 35
    healed=min(amount,s["max_hp"]-s["hp"])
    if healed<=0:
        s["log"].append("Your HP is already full; the potion is saved.")
        return False
    s["hp"]+=healed
    potion["qty"]-=1
    s["log"].append(f"You use {potion['name']} and recover {healed} HP.")
    return True


def equip(s,item_name):
    item=next((i for i in s["inventory"] if i["name"]==item_name and i.get("type")=="equipment"),None)
    if not item:return False
    slot=item.get("slot")
    if slot not in ("weapon","armor"):return False
    previous=s["equipment"].get(slot)
    if previous:_add_item(s,previous)
    s["equipment"][slot]=dict(item)
    s["inventory"].remove(item)
    s["log"].append(f"Equipped {item_name}.")
    return True

def descend(s):
    if s["combat"]:return False
    room=current_room(s)
    if room["kind"] not in ("exit","boss") and not (room.get("enemy") and room["enemy"]["defeated"]):return False
    if room.get("enemy") and room["enemy"].get("boss") and not room["enemy"]["defeated"]:return False
    if s["floor"]>=5:return False
    s["floor"]+=1;s["rooms"],s["room_id"]=_new_floor(s["floor"]);s["scene"]=current_room(s)["name"]
    s["hp"]=min(s["max_hp"],s["hp"]+20);s["mp"]=min(s["max_mp"],s["mp"]+10)
    s["log"].append(f"You descend to floor {s['floor']}. The dungeon rearranges around you.")
    return True

def act(s,action,skill_index=None):
    if s["dead"] or not s["combat"]:return s
    e=s["enemy"];c=s["char"];action=action.lower()
    bonus=(s["equipment"]["weapon"] or {}).get("attack",0)
    defense=(s["equipment"]["armor"] or {}).get("defense",0)
    if action=="attack":
        dmg=max(5,c["stats"]["strength"]+8+bonus-e["defense"]);e["hp"]=max(0,e["hp"]-dmg);s["log"].append(f"You strike for {dmg} damage.")
    elif action=="skill":
        skills=c["skills"]
        if skill_index is None or not 0<=skill_index<len(skills):s["log"].append("Choose a valid skill.");return s
        sk=skills[skill_index]
        if s["mp"]<sk["mp_cost"]:s["log"].append("Not enough MP.");return s
        s["mp"]-=sk["mp_cost"]
        if sk["kind"]=="heal":
            v=min(sk["power"],s["max_hp"]-s["hp"]);s["hp"]+=v;s["log"].append(f"{sk['name']} restores {v} HP.")
        elif sk["kind"]=="guard":s["guarding"]=True;s["log"].append(f"{sk['name']} prepares you to defend.")
        else:
            dmg=max(1,sk["power"]+c["stats"]["intelligence"]//2+bonus-e["defense"]);e["hp"]=max(0,e["hp"]-dmg);s["log"].append(f"{sk['name']} deals {dmg} damage.")
    elif action=="guard":s["guarding"]=True;s["log"].append("You guard.")
    elif action=="meditate":
        v=min(10,s["max_mp"]-s["mp"]);s["mp"]+=v;s["log"].append(f"You recover {v} MP.")
    elif action=="potion":
        p=next((i for i in s["inventory"] if i["type"]=="consumable" and "Potion" in i["name"] and i["qty"]>0),None)
        if not p:s["log"].append("No potion available.");return s
        amount=70 if "Greater" in p["name"] else 35;v=min(amount,s["max_hp"]-s["hp"]);s["hp"]+=v;p["qty"]-=1;s["log"].append(f"{p['name']} restores {v} HP.")
    else:return s
    if e["hp"]<=0:
        e["defeated"]=True;s["log"].append(f"{e['name']} defeated. You gain {e['xp']} XP and 15 coins.")
        s["xp"]+=e["xp"];s["coins"]+=15;s["combat"]=False;s["enemy"]=None
        if s["quest"]["status"]=="active" and (s["quest"].get("objective")=="defeat" or s["quest"]["id"]=="first_blood"):
            q=s["quest"];q["progress"]=q.get("goal",1);q["status"]="complete";s["xp"]+=q["reward_xp"];s["coins"]+=q["reward_coins"];s["log"].append(f"Quest complete: {q['title']}. Reward claimed.")
            s.setdefault("quest_history",[]).append({"title":q["title"],"status":"complete"})
        if e.get("boss"):s["bosses_defeated"].append(e["name"])
        if s["xp"]>=s["xp_next"]:
            s["xp"]-=s["xp_next"];s["level"]+=1;s["xp_next"]=int(s["xp_next"]*1.5);s["max_hp"]+=15;s["max_mp"]+=5;s["hp"]=s["max_hp"];s["mp"]=s["max_mp"];s["log"].append(f"LEVEL UP! Level {s['level']}.")
        return s
    if e.get("boss") and e["hp"]<=e["max_hp"]//2 and e.get("phase",1)==1:
        e["phase"]=2;e["attack"]+=8;s["log"].append(f"{e['name']} enters phase two! Its attacks intensify.")
    dmg=max(3,e["attack"]-c["stats"]["defense"]//3-defense)
    if s["guarding"]:dmg=max(1,dmg//2);s["guarding"]=False
    s["hp"]=max(0,s["hp"]-dmg);s["log"].append(f"{e['name']} attacks for {dmg} damage.")
    if s["hp"]<=0:s["dead"]=True;s["log"].append("You fall. The expedition ends.")
    return s
