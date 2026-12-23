#!/usr/bin/env python3
"""Generate the standalone fictional PUBG UGC bridge challenge from native donors.

All geometry uses game-coordinate centimetres. No runtime scripts or extra assets
are installed into Steam; the encoded file references native UGC catalog IDs.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
NAME = "飞夺泸定桥-人机攻防"
CX, CY, TOP = 18500, 45450, 1200
ATTACK, DEFEND = 1, 2
BRIDGE_HALF = 2200
WAVE_DEVICES = 3
WAVE_REPEATS = 7
WAVE_INTERVAL = 20
GOAL = 10
DONORS = {
    "base": "基础.pugc",
    "team": "守点.pugc",
    "rifles": "沙漠灰.pugc",
    "tommy": "真假躲猫猫-双木.pugc",
    "ai": "山体作战AI练枪图.pugc",
    "objective": "第五风格.pugc",
    "arrived": "张大炮的训练场免费版1029.pugc",
}
KIT_ID = (12, 1)
WIN_SCORE = (1, 3)
FINAL = (23, 2)
MID = (23, 1)

def device_key(o):
    return o["objectId"], o["deviceIndex"]

def properties(o):
    return json.loads(o["devicePropertyData"])

def ref(key, event):
    return {"deviceInstanceId": {"objectId": key[0], "deviceIndex": key[1]}, "eventName": event}

def target(kind, team=1, tag=""):
    return dict(targetType=kind, teamId=team, squadMemberId=1, targetPlayerTag=tag)

def at(x, y, z, yaw=0, scale=(1,1,1), rotation=None):
    a = math.radians(yaw)/2
    return {
        "translation": dict(x=CX+x, y=CY+y, z=z),
        "rotation": dict(zip("xyzw",rotation or (0,0,math.sin(a),math.cos(a)))),
        "scale3D": dict(zip("xyz",scale)),
    }

def item(name, count=1):
    return dict(itemId=name, itemCount=count)

def empty_weapon():
    return dict(weaponItem=item("None"), attachmentIds=[], bReloadedWhenProvide=True,
                bReloadWithoutAnyAmmo=False, bInfiniteAmmo=False)

class MapBuilder:
    def __init__(self, games):
        self.games = games
        self.game = deepcopy(games["base"])
        self.game["objects"] = []
        self.game["deviceEventList"] = []
        self.labels = []
        self.devices = {}
        self.events = {}

    def obj(self, label, o, assembly):
        self.game["objects"].append(o)
        self.labels.append({"id":label, "objectId":o["objectId"], "zone":"near", "assembly":assembly})

    def prop(self,label,oid,x,y,z,*,yaw=0,scale=(1,1,1),rotation=None,assembly="Scenery"):
        self.obj(label,dict(objectId=oid,deviceIndex=-1,userDeviceName="",
                            spawnTransform=at(x,y,z,yaw,scale,rotation)),assembly)

    def src(self, game, key):
        matches = [o for o in self.games[game]["objects"] if device_key(o)==key]
        assert len(matches)==1,(game,key,len(matches))
        return matches[0]

    def device(self, donor, donor_key, key, label, x,y,z, *, yaw=0, changes=None):
        assert key not in self.devices
        o = deepcopy(self.src(donor,donor_key))
        c = properties(o)
        if changes:
            c.update(deepcopy(changes))
        o.update(objectId=key[0],deviceIndex=key[1],userDeviceName=label,
                 spawnTransform=at(x,y,z,yaw),spawnWeight=1,groupId=-1,
                 devicePropertyData=json.dumps(c,ensure_ascii=False,separators=(",",":")))
        self.devices[key]=o
        self.obj(f"device-{key[0]}-{key[1]}",o,"Native gameplay devices")
        return c

    def wire(self, source, event, *targets):
        key=(source,event)
        assert key not in self.events and targets
        route={"eventId":ref(source,event),
               "relationEventId":[ref(k,e) for k,e in targets]}
        self.events[key]=route
        self.game["deviceEventList"].append(route)

    def floor(self,label,x0,x1,y0,y1,*,assembly="Bridge deck"):
        # #13001 native mesh bounds [0,-1000,0] to [1000,0,20.42] cm.
        self.prop(label,13001,x0,y1,TOP-20.42,scale=((x1-x0)/1000,(y1-y0)/1000,1),assembly=assembly)

    def beam(self,label,start,end,*,thickness=.35,assembly="Suspension-style details"):
        # Native wooden #12068, local +Z axis, 6m long. Set quaternion from +Z to segment.
        v=[b-a for a,b in zip(start,end)]
        length=math.sqrt(sum(i*i for i in v))
        ux,uy,uz=(i/length for i in v)
        if uz < -.99999:
            q=(1,0,0,0)
        else:
            q=(-uy,ux,0,1+uz)
            norm=math.sqrt(sum(i*i for i in q)); q=tuple(i/norm for i in q)
        self.prop(label,12068,*start,scale=(thickness,thickness,round(length/600,2)),
                  rotation=q,assembly=assembly)

    def iron(self,label,start,end,*,thickness=.50,assembly="Iron chain framework"):
        # Native VK iron-fence post #12072: -100..262 cm along local Z.
        v=[b-a for a,b in zip(start,end)]
        length=math.sqrt(sum(i*i for i in v))
        ux,uy,uz=(i/length for i in v)
        if uz < -.99999:
            q=(1,0,0,0)
        else:
            q=(-uy,ux,0,1+uz)
            norm=math.sqrt(sum(i*i for i in q)); q=tuple(i/norm for i in q)
        sz=max(.10,round(length/362,2))
        pivot=(start[0]+100*sz*ux,start[1]+100*sz*uy,start[2]+100*sz*uz)
        self.prop(label,12072,*pivot,scale=(thickness,thickness,sz),
                  rotation=q,assembly=assembly)

    @staticmethod
    def mulq(a,b):
        x,y,z,w=a; X,Y,Z,W=b
        return (w*X+x*W+y*Z-z*Y,w*Y-x*Z+y*W+z*X,
                w*Z+x*Y-y*X+z*W,w*W-x*X-y*Y-z*Z)

    def chain(self,label,y,height,*,deck=False,has_board=None):
        """Native ring mesh #16087, compressed into interleaved oval links.
        Its original tire material is dark rubber, not actual steel; #12072
        iron-post geometry is used for metallic strands and anchorage.
        """
        n=math.ceil(4400/28)
        pitch=4400/n
        # Continuous thin iron strand beneath the interlinked ring geometry.
        for j in range(16):
            x=-2200+j*275
            self.iron(f"{label}-rod-{j}",(x,y,height(x)-5),
                      (x+275,y,height(x+275)-5),thickness=.35)
        h=math.sqrt(.5)
        base=(0,0,-h,h)                 # local Y -> world X
        roll=(h,0,0,h)                 # alternate ring plane
        for i in range(n):
            x=-2200+(i+.5)*pitch
            plank_index=min(146,max(0,int((x+2200)//30)))
            # Rings under placed wooden boards aren't needed; outboard rings
            # remain visible across the whole bridge.
            if deck and abs(y)<180 and has_board(plank_index):
                continue
            slope=math.atan2(height(x+1)-height(x-1),2)
            q=self.mulq((0,-math.sin(slope/2),0,math.cos(slope/2)),
                        self.mulq(roll,base) if i%2 else base)
            z=height(x)
            if deck and abs(y)<180:
                # Keep ring tops low and horizontal links visible without a
                # significant height discontinuity in the middle walkway.
                z+=3 if i%2 else -3
            self.prop(f"{label}-link-{i:03d}",16087,x,y,z,
                      scale=(.10,.40,.18),rotation=q,
                      assembly="Interleaved oval links")

    def scenery(self):
        # Elevated bank platforms beside the native island and over its water.
        for sign,label in ((-1,"Arrival bank"),(1,"Destination bank")):
            a,b=sorted((sign*BRIDGE_HALF,sign*(BRIDGE_HALF+2000)))
            for i in range(2):
                for j in range(2):
                    self.floor(f"bank-{sign}-{i}-{j}",a+1000*i,a+1000*(i+1),-900+900*j,900*j,assembly=label)
            # Native large rock mesh columns remain below walkable surface.
            for i,dx in enumerate((550,1500)):
                for j,dy in enumerate((-480,480)):
                    self.prop(f"cliff-{sign}-{i}-{j}",15017,sign*(BRIDGE_HALF+dx),dy,-820,
                              yaw=(90 if sign<0 else 270)+i*14-j*19,
                              scale=(1.02,.77,1.66),assembly="Rocky banks")
            for j,dy in enumerate((-780,780)):
                self.prop(f"bank-rock-{sign}-{j}",15026,sign*(BRIDGE_HALF+1350),dy,TOP-100,
                          yaw=sign*30+j*120,scale=(.72,.66,.55),assembly="Rocky banks")
            # Simple peripheral native wall pieces; keep all named routes open.
            for j in range(4):
                x=a+500*j
                for edge in (-1,1):
                    self.prop(f"bank-edge-{sign}-{j}-{edge}",12063,x,edge*885,TOP,
                              scale=(1.64,1,1),assembly=label)
            for j in range(3):
                self.prop(f"bank-end-{sign}-{j}",12063,sign*(BRIDGE_HALF+1990),-900+j*600,TOP,
                          yaw=90,scale=(1.96,1,1),assembly=label)
            for j,dy in enumerate((-450,450)):
                self.prop(f"crate-{sign}-{j}",16014,sign*(BRIDGE_HALF+500),dy,TOP,
                          yaw=90 if j==0 else 0,scale=(.88,.88,.88),assembly=label)

        # No full-width modern catwalk. Nine longitudinal chain rows and
        # two side pairs evoke the original iron-chain silhouette. A continuous
        # three narrow recessed native metal lanes support the unchanged AI paths.
        # The outer margins really have gaps wherever there are no wooden boards.
        # #13003 native metal plate bounds x +/-87.7cm; y -166.3..162.3cm,
        # top 6.5cm. 4m-pitch overlapping modules leave two narrow real slots.
        for lane,y in enumerate((-115,0,115)):
            for i in range(11):
                self.prop(f"deck-lane-{lane}-{i}",13003,-2000+400*i,y+.6,TOP-13,
                          scale=(2.60,.30,.30),assembly="Recessed metal support lanes")
        self.floor("checkpoint", -280,280,-300,300,assembly="Checkpoint deck")

        def has_board(i):
            x=-2185+i*30
            return i<8 or i>=139 or abs(x)<300 or i%7 in (0,1,2)

        for k,y in enumerate(range(-200,201,50)):
            self.chain(f"deck-chain-{k+1}",y,lambda x: TOP-3,
                       deck=True,has_board=has_board)

        for i in range(147):
            if not has_board(i):
                continue
            x=-2185+i*30
            self.prop(f"plank-{i:03}",12068,x,210,TOP-5,
                      rotation=(math.sqrt(.5),0,0,math.sqrt(.5)),
                      scale=(.99,.35,.70),assembly="Grouped partial timber decking")
        for side in (-1,1):
            y=side*236
            sag=lambda x: TOP+140+225*(x/2200)**2
            rail=lambda x: TOP+96+12*(x/2200)**2
            self.chain(f"side-upper-{side}",y,sag)
            self.chain(f"side-lower-{side}",y,rail)
            for i,x in enumerate((-2200,-1650,-1100,-550,0,550,1100,1650,2200)):
                if i in (0,8):
                    # Substantial steel-colored suspension anchors on both banks.
                    self.iron(f"tower-{side}-{i}",(x,y,TOP-110),(x,y,TOP+390),thickness=1.15)
                    self.iron(f"anchor-{side}-{i}",(x,y,TOP+365),
                              (x+(180 if i==8 else -180),y,TOP+5),thickness=.82)
                else:
                    self.iron(f"hanger-{side}-{i}",(x,y,TOP-4),(x,y,sag(x)),thickness=.52)
        for i,x in enumerate((-2200,2200)):
            self.iron(f"crossbar-{i}",(x,-236,TOP+382),(x,236,TOP+382),thickness=.82)

    def rules(self):
        g=self.game
        g["gameRuleData"].update(teamSize=2,squadSize=5,squadMinSize=0,
            perTeamRules=[],teamDistributionMethod="Custom",teamKillDamageModifier=0,
            enableDBNO=False,useRespawn=True,respawnPeriod=8,
            respawnBuffEnabled=True,respawnInvincibleDuration=3,
            enableLootBox=False,useScoreLeaderboard=True)
        g["roundRuleData"].update(roundGameCount=1,goalRoundCount=1,goalScore=GOAL,
            timeLimit=180,warmupTime=5,roundWarmupTime=5,
            bSaveInventoryWhenRoundEnded=False,bSaveInventoryWhenDied=False)
        g["userSelectableData"]["modUserSelectPlayType"]="NONE"
        g["creatorData"].update(name=NAME,description=(
            "44米铁索风格悬桥，分组木板和深色链环，人机协同占点。1队汤姆逊，2队M416/M16A4。"
            "单回合180秒，真人或AI到达最终目标获胜；手动换边。"))
        # The two raw rifle slot definitions are copied intact from the
        # owner's real desert-map kit, not invented asset identifiers.
        atk_cfg=properties(self.src("team",(12,2)))
        atk=deepcopy(atk_cfg["itemInfo"])
        tommy=deepcopy(properties(self.src("tommy",(12,10)))["itemInfo"]["primaryWeapon1"])
        assert tommy["weaponItem"]["itemId"]=="Item_Weapon_Thompson_C"
        tommy.update(attachmentIds=[],bReloadedWhenProvide=True,bReloadWithoutAnyAmmo=False,bInfiniteAmmo=False)
        atk.update(primaryWeapon1=tommy,primaryWeapon2=empty_weapon(),pistolWeaponId=empty_weapon(),meleeWeaponId=item("None"),
                   stackableItems=[item("Item_Ammo_9mm_C",90),item("Item_Heal_Bandage_C",3)])
        defense=deepcopy(properties(self.src("rifles",(12,4)))["itemInfo"])
        assert defense["primaryWeapon1"]["weaponItem"]["itemId"]=="Item_Weapon_M16A4_C"
        assert defense["primaryWeapon2"]["weaponItem"]["itemId"]=="Item_Weapon_HK416_C"
        defense["primaryWeapon1"],defense["primaryWeapon2"]=defense["primaryWeapon2"],defense["primaryWeapon1"]
        for slot in ("primaryWeapon1","primaryWeapon2"):
            defense[slot].update(bReloadedWhenProvide=True,bReloadWithoutAnyAmmo=False,bInfiniteAmmo=False)
        defense.update(pistolWeaponId=empty_weapon(),meleeWeaponId=item("None"),
                   stackableItems=[item("Item_Ammo_556mm_C",180),item("Item_Heal_FirstAid_C",2),
                                   item("Item_Boost_EnergyDrink_C",2)])
        self.device("team",(12,2),KIT_ID,"ATTACKER KIT",-4010,-790,TOP+30,
                    changes={"recipientType":target("ActivatingPlayer"),"inventoryAction":"AllClear","itemInfo":atk})
        self.device("team",(12,1),(12,2),"DEFENDER KIT",4010,-790,TOP+30,
                    changes={"recipientType":target("ActivatingPlayer",2),"inventoryAction":"AllClear","itemInfo":defense})
        # Native Swyp93 donor uses ActivatingPlayer for AI-spawn item grants.
        bot=deepcopy(atk)
        bot["stackableItems"]=[item("Item_Ammo_9mm_C",60)]
        self.device("team",(12,2),(12,3),"ATTACKER NPC KIT",-4010,-690,TOP+30,
                    changes={"recipientType":target("ActivatingPlayer"),"inventoryAction":"AllClear","itemInfo":bot})
        for side,team,kit,n in ((-1,ATTACK,KIT_ID,6),(1,DEFEND,(12,2),6)):
            for j in range(n):
                x=side*(3500+300*(j//3))
                y=(-300,0,300)[j%3]
                key=(2,1+j+(0 if side<0 else 6))
                self.device("team",(2,1),key,f"TEAM {team} START {j+1}",x,y,TOP+6,
                    yaw=0 if side<0 else 180,
                    changes={"applyTarget":target("SelectedParty",team),"bBaseSpawner":True,
                             "enemyDetectionSize":0,"activationRoundPhase":"DeviceCreation"})
                self.wire(key,"TriggerPlayerSpawnInDevice",(kit,"ActionProvideItem"))

        # Defense starts at 1, attackers need a terminal event worth GOAL.
        # A higher goal than the maximum human squad size also protects against
        # any client-side aggregation of the defense baseline per teammate.
        # This prevents a failed midpoint or score tie becoming an attacker win.
        for key,point,recipient,cap,label in [
            ((1,1),1,target("AllPlayers"),9999,"RESET SCORE"),
            ((1,2),1,target("SelectedParty",DEFEND),1,"DEFENSE TIMEOUT BASELINE"),
            (WIN_SCORE,GOAL,target("SelectedParty",ATTACK),GOAL,"ATTACK OBJECTIVE WIN")]:
            self.device("objective",(1,2),key,label,4100,-650+100*key[1],TOP+30,
                changes={"applyTarget":recipient,"point":point,"maxPointClamp":cap,
                         "minPointClamp":0,"targetPoint":GOAL, "condition":{"bLimitActivateCount":key==WIN_SCORE,"maxActivateCount":1}})
        for key,x,radius,seconds,label in [(MID,0,260,4,"MID BRIDGE CHECKPOINT"),
                                          (FINAL,2900,330,10,"END CAPTURE")]:
            self.device("objective",(23,2),key,label,x,0,TOP+50,
                changes={"targetInfo":target("SelectedParty",ATTACK),
                         "captureTimeSeconds":seconds,
                         "captureTimePerTeamMemberSeconds":1,
                         "bKeepCapturedState":True,"bUseCoolDown":True,
                         "capturedCooldownSeconds":180,"bProgressOnStalemateByMajorityTeam":False,
                         "sphereRadius":radius,"activationRoundPhase":"None"})
        self.wire(MID,"OnCapturedTrigger",(FINAL,"ActivateDevice"))
        self.wire(FINAL,"OnCapturedTrigger",(WIN_SCORE,"ChangePointEvent"))

        # Three lane-local navigation chains with native terminal event.
        # Explicit arrival rewards the attack side even if Steam's standard
        # capture volume doesn't treat spawned AI as players.
        spawners=[]
        for lane,y in enumerate((-115,0,115)):
            indices=tuple(range(lane*5+1,lane*5+6))
            xs=(-2850,-1800,0,2000,2900)
            for j,(idx,x) in enumerate(zip(indices,xs)):
                nxt=(39,indices[j+1]) if j<len(xs)-1 else (-1,-1)
                self.device("ai",(39,1),(39,idx),f"NPC L{lane+1} NODE {j+1}",x,y,TOP+8,
                    changes={"cadidateNavPointList":[{"availAITeamId":ATTACK,
                        "nextPointNavDevice":{"objectId":nxt[0],"deviceIndex":nxt[1]},"weight":1}]})
            self.wire((39,indices[2]),"TriggerAIReachedPoint",(FINAL,"ActivateDevice"))
            self.wire((39,indices[-1]),"TriggerAIReachedPoint",(WIN_SCORE,"ChangePointEvent"))
            sp=(34,lane+1)
            self.device("ai",(34,1),sp,f"ATTACK NPC {lane+1}",-3200,y,TOP+6,
                changes={"teamId":ATTACK,"maxSpawnCount":1,"stanceOption":"Stand",
                         "actionOption":"NavigationMove","firstNavDevice":{"objectId":39,"deviceIndex":indices[0]},
                         "bTeleportToFirstNavDevice":False,"bMoveAtDeviceTransform":True})
            self.wire(sp,"TriggerDummySpawn",((12,3),"ActionProvideItem"))
            spawners.append((sp,"ActionDummySpawn"))
        self.device("ai",(10,1),(10,1),"NPC WAVE TIMER",-4010,-590,TOP+40,
            changes={"repeatCount":WAVE_REPEATS,"intervalSecond":WAVE_INTERVAL,
                     "bShowWidget":False,"activationRoundPhase":"DeviceCreation"})
        self.wire((10,1),"TriggerTime",*spawners)
        self.device("ai",(9,1),(9,1),"ROUND START",-4010,-490,TOP+40)
        self.wire((9,1),"TriggerEventOnCondition",
                  ((1,1),"ResetPointEvent"),((1,2),"ChangePointEvent"),
                  (MID,"ActivateDevice"),*spawners,((10,1),"StartTimer"))
        # Reset players who fall well below the bridge, so falling doesn't trap
        # them in the surrounding water. The game-native trigger and damage
        # action use identical fields to existing source maps.
        self.device("objective",(6,1),(6,1),"FALL RESET AREA",0,0,300,
            changes={"applyTarget":target("AllPlayers"),"volumeShape":"Box",
                     "boxExtent":{"x":4600,"y":1300,"z":500},"triggerType":"OnEnter","visualizeColor":"None"})
        # Native DamagePlayer target documented by AI-navigation donor.
        self.device("arrived",(17,9),(17,1),"FALL RESET",0,0,200,
            changes={"applyTarget":target("ActivatingPlayer"),"damageAmount":1000})
        self.wire((6,1),"OnEnterEvent",((17,1),"DamagePlayer"))

    def check(self):
        dev=self.devices
        assert len(self.labels)==len(self.game["objects"])
        assert len(set(o["id"] for o in self.labels))==len(self.labels)
        assert len(dev)==sum(o["deviceIndex"]>=0 for o in self.game["objects"])
        for (src,event),route in self.events.items():
            assert src in dev and len(route["relationEventId"])<=100
            for dst in route["relationEventId"]:
                assert device_key(dst["deviceInstanceId"]) in dev
        assert self.game["roundRuleData"]["goalScore"]==GOAL
        assert properties(dev[WIN_SCORE])["maxPointClamp"]==GOAL
        assert properties(dev[(1,2)])["point"]==1
        assert properties(dev[(1,2)])["applyTarget"]["teamId"]==DEFEND
        assert properties(dev[WIN_SCORE])["applyTarget"]["teamId"]==ATTACK
        assert properties(dev[FINAL])["activationRoundPhase"]=="None"
        assert len([k for k in dev if k[0]==34])==WAVE_DEVICES
        for team,kit in ((ATTACK,(12,1)),(DEFEND,(12,2))):
            for k,o in dev.items():
                if k[0]==2 and properties(o)["applyTarget"]["teamId"]==team:
                    assert self.events[k,"TriggerPlayerSpawnInDevice"]["relationEventId"]==[ref(kit,"ActionProvideItem")]
        for k in ((12,1),(12,3)):
            cfg=properties(dev[k])
            inv=cfg["itemInfo"]
            assert inv["primaryWeapon1"]["weaponItem"]["itemId"]=="Item_Weapon_Thompson_C"
            assert not inv["primaryWeapon1"]["attachmentIds"]
            assert all(inv[s]["weaponItem"]["itemId"]=="None" for s in ("primaryWeapon2","pistolWeaponId"))
            assert inv["meleeWeaponId"]["itemId"]=="None"
        defense=properties(dev[(12,2)])["itemInfo"]
        assert [defense[k]["weaponItem"]["itemId"] for k in ("primaryWeapon1","primaryWeapon2")]==["Item_Weapon_HK416_C","Item_Weapon_M16A4_C"]
        assert [len(defense[k]["attachmentIds"]) for k in ("primaryWeapon1","primaryWeapon2")]==[5,4]
        wins=[(k,e) for (k,e),r in self.events.items() if ref(WIN_SCORE,"ChangePointEvent") in r["relationEventId"]]
        assert len(wins)==1+WAVE_DEVICES
        for i in range(WAVE_DEVICES):
            final=(39,i*5+5)
            assert (final,"TriggerAIReachedPoint") in wins
            assert properties(dev[final])["cadidateNavPointList"][0]["nextPointNavDevice"]=={"objectId":-1,"deviceIndex":-1}
        assert properties(dev[(10,1)])["repeatCount"]==WAVE_REPEATS
        assert (WAVE_REPEATS*WAVE_INTERVAL)<180
        return self.game

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--toolkit",required=True,type=Path)
    p.add_argument("--source-root",type=Path,default=ROOT)
    p.add_argument("--out-dir",type=Path,default=ROOT)
    p.add_argument("--check",action="store_true")
    a=p.parse_args()
    sys.path.insert(0,str(a.toolkit.resolve()))
    sys.path.insert(0,str(a.source_root/"scripts"))
    from pugc_toolkit.pugc_codec import decode_raw,encode_raw
    from build_sky_templates import check_export
    games={k:decode_raw((a.source_root/v).read_bytes()) for k,v in DONORS.items()}
    m=MapBuilder(games)
    m.scenery()
    m.rules()
    game=m.check()
    check_export(game)
    raw=encode_raw(game)
    assert decode_raw(raw)==game
    receipt={"schema":2,"coordinate_space":"game-xyz-cm","pugc_sha256":sha256(raw).hexdigest(),
             "instances":m.labels,"approved_road":{}}
    outputs={a.out_dir/(NAME+".pugc"):raw,a.out_dir/(NAME+".pugc.json"):
             (json.dumps(receipt,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode()}
    for name,value in outputs.items():
        if a.check:
            assert name.read_bytes()==value,name
        else:
            name.write_bytes(value)
    print(f"{NAME}: {len(game['objects'])} objects, {len(m.devices)} devices, {len(m.events)} routes, SHA256 {receipt['pugc_sha256']}")

if __name__=="__main__":
    main()
