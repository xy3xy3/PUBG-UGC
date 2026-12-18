#!/usr/bin/env python3
"""Copy the original Desert Dust; transplant the 60m map's native sky lobby."""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

from build_sky_arena_updates import N60, check_bank, sky
from build_sky_templates import check_export, key
from ugc_desert_signals import apply_signals
from ugc_sky_speed import SPEED_ACTION, SPAWN_EVENT, _append_link, _ref
from weapon_transform import event_key, properties

ROOT = Path(__file__).resolve().parents[1]
NAME = "沙漠灰-空中选枪"
ROUND_START = ((9, 1), "TriggerEventOnCondition")
LEGACY_GRANTS = {(12, i) for i in (2, 4, 5, 9, 10, 11, 12)}
LEGACY = LEGACY_GRANTS | {(3, 2), (22, 1)}
DONOR_OMIT = {(1, 1), (1, 2), (3, 2), (9, 1), (9, 3), (20, 1)}


def route_map(game):
    return {event_key(r["eventId"]): list(map(event_key, r["relationEventId"]))
            for r in game["deviceEventList"]}


def build(original, donor):
    game = deepcopy(original)
    assert game["dataVersion"] == donor["dataVersion"] == 3
    assert max(o["spawnTransform"]["translation"]["x"] for o in original["objects"]) < 49900
    assert max(o["spawnTransform"]["translation"]["z"] for o in original["objects"]) < 5000
    old = route_map(original)
    assert set(old[(22, 1), "OnTrigger"]) == {(k, "ActionProvideItem") for k in LEGACY_GRANTS}
    assert old[ROUND_START] == [((1, 2), "ResetPointEvent")]
    assert old[(3, 2), "TriggerEvent"] == [((22, 1), "Trigger")]
    game["objects"] = [o for o in game["objects"] if key(o) not in LEGACY]
    game["deviceEventList"] = [
        r for r in game["deviceEventList"]
        if event_key(r["eventId"])[0] not in LEGACY and r["relationEventId"]
    ]
    spawns = [o for o in game["objects"] if o["objectId"] == 2]
    assert len(spawns) == 39
    for o in spawns:
        cfg = properties(o)
        assert cfg["activationRoundPhase"] == "DeviceCreation"
        cfg["activationRoundPhase"] = "None"
        o["devicePropertyData"] = json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))

    retained = {key(o) for o in game["objects"] if o["deviceIndex"] >= 0}
    incoming = [deepcopy(o) for o in donor["objects"] if sky(o) and key(o) not in DONOR_OMIT]
    device_ids = [key(o) for o in incoming if o["deviceIndex"] >= 0]
    occupied = retained | set(device_ids)
    mapped = {}
    for k in device_ids:
        replacement = k
        if k in retained:
            replacement = (k[0], max(i for kind, i in occupied if kind == k[0]) + 1)
            occupied.add(replacement)
        mapped[k] = replacement
    for o in incoming:
        if key(o) in mapped:
            o["deviceIndex"] = mapped[key(o)][1]
    game["objects"] += incoming

    # The donor's scoring and ground routes belong to the donor arena only.
    # Keep the complete self-contained selection/pickup/respawn lobby graph.
    for row in donor["deviceEventList"]:
        k, event = event_key(row["eventId"])
        if k not in mapped:
            continue
        for dst, action in map(event_key, row["relationEventId"]):
            assert dst in mapped, (k, dst, action)
            _append_link(game["deviceEventList"], _ref(mapped[k], event), _ref(mapped[dst], action))

    select = mapped[2, 1]
    reset = _ref(mapped[20, 3], SPEED_ACTION)
    events = game["deviceEventList"]
    standby = _ref(mapped[9, 2], "TriggerEventOnCondition")
    _append_link(events, standby, _ref(select, "ActivateDevice"))
    source = _ref(*ROUND_START)
    _append_link(events, source, _ref(select, "DeactivateDevice"))
    for o in spawns:
        _append_link(events, standby, _ref(key(o), "DeactivateDevice"))
        _append_link(events, source, _ref(key(o), "ActivateDevice"))
        _append_link(events, _ref(key(o), SPAWN_EVENT), reset)

    # Use donor's current native build marker: the graft uses its device schema.
    game["buildVersion"] = donor["buildVersion"]
    game["roundRuleData"].update(warmupTime=45, roundWarmupTime=10)
    game["creatorData"].update(name=NAME, description="保留原版地形与个人竞技规则，空中双槽选枪。")
    check_export(game)
    check_bank(dict(game, objects=[o for o in game["objects"]
                                   if o["objectId"] != 18 or sky(o)]))
    assert game["gameRuleData"] == original["gameRuleData"]
    assert game["userSelectableData"] == original["userSelectableData"]
    assert all(a == b for a, b in zip(
        (o for o in original["objects"] if o["objectId"] != 2 and key(o) not in LEGACY),
        (o for o in game["objects"] if not sky(o) and o["objectId"] != 2), strict=True))
    routes = route_map(game)
    for r, lst in old.items():
        if lst and r[0] not in LEGACY and r != ROUND_START:
            assert routes[r] == lst, r
    assert routes[ROUND_START] == old[ROUND_START] + [(select, "DeactivateDevice")] + [
        (key(o), "ActivateDevice") for o in spawns]
    assert routes[mapped[9, 2], "TriggerEventOnCondition"][-40:] == [
        (select, "ActivateDevice")] + [(key(o), "DeactivateDevice") for o in spawns]
    assert all(o["spawnTransform"] == next(
        old_obj["spawnTransform"] for old_obj in original["objects"] if key(old_obj) == key(o))
        and routes[key(o), SPAWN_EVENT] == [(mapped[20, 3], SPEED_ACTION)]
        for o in spawns)
    per_source = Counter()
    for (k, _), actions in routes.items():
        per_source[k] += len(actions)
    assert max(per_source.values()) <= 100
    assert sum(o["deviceIndex"] >= 0 for o in game["objects"]) <= 1100
    assert properties(next(o for o in game["objects"] if key(o) == mapped[20, 2]))["speedScalePercent"] == 150
    assert properties(next(o for o in game["objects"] if key(o) == mapped[20, 3]))["speedScalePercent"] == 100
    apply_signals(game, standby)
    check_export(game)
    return game


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--toolkit", type=Path, required=True)
    p.add_argument("--check", action="store_true")
    opts = p.parse_args()
    sys.path.insert(0, str(opts.toolkit.resolve()))
    from pugc_toolkit.pugc_codec import decode_raw, encode_raw
    original, donor = (decode_raw((ROOT / f"{name}.pugc").read_bytes())
                       for name in ("沙漠灰", N60))
    game = build(original, donor)
    data = encode_raw(game)
    assert decode_raw(data) == game
    receipt = {"schema": 2, "coordinate_space": "game-xyz-cm", "pugc_sha256": sha256(data).hexdigest(),
               "instances": [{"id": f"desert-{i:04d}", "objectId": o["objectId"], "zone": "near",
                              "assembly": ("Sky loadout" if sky(o) else
                                           "Respawn signals" if o["objectId"] in (10, 33)
                                           else "Original ground")}
                             for i, o in enumerate(game["objects"])], "approved_road": {}}
    for ext, payload in [(".pugc", data),
                         (".pugc.json", (json.dumps(receipt, ensure_ascii=False, indent=2)+"\n").encode())]:
        path = ROOT / (NAME + ext)
        if opts.check:
            assert path.read_bytes() == payload, path
        else:
            path.write_bytes(payload)
    print(len(game["objects"]), len(game["deviceEventList"]), receipt["pugc_sha256"])


if __name__ == "__main__":
    main()
