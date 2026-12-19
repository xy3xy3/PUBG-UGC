#!/usr/bin/env python3
"""Build the one-life hill game with the existing PUGC editor toolkit."""
import argparse
from copy import deepcopy
from pathlib import Path
import sys

from build_sky_arena_updates import export
from weapon_transform import device_key, event_key, event_ref, properties, set_properties

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "浅丘林地-100米-空中选枪.pugc"
OUTPUT = "浅丘林地-100米-一命小圈"
PARACHUTE = "templates/基础-空中选枪-跳伞不复活.pugc"
BLUE_DONOR = "真假躲猫猫-双木.pugc"
CENTER = {"x": 38900.0, "y": 45450.0, "z": 1600.0}
GROUND = [(2, n) for n in range(2, 14)]
SPAWN = "TriggerPlayerSpawnInDevice"
ROUND = "TriggerEventOnCondition"
TRIGGER = "TriggerEvent"
# Native UGC ratios; do not assume these are exact meter units.
# Phase 1 wait (s), warning (s), close duration (s), DPS, radius ratio.
PHASES = [(38, 7, 20, 1, .08), (10, 5, 21, 3, .66),
          (5, 4, 16, 6, .50), (0, 3, 12, 12, .15)]


def build(hills, parachute, blue):
    game = deepcopy(hills)
    assert game["buildVersion"] == parachute["buildVersion"]
    dev = {device_key(o): o for o in game["objects"] if o["deviceIndex"] >= 0}
    donor = {device_key(o): o for o in parachute["objects"] if o["deviceIndex"] >= 0}
    routes = {event_key(e["eventId"]): e for e in game["deviceEventList"]}

    def update_device(key, **changes):
        config = properties(dev[key])
        config.update(changes)
        set_properties(dev[key], config)

    def wire(key, source, *out):
        endpoint = key, source
        route = {"eventId": event_ref(key, source),
                 "relationEventId": [event_ref(*action) for action in out]}
        if endpoint in routes:
            routes[endpoint].update(route)
        else:
            game["deviceEventList"].append(route)
            routes[endpoint] = route

    def add(source_obj, kind, idx, label, *, at_center=False):
        assert (kind, idx) not in dev
        o = deepcopy(source_obj)
        o.update(objectId=kind, deviceIndex=idx, userDeviceName=label,
                 spawnWeight=1, groupId=-1)
        if at_center:
            o["spawnTransform"]["translation"] = dict(CENTER)
        game["objects"].append(o)
        dev[kind, idx] = o

    # Use the stock parachute action, keeping distinct initial launch pads.
    add(donor[30, 1], 30, 1, "ROUND AIRBORNE", at_center=True)
    for key in GROUND:
        update_device(key, enemyDetectionSize=0)
        wire(key, SPAWN, ((20, 3), "SetSpeedScale"), ((30, 1), "Airborne"))

    # Start each new round's built-in circle after players have spawned,
    # not on device creation while they are still on the loadout deck.
    blue_obj, = (o for o in blue["objects"] if o["objectId"] == 15)
    add(blue_obj, 15, 1, "SMALL CIRCLE", at_center=True)
    update_device((15, 1), blueZoneCustomOptions=[
        dict(startDelay=wait, warningDuration=warn, releaseDuration=close,
             blueZoneDamagePerSecond=dps, radiusRate=ratio, spreadBias=0, landPercent=100)
        for wait, warn, close, dps, ratio in PHASES
    ])
    add(dev[9, 3], 9, 4, "ROUND CIRCLE START")
    update_device((9, 4), sendRoundEvent={
        "roundEventCondition": "RoundStart_AfterSpawn", "delayedRoundStartEventSecond": 1})
    wire((9, 4), ROUND, ((3, 2), "ActivateDevice"), ((15, 1), "StartBlueZone"))

    # The loser never returns during this round. A single survival point
    # ends the round; kills do not grant points, refill health or restock items.
    dev[3, 2]["userDeviceName"] = "LAST SURVIVOR"
    update_device((3, 2), bSendOnEnemyKilled=False, bSendOnLastSurvival=True,
                  activationRoundPhase="None")
    wire((3, 2), TRIGGER, ((1, 2), "ChangePointEvent"))
    game["gameRuleData"].update(
        useRespawn=False, respawnBuffEnabled=False, teamSize=8, squadSize=2)
    game["roundRuleData"].update(roundGameCount=1, goalRoundCount=1,
                                 goalScore=1, timeLimit=165,
                                 warmupTime=45)
    game["creatorData"].update(name=OUTPUT, description=(
        "100 米浅丘。空中双槽选枪，跳伞入场，阵亡本回合不复活。3～8 人，"
        "可单排或双排；单局，蓝圈逐步收紧。"))

    assert all(before == after for before, after in zip(hills["objects"], game["objects"])
               if before["deviceIndex"] < 0)
    assert len(game["objects"]) == len(hills["objects"]) + 3
    assert len(game["deviceEventList"]) == len(hills["deviceEventList"]) + 1
    assert set(map(event_key, routes[(9, 3), ROUND]["relationEventId"])) == (
        {((2, 1), "DeactivateDevice")} | {(key, "ActivateDevice") for key in GROUND})
    assert all(properties(dev[key])["applyTarget"]["targetType"] == "AllPlayers"
               for key in GROUND)
    assert sum(wait + warn + close for wait, warn, close, *_ in PHASES) < 165
    return game


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--toolkit", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    sys.path.insert(0, str(args.toolkit.resolve()))
    from pugc_toolkit.pugc_codec import decode_raw
    export(build(*(decode_raw((ROOT / path).read_bytes())
                   for path in (SOURCE, PARACHUTE, BLUE_DONOR))),
           OUTPUT, ROOT, args.check)


if __name__ == "__main__":
    main()
