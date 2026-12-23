"""Offline interpreter for the actual scoring event graph, not Steam."""
import json,sys,itertools
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
from pugc_toolkit.pugc_codec import decode_raw
p=Path(sys.argv[2]);g=decode_raw(p.read_bytes())
key=lambda o:(o["objectId"],o["deviceIndex"])
ep=lambda x:(key(x["deviceInstanceId"]),x["eventName"])
devices={key(o):json.loads(o["devicePropertyData"]) for o in g["objects"] if o["deviceIndex"]>=0}
routes={ep(r["eventId"]):[ep(x) for x in r["relationEventId"]] for r in g["deviceEventList"]}
assert len(devices)==225 and len(routes)==98
score_keys={k for k in devices if k[0]==1}
death_keys={p["applyTarget"]["teamId"]:k for k,p in devices.items() if k[0]==3 and p["bSendOnDeathByEnemy"]}
assert set(death_keys)=={1,2}
assert all(not (p["bSendOnEnemyKilled"] or p["bSendOnEnemyKilledLast"] or p["bSendOnLastSurvival"]) for k,p in devices.items() if k[0]==3)
assert g["gameRuleData"]["useRespawn"] is False and g["gameRuleData"]["squadMinSize"]==1
assert g["roundRuleData"]["goalScore"]==6
def match(sizes,orders):
    active={k:p["activationRoundPhase"]!="None" for k,p in devices.items() if k[0] in(1,2,3,9)}
    score={1:0,2:0};wins=0;steps=0;warm=0
    def invoke(k,e):
        if e=="ActivateDevice":active[k]=True
        elif e=="DeactivateDevice":active[k]=False
        elif k[0]==1 and active[k]:
            p=devices[k];t=p["applyTarget"]["teamId"]
            if e=="ResetPointEvent":assert p["applyTarget"]["targetType"]=="AllPlayers";score.update({1:0,2:0})
            elif e=="ChangePointEvent":
                assert p["applyTarget"]["targetType"]=="SelectedParty"
                score[t]=max(p["minPointClamp"],min(p["maxPointClamp"],score[t]+p["point"]))
    def fire(k,e):
        if k[0] in(2,3) and not active[k]:return
        for a in routes.get((k,e),[]):invoke(*a)
    for r in range(1,6):
        # First sky warmup, subsequent ground warmup; no effect on old scores,
        # although gated finalize activation may occur then, reset in Before.
        fire((9,2 if r==1 else r+3),"TriggerEventOnCondition")
        old=score.copy()
        for t,n in sizes.items():
            for j in range(n):
                fire((2,1 if r==1 else 2+4*(t-1)+j),"TriggerPlayerSpawnInDevice")
                fire(death_keys[t],"TriggerEvent")
                warm+=1
        assert score==old
        fire((9,3),"TriggerEventOnCondition")
        assert score=={1:5,2:5}
        alive=sizes.copy()
        for t,n in sizes.items():
            for j in range(n):
                fire((2,2+4*(t-1)+j),"TriggerPlayerSpawnInDevice")
        assert score=={1:5-sizes[2],2:5-sizes[1]}
        fire((9,4),"TriggerEventOnCondition")
        assert score=={1:6-sizes[2],2:6-sizes[1]}
        # Spurious afterspawn triggers: they don't alter counters since closed.
        for t,n in sizes.items():
            fire((2,2+4*(t-1)),"TriggerPlayerSpawnInDevice")
        for t in orders:
            assert alive[t]>0
            alive[t]-=1;fire(death_keys[t],"TriggerEvent");steps+=1
            assert score[3-t]==6-alive[t]
            if alive[t]==0:
                assert score[3-t]==6;wins+=1;break
            assert score[3-t]<6
        fire((9,1),"TriggerEventOnCondition")
        old=score.copy();fire(death_keys[1],"TriggerEvent");fire(death_keys[2],"TriggerEvent")
        assert score==old
    return wins,steps,warm
n=steps=warm=0
for a,b in itertools.product(range(1,5),repeat=2):
    for s in itertools.product((1,2),repeat=a+b):
        if s.count(1)!=a or s.count(2)!=b:continue
        w,k,z=match({1:a,2:b},s);n+=w;steps+=k;warm+=z
# Include missing formal spawn edge: guarded finish must not increment the
# absent opponent counter. Bridge/other official map files are unaffected.
def endpoints(k):
    return [(e,devices[t] if t[0] in (1,3) else None) for t,e in routes.get(((9,k),"TriggerEventOnCondition"),[])]
assert sum(e=="ChangePointEvent" for e,p in endpoints(3))==2
assert sum(e=="ChangePointEvent" for e,p in endpoints(4))==2
print(json.dumps(dict(map_sha256=sha256(p.read_bytes()).hexdigest(),round_proxy_paths=n,elimination_proxy_steps=steps,warmup_proxy_spawns=warm,
assumptions=["Native SelectedParty Score Manager changes team score once per action; inactive devices ignore ChangePointEvent.","RoundStart_BeforeSpawn and AfterSpawn surround precisely one formal spawn/player, before combat.","Native DeathByEnemy fires once per actual enemy-caused death; self-death/disconnect not covered."],
notes=["Offline graph arithmetic passed; no Steam engine runtime.","No empty-opponent initialization bonus if zero real ground spawns were observed."]),ensure_ascii=False,indent=2))
