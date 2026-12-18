"""Offline regression checks for the generated Steam UGC saves."""
import json
import sys
from pathlib import Path

from build_sky_arena_updates import (
    DONOR, H50, H70, H100, HILL_TEAM_SLOTS, N60, ROOT, check_bank, check_export, sky, source,
)


def validate_outputs(out):
    from pugc_toolkit.pugc_codec import decode_raw

    donor = source(DONOR)
    old50 = source(H50 + ".pugc")
    old100 = source(H100 + ".pugc")
    originals = {N60: donor, H70: old50, H100: old100}
    baseline_lobby = [o for o in donor["objects"] if sky(o)]
    for name, previous in originals.items():
        game = decode_raw((out / (name + ".pugc")).read_bytes())
        check_export(game)
        check_bank(game)
        for field in ("roundRuleData", "characterRuleData", "gameRuleData", "userSelectableData"):
            expected = previous[field].copy()
            if field == "gameRuleData" and name != N60:
                expected.update(teamSize=HILL_TEAM_SLOTS, respawnInvincibleDuration=4)
            assert game[field] == expected, (name, field)
        assert [o for o in game["objects"] if sky(o)][:len(baseline_lobby)] == baseline_lobby
        ground = [o for o in game["objects"] if not sky(o)]
        prior_ground = [o for o in previous["objects"] if not sky(o)]
        if name != H70:
            assert ground == prior_ground, (name, "ground geometry or spawner changed")
        else:
            assert len(ground) > len(prior_ground)
            assert len([o for o in ground if o["objectId"] == 2]) == 12
        if name != N60:
            shared = [json.loads(o["devicePropertyData"]) for o in ground if o["objectId"] == 2]
            assert len(shared) == 12 and all(
                x["applyTarget"]["targetType"] == "AllPlayers" and x["bBaseSpawner"]
                and x["enemyDetectionSize"] == 1500 and x["activationRoundPhase"] == "None"
                for x in shared
            )
        objs = {(o["objectId"], o["deviceIndex"]): o for o in game["objects"]}
        by_source = {}
        for row in game["deviceEventList"]:
            ep = row["eventId"]
            d = ep["deviceInstanceId"]
            by_source[(d["objectId"], d["deviceIndex"], ep["eventName"])] = row["relationEventId"]

        def speeds(actions):
            return [
                json.loads(objs[d["objectId"], d["deviceIndex"]]["devicePropertyData"])
                for a in actions if a["eventName"] == "SetSpeedScale"
                for d in [a["deviceInstanceId"]]
            ]

        for original_route in donor["deviceEventList"]:
            d=original_route["eventId"]["deviceInstanceId"]
            key=(d["objectId"],d["deviceIndex"],original_route["eventId"]["eventName"])
            assert by_source[key] == original_route["relationEventId"]
        area, = [o for o in game["objects"] if o["userDeviceName"] == "SKY Speed Area"]
        box=json.loads(area["devicePropertyData"])
        xyz=area["spawnTransform"]["translation"]
        assert box["volumeShape"] == "Box" and box["triggerType"] == "Both"
        limits=[(xyz[k]-box["boxExtent"][k],xyz[k]+box["boxExtent"][k]) for k in "xyz"]
        assert limits[:2] == [(49900,57900),(43450,47450)]
        assert max(o["spawnTransform"]["translation"]["z"] for o in ground if o["objectId"] == 2) < limits[2][0]
        for i in range(1,14):
            values = speeds(by_source[(2,i,"TriggerPlayerSpawnInDevice")])
            assert len(values) == 1 and values[0]["speedScalePercent"] == (150 if i==1 else 100)
            assert values[0]["targetInfo"]["targetType"] == "ActivatingPlayer"
        for event, expected in (("OnEnterEvent",150),("OnExitEvent",100)):
            values = [s for k,t in by_source.items() if k[0] == 6 and k[2] == event for s in speeds(t)]
            assert len(values)==1 and values[0]["speedScalePercent"] == expected
            assert values[0]["targetInfo"]["targetType"] == "ActivatingPlayer"
        print(f"{name}: expected rules, lobby, complete payloads, 12 ground reset routes, entry/exit passed")


if __name__ == "__main__":
    sys.path.insert(0, sys.argv[1])
    validate_outputs(Path(sys.argv[2]) if len(sys.argv)>2 else ROOT)
