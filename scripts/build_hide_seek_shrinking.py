#!/usr/bin/env python3
"""Build an eight-minute variant of the original true/false hide-and-seek map."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

from build_sky_templates import check_export
from weapon_transform import device_key, event_key, event_ref, properties, set_properties

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "真假躲猫猫-双木.pugc"
OUTPUT = "真假躲猫猫-8分钟缩圈版"
ROUND_TIME = 480
HIDE_SECONDS = 60
FINAL_SECONDS = 180
FINAL_START = ROUND_TIME - FINAL_SECONDS
ROUND_START = ((9, 1), "TriggerEventOnCondition")
HIDE_END = ((10, 4), "TriggerTime")
FINAL_END = ((10, 6), "TriggerTime")
CIRCLE_ACTION = ((15, 1), "StartBlueZone")
# Native phase geometry from the source (radiusRate, spreadBias, landPercent)
# is retained: those settings are ratios, not calibrated distances in metres.
# New per-stage timing: wait, warning, release, damage/second.
PHASES = [(0, 10, 65, 1), (15, 8, 65, 1),
          (15, 8, 55, 2), (10, 8, 55, 3),
          (20, 8, 60, 5)]


def build(source):
    check_export(source)
    game = deepcopy(source)
    devices = {device_key(o): o for o in game["objects"] if o["deviceIndex"] >= 0}
    routes = {event_key(e["eventId"]): e for e in game["deviceEventList"]}
    circle = properties(devices[15, 1])
    assert len(circle["blueZoneCustomOptions"]) == len(PHASES) == 5
    assert circle["blueZoneShape"] == "Circle"
    assert tuple(map(event_key, routes[FINAL_END]["relationEventId"])) == (
        ((12, 10), "ActionProvideItem"),)
    assert ((5, 7), "DeactivateDevice") in map(event_key, routes[HIDE_END]["relationEventId"])
    assert [key for key, r in routes.items() if CIRCLE_ACTION in
            map(event_key, r["relationEventId"])] == [ROUND_START]

    # Start the circle only when the native 60-second hide timer ends and
    # the cat-area barrier opens. This preserves a full safe hiding interval.
    old = routes[ROUND_START]["relationEventId"]
    routes[ROUND_START]["relationEventId"] = [
        x for x in old if event_key(x) != CIRCLE_ACTION
    ]
    routes[HIDE_END]["relationEventId"].append(event_ref(*CIRCLE_ACTION))
    assert properties(devices[10, 4])["intervalSecond"] == HIDE_SECONDS
    for phase, (wait, warn, close, dps) in zip(circle["blueZoneCustomOptions"], PHASES):
        phase.update(startDelay=wait, warningDuration=warn,
                     releaseDuration=close, blueZoneDamagePerSecond=dps)
    set_properties(devices[15, 1], circle)

    # Preserve the original final three-minute all-player showdown, and
    # synchronize its existing item-delivery timer to the shorter round.
    final_timer = properties(devices[10, 6])
    assert final_timer["intervalSecond"] == 720
    final_timer["intervalSecond"] = FINAL_START
    set_properties(devices[10, 6], final_timer)
    game["roundRuleData"]["timeLimit"] = ROUND_TIME
    # Retain the source's account/creator metadata, hide-and-seek roles,
    # dummy and item mechanisms, and creator credit.
    game["creatorData"].update(
        name=OUTPUT,
        description=("8分钟缩圈版（原图：双木先生 / dy_ShuangMu；agougame.com）\r\n"
                     "队伍1-5老鼠，10队猫；建议3-8人，按原图规则手动组队。"
                     "单局8分钟不复活。前60秒躲藏，倒计时到时开放猫区并启动五段蓝圈；"
                     "约5分钟时按原图发放乱斗装备，最后3分钟大乱斗。"
                     "原图场景、假人和道具保留。原作者：@双木先生PUBG，"
                     "更多地图见 agougame.com。"))
    check_export(game)

    # The only changes to original objects are the two timer/zone configs.
    assert len(game["objects"]) == len(source["objects"])
    assert all(before == after for before, after in zip(source["objects"], game["objects"])
               if device_key(before) not in {(10, 6), (15, 1)})
    assert all(before["spawnTransform"] == after["spawnTransform"]
               for before, after in zip(source["objects"], game["objects"]))
    assert source["gameRuleData"] == game["gameRuleData"]
    assert not game["gameRuleData"]["useRespawn"]
    assert len(game["deviceEventList"]) == len(source["deviceEventList"])
    assert sum(wait + warn + close for wait, warn, close, _ in PHASES) + HIDE_SECONDS + 1 < ROUND_TIME
    assert FINAL_START + FINAL_SECONDS == ROUND_TIME
    return game


def export(game, output_dir, check):
    from pugc_toolkit.pugc_codec import decode_raw, encode_raw
    data = encode_raw(game)
    assert decode_raw(data) == game
    path = output_dir / (OUTPUT + ".pugc")
    receipt = {
        "schema": 2,
        "coordinate_space": "game-xyz-cm",
        "pugc_sha256": sha256(data).hexdigest(),
        "instances": [
            {"id": f"hide-seek-{i:04d}", "objectId": o["objectId"], "zone": "near",
             "assembly": ("Playzone" if o["objectId"] == 15 else
                          "Cat/Hider spawn" if o["objectId"] == 2 else
                          "Original devices" if o["deviceIndex"] >= 0 else
                          "Original arena")}
            for i, o in enumerate(game["objects"])
        ],
        "approved_road": {},
    }
    files = [(path, data), (path.with_suffix(".pugc.json"),
             (json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode())]
    for file, value in files:
        if check:
            assert file.read_bytes() == value, f"{file} differs"
        else:
            file.write_bytes(value)
    print(f"{OUTPUT}: {len(game['objects'])} objects, "
          f"{len(game['deviceEventList'])} routes, {receipt['pugc_sha256']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--toolkit", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    sys.path.insert(0, str(args.toolkit.resolve()))
    from pugc_toolkit.pugc_codec import decode_raw
    export(build(decode_raw((ROOT / SOURCE).read_bytes())), ROOT, args.check)


if __name__ == "__main__":
    main()
