#!/usr/bin/env python3
"""Mesh-backed geometric and rule validation for 苦行东南山 (offline, not Steam)."""
import argparse,json
from pathlib import Path
import sys
import numpy as np
from build_dongnan_mountain import NAME,ROOT,PROFILE,CY,height,key,props

def run(toolkit,meshes):
    sys.path.insert(0,str(toolkit))
    from pugc_toolkit.pugc_codec import decode_raw
    from pugc_toolkit.mesh_library import MeshLibrary
    from pugc_toolkit.ugc_raycast import MeshRayScene
    d=decode_raw((ROOT/(NAME+".pugc")).read_bytes())
    libs=MeshLibrary(meshes)
    prop=[o for o in d["objects"] if o["deviceIndex"]<0]
    scene=MeshRayScene(prop,libs.geometry,np.zeros(3))
    def surface(x,y):
        z=height(x)
        hit=scene.cast(np.array([x,y,z+250])/100,np.array([x,y,z-120])/100)
        if hit is None:raise AssertionError(("missing support",x,y,z))
        return hit.point[2]*100
    # Include exact joins and dense samples before/after each seam.
    xs=sorted(set(range(PROFILE[0][0]+50,PROFILE[-1][0],100))|
              {x+j for x,_ in PROFILE[1:-1] for j in (-25,-5,0,5,25)})
    ys=[CY+i for i in range(-1500,1501,250)]
    max_above=-np.inf;min_above=np.inf;max_step=0
    for y in ys:
        vals=[surface(x,y) for x in xs]
        dev=[z-height(x) for x,z in zip(xs,vals)]
        max_above=max(max_above,max(dev));min_above=min(min_above,min(dev))
        assert min(dev)>-5 and max(dev)<20,(y,min(dev),max(dev))
        for a,b,x0,x1 in zip(vals,vals[1:],xs,xs[1:]):
            # Surface variations after removing expected grade.
            step=abs((b-a)-(height(x1)-height(x0)))
            max_step=max(max_step,step)
            assert step<=20,(x0,x1,y,step)
    devs={key(o):o for o in d["objects"] if o["deviceIndex"]>=0}
    spawn_samples=0;spawn_clearance=[]
    for k,o in devs.items():
        if k[0]!=2:continue
        t=o["spawnTransform"]["translation"]
        for dx in (-25,0,25):
            for dy in (-25,0,25):
                z=surface(t["x"]+dx,t["y"]+dy)
                clear=t["z"]-z
                assert 0<=clear<=25,(k,dx,dy,z,t["z"])
                # Vertical clearance from the feet up 1.8 m.
                ray0=np.array([t["x"]+dx,t["y"]+dy,t["z"]+1])/100
                ray1=ray0+np.array([0,0,1.8])
                assert scene.cast(ray0,ray1) is None,(k,dx,dy)
                spawn_samples+=1;spawn_clearance.append(clear)
    cap=props(devs[23,2]);assert cap["captureTimeSeconds"]==8
    capture=devs[23,2]["spawnTransform"]["translation"]
    capz=surface(capture["x"],capture["y"])
    assert 25<=capture["z"]-capz<=65
    assert cap["targetInfo"]["targetType"]=="SelectedParty" and cap["targetInfo"]["teamId"]==1
    assert not {34,39}.intersection(o["objectId"] for o in d["objects"])
    assert not any("Dummy" in str(e) or "TriggerAI" in str(e) or "NavDevice" in str(e) for e in d["deviceEventList"])
    return dict(path_samples=len(xs)*len(ys),max_surface_offset_cm=round(max_above,3),
         min_surface_offset_cm=round(min_above,3),max_grade_adjusted_step_cm=round(max_step,3),
         spawn_samples=spawn_samples,spawn_clearance_cm=[round(min(spawn_clearance),3),round(max(spawn_clearance),3)],
         capture_clearance_cm=round(capture["z"]-capz,3),objects=len(d["objects"]),devices=len(devs),
         event_routes=len(d["deviceEventList"]),all_human=True)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--toolkit",type=Path,required=True);p.add_argument("--meshes",type=Path,required=True)
    args=p.parse_args();print(json.dumps(run(args.toolkit,args.meshes),ensure_ascii=False,indent=2))
