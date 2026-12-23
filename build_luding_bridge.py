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
# Public architectural dimensions: 103.67m span, 3m width, 9 bottom / 4 side chains.
# Sag and bank heights are explicitly gameplay adaptations, not historical measurements.
BRIDGE_HALF = 5183.5
BRIDGE_WIDTH = 300
LEFT_TOP, RIGHT_TOP, SAG = 1400, 1600, 500
ROUND_TIME = 240
PLANK_COUNT = math.ceil(2*BRIDGE_HALF/30)
PLANK_PITCH = 2*BRIDGE_HALF/PLANK_COUNT
NAV_X = [-BRIDGE_HALF-650] + [
    -BRIDGE_HALF + 2*BRIDGE_HALF*i/14 for i in range(15)
] + [BRIDGE_HALF+700]
NAV_COUNT = len(NAV_X)
FALL_TOP = 750

def bridge_height(x):
    u=max(-1,min(1,x/BRIDGE_HALF))
    return (LEFT_TOP+RIGHT_TOP)/2 + (RIGHT_TOP-LEFT_TOP)*u/2 - SAG*(1-u*u)

def bridge_angle(x):
    if abs(x)>BRIDGE_HALF: return 0.0
    u=x/BRIDGE_HALF
    return math.atan(((RIGHT_TOP-LEFT_TOP)/2+2*SAG*u)/BRIDGE_HALF)

def old_position(x,z):
    if abs(x)>2200:
        nx=math.copysign(BRIDGE_HALF+abs(x)-2200,x)
    else:
        nx=x*BRIDGE_HALF/2200
    return nx,bridge_height(nx)+(z-TOP)

def plank_index(x):
    return min(PLANK_COUNT-1,max(0,int((x+BRIDGE_HALF)/PLANK_PITCH)))

def plank_center(i):
    return -BRIDGE_HALF+(i+.5)*PLANK_PITCH

def has_board(i):
    x=plank_center(i)
    return abs(x)>BRIDGE_HALF-600 or abs(x)<250 or i%12<6

def open_side(x,y):
    if abs(y)<70 or abs(x)>BRIDGE_HALF-600 or abs(x)<250: return False
    i=plank_index(x)
    return not has_board(i) and ((i//12)%2==0)==(y>0)

WAVE_DEVICES = 3
WAVE_REPEATS = 7
WAVE_INTERVAL = 20
REINFORCE_TIMER = (10, 2)
REINFORCE_DEVICES = 3
DEFENDER_BRIDGE_LIMIT = (6, 3)
DEFENDER_RETURN = (13, 1)
# Restrict only a short strip immediately inside the destination bank boundary;
# not the full bridge. The elevated return point is above a flat slab, away
# from slab seams, bank edge, other hazards and all original spawn devices.
DEFENDER_LIMIT_HALF_X = 120
DEFENDER_LIMIT_X = BRIDGE_HALF-DEFENDER_LIMIT_HALF_X
DEFENDER_LIMIT_Y = 330
DEFENDER_LIMIT_Z = 1950
DEFENDER_LIMIT_HALF_Z = 500
DEFENDER_RETURN_X = BRIDGE_HALF+1120
DEFENDER_RETURN_Y = 160
DEFENDER_RETURN_Z = RIGHT_TOP+110
# Physical upper-side-chain access; no jump devices, no opposite-bank ramp.
RAMP_LOW_X = -BRIDGE_HALF - 750
RAMP_HIGH_X = -BRIDGE_HALF + 450
RAMP_Y = 255
UPPER_WALK_MARGIN = 140
UPPER_WALK_OFFSET = 19
UPPER_WALK_Y = 155
UPPER_WALK_SCALE_Y = .11

def upper_chain_height(x):
    return bridge_height(x)+140+220*(x/BRIDGE_HALF)**2

def upper_walk_height(x):
    return upper_chain_height(x)+UPPER_WALK_OFFSET

RAMP_RISE = upper_walk_height(RAMP_HIGH_X)-LEFT_TOP
GOAL = 10
DONORS = {
    "base": "基础.pugc",
    "team": "守点.pugc",
    "rifles": "沙漠灰.pugc",
    "tommy": "真假躲猫猫-双木.pugc",
    "ai": "山体作战AI练枪图.pugc",
    "objective": "第五风格.pugc",
    "arrived": "张大炮的训练场免费版1029.pugc",
    "sniper": "浅丘林地-70米-空中选枪.pugc",
    "optics": "（步枪练习场地-多方位结合版）无说明一眼懂.pugc",
    "ammo": "迷宫跑酷躲猫猫躲.pugc",
    "team_zone": "SLAY THE SPIRE.pugc",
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

    def device(self, donor, donor_key, key, label, x,y,z, *, yaw=0, changes=None, absolute=False):
        assert key not in self.devices
        o = deepcopy(self.src(donor,donor_key))
        c = properties(o)
        if changes:
            c.update(deepcopy(changes))
        if not absolute:
            x,z=old_position(x,z)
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

    def floor(self,label,x0,x1,y0,y1,*,top=TOP,assembly="Bridge deck"):
        # #13001 native mesh bounds [0,-1000,0] to [1000,0,20.42] cm.
        self.prop(label,13001,x0,y1,top-20.42,scale=((x1-x0)/1000,(y1-y0)/1000,1),assembly=assembly)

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

    def chain(self,label,y,height,*,deck=False):
        """Native dark hollow ring surrogate + genuine iron-material beams.
        The outer bottom strands are locally interrupted to leave game hazards.
        """
        n=math.ceil(2*BRIDGE_HALF/55)
        pitch=2*BRIDGE_HALF/n
        # Partition rods at actual gap boundaries. Repeated spans follow the
        # intended curve; no rods are allowed through open edge segments.
        breaks=[-BRIDGE_HALF+i*PLANK_PITCH for i in range(PLANK_COUNT+1)]
        ranges=[]
        start=None
        for j,(a,b) in enumerate(zip(breaks,breaks[1:])):
            blocked=deck and open_side((a+b)/2,y)
            if not blocked and start is None: start=a
            if blocked and start is not None:
                ranges.append((start,a)); start=None
            if j==PLANK_COUNT-1 and start is not None:
                ranges.append((start,b))
        count=0
        for a,b in ranges:
            m=max(1,math.ceil((b-a)/275))
            for j in range(m):
                x=a+(b-a)*j/m; xx=a+(b-a)*(j+1)/m
                self.iron(f"{label}-rod-{count}",(x,y,height(x)-5),
                          (xx,y,height(xx)-5),thickness=.35)
                count+=1
        h=math.sqrt(.5)
        base=(0,0,-h,h)
        roll=(h,0,0,h)
        for i in range(n):
            x=-BRIDGE_HALF+(i+.5)*pitch
            # Avoid a ring sticking into a designated true fall opening.
            if deck and any(open_side(xx,y) for xx in (x-35,x,x+35)): continue
            if deck and abs(y)<125 and has_board(plank_index(x)): continue
            slope=math.atan2(height(x+1)-height(x-1),2)
            q=self.mulq((0,-math.sin(slope/2),0,math.cos(slope/2)),
                        self.mulq(roll,base) if i%2 else base)
            z=height(x)+(3 if i%2 else -3) if deck and abs(y)<80 else height(x)
            self.prop(f"{label}-link-{i:03d}",16087,x,y,z,
                      scale=(.10,.72,.21),rotation=q,
                      assembly="Interleaved oval links")

    def scenery(self):
        # Banks retain their native props, at the respective adapted deck level.
        for sign,label in ((-1,"Arrival bank"),(1,"Destination bank")):
            top=bridge_height(sign*BRIDGE_HALF)
            a,b=sorted((sign*BRIDGE_HALF,sign*(BRIDGE_HALF+2000)))
            for i in range(2):
                for j in range(2):
                    self.floor(f"bank-{sign}-{i}-{j}",a+1000*i,a+1000*(i+1),
                               -900+900*j,900*j,top=top,assembly=label)
            for i,dx in enumerate((550,1500)):
                for j,dy in enumerate((-480,480)):
                    # Larger cliff columns support the taller virtual bank decks.
                    self.prop(f"cliff-{sign}-{i}-{j}",15017,sign*(BRIDGE_HALF+dx),dy,-820,
                              yaw=(90 if sign<0 else 270)+i*14-j*19,
                              scale=(1.02,.77,round((top+820-47)/1188.32,2)),assembly="Rocky banks")
            for j,dy in enumerate((-780,780)):
                self.prop(f"bank-rock-{sign}-{j}",15026,sign*(BRIDGE_HALF+1350),dy,top-100,
                          yaw=sign*30+j*120,scale=(.72,.66,.55),assembly="Rocky banks")
            for j in range(4):
                x=a+500*j
                for edge in (-1,1):
                    self.prop(f"bank-edge-{sign}-{j}-{edge}",12063,x,edge*885,top,
                              scale=(1.64,1,1),assembly=label)
            for j in range(3):
                self.prop(f"bank-end-{sign}-{j}",12063,sign*(BRIDGE_HALF+1990),-900+j*600,top,
                          yaw=90,scale=(1.96,1,1),assembly=label)
            for j,dy in enumerate((-450,450)):
                self.prop(f"crate-{sign}-{j}",16014,sign*(BRIDGE_HALF+500),dy,top,
                          yaw=90 if j==0 else 0,scale=(.88,.88,.88),assembly=label)

        # One 1.54m-wide, robust play lane is recessed just below the 3m-wide
        # partial wooden deck. Actual 0.7m edge gaps will be exposed on
        # alternating sides. Use native overlapping metal plate modules.
        count=math.ceil(2*BRIDGE_HALF/200)
        pitch=2*BRIDGE_HALF/count
        for i in range(count):
            x=-BRIDGE_HALF+(i+.5)*pitch
            ang=bridge_angle(x)
            self.prop(f"deck-support-{i:02d}",13003,x,.94,bridge_height(x)-10.5,
                      scale=(round((pitch+21)/175.4,2),.47,.30),
                      rotation=(0,-math.sin(ang/2),0,math.cos(ang/2)),
                      assembly="Continuous recessed central metal support")

        for k in range(9):
            y=-150+k*37.5
            self.chain(f"deck-chain-{k+1}",y,lambda x:bridge_height(x)-3,deck=True)

        for i in range(PLANK_COUNT):
            if not has_board(i): continue
            x=plank_center(i); ang=bridge_angle(x)
            q=self.mulq((0,-math.sin(ang/2),0,math.cos(ang/2)),
                        (math.sqrt(.5),0,0,math.sqrt(.5)))
            self.prop(f"plank-{i:03}",12068,x,150,bridge_height(x)-5,
                      rotation=q,scale=(round(PLANK_PITCH/30.2,2),.35,.50),
                      assembly="Grouped partial timber decking")
        for side in (-1,1):
            y=side*155
            sag=lambda x: bridge_height(x)+140+220*(x/BRIDGE_HALF)**2
            rail=lambda x: bridge_height(x)+96+12*(x/BRIDGE_HALF)**2
            self.chain(f"side-upper-{side}",y,sag)
            self.chain(f"side-lower-{side}",y,rail)
            for i in range(17):
                x=-BRIDGE_HALF+2*BRIDGE_HALF*i/16
                h=bridge_height(x)
                if i in (0,16):
                    self.iron(f"tower-{side}-{i}",(x,y,h-110),(x,y,h+382),thickness=1.15)
                    self.iron(f"anchor-{side}-{i}",(x,y,h+360),
                              (x+(180 if i==16 else -180),y,h+5),thickness=.82)
                else:
                    self.iron(f"hanger-{side}-{i}",(x,y,h-4),(x,y,sag(x)),thickness=.52)
        for i,x in enumerate((-BRIDGE_HALF,BRIDGE_HALF)):
            h=bridge_height(x)
            self.iron(f"crossbar-{i}",(x,-155,h+382),(x,155,h+382),thickness=.82)

        # A narrow visible native steel spine follows each upper side chain.
        # Its 36cm width is deliberately precarious, not a new wide bridge.
        # Leave both steel spines clear of the existing end towers/crossbars.
        lo,hi=-BRIDGE_HALF+UPPER_WALK_MARGIN,BRIDGE_HALF-UPPER_WALK_MARGIN
        count=math.ceil((hi-lo)/200)
        pitch=(hi-lo)/count
        for side in (-1,1):
            for i in range(count):
                x=lo+(i+.5)*pitch
                ang=math.atan2(upper_walk_height(x+1)-upper_walk_height(x-1),2)
                self.prop(f"upper-side-walk-{side}-{i:02d}",13003,x,side*UPPER_WALK_Y+.22,
                          upper_walk_height(x)-1.96*math.cos(ang),
                          scale=(round((pitch+18)/(175.4166*math.cos(ang)),2),UPPER_WALK_SCALE_Y,.30),
                          rotation=(0,-math.sin(ang/2),0,math.cos(ang/2)),
                          assembly="Upper side-chain narrow steel support")
        # Two ordinary continuous metal ramps on the attacking/arrival bank, outside
        # the anchor posts. A short flat landing connects each ramp to that
        # same side's high rope. This replaces the previous two lower ramps.
        # No gameplay device is added. All geometry remains visible.
        angle=math.atan2(RAMP_RISE,RAMP_HIGH_X-RAMP_LOW_X)
        count=math.ceil((RAMP_HIGH_X-RAMP_LOW_X)/200)
        pitch=(RAMP_HIGH_X-RAMP_LOW_X)/count
        for side in (-1,1):
            for i in range(count):
                x=RAMP_LOW_X+(i+.5)*pitch
                z=LEFT_TOP+(x-RAMP_LOW_X)*RAMP_RISE/(RAMP_HIGH_X-RAMP_LOW_X)
                self.prop(f"upper-side-entry-ramp-{side}-{i:02d}",13003,x,side*RAMP_Y+.60,
                          z-1.96*math.cos(angle),
                          scale=(round((pitch+20)/(175.4166*math.cos(angle)),2),.31,.30),
                          rotation=(0,-math.sin(angle/2),0,math.cos(angle/2)),
                          assembly="Attacking bank upper side-chain entry ramps")
            self.prop(f"upper-side-entry-landing-{side}",13003,RAMP_HIGH_X,side*205+.98,
                      upper_walk_height(RAMP_HIGH_X)-1.96,
                      scale=(.58,.49,.30),assembly="Attacking bank upper side-chain landings")

    def rules(self):
        g=self.game
        g["gameRuleData"].update(teamSize=2,squadSize=5,squadMinSize=0,
            perTeamRules=[],teamDistributionMethod="Custom",teamKillDamageModifier=0,
            enableDBNO=False,useRespawn=True,respawnPeriod=3,
            respawnBuffEnabled=True,respawnInvincibleDuration=3,
            enableLootBox=False,useScoreLeaderboard=True)
        g["roundRuleData"].update(roundGameCount=1,goalRoundCount=1,goalScore=GOAL,
            timeLimit=ROUND_TIME,warmupTime=5,roundWarmupTime=5,
            bSaveInventoryWhenRoundEnded=False,bSaveInventoryWhenDied=False)
        g["userSelectableData"]["modUserSelectPlayType"]="NONE"
        g["creatorData"].update(name=NAME,description=(
            "103.67米×3米铁索风格虚拟悬桥，游戏化下垂与侧边缺口，人机协同占点。1队汤姆逊/98K，2队M416/M16A4，3秒复活，中点追加一波人机。"
            "双方备弹无限但需要换弹，真人每次复活按队发手雷和烟雾弹；防守方越过桥边回送岸台。单回合240秒，开局启用终点，进攻队须完成基础8秒终点占领才获胜，AI到达终点不会直接判胜；手动换边。"))
        # The two raw rifle slot definitions are copied intact from the
        # owner's real desert-map kit, not invented asset identifiers.
        atk_cfg=properties(self.src("team",(12,2)))
        atk=deepcopy(atk_cfg["itemInfo"])
        tommy=deepcopy(properties(self.src("tommy",(12,10)))["itemInfo"]["primaryWeapon1"])
        assert tommy["weaponItem"]["itemId"]=="Item_Weapon_Thompson_C"
        muzzle="Item_Attach_Weapon_Muzzle_Suppressor_Medium_C"
        holo="Item_Attach_Weapon_Upper_Holosight_C"
        grip="Item_Attach_Weapon_Lower_Foregrip_C"
        scope2="Item_Attach_Weapon_Upper_Aimpoint_C"
        scope3="Item_Attach_Weapon_Upper_Scope3x_C"
        heavy="Item_Attach_Weapon_Stock_AR_HeavyStock_C"
        composite="Item_Attach_Weapon_Stock_AR_Composite_C"
        # Actual game item IDs appear in native donor maps, not guessed.
        suppressors={a["itemId"] for a in tommy["attachmentIds"]}
        assert muzzle in suppressors
        assert grip in suppressors
        optics={a["item"]["itemId"] for idx in (1,3)
                for a in properties(self.src("optics",(41,idx)))["sellItemList"]}
        assert {holo,scope2,scope3}<=optics
        native_heavy=properties(self.src("sniper",(12,7)))["itemInfo"]["primaryWeapon1"]
        assert native_heavy["weaponItem"]["itemId"]=="Item_Weapon_HK416_C"
        assert heavy in {a["itemId"] for a in native_heavy["attachmentIds"]}
        native_def_info=properties(self.src("team",(12,1)))["itemInfo"]
        for slot in ("primaryWeapon1","primaryWeapon2"):
            native_flags=native_def_info[slot]
            assert native_flags["bReloadedWhenProvide"] is True
            assert native_flags["bReloadWithoutAnyAmmo"] is True
            assert native_flags["bInfiniteAmmo"] is False
        assert item("Item_Weapon_SmokeBomb_C",1) in properties(self.src("objective",(12,1)))["itemInfo"]["stackableItems"]
        native_def=native_def_info["stackableItems"]
        assert item("Item_Weapon_Grenade_C",2) in native_def
        assert {"Item_BulletproofShield_C","Item_Weapon_Grenade_C"} <= {a["itemId"] for a in native_def}
        native_ammo=properties(self.src("ammo",(12,21)))["itemInfo"]["stackableItems"]
        assert item("Item_Ammo_762mm_C",30) in native_ammo
        tommy.update(attachmentIds=[item(muzzle),item(holo),item(grip)],bReloadedWhenProvide=True,
                     bReloadWithoutAnyAmmo=True,bInfiniteAmmo=False)
        sniper=deepcopy(properties(self.src("sniper",(12,29)))["itemInfo"]["primaryWeapon2"])
        assert sniper["weaponItem"]["itemId"]=="Item_Weapon_Kar98k_C"
        sniper.update(attachmentIds=[item(scope2)],bReloadedWhenProvide=True,
                      bReloadWithoutAnyAmmo=True,bInfiniteAmmo=False)
        atk.update(primaryWeapon1=tommy,primaryWeapon2=sniper,pistolWeaponId=empty_weapon(),meleeWeaponId=item("None"),
                   stackableItems=[item("Item_Ammo_9mm_C",90),item("Item_Heal_Bandage_C",3),
                                   item("Item_Ammo_762mm_C",30),item("Item_Weapon_Grenade_C",1),
                                   item("Item_Weapon_SmokeBomb_C",1)])
        defense=deepcopy(properties(self.src("rifles",(12,4)))["itemInfo"])
        assert defense["primaryWeapon1"]["weaponItem"]["itemId"]=="Item_Weapon_M16A4_C"
        assert defense["primaryWeapon2"]["weaponItem"]["itemId"]=="Item_Weapon_HK416_C"
        defense["primaryWeapon1"],defense["primaryWeapon2"]=defense["primaryWeapon2"],defense["primaryWeapon1"]
        for slot in ("primaryWeapon1","primaryWeapon2"):
            defense[slot].update(bReloadedWhenProvide=True,bReloadWithoutAnyAmmo=True,bInfiniteAmmo=False)
        def swap_attachment(weapon,old,new):
            entries=weapon["attachmentIds"]
            assert sum(a["itemId"]==old for a in entries)==1
            weapon["attachmentIds"]=[item(new,a["itemCount"]) if a["itemId"]==old else a for a in entries]
        swap_attachment(defense["primaryWeapon1"],composite,heavy)
        swap_attachment(defense["primaryWeapon2"],scope2,scope3)
        defense.update(pistolWeaponId=empty_weapon(),meleeWeaponId=item("None"),
                   stackableItems=[item("Item_Ammo_556mm_C",180),item("Item_Heal_FirstAid_C",2),
                                   item("Item_Boost_EnergyDrink_C",2),item("Item_BulletproofShield_C"),
                                   item("Item_Weapon_Grenade_C",2),item("Item_Weapon_SmokeBomb_C",1)])
        self.device("team",(12,2),KIT_ID,"ATTACKER KIT",-4010,-790,TOP+30,
                    changes={"recipientType":target("ActivatingPlayer"),"inventoryAction":"AllClear","itemInfo":atk})
        self.device("team",(12,1),(12,2),"DEFENDER KIT",4010,-790,TOP+30,
                    changes={"recipientType":target("ActivatingPlayer",2),"inventoryAction":"AllClear","itemInfo":defense})
        # Native Swyp93 donor uses ActivatingPlayer for AI-spawn item grants.
        bot=deepcopy(atk)
        bot["primaryWeapon2"]=empty_weapon()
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
                                          (FINAL,2900,330,8,"END CAPTURE")]:
            self.device("objective",(23,2),key,label,x,0,TOP+50,
                changes={"targetInfo":target("SelectedParty",ATTACK),
                         "captureTimeSeconds":seconds,
                         # Restore the native nonzero contributor and empty-area values.
                         "captureTimePerTeamMemberSeconds":1,
                         "areaEmptyCaptureTimeDecreaseSeconds":1,
                         "bKeepCapturedState":True,"bUseCoolDown":True,
                         "capturedCooldownSeconds":ROUND_TIME,"bProgressOnStalemateByMajorityTeam":False,
                         "sphereRadius":radius,"activationRoundPhase":"None"})
        # The final point starts at round start, not on repeated midpoint events.
        # Midpoint remains an independent reinforcement bonus.
        self.wire(MID,"OnCapturedTrigger",(REINFORCE_TIMER,"StartTimer"))
        self.wire(FINAL,"OnCapturedTrigger",(WIN_SCORE,"ChangePointEvent"))

        # Three lane-local navigation chains retain the midpoint reinforcement bonus.
        # The terminal arrival does not grant points: only the native Conquest
        # completion event may win the round, including any AI that the engine
        # actually recognizes for area capture.
        spawners=[]
        for lane,y in enumerate((-42,0,42)):
            indices=tuple(range(lane*NAV_COUNT+1,(lane+1)*NAV_COUNT+1))
            for j,(idx,x) in enumerate(zip(indices,NAV_X)):
                nxt=(39,indices[j+1]) if j<len(NAV_X)-1 else (-1,-1)
                self.device("ai",(39,1),(39,idx),f"NPC L{lane+1} NODE {j+1}",
                    x,y,bridge_height(x)+5,absolute=True,
                    changes={"cadidateNavPointList":[{"availAITeamId":ATTACK,
                        "nextPointNavDevice":{"objectId":nxt[0],"deviceIndex":nxt[1]},"weight":1}]})
            # The exact midpoint node lies at x=0.
            mid_j=min(range(NAV_COUNT),key=lambda i:abs(NAV_X[i]))
            self.wire((39,indices[mid_j]),"TriggerAIReachedPoint",(REINFORCE_TIMER,"StartTimer"))
            sp=(34,lane+1)
            # Slight stagger reduces exact co-location without changing team loadout.
            bx=-BRIDGE_HALF-1000-75*lane
            self.device("ai",(34,1),sp,f"ATTACK NPC {lane+1}",bx,y,bridge_height(bx)+6,
                absolute=True,changes={"teamId":ATTACK,"maxSpawnCount":1,"stanceOption":"Stand",
                         "actionOption":"NavigationMove","firstNavDevice":{"objectId":39,"deviceIndex":indices[0]},
                         "bTeleportToFirstNavDevice":False,"bMoveAtDeviceTransform":True})
            self.wire(sp,"TriggerDummySpawn",((12,3),"ActionProvideItem"))
            spawners.append((sp,"ActionDummySpawn"))
        # Separate spawners are necessary: requests to the original capped
        # spawners could be wasted while they still have living bots.
        # All new spawners are on the existing attack bank and follow the same
        # lane-local route; nothing spawns onto the narrow bridge/capture area.
        reinforcement=[]
        for lane,y in enumerate((-42,0,42)):
            sp=(34,WAVE_DEVICES+lane+1)
            bx=-BRIDGE_HALF-800-75*lane
            self.device("ai",(34,1),sp,f"MIDPOINT BONUS NPC {lane+1}",bx,y,bridge_height(bx)+6,
                absolute=True,changes={"teamId":ATTACK,"maxSpawnCount":1,"stanceOption":"Stand",
                         "actionOption":"NavigationMove","firstNavDevice":{"objectId":39,"deviceIndex":lane*NAV_COUNT+1},
                         "bTeleportToFirstNavDevice":False,"bMoveAtDeviceTransform":True})
            self.wire(sp,"TriggerDummySpawn",((12,3),"ActionProvideItem"))
            reinforcement.append((sp,"ActionDummySpawn"))
        # Every midpoint unlock feeds one native timer (not independent waves).
        # The timer is created enabled, never re-enabled by any event, and its
        # first 1-second TriggerTime requests the one bonus wave then disables
        # itself. RepeatCount=1 plus the deactivation action prevents a later
        # human/NPC midpoint event from intentionally rearming the timer.
        # Exact in-game reentry semantics still need Steam private-room test.
        self.device("ai",(10,1),REINFORCE_TIMER,"MIDPOINT BONUS ONE SHOT",-4010,-390,TOP+40,
            changes={"repeatCount":1,"intervalSecond":1,"bShowWidget":False,
                     "activationRoundPhase":"DeviceCreation"})
        self.wire(REINFORCE_TIMER,"TriggerTime",*reinforcement,(REINFORCE_TIMER,"DeactivateDevice"))
        self.device("ai",(10,1),(10,1),"NPC WAVE TIMER",-4010,-590,TOP+40,
            changes={"repeatCount":WAVE_REPEATS,"intervalSecond":WAVE_INTERVAL,
                     "bShowWidget":False,"activationRoundPhase":"DeviceCreation"})
        self.wire((10,1),"TriggerTime",*spawners)
        self.device("ai",(9,1),(9,1),"ROUND START",-4010,-490,TOP+40)
        self.wire((9,1),"TriggerEventOnCondition",
                  ((1,1),"ResetPointEvent"),((1,2),"ChangePointEvent"),
                  (MID,"ActivateDevice"),(FINAL,"ActivateDevice"),*spawners,((10,1),"StartTimer"))
        # Reset players who fall well below the bridge, so falling doesn't trap
        # them in the surrounding water. The game-native trigger and damage
        # action use identical fields to existing source maps.
        self.device("objective",(6,1),(6,1),"FALL RESET AREA",0,0,300,absolute=True,
            changes={"applyTarget":target("AllPlayers"),"volumeShape":"Box",
                     "boxExtent":{"x":int(BRIDGE_HALF+2400),"y":1300,"z":FALL_TOP-300},"triggerType":"OnEnter","visualizeColor":"None"})
        # Native DamagePlayer target documented by AI-navigation donor.
        self.device("arrived",(17,9),(17,1),"FALL RESET",0,0,200,absolute=True,
            changes={"applyTarget":target("ActivatingPlayer"),"damageAmount":1000})
        self.wire((6,1),"OnEnterEvent",((17,1),"DamagePlayer"))
        # Near the destination bank, native terrain rises above the low catch
        # volume. A separate higher catch box remains at least 1.6m below
        # the increasing bridge surface, preventing a bypass under the bank.
        lo,hi=4000,BRIDGE_HALF+2400
        self.device("objective",(6,1),(6,2),"FALL EAST EDGE",
                    (lo+hi)/2,0,500,absolute=True,
                    changes={"applyTarget":target("AllPlayers"),"volumeShape":"Box",
                             "boxExtent":{"x":(hi-lo)/2,"y":1300,"z":700},
                             "triggerType":"OnEnter","visualizeColor":"None"})
        self.wire((6,2),"OnEnterEvent",((17,1),"DamagePlayer"))

        # Native AreaBlocking has no target-team property. This team-filtered
        # entry detector instead returns only Team 2's activating player. The
        # detector/teleport pair is a native donor route; SelectedParty is a
        # native trigger selector and Team 2 already used by the spawn devices.
        source_zone=properties(self.src("team_zone",(6,1)))
        assert source_zone["applyTarget"]["targetType"]=="SelectedParty"
        source_teleport=properties(self.src("optics",(13,1)))
        assert source_teleport["teleportTargetInfo"]["targetType"]=="ActivatingPlayer"
        donor_routes=self.games["optics"]["deviceEventList"]
        assert any(r["eventId"]==ref((6,430),"OnEnterEvent") and
                   ref((13,1),"TeleportToTarget") in r["relationEventId"] for r in donor_routes)
        # A narrow cross-bridge strip on the destination side catches the
        # original Team 2 entry event, including the upper-side walking supports.
        # Return position has real slab support and clearance above it.
        self.device("team_zone",(6,1),DEFENDER_BRIDGE_LIMIT,
                    "DEFENDER ONLY BRIDGE ENTRY LIMIT",DEFENDER_LIMIT_X,0,
                    DEFENDER_LIMIT_Z,absolute=True,
                    changes={"applyTarget":target("SelectedParty",DEFEND),
                             "volumeShape":"Box","boxExtent":{"x":DEFENDER_LIMIT_HALF_X,"y":DEFENDER_LIMIT_Y,"z":DEFENDER_LIMIT_HALF_Z},
                             "triggerType":"OnEnter","visualizeColor":"None"})
        self.device("optics",(13,1),DEFENDER_RETURN,"DEFENDER RETURN TO BANK",
                    DEFENDER_RETURN_X,DEFENDER_RETURN_Y,DEFENDER_RETURN_Z,yaw=180,absolute=True,
                    changes={"teleportTargetInfo":target("ActivatingPlayer",DEFEND),
                             "visualizeColor":"None","activationRoundPhase":"DeviceCreation"})
        self.wire(DEFENDER_BRIDGE_LIMIT,"OnEnterEvent",(DEFENDER_RETURN,"TeleportToTarget"))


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
        assert len([k for k in dev if k[0]==34])==WAVE_DEVICES+REINFORCE_DEVICES
        assert self.game["gameRuleData"]["respawnPeriod"]==3
        reinf=properties(dev[REINFORCE_TIMER])
        assert reinf["repeatCount"]==1 and reinf["intervalSecond"]==1
        rt=self.events[REINFORCE_TIMER,"TriggerTime"]["relationEventId"]
        assert rt==[ref((34,i),"ActionDummySpawn") for i in range(4,7)]+[ref(REINFORCE_TIMER,"DeactivateDevice")]
        assert sum(ref(REINFORCE_TIMER,"StartTimer") in e["relationEventId"] for e in self.events.values())==4
        assert not any(ref(REINFORCE_TIMER,"ActivateDevice") in e["relationEventId"] for e in self.events.values())
        for i in range(4,7):
            assert properties(dev[(34,i)])["maxSpawnCount"]==1
            assert self.events[(34,i),"TriggerDummySpawn"]["relationEventId"]==[ref((12,3),"ActionProvideItem")]
            assert sum(ref((34,i),"ActionDummySpawn") in e["relationEventId"] for e in self.events.values())==1
        for team,kit in ((ATTACK,(12,1)),(DEFEND,(12,2))):
            for k,o in dev.items():
                if k[0]==2 and properties(o)["applyTarget"]["teamId"]==team:
                    assert self.events[k,"TriggerPlayerSpawnInDevice"]["relationEventId"]==[ref(kit,"ActionProvideItem")]
        for k in ((12,1),(12,3)):
            cfg=properties(dev[k])
            inv=cfg["itemInfo"]
            assert inv["primaryWeapon1"]["weaponItem"]["itemId"]=="Item_Weapon_Thompson_C"
            assert [a["itemId"] for a in inv["primaryWeapon1"]["attachmentIds"]]==[
                "Item_Attach_Weapon_Muzzle_Suppressor_Medium_C","Item_Attach_Weapon_Upper_Holosight_C",
                "Item_Attach_Weapon_Lower_Foregrip_C"]
            if k==(12,1):
                assert inv["primaryWeapon2"]["weaponItem"]["itemId"]=="Item_Weapon_Kar98k_C"
                assert inv["primaryWeapon2"]["attachmentIds"]==[item("Item_Attach_Weapon_Upper_Aimpoint_C")]
                assert item("Item_Ammo_762mm_C",30) in inv["stackableItems"]
                assert inv["stackableItems"]==[item("Item_Ammo_9mm_C",90),item("Item_Heal_Bandage_C",3),
                    item("Item_Ammo_762mm_C",30),item("Item_Weapon_Grenade_C",1),item("Item_Weapon_SmokeBomb_C",1)]
            else:
                assert inv["primaryWeapon2"]==empty_weapon()
                assert inv["stackableItems"]==[item("Item_Ammo_9mm_C",60)]
            assert inv["pistolWeaponId"]["weaponItem"]["itemId"]=="None"
            assert inv["meleeWeaponId"]["itemId"]=="None"
        defense=properties(dev[(12,2)])["itemInfo"]
        assert [defense[k]["weaponItem"]["itemId"] for k in ("primaryWeapon1","primaryWeapon2")]==["Item_Weapon_HK416_C","Item_Weapon_M16A4_C"]
        assert [len(defense[k]["attachmentIds"]) for k in ("primaryWeapon1","primaryWeapon2")]==[5,4]
        assert item("Item_Attach_Weapon_Stock_AR_HeavyStock_C") in defense["primaryWeapon1"]["attachmentIds"]
        assert item("Item_Attach_Weapon_Upper_Scope3x_C") in defense["primaryWeapon2"]["attachmentIds"]
        assert item("Item_BulletproofShield_C") in defense["stackableItems"]
        assert item("Item_Weapon_Grenade_C",2) in defense["stackableItems"]
        assert item("Item_Weapon_SmokeBomb_C",1) in defense["stackableItems"]
        for k in ((12,1),(12,2),(12,3)):
            inv=properties(dev[k])["itemInfo"]
            for slot in ("primaryWeapon1","primaryWeapon2","pistolWeaponId"):
                weapon=inv[slot]
                if weapon["weaponItem"]["itemId"]!="None":
                    assert (weapon["bReloadedWhenProvide"],weapon["bReloadWithoutAnyAmmo"],weapon["bInfiniteAmmo"])==(True,True,False)
        zone=properties(dev[DEFENDER_BRIDGE_LIMIT])
        assert zone["applyTarget"]==target("SelectedParty",DEFEND)
        assert zone["triggerType"]=="OnEnter"
        assert zone["boxExtent"]=={"x":DEFENDER_LIMIT_HALF_X,"y":DEFENDER_LIMIT_Y,"z":DEFENDER_LIMIT_HALF_Z}
        assert DEFENDER_LIMIT_X+DEFENDER_LIMIT_HALF_X==BRIDGE_HALF
        assert DEFENDER_RETURN_X>BRIDGE_HALF and DEFENDER_RETURN_Z>RIGHT_TOP
        assert properties(dev[DEFENDER_RETURN])["teleportTargetInfo"]["targetType"]=="ActivatingPlayer"
        assert self.events[DEFENDER_BRIDGE_LIMIT,"OnEnterEvent"]["relationEventId"]==[ref(DEFENDER_RETURN,"TeleportToTarget")]
        assert sum(ref(DEFENDER_RETURN,"TeleportToTarget") in r["relationEventId"] for r in self.events.values())==1
        assert sum(o["assembly"]=="Attacking bank upper side-chain landings" for o in self.labels)==2
        assert sum(o["assembly"]=="Attacking bank upper side-chain entry ramps" for o in self.labels)==12
        assert sum(o["assembly"]=="Upper side-chain narrow steel support" for o in self.labels)==102
        wins=[(k,e) for (k,e),r in self.events.items() if ref(WIN_SCORE,"ChangePointEvent") in r["relationEventId"]]
        assert wins==[(FINAL,"OnCapturedTrigger")]
        assert properties(dev[FINAL])["captureTimeSeconds"]==8
        assert properties(dev[FINAL])["captureTimePerTeamMemberSeconds"]==1
        assert properties(dev[FINAL])["areaEmptyCaptureTimeDecreaseSeconds"]==1
        assert [(k,e) for (k,e),r in self.events.items() if ref(FINAL,"ActivateDevice") in r["relationEventId"]]==[((9,1),"TriggerEventOnCondition")]
        unlocks=[(k,e) for (k,e),r in self.events.items() if ref(REINFORCE_TIMER,"StartTimer") in r["relationEventId"]]
        assert unlocks==[(MID,"OnCapturedTrigger")]+[((39,9+i*NAV_COUNT),"TriggerAIReachedPoint") for i in range(WAVE_DEVICES)]
        assert all(self.events[k,e]["relationEventId"]==[ref(REINFORCE_TIMER,"StartTimer")] for k,e in unlocks)
        for i in range(WAVE_DEVICES):
            final=(39,(i+1)*NAV_COUNT)
            assert (final,"TriggerAIReachedPoint") not in self.events
            assert properties(dev[final])["cadidateNavPointList"][0]["nextPointNavDevice"]=={"objectId":-1,"deviceIndex":-1}
        assert properties(dev[(10,1)])["repeatCount"]==WAVE_REPEATS
        assert (WAVE_REPEATS*WAVE_INTERVAL)<ROUND_TIME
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
