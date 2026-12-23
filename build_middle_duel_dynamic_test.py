#!/usr/bin/env python3
"""Diagnostic native UGC dynamic team-size scoring. NOT a verified Steam runtime fix."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import argparse,json,sys,itertools

NAME="中距离对掏-动态人数结算-测试"
BASE="中距离对掏-一命-空中选枪"
ROUND="TriggerEventOnCondition"
SPAWN="TriggerPlayerSpawnInDevice"
PLAYER="TriggerEvent"
TEAMS=(1,2)
GOAL=6
START=5

def key(o): return o["objectId"],o["deviceIndex"]
def ek(e): return key(e["deviceInstanceId"]),e["eventName"]
def ref(k,e): return dict(deviceInstanceId=dict(objectId=k[0],deviceIndex=k[1]),eventName=e)
def prop(o): return json.loads(o["devicePropertyData"])
def setprop(o,p): o["devicePropertyData"]=json.dumps(p,ensure_ascii=False,separators=(",",":"))
def target(t): return dict(targetType="SelectedParty",teamId=t,squadMemberId=1,targetPlayerTag="")

def build(base,school,negative,death_donor,minsize):
    g=deepcopy(base)
    before={key(o):o for o in g["objects"] if o["deviceIndex"]>=0}
    schooldev={key(o):o for o in school["objects"] if o["deviceIndex"]>=0}
    negdev={key(o):o for o in negative["objects"] if o["deviceIndex"]>=0}
    deathdev={key(o):o for o in death_donor["objects"] if o["deviceIndex"]>=0}
    assert prop(negdev[1,2])["point"]==-1
    assert minsize["gameRuleData"]["squadMinSize"]==1
    # Explicit native selected-party scorer and ordinary victim-side event.
    assert prop(schooldev[1,1])["applyTarget"]==target(1)
    assert prop(schooldev[1,2])["applyTarget"]==target(2)
    assert prop(deathdev[3,2])["applyTarget"]==target(1) and prop(deathdev[3,2])["bSendOnDeathByEnemy"]
    assert prop(deathdev[3,4])["applyTarget"]==target(2) and prop(deathdev[3,4])["bSendOnDeathByEnemy"]
    # Remove both old objects and every old endpoint, not merely change threshold.
    removed={(1,2),(3,2)}
    g["objects"]=[o for o in g["objects"] if key(o) not in removed]
    g["deviceEventList"]=[e for e in g["deviceEventList"] if ek(e["eventId"])[0] not in removed]
    for e in g["deviceEventList"]:
        e["relationEventId"]=[r for r in e["relationEventId"] if ek(r)[0] not in removed]
    g["deviceEventList"]=[e for e in g["deviceEventList"] if e["relationEventId"]]
    devices={key(o):o for o in g["objects"] if o["deviceIndex"]>=0}
    routes={ek(e["eventId"]):e for e in g["deviceEventList"]}
    def actions(k,e): return [ek(x) for x in routes[k,e]["relationEventId"]]
    def wire(k,e,a):
        row=dict(eventId=ref(k,e),relationEventId=[ref(*ep) for ep in a])
        if (k,e) in routes:routes[k,e].update(row)
        else:g["deviceEventList"].append(row);routes[k,e]=row
    # Logical pedestals in the old logical device cluster, not new geometry.
    origin=before[1,2]["spawnTransform"]["translation"]
    def add(o,k,name,p,i):
        assert k not in devices
        o=deepcopy(o);o.update(objectId=k[0],deviceIndex=k[1],userDeviceName=name,spawnWeight=1,groupId=-1)
        o["spawnTransform"]["translation"]=dict(x=origin["x"]+(i%5)*130,y=origin["y"]+(i//5+1)*130,z=origin["z"])
        o["spawnTransform"]["scale3D"]=dict(x=1,y=1,z=1)
        setprop(o,p);devices[k]=o;g["objects"].append(o)
    # For each scoreboard, same SelectedParty target on all changes.
    # Index 2+4*(team-1): base +5; next -1; next postspawn +1; next enemy death +1.
    def sk(team,kind):return (1,2+4*(team-1)+kind)
    def ep(team,kind,action):return sk(team,kind),action
    death={}
    next3=max(k[1] for k in devices if k[0]==3)+1
    for team in TEAMS:
        for kind,points,label,phase in [
            (0,START,"BASE 5","DeviceCreation"),
            (1,-1,"ENEMY REAL GROUND SPAWN -1","None"),
            (2,1,"POSTSPAWN +1 GUARDED","None"),
            (3,1,"ENEMY DEATH +1 GUARDED","None")]:
            p=prop(schooldev[1,team]);p.update(point=points,maxPointClamp=9999,minPointClamp=-9999,
                   targetPoint=100,activationRoundPhase=phase,condition=dict(bLimitActivateCount=False,maxActivateCount=1))
            add(schooldev[1,team],sk(team,kind),f"T{team} {label}",p,4*(team-1)+kind)
        # Victim-side ordinary death by enemy makes a single score change to
        # the opponent side. Do NOT also count the killer event.
        k=(3,next3+team-1);death[team]=k
        p=prop(deathdev[3,2 if team==1 else 4])
        assert {x for x,v in p.items() if x.startswith("bSend") and v}=={"bSendOnDeathByEnemy"}
        p["activationRoundPhase"]="None"
        add(deathdev[3,2 if team==1 else 4],k,f"T{team} ORDINARY DEATH BY ENEMY",p,8+team-1)
        wire(k,PLAYER,[ep(3-team,3,"ChangePointEvent")])
    # Use native TriggerPlayerSpawnInDevice once per actual formal spawn.
    # Warmup spawns may send bonus Activate, but the BeforeSpawn gate resets
    # bonus and counter states first. No respawn means no second live spawn.
    starts={t:[] for t in TEAMS}
    for k,o in before.items():
        if k[0]==2 and k[1]!=1:
            t=prop(o)["applyTarget"]["teamId"];starts[t].append(k)
            assert prop(o)["applyTarget"]==target(t)
            wire(k,SPAWN,actions(k,SPAWN)+[
                ep(3-t,1,"ChangePointEvent"),
                ep(3-t,2,"ActivateDevice"),
                ep(3-t,3,"ActivateDevice")])
    assert [len(starts[t]) for t in TEAMS]==[4,4]
    def disable():
        return [*((k,"DeactivateDevice") for k in death.values()),
                *(ep(t,j,"DeactivateDevice") for t in TEAMS for j in (1,2,3))]
    # Preserve the first-round sky and subsequent ground warmup placement.
    for k in ((9,1),(9,2),(9,5),(9,6),(9,7),(9,8)):
        wire(k,ROUND,disable()+actions(k,ROUND))
    # Native phases: BEFORE clears scores and sets five below six before any
    # official spawn count. AFTER closes count, applies +1 only when the
    # opposite side had >=1 observed formal spawn, opens normal elimination.
    r3=actions((9,3),ROUND)
    assert ((1,1),"ResetPointEvent") in r3
    r3=[x for x in r3 if x!=((1,1),"ResetPointEvent")]
    wire((9,3),ROUND,disable()+[((1,1),"ResetPointEvent")]+
         [ep(t,0,"ChangePointEvent") for t in TEAMS]+
         [ep(t,1,"ActivateDevice") for t in TEAMS]+r3)
    if (9,4) not in devices:raise AssertionError("Missing live phase")
    devices[9,4]["userDeviceName"]="LOCK REAL SPAWN COUNT / BEGIN LIVE DEATH COUNT"
    wire((9,4),ROUND,[ep(t,1,"DeactivateDevice") for t in TEAMS]+
        [ep(t,2,"ChangePointEvent") for t in TEAMS]+
        [ep(t,2,"DeactivateDevice") for t in TEAMS]+
        [(k,"ActivateDevice") for k in death.values()])
    g["gameRuleData"]["squadMinSize"]=1
    g["roundRuleData"]["goalScore"]=GOAL
    g["creatorData"].update(name=NAME,description=(
      "测试版：首局45秒空中选枪，后续8秒地面准备，5局3胜。"
      "计分5−对手正式出生人数+1，每次对手被敌方淘汰加1，达到6胜。"
      "非固定击杀数。须验证首局与后续回合初始比分，非Steam实测；自杀/掉线未覆盖。"))
    assert all(not (o["objectId"]==3 and (prop(o)["bSendOnEnemyKilledLast"] or prop(o)["bSendOnLastSurvival"])) for o in g["objects"] if o["deviceIndex"]>=0)
    return g

def simulate(g):
    """Reference integer arithmetic, NOT a PUBG event-runtime emulator."""
    total=0;early=0;matches=[]
    for n1,n2 in itertools.product(range(1,5),repeat=2):
        # Each indexed death permutation for either team order; repeated
        # warmup spawn events are ignored by the formal count gate.
        n={1:n1,2:n2}
        init={t:GOAL-n[3-t] for t in TEAMS}
        for seq in itertools.product(TEAMS,repeat=n1+n2):
            if seq.count(1)!=n1 or seq.count(2)!=n2:continue
            scores=init.copy();alive=n.copy();winner=None
            for v in seq:
                assert alive[v]>0
                alive[v]-=1;scores[3-v]+=1
                assert scores[3-v]==GOAL-alive[v]
                if scores[3-v]>=GOAL:
                    assert alive[v]==0;winner=3-v;break
                assert alive[v]>0;early+=1
            assert winner is not None
            total+=1
        matches.append(dict(team1=n1,team2=n2,score1=init[1],score2=init[2]))
    return dict(assumption="SelectedParty changes one team score per event; native formal spawn once/player; ordinary DeathByEnemy once/player",goal=GOAL,case_count=16,death_orders=total,nonfinal_elims_no_win=early,initial_scores=matches)

def main():
    a=argparse.ArgumentParser();a.add_argument("--toolkit",type=Path,required=True);a.add_argument("--source-root",type=Path,required=True);a.add_argument("--out-dir",type=Path,required=True);a.add_argument("--check",action="store_true")
    a=a.parse_args();sys.path.insert(0,str(a.toolkit.resolve()));sys.path.insert(0,str(a.source_root/"scripts"))
    from pugc_toolkit.pugc_codec import decode_raw,encode_raw
    from build_sky_templates import check_export
    src=lambda n:decode_raw((a.source_root/n).read_bytes())
    # Reconstruct the pre-V2 formal map exactly. The current official map
    # is V2 and must not become the input to this builder (would double-apply
    # the dynamic rule graph). The original build() remains a legacy fixture.
    from build_middle_duel_one_life import build as legacy_build, SKY,DONOR,SPEED_DONOR,SURVIVAL_DONOR,RELOBBY_DONOR
    orig=legacy_build(*(src(n) for n in (SKY,DONOR,SPEED_DONOR,SURVIVAL_DONOR,RELOBBY_DONOR)))
    assert sha256(encode_raw(orig)).hexdigest()=="1ac65a199db3ffcf45fe5119667c6fff70d1d23fce5e7531d37989ad4256448b"
    game=build(orig,src("艾伦格学校对掏图.pugc"),src("柱子打狙.pugc"),
               src("真假躲猫猫-双木.pugc"),src("学校barry喷子.pugc"))
    check_export(game)
    raw=encode_raw(game);assert decode_raw(raw)==game
    # Keep all world geometry, loadout equipment and existing device properties
    # (except retired scoring and renamed phase) exactly as in current master.
    assert [o for o in game["objects"] if o["deviceIndex"]<0]==[o for o in orig["objects"] if o["deviceIndex"]<0]
    old={key(o):o for o in orig["objects"] if o["deviceIndex"]>=0}
    new={key(o):o for o in game["objects"] if o["deviceIndex"]>=0}
    for k,o in old.items():
        if k in {(1,2),(3,2),(9,4)}:continue
        assert new[k]==o,k
    receipt=dict(schema=2,coordinate_space="game-xyz-cm",pugc_sha256=sha256(raw).hexdigest(),
      instances=[dict(id=f"dynamic-test-{i:04d}",objectId=o["objectId"],assembly="Original world geometry" if o["deviceIndex"]<0 else "Native match logic",zone="near") for i,o in enumerate(game["objects"])],approved_road={})
    out={NAME+".pugc":raw,NAME+".pugc.json":(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n").encode(),
         "dynamic_team_score_proxy.json":(json.dumps(simulate(game),ensure_ascii=False,indent=2)+"\n").encode()}
    for file,content in out.items():
        p=a.out_dir/file
        if a.check:assert p.read_bytes()==content,p
        else:p.write_bytes(content)
    print(f"{NAME}: {len(game['objects'])} objects, {len(new)} devices, {len(game['deviceEventList'])} routes; sha256 {receipt['pugc_sha256']}; {simulate(game)['death_orders']} proxy elimination orders")
if __name__=="__main__":main()
