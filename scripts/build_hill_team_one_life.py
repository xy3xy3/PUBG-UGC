#!/usr/bin/env python3
"""Transplant the existing 100 m hill arena into the confirmed two-team V2 mode.

Keep the entire V2 device graph unchanged, including first-round sky loadouts,
subsequent ground warmups, and dynamic scoring based on actual opponent
spawns. Only ground scenery and eight team-spawn transforms change.
"""
import argparse
from copy import deepcopy
from math import atan2, cos, dist, sin
from pathlib import Path
import sys

from build_sky_arena_updates import export, check_bank, sky
from build_sky_templates import check_export
from weapon_transform import properties

ROOT = Path(__file__).resolve().parents[1]
RULES = "中距离对掏-一命-空中选枪.pugc"
HILL = "浅丘林地-100米-空中选枪.pugc"
NAME = "浅丘林地-100米-两队一命"
CENTER = (38900, 45450)
# Reuse eight distinct, already placed, ground-level hill spawn coordinates.
# V2 keeps its four native SelectedParty spawns per team; only their
# transforms move. The two groups occupy the west/east halves of the arena.
START_DONORS = {1: (2, 11, 10, 9), 2: (4, 5, 6, 7)}


def point(o):
    return tuple(o["spawnTransform"]["translation"][a] for a in "xyz")


def ground_prop(o):
    return o["deviceIndex"] < 0 and not sky(o)


def build(rules, hill):
    assert rules["buildVersion"] == hill["buildVersion"] == "2612.1.1"
    assert rules["dataVersion"] == hill["dataVersion"]
    assert [o for o in rules["objects"] if o["deviceIndex"] < 0 and sky(o)] == [
        o for o in hill["objects"] if o["deviceIndex"] < 0 and sky(o)
    ], "Sky lobby mismatch"
    assert rules["gameRuleData"]["teamSize"] == 2
    assert rules["gameRuleData"]["squadMinSize"] == 1
    assert rules["gameRuleData"]["squadSize"] == 4
    assert not rules["gameRuleData"]["useRespawn"]
    assert rules["roundRuleData"]["roundGameCount"] == 5
    assert rules["roundRuleData"]["goalRoundCount"] == 3
    assert rules["roundRuleData"]["goalScore"] == 6
    assert rules["roundRuleData"]["bSaveInventoryWhenRoundEnded"]
    assert rules["roundRuleData"]["bSaveInventoryWhenDied"]

    game = deepcopy(rules)
    source_props = [o for o in hill["objects"] if ground_prop(o)]
    assert len(source_props) == 184
    assert sum(ground_prop(o) for o in rules["objects"]) == 82
    game["objects"] = [o for o in game["objects"] if not ground_prop(o)]
    game["objects"].extend(deepcopy(source_props))
    hill_starts = {o["deviceIndex"]: o for o in hill["objects"]
                   if o["objectId"] == 2 and o["deviceIndex"] > 1 and not sky(o)}
    assert set(hill_starts) == set(range(2, 14))
    v2_starts = {o["deviceIndex"]: o for o in game["objects"]
                 if o["objectId"] == 2 and o["deviceIndex"] > 1}
    assert set(v2_starts) == set(range(2, 10))

    positions = {1: [], 2: []}
    for team in (1, 2):
        for j, donor_index in enumerate(START_DONORS[team]):
            obj = v2_starts[2 + (team - 1) * 4 + j]
            target = properties(obj)["applyTarget"]
            assert target["targetType"] == "SelectedParty"
            assert target["teamId"] == team
            assert properties(obj)["activationRoundPhase"] == "None"
            donor = hill_starts[donor_index]
            assert properties(donor)["bBaseSpawner"]
            x, y, z = point(donor)
            assert abs(x-CENTER[0]) < 5000 and abs(y-CENTER[1]) < 5000
            assert (x < CENTER[0]) == (team == 1)
            angle = atan2(CENTER[1]-y, CENTER[0]-x) / 2
            obj["spawnTransform"]["translation"] = deepcopy(donor["spawnTransform"]["translation"])
            obj["spawnTransform"]["rotation"] = dict(x=0, y=0, z=sin(angle), w=cos(angle))
            positions[team].append((x, y, z))

    # Verify grouping and separation without altering any donor terrain.
    assert min(dist(a, b) for a in positions[1] for b in positions[2]) >= 6000
    for team in (1, 2):
        assert min(dist(a, b) for a in positions[team] for b in positions[team] if a != b) >= 2200
    assert abs(sum(p[2] for p in positions[1]) - sum(p[2] for p in positions[2])) / 4 < 100
    game["creatorData"].update(name=NAME, description=(
        "100米浅丘林地，两队各1至4人，首局45秒空中双槽选枪，之后8秒地面准备。"
        "西东两侧专属出生，一命无复活，180秒每局，最多5局先胜3局。"
        "沿用中距离对掏经用户确认的按实际对手人数动态结算规则。"))

    assert game["deviceEventList"] == rules["deviceEventList"]
    assert game["gameRuleData"] == rules["gameRuleData"]
    assert game["roundRuleData"] == rules["roundRuleData"]
    assert [o for o in game["objects"] if ground_prop(o)] == source_props
    before = {(o["objectId"], o["deviceIndex"]): o for o in rules["objects"] if o["deviceIndex"] >= 0}
    after = {(o["objectId"], o["deviceIndex"]): o for o in game["objects"] if o["deviceIndex"] >= 0}
    assert before.keys() == after.keys()
    for k, obj in before.items():
        if k[0] == 2 and k[1] > 1:
            assert {a: b for a, b in after[k].items() if a != "spawnTransform"} == {
                a: b for a, b in obj.items() if a != "spawnTransform"}
        else:
            assert after[k] == obj
    check_export(game)
    check_bank(game)
    return game


def verify_spawn_geometry(game, mesh_archive):
    """Sample game-space native visual meshes, not Steam collision meshes."""
    import numpy as np
    from pugc_toolkit.mesh_library import MeshLibrary
    from pugc_toolkit.placement_geometry import projected_heights, world_vertices

    spawns = [o for o in game["objects"] if o["objectId"] == 2 and o["deviceIndex"] > 1]
    props = [o for o in game["objects"] if ground_prop(o)]
    clearances = []
    with MeshLibrary(mesh_archive) as library:
        models = {oid: library.geometry(oid) for oid in {o["objectId"] for o in props}}
        for spawn in spawns:
            x, y, z = point(spawn)
            nearby = []
            for o in props:
                mesh = models[o["objectId"]]
                vertices = world_vertices(mesh, o["spawnTransform"])
                lo, hi = vertices.min(0), vertices.max(0)
                if lo[0] <= x + 25 and hi[0] >= x - 25 and lo[1] <= y + 25 and hi[1] >= y - 25:
                    triangles = vertices[mesh.triangles]
                    nearby.append((o["objectId"], triangles, triangles.min(1), triangles.max(1)))
            for dx in (-25, 0, 25):
                for dy in (-25, 0, 25):
                    xy = np.array([x + dx, y + dy])
                    hits = []
                    for oid, triangles, lo, hi in nearby:
                        selected = triangles[np.all((lo[:, :2] <= xy) & (hi[:, :2] >= xy), axis=1)]
                        levels = projected_heights(selected, xy)
                        hits.extend((float(h), oid) for h in levels[np.isfinite(levels)])
                    floor, oid = max((h, oid) for h, oid in hits if h <= z + 50)
                    clearance = z - floor
                    assert oid in (15026, 15027), (spawn["deviceIndex"], dx, dy, oid)
                    assert 0 <= clearance <= 20, (spawn["deviceIndex"], dx, dy, clearance)
                    assert not any(z + 50 <= h < z + 200 for h, oid in hits), spawn["deviceIndex"]
                    clearances.append(clearance)
    assert len(clearances) == 72
    print(f"Spawn mesh samples: {len(clearances)}/72; native hill clearance "
          f"{min(clearances):.2f}–{max(clearances):.2f} cm; no overlying surface below +200 cm")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--toolkit", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--meshes", type=Path, help="Optional pinned native mesh ZIP for spawn checks")
    args = parser.parse_args()
    sys.path.insert(0, str(args.toolkit.resolve()))
    from pugc_toolkit.pugc_codec import decode_raw
    rules, hill = (decode_raw((ROOT / path).read_bytes()) for path in (RULES, HILL))
    game = build(rules, hill)
    if args.meshes:
        verify_spawn_geometry(game, args.meshes.resolve())
    export(game, NAME, ROOT, args.check)


if __name__ == "__main__":
    main()
