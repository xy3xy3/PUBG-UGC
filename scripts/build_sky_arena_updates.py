#!/usr/bin/env python3
"""Rebuild the three sky-lobby arenas from the pinned pre-update game saves."""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

from build_sky_templates import check_export
from weapon_transform import event_key, native_item, properties

ROOT = Path(__file__).resolve().parents[1]
BASE = "19acd5956ec52991127838475739cea7d8c08c51"
DONOR = "maps/双坡街区-60米-团战.pugc"
N60 = "双坡街区-60米-团战"
H50 = "浅丘林地-50米-空中选枪"
H70 = "浅丘林地-70米-空中选枪"
H100 = "浅丘林地-100米-空中选枪"


def sky(obj):
    return obj["spawnTransform"]["translation"]["z"] > 5000


def source(path):
    from pugc_toolkit.pugc_codec import decode_raw
    data = subprocess.check_output(["git", "show", f"{BASE}:{path}"], cwd=ROOT)
    return decode_raw(data)


def use_lobby(target, donor):
    """The checked-in hills share the donor's native round/ground-spawn IDs."""
    ground = [o for o in target["objects"] if not sky(o)]
    ground_keys = {(o["objectId"], o["deviceIndex"]) for o in ground if o["deviceIndex"] >= 0}
    donor_ground_keys = {(o["objectId"], o["deviceIndex"]) for o in donor["objects"]
                         if not sky(o) and o["deviceIndex"] >= 0}
    if ground_keys != donor_ground_keys:
        raise ValueError("Ground spawners do not match the donor")
    if any(event_key(e["eventId"])[0] in ground_keys for e in target["deviceEventList"]):
        raise ValueError("Refusing to lose hill-specific ground event logic")
    target["objects"] = deepcopy([o for o in donor["objects"] if sky(o)]) + ground
    target["deviceEventList"] = deepcopy(donor["deviceEventList"])
    check_export(target)
    return target



# Partition the retained, floor-verified spawn positions by opposite X sides.
# These two named layouts use different native indices for their western side.
HILL_WEST = {
    H70: frozenset((2, 3, 5, 8, 9, 11)),
    H100: frozenset((2, 3, 9, 10, 11, 12)),
}


def separate_hill_spawns(game, name):
    """Use the team-target schema from the native two-team 60m arena."""
    rules = game["gameRuleData"]
    assert rules["teamSize"] == 2 and rules["squadSize"] == 4
    assert rules["respawnBuffEnabled"] and rules["respawnInvincibleDuration"] == 3
    west = HILL_WEST[name]
    ground = [o for o in game["objects"] if o["objectId"] == 2 and
              o["deviceIndex"] >= 0 and not sky(o)]
    assert {o["deviceIndex"] for o in ground} == set(range(2, 14)) and len(ground) == 12
    assert max(o["spawnTransform"]["translation"]["x"] for o in ground
               if o["deviceIndex"] in west) < min(o["spawnTransform"]["translation"]["x"]
                                                  for o in ground if o["deviceIndex"] not in west)
    count = Counter()
    for o in ground:
        cfg = properties(o)
        assert cfg["applyTarget"]["targetType"] == "AllPlayers"
        assert cfg["enemyDetectionSize"] == 1500 and cfg["activationRoundPhase"] == "None"
        team = 1 if o["deviceIndex"] in west else 2
        cfg["applyTarget"].update(targetType="SelectedParty", teamId=team)
        o["devicePropertyData"] = json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))
        count[team] += 1
    assert count == {1: 6, 2: 6}
    rules["respawnInvincibleDuration"] = 4


def check_bank(game):
    objects = {(o["objectId"], o["deviceIndex"]): o for o in game["objects"]
               if o["deviceIndex"] >= 0}
    routes = {event_key(e["eventId"]): list(map(event_key, e["relationEventId"]))
              for e in game["deviceEventList"]}
    bank = Counter()
    kits = {}
    tag_routes = []
    for key, obj in objects.items():
        if key[0] != 18:
            continue
        actions = routes[key, "OnFinishInteract"]
        grant, = (k for k, a in actions if k[0] == 12 and a == "ActionProvideItem")
        tag, = (k for k, a in actions if k[0] == 8 and a == "ActionAddTag")
        removals = {k for k,a in actions if k[0] == 8 and a=="ActionRemoveTag"}
        info = properties(objects[grant])["itemInfo"]
        slot, item = native_item(info)
        bank[slot] += 1
        tag_routes.append((slot,tag,removals))
        assert obj["userDeviceName"].startswith("1号位" if slot.endswith("1") else "2号位")
        tagname = properties(objects[tag])["tag"]
        watcher, = (k for k,o in objects.items() if k[0] == 3 and
                    properties(o).get("applyTarget",{}).get("targetPlayerTag") == tagname)
        assert (grant,"ActionProvideItem") in routes[watcher,"TriggerEvent"]
        assert (slot,item) not in kits
        kits[slot,item] = info[slot]
    assert bank == {"primaryWeapon1":19,"primaryWeapon2":19}
    assert len({tag for _,tag,_ in tag_routes}) == 38
    for slot,tag,removals in tag_routes:
        assert removals == {other for bank_slot,other,_ in tag_routes
                            if bank_slot == slot and other != tag}
    assert {i for s,i in kits if s.endswith("1")} == {i for s,i in kits if s.endswith("2")}
    for (slot,item), v in kits.items():
        assert v == kits["primaryWeapon2" if slot.endswith("1") else "primaryWeapon1",item]


def export(game, name, out, check):
    from pugc_toolkit.pugc_codec import decode_raw, encode_raw
    check_export(game)
    check_bank(game)
    data = encode_raw(game)
    assert decode_raw(data) == game
    path = out / (name + ".pugc")
    receipt = {"schema": 2, "coordinate_space": "game-xyz-cm",
               "pugc_sha256": sha256(data).hexdigest(),
               "instances": [
                   {"id":f"sky-arena-{i:04d}","objectId":o["objectId"],"zone":"near",
                    "assembly": "Sky loadout" if sky(o) else
                                "Ground spawn" if o["objectId"] == 2 else "Ground arena"}
                   for i,o in enumerate(game["objects"])],
               "approved_road": {}}
    for f, value in [(path,data),(path.with_suffix(".pugc.json"),
                                  (json.dumps(receipt, ensure_ascii=False, indent=2)+"\n").encode())]:
        if check:
            assert f.read_bytes() == value, f"{f} differs"
        else:
            f.write_bytes(value)
    print(f"{name}: {len(game['objects'])} objects, {len(game['deviceEventList'])} routes, {receipt['pugc_sha256']}")


def run(out, check):
    from ugc_hill_geometry import expand_hill
    from ugc_sky_speed import apply_sky_speed
    donor = source(DONOR)
    for name, game in ((N60, deepcopy(donor)),
                       (H70, use_lobby(source(H50+".pugc"),donor)),
                       (H100, use_lobby(source(H100+".pugc"),donor))):
        if name == H70:
            expand_hill(game)
        if name != N60:
            separate_hill_spawns(game, name)
            game["creatorData"].update(name=name,
                description=f"{70 if name == H70 else 100} 米山地对练，空中双槽选枪，地面正常移速。")
        apply_sky_speed(game)
        export(game,name,out,check)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--toolkit", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, default=ROOT)
    parser.add_argument("--check", action="store_true")
    opts = parser.parse_args()
    sys.path.insert(0, str(opts.toolkit.resolve()))
    opts.out_dir.mkdir(parents=True, exist_ok=True)
    run(opts.out_dir, opts.check)
