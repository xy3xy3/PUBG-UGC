#!/usr/bin/env python3
"""Build a standalone fictional UGC one-life, medium-distance two-team duel."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import argparse
import json
import math
import sys

ROOT = Path(__file__).resolve().parent
NAME = "中距离对掏-一命-空中选枪"
SKY = "templates/基础-空中选枪-跳伞不复活.pugc"
DONOR = "1V1对掏图近中距离.pugc"
SPEED_DONOR = "双坡街区-60米-团战.pugc"
SURVIVAL_DONOR = "浅丘林地-100米-一命小圈.pugc"
RELOBBY_DONOR = "沙漠灰-空中选枪.pugc"
SCORE_GATE_DONOR = "1v1对掏图近距离.pugc"
# Same original main arena, with regularly spaced, mirror-symmetric rows.
# The pinned native island ground is 1058.59375cm at all eight positions.
SPAWN_X = [44150, 44850, 45650, 46200]
SPAWN_Y = {1:47240, 2:44120}
SPAWN_Z = 1064.59375
ROUND_SECONDS = 180
WARMUP_SECONDS = 45
INTERROUND_WARMUP_SECONDS = 30
MAX_ROUNDS = 5
WIN_ROUNDS = 3
SPAWN_EVENT = "TriggerPlayerSpawnInDevice"
ROUND_EVENT = "TriggerEventOnCondition"
TRIGGER = "TriggerEvent"

def key(o):
    return o["objectId"],o["deviceIndex"]

def prop(o):
    return json.loads(o["devicePropertyData"])

def setprop(o, p):
    o["devicePropertyData"] = json.dumps(p,ensure_ascii=False,separators=(",",":"))

def ekey(e):
    return key(e["deviceInstanceId"]),e["eventName"]

def ref(k,e):
    return {"deviceInstanceId":{"objectId":k[0],"deviceIndex":k[1]},"eventName":e}

def rotation(yaw):
    a=math.radians(yaw)/2
    return dict(x=0,y=0,z=math.sin(a),w=math.cos(a))

def is_main_prop(o):
    if o["deviceIndex"]>=0:
        return False
    t=o["spawnTransform"]["translation"]
    # Exclude the remote old select area, exterior props and spectator scenery.
    return 42000<t["x"]<48500 and 40500<t["y"]<49500

def build(template, donor, speed, survival, relobby, score_gate):
    game=deepcopy(template)
    assert len({g["dataVersion"] for g in (template,donor,speed,survival,relobby,score_gate)})==1
    assert len({g["buildVersion"] for g in (template,speed,survival)})==1
    # Older original duel is v3/2608.1.2. Output retains current 2612.1.1
    # base metadata and adopts only native catalog geometry and spawn fields.
    original={key(o):o for o in template["objects"] if o["deviceIndex"]>=0}
    donor_devices={key(o):o for o in donor["objects"] if o["deviceIndex"]>=0}
    speed_devices={key(o):o for o in speed["objects"] if o["deviceIndex"]>=0}
    surv_devices={key(o):o for o in survival["objects"] if o["deviceIndex"]>=0}
    # Stock sky deck/selection logic is preserved. Remove fallback parachute
    # device and obsolete on-kill heal device; direct team start instead.
    removed={(2,2),(20,1),(30,1)}
    game["objects"]=[o for o in game["objects"] if key(o) not in removed]
    game["deviceEventList"]=[e for e in game["deviceEventList"] if ekey(e["eventId"])[0] not in removed]
    devices={key(o):o for o in game["objects"] if o["deviceIndex"]>=0}
    routes={ekey(e["eventId"]): e for e in game["deviceEventList"]}
    def wire(k,event,*targets):
        row={"eventId":ref(k,event),"relationEventId":[ref(*t) for t in targets]}
        if (k,event) in routes: routes[k,event].update(row)
        else:game["deviceEventList"].append(row);routes[k,event]=row
    def add(o,k,label):
        assert k not in devices
        o=deepcopy(o)
        o.update(objectId=k[0],deviceIndex=k[1],userDeviceName=label,spawnWeight=1,groupId=-1)
        devices[k]=o;game["objects"].append(o)
        return o
    def update(k,**kw):
        p=prop(devices[k]);p.update(kw);setprop(devices[k],p)
    # Exact native main arena proportions and cover arrangement. Native editor
    # stores float32 scale noise; normalize only scale decimal precision.
    main=[deepcopy(o) for o in donor["objects"] if is_main_prop(o)]
    assert len(main)==80
    for o in main:
        o.update(spawnWeight=1,groupId=-1)
        o["spawnTransform"]["scale3D"]={a:round(v,2) for a,v in o["spawnTransform"]["scale3D"].items()}
    game["objects"].extend(main)
    # Close two actual corner gaps found by native mesh rays. Same original
    # boundary panel, thickness, height and facing; short sections only.
    for label,src,x,y,yaw in [("NW-SEAM",284,42340,48870,90),("SE-SEAM",287,46850,41740,-90)]:
        o=deepcopy(donor["objects"][src]);assert key(o)==(12018,-1)
        o["spawnTransform"].update(
            translation=dict(x=x,y=y,z=1690),
            rotation=rotation(yaw),
            scale3D=dict(x=1.6,y=6.3,z=6.3))
        o.update(userDeviceName="",spawnWeight=1,groupId=-1)
        game["objects"].append(o)
    # Eight safe, evenly spaced starts: exact mirror rows around y=45680.
    # Original donor has selected-party team assignment; positions are
    # adjusted symmetrically and ground height is verified offline.
    starts=[]
    for team,donor_ids,yaw in [(1,(1,3,4,5),-90),(2,(2,6,7,8),90)]:
        for j,(x,idx) in enumerate(zip(SPAWN_X,donor_ids),1):
            k=(2,2+len(starts));starts.append(k)
            o=add(donor_devices[2,idx],k,f"TEAM {team} START {j}")
            p=prop(o);assert p["applyTarget"]["targetType"]=="SelectedParty"
            assert p["applyTarget"]["teamId"]==team
            p.update(activationRoundPhase="None",bBaseSpawner=True,enemyDetectionSize=0)
            setprop(o,p)
            o["spawnTransform"].update(translation=dict(x=x,y=SPAWN_Y[team],z=SPAWN_Z),
                                       rotation=rotation(yaw),scale3D=dict(x=1,y=1,z=1))
            wire(k,SPAWN_EVENT,((20,3),"SetSpeedScale"))
    # Native multi-round desert sky map explicitly returns players to the
    # sky spawn during Standby_BeforeSpawn, disables every ground spawn,
    # then inversely switches and resets score at RoundStart_BeforeSpawn.
    relobby_devices={key(o):o for o in relobby["objects"] if o["deviceIndex"]>=0}
    relobby_routes={ekey(e["eventId"]):list(map(ekey,e["relationEventId"])) for e in relobby["deviceEventList"]}
    assert relobby["roundRuleData"]["roundGameCount"]>1
    assert prop(relobby_devices[9,2])["sendRoundEvent"]["roundEventCondition"]=="Standby_BeforeSpawn"
    assert ((2,1),"ActivateDevice") in relobby_routes[(9,2),ROUND_EVENT]
    assert any(k[0]==2 and k[1]!=1 and e=="DeactivateDevice" for k,e in relobby_routes[(9,2),ROUND_EVENT])
    assert ((2,1),"DeactivateDevice") in relobby_routes[(9,1),ROUND_EVENT]
    assert ((1,2),"ResetPointEvent") in relobby_routes[(9,1),ROUND_EVENT]
    assert prop(relobby_devices[9,1])["sendRoundEvent"]["roundEventCondition"]=="RoundStart_BeforeSpawn"
    # Reset only current score before each live round, not the native
    # round-win total. Do not leave the ground or score action active
    # in warmup. Redundant round-end and standby switches handle both
    # engines that persist device state and those that reset it.
    lobby_state=[((3,2),"DeactivateDevice"),((2,1),"ActivateDevice")] + [
        (k,"DeactivateDevice") for k in starts]
    initial_previews=list(map(ekey,routes[(9,2),ROUND_EVENT]["relationEventId"]))
    assert len(initial_previews)==39 and all(k[0]==11 and e=="ActionSpawnItem" for k,e in initial_previews)
    wire((9,1),ROUND_EVENT,*lobby_state)
    wire((9,2),ROUND_EVENT,*lobby_state,*initial_previews)
    wire((9,3),ROUND_EVENT,((3,2),"DeactivateDevice"),((1,1),"ResetPointEvent"),
         ((2,1),"DeactivateDevice"),*((k,"ActivateDevice") for k in starts))
    # Use the exact existing speed-only native devices and play-area events.
    for k in ((6,1),(20,2),(20,3)):
        add(speed_devices[k],k,speed_devices[k]["userDeviceName"])
    speed_routes={ekey(e["eventId"]):e for e in speed["deviceEventList"]}
    for event in (((2,1),SPAWN_EVENT),((6,1),"OnEnterEvent"),((6,1),"OnExitEvent")):
        wire(*event,*[ekey(r) for r in speed_routes[event]["relationEventId"]])
    # Original mid-duel donor emits a final-enemy kill. LastSurvival is a
    # separate native fallback for final deaths not caused by an enemy kill.
    # Both reach the same one-point, round-capped winner action. No
    # lifetime activation cap (the native original 15-round duel uses false),
    # which otherwise might leave subsequent rounds unable to score.
    final_event=next(e for e in donor["deviceEventList"] if ekey(e["eventId"])==((3,3),TRIGGER))
    assert prop(donor_devices[3,3])["bSendOnEnemyKilledLast"]
    assert ekey(final_event["relationEventId"][0])==((1,3),"ChangePointEvent")
    assert prop(surv_devices[3,2])["bSendOnLastSurvival"]
    devices[3,2]["userDeviceName"]="FINAL ENEMY / LAST SURVIVOR"
    update((3,2),activationRoundPhase="None",bSendOnEnemyKilled=False,
           bSendOnEnemyKilledLast=True,bSendOnLastSurvival=True)
    devices[1,2]["userDeviceName"]="WIN ONE ROUND"
    assert not prop(donor_devices[1,3])["condition"]["bLimitActivateCount"]
    update((1,2),point=1,maxPointClamp=1,minPointClamp=0,targetPoint=1,
           condition=dict(bLimitActivateCount=False,maxActivateCount=1))
    wire((3,2),TRIGGER,((1,2),"ChangePointEvent"))
    # The original near-distance duel has a native Score Manager condition
    # event. On reaching the one-point target, close this round's winner
    # listener; only AfterSpawn on the next round opens it again.
    score_gate_route=next(e for e in score_gate["deviceEventList"]
                          if ekey(e["eventId"])==((1,2),ROUND_EVENT))
    assert ref((9,1),"ActivateDevice") in score_gate_route["relationEventId"]
    wire((1,2),ROUND_EVENT,((3,2),"DeactivateDevice"))
    # Activate winner listener only after official ground spawning, not
    # during sky warm-up. RoundEnd/Standby/BeforeSpawn then deactivate
    # listener until the next live round. No guessed tag clear semantics:
    # original selectors reissue each chosen slot through the tag listeners.
    # At timer expiry a zero-score tie is possible.
    add(surv_devices[9,4],(9,4),"LIVE ROUND ENABLE WIN")
    wire((9,4),ROUND_EVENT,((3,2),"ActivateDevice"))
    game["gameRuleData"].update(teamSize=2,squadSize=4,teamDistributionMethod="Custom",
        teamKillDamageModifier=0,enableDBNO=False,cameraViewBehaviour="FpsAndTps",
        useRespawn=False,respawnBuffEnabled=False,enableLootBox=False,useScoreLeaderboard=True)
    game["roundRuleData"].update(roundGameCount=MAX_ROUNDS,goalRoundCount=WIN_ROUNDS,goalScore=1,
        timeLimit=ROUND_SECONDS,warmupTime=WARMUP_SECONDS,roundWarmupTime=INTERROUND_WARMUP_SECONDS,
        bSaveInventoryWhenRoundEnded=False,bSaveInventoryWhenDied=False)
    game["creatorData"].update(name=NAME,description=(
        "参考原1V1对掏近中距离。空中两个主武器槽各19种选择，首轮45秒、后续30秒准备，正式开始直接分队地面出生；"
        "两队对称31.2米出生距离，本回合阵亡不复活，180秒每局，最多5局先胜3局。2至8人。"))
    assert [o for o in game["objects"] if key(o)[1]<0 and o["spawnTransform"]["translation"]["z"]>5000]==[
        o for o in template["objects"] if key(o)[1]<0 and o["spawnTransform"]["translation"]["z"]>5000]
    # All 38 native slot tags, consoles and each corresponding grant,
    # 38 spawn listeners, 39 preview items: exact original payload/transforms.
    for k in original:
        if k[0] in (8,11,12,18) or k[0]==3 and k[1]>=3:
            assert devices[k]==original[k]
    for e in template["deviceEventList"]:
        k,event=ekey(e["eventId"])
        if k[0] in (8,11,12,18) or k[0]==3 and k[1]!=2:
            assert routes[k,event]==e
    assert list(map(ekey,routes[(9,2),ROUND_EVENT]["relationEventId"]))==lobby_state+initial_previews
    for phase in ((9,1),(9,2),(9,3),(9,4)):
        assert prop(devices[phase])["applyRoundScope"]["roundConditionScope"]=="AllRounds"
    assert len(starts)==8
    assert len([k for k in devices if k[0]==2])==9
    assert set(o["deviceIndex"] for o in game["objects"] if o["objectId"]==18)==set(range(1,39))
    return game

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--toolkit",type=Path,required=True)
    p.add_argument("--source-root",type=Path,default=ROOT)
    p.add_argument("--out-dir",type=Path,default=ROOT)
    p.add_argument("--check",action="store_true")
    a=p.parse_args()
    sys.path.insert(0,str(a.toolkit.resolve()))
    sys.path.insert(0,str(a.source_root/"scripts"))
    from pugc_toolkit.pugc_codec import decode_raw,encode_raw
    from build_sky_templates import check_export
    game=build(*(decode_raw((a.source_root/p).read_bytes()) for p in (SKY,DONOR,SPEED_DONOR,SURVIVAL_DONOR,RELOBBY_DONOR,SCORE_GATE_DONOR)))
    check_export(game)
    raw=encode_raw(game)
    assert decode_raw(raw)==game
    labels=[]
    for i,o in enumerate(game["objects"]):
        z=o["spawnTransform"]["translation"]["z"]
        if z>5000:
            assembly="Sky dual-slot selectors"
        elif o["objectId"]==2:
            assembly="Ground team spawns"
        elif o["deviceIndex"]>=0:
            assembly="Round rules"
        else:
            assembly="Native medium-distance arena"
        labels.append(dict(id=f"mid-duel-{i:04d}",objectId=o["objectId"],assembly=assembly,zone="near"))
    receipt=dict(schema=2,coordinate_space="game-xyz-cm",pugc_sha256=sha256(raw).hexdigest(),
                 instances=labels,approved_road={})
    outputs={a.out_dir/(NAME+".pugc"):raw,a.out_dir/(NAME+".pugc.json"):
        (json.dumps(receipt,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode()}
    if a.check:
        for path,content in outputs.items():assert path.read_bytes()==content,path
    else:
        a.out_dir.mkdir(parents=True,exist_ok=True)
        for path,content in outputs.items():path.write_bytes(content)
    print(f"{NAME}: {len(game['objects'])} objects, {sum(o['deviceIndex']>=0 for o in game['objects'])} devices, {len(game['deviceEventList'])} routes, SHA256={receipt['pugc_sha256']}")

if __name__=="__main__":main()
