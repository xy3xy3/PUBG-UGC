#!/usr/bin/env python3
"""Build the fictional PUBG UGC map 苦行东南山 from the native bridge map."""
from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
import json, math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
NAME="苦行东南山"
DONOR="飞夺泸定桥-人机攻防.pugc"
# Centimetres. Pinned island terrain has Z=1058.59375 throughout this site.
CY=45450
BASE=1060
# broad mountain foot, four continuous inclined sections, flat summit
PROFILE=((29200,BASE),(31800,BASE),(34300,1660),(36800,2410),(39300,3160),
         (41800,3760),(45400,3760))
ROUND_TIME=300
PATH_HALF=1800
ROCK_BOUNDS={15043:((-558.432,-608.878,-300.0),(563.754,653.320,441.906)),
             15026:((-337.282,-291.185,-102.363),(382.087,326.399,257.285)),
             15027:((-316.176,-362.511,-114.578),(297.098,430.874,308.517))}

def height(x):
    for (a,h0),(b,h1) in zip(PROFILE,PROFILE[1:]):
        if a<=x<=b:
            return h0+(h1-h0)*(x-a)/(b-a)
    return PROFILE[0 if x<PROFILE[0][0] else -1][1]

def ref(k,e):
    return {"deviceInstanceId":{"objectId":k[0],"deviceIndex":k[1]},"eventName":e}

def key(o): return (o["objectId"],o["deviceIndex"])
def props(o):return json.loads(o["devicePropertyData"])
def prop_data(o,p):
    o["devicePropertyData"]=json.dumps(p,ensure_ascii=False,separators=(",",":"))

def transform(x,y,z,scale=(1,1,1),yaw=0,pitch=0):
    # Rz(yaw)*Ry(-pitch) rotates a native +X floor into the uphill direction.
    a,b=math.radians(yaw)/2,-pitch/2
    return {"translation":dict(x=x,y=y,z=z),
            "rotation":dict(x=-math.sin(a)*math.sin(b),y=math.cos(a)*math.sin(b),
                            z=math.sin(a)*math.cos(b),w=math.cos(a)*math.cos(b)),
            "scale3D":dict(zip("xyz",scale))}

def build(donor):
    game=deepcopy(donor); game["objects"]=[]; game["deviceEventList"]=[]
    labels=[]
    def add(o,label,assembly):
        game["objects"].append(o)
        labels.append(dict(id=label,objectId=o["objectId"],zone="near",assembly=assembly))
    def prop(i,oid,x,y,z,scale=(1,1,1),yaw=0,pitch=0,assembly="Mountain rock"):
        add(dict(objectId=oid,deviceIndex=-1,userDeviceName="",
                 spawnTransform=transform(x,y,z,scale,yaw,pitch)),i,assembly)
    def slab(label,x0,x1,y0,y1,assembly):
        # Native 13001 slab bounds: local x=[0,1000], y=[-1000,0], z=[0,20] cm.
        # Round X upward and overlap seams by 6 cm to maintain support.
        z0,z1=height(x0),height(x1)
        pitch=math.atan2(z1-z0,x1-x0)
        start=x0-6
        startz=z0-6*math.tan(pitch)
        length=(x1-x0+12)/math.cos(pitch)
        sx=math.ceil(length/10)/100;sy=round((y1-y0)/1000,2)
        # Adjust pivot so upper face begins at desired point on slope.
        prop(label,13001,start+20*math.sin(pitch),y1,startz-20*math.cos(pitch),
             (sx,sy,1),pitch=pitch,assembly=assembly)
    # continuous 36 m broad ascents; larger 48 m summit and foot.
    for i,((x0,z0),(x1,z1)) in enumerate(zip(PROFILE,PROFILE[1:])):
        half=2400 if i in (0,len(PROFILE)-2) else PATH_HALF
        for j in range(4):
            y0=CY-half+2*half*j/4
            y1=CY-half+2*half*(j+1)/4
            slab(f"surface-{i}-{j}",x0,x1,y0,y1,"Summit clearing" if i==5 else "Foot clearing" if i==0 else "Continuous mountain slope")
    # Native small ground-rock meshes form an irregular low-relief rock skin.
    # Flattened to 10–15 cm; the load-bearing continuous native sloped floor
    # remains underneath and fills gaps. Each mesh lies within a single plane.
    # Their irregular projected outlines naturally break up the repeated floor.
    skincount=0
    for i,((x0,z0),(x1,z1)) in enumerate(zip(PROFILE,PROFILE[1:])):
        half=2400 if i in (0,len(PROFILE)-2) else PATH_HALF
        ncols=max(1,round((x1-x0)/620))
        pitch=math.atan2(z1-z0,x1-x0)
        for ix in range(ncols):
            gx=x0+(ix+.5)*(x1-x0)/ncols
            # Baltic_GroundRock_01_SM bounds x=-169..168, y=-120..126, z=-82..57.
            # Constrain scaled X width to current segment and keep natural edges.
            sx=round(min(4.6,max(1.4,min(gx-x0,x1-gx)/170)),2)
            for jy in range(6):
                gy=CY-half+(jy+.5)*2*half/6+(ix%3-1)*42
                sy=round(min(4.8,max(2.3,((2*half/6)/2+115)/126)),2)
                sz=.12 if (ix+jy)%2 else .15
                prop(f"stone-skin-{skincount}",15015,gx,gy,height(gx),
                     (sx,sy,sz),pitch=pitch,assembly="Rocky walking surface")
                skincount+=1
    # Full rock mass beneath the artificially raised surface, built from native
    # mountain meshes; rock apex kept below the lowest overlying trail elevation.
    # Overlapping footprint fills the ridge under the broad walking surface.
    rockcount=0
    for gx in range(32800,45101,1800):
        for gy in (-1750,0,1750):
            oid=15043 if (gx//1800+gy//1750)%2 else 15026
            lo,hi=ROCK_BOUNDS[oid]
            sx=2.1 if oid==15043 else 3.2
            sy=1.7 if oid==15043 else 3.3
            start=max(PROFILE[0][0],gx+lo[0]*sx)
            top=height(start)-42
            if top<BASE+100:continue
            sz=round(min(8.5,max(.1,(top-BASE)/(hi[2]-lo[2]))),2)
            # Seat lower bound below island surface and don't protrude through route.
            pivot=top-hi[2]*sz
            prop(f"rock-core-{rockcount}",oid,gx,CY+gy,pivot,(sx,sy,sz),assembly="Mountain rock core")
            rockcount+=1
    # Irregular stepped rock flanks, spanning roughly 110 metres across.
    # The inner boundary is separated from the broad central route by >1m.
    for side in (-1,1):
        for row,offset in enumerate((3500,4600)):
            for i,gx in enumerate(range(32000,45301,1800)):
                oid=(15043,15026,15027)[(i+row+int(side>0))%3]
                lo,hi=ROCK_BOUNDS[oid]
                sx=2.1 if oid==15043 else 3.1
                sy=1.6 if oid==15043 else 2.2
                gy=CY+side*(offset+(i%3-1)*120)
                # Coordinates with a downhill profile, with independent rugged variation.
                top=BASE+max(250,(height(gx)-BASE)*(0.82 if row==0 else .50)) + (i%3)*120
                sz=round(min(8.5,max(.35,(top-BASE+80)/(hi[2]-lo[2]))),2)
                pivot=top-hi[2]*sz
                prop(f"rock-flank-{side}-{row}-{i}",oid,gx,gy,pivot,(sx,sy,sz),assembly="Mountain rock flanks")
    # Smaller native rocks and trees outside the traversable strip provide a
    # coherent mountain scenery silhouette without placing obstacles on routes.
    for side in (-1,1):
        for i,(gx,off) in enumerate(((30100,3100),(32100,4450),(34300,4800),
                                     (36800,4900),(39900,5000),(43800,4900),(45300,3400))):
            # Use modest native tree scale; place on island outside core.
            # Trees are not used as traversable terrain.
            prop(f"vegetation-{side}-{i}",15008,gx,CY+side*(off+1000),BASE,
                 (.65,.65,.65),yaw=(i*71+side*20)%360,assembly="Peripheral vegetation")
    # Reuse only human match devices from the tested bridge donor.
    devs={key(o):o for o in donor["objects"] if o["deviceIndex"]>=0}
    keep={(2,i) for i in range(1,13)}|{(12,1),(12,2),(1,1),(1,2),(1,3),(23,2),(9,1)}
    xfoot,xsummit=30500,44300
    for k in sorted(keep):
        o=deepcopy(devs[k]);oid,n=k
        if oid==2:
            local=n-1 if n<=6 else n-7
            x=(xfoot if n<=6 else xsummit)+(local//3)*350-175
            y=CY+(local%3-1)*450
            z=height(x)+16
            o["spawnTransform"]=transform(x,y,z,yaw=0 if n<=6 else 180)
        elif k==(23,2):
            # Native Conquest device's timing schema unchanged from donor.
            o["spawnTransform"]=transform(43000,CY,height(43000)+50)
            c=props(o);c["capturedCooldownSeconds"]=ROUND_TIME;prop_data(o,c)
        else:
            x,y=30100,CY+1900+100*(n%3)
            o["spawnTransform"]=transform(x,y,height(x)+40)
        add(o,f"device-{oid}-{n}","Human match devices")
    def wire(source,event,*targets):
        game["deviceEventList"].append({"eventId":ref(source,event),
               "relationEventId":[ref(k,e) for k,e in targets]})
    for n in range(1,13):
        wire((2,n),"TriggerPlayerSpawnInDevice",((12,1 if n<=6 else 2),"ActionProvideItem"))
    wire((9,1),"TriggerEventOnCondition",((1,1),"ResetPointEvent"),((1,2),"ChangePointEvent"),((23,2),"ActivateDevice"))
    wire((23,2),"OnCapturedTrigger",((1,3),"ChangePointEvent"))
    game["roundRuleData"]["timeLimit"]=ROUND_TIME
    game["gameRuleData"]["squadSize"]=4
    game["gameRuleData"]["squadMinSize"]=1
    game["creatorData"].update(name=NAME,description="真人两队山地占点玩法。1队山脚出发，2队山顶出生。约162米场地、27米高差，沿连续宽坡或山脚活动。3秒复活，不生成NPC。单回合300秒，山顶占点基础8秒，成功进攻方胜，未占领按原泸定桥超时规则结算。可手动换边。")
    # All device routes reference exactly the selected human devices.
    assert {key(o) for o in game["objects"] if o["deviceIndex"]>=0}==keep
    for route in game["deviceEventList"]:
        for endpoint in [route["eventId"],*route["relationEventId"]]:
            assert key(endpoint["deviceInstanceId"]) in keep
    assert len(game["deviceEventList"])==14
    assert game["gameRuleData"]["teamSize"]==2 and game["gameRuleData"]["useRespawn"]
    assert game["gameRuleData"]["respawnPeriod"]==3
    assert props(next(o for o in game["objects"] if key(o)==(23,2)))["captureTimeSeconds"]==8
    return game, labels

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--toolkit",required=True,type=Path)
    p.add_argument("--check",action="store_true")
    p.add_argument("--out-dir",type=Path,default=ROOT)
    a=p.parse_args()
    sys.path.insert(0,str(a.toolkit.resolve()))
    from pugc_toolkit.pugc_codec import decode_raw,encode_raw
    from build_sky_templates import check_export
    donor=decode_raw((ROOT/DONOR).read_bytes())
    game,labels=build(donor);check_export(game)
    raw=encode_raw(game)
    assert decode_raw(raw)==game
    receipt={"schema":2,"coordinate_space":"game-xyz-cm","pugc_sha256":sha256(raw).hexdigest(),
             "instances":labels,"approved_road":{}}
    outputs={a.out_dir/(NAME+".pugc"):raw,a.out_dir/(NAME+".pugc.json"):
             (json.dumps(receipt,ensure_ascii=False,indent=2)+"\n").encode()}
    for path,data in outputs.items():
        if a.check: assert path.read_bytes()==data
        else:path.write_bytes(data)
    print(f"{NAME}: {len(game['objects'])} objects, {len(game['deviceEventList'])} routes, {receipt['pugc_sha256']}")

if __name__=="__main__":main()
