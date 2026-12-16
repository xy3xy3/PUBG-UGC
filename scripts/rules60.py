"""Apply the two-team match to the owner's continuous-respawn template."""
from collections import Counter
import json
import math


def _key(device):
    return device["objectId"], device["deviceIndex"]


def _check_template(game):
    devices = {_key(o): o for o in game["objects"] if o["deviceIndex"] >= 0}
    starts = [o["deviceIndex"] for o in game["objects"] if o["objectId"] == 2]
    if sorted(starts) != list(range(1, 14)):
        raise ValueError("Expected one sky start and twelve ground starts")

    def props(kind, index):
        return json.loads(devices[kind, index]["devicePropertyData"])

    def routes(kind, index):
        return [
            (_key(dst["deviceInstanceId"]), dst["eventName"])
            for row in game["deviceEventList"]
            if _key(row["eventId"]["deviceInstanceId"]) == (kind, index)
            for dst in row["relationEventId"]
        ]

    # The lobby stays shared until the stock before-spawn event switches all
    # players to the arena. Do not append an additional switch or score path.
    if (props(2, 1)["activationRoundPhase"] != "DeviceCreation"
            or props(2, 1)["applyTarget"]["targetType"] != "AllPlayers"
            or props(9, 3)["sendRoundEvent"]["roundEventCondition"] != "RoundStart_BeforeSpawn"
            or routes(9, 3) != [((2, 1), "DeactivateDevice")] + [
                ((2, i), "ActivateDevice") for i in range(2, 14)]):
        raise ValueError("Expected the continuous template's spawn switch")
    bonus = props(1, 2)
    if (not props(3, 2)["bSendOnEnemyKilled"]
            or props(3, 2)["applyTarget"]["targetType"] != "AllPlayers"
            or routes(3, 2).count(((1, 2), "ChangePointEvent")) != 1
            or bonus["point"] != 1 or bonus["applyTarget"]["targetType"] != "ActivatingParty"
            or props(9, 1)["sendRoundEvent"]["roundEventCondition"] != "RoundEnd"
            or ((1, 1), "ResetPointEvent") not in routes(9, 1)):
        raise ValueError("Expected native kill point and round reset wiring")
    return devices


def apply_rules(game, spawns):
    """Mutate a decoded map; spawns: (team, x_cm, y_cm, z_cm, yaw_deg)."""
    spots = list(spawns)
    if Counter(p[0] for p in spots) != {1: 6, 2: 6}:
        raise ValueError("Expected six ground starts per team")
    if any(len(p) != 5 or not all(math.isfinite(n) for n in p) for p in spots):
        raise ValueError("Expected finite spawn coordinates and yaw")
    if len({(p[1], p[2]) for p in spots}) != 12:
        raise ValueError("Ground starts overlap")
    devices = _check_template(game)
    game["gameRuleData"].update(
        teamSize=2, squadSize=4, teamDistributionMethod="Custom",
        teamKillDamageModifier=0, enableDBNO=False, useScoreLeaderboard=True,
        useRespawn=True, respawnPeriod=3, respawnBuffEnabled=True,
        respawnInvincibleDuration=3,
    )
    game["roundRuleData"].update(
        roundGameCount=3, goalRoundCount=2, goalScore=20, timeLimit=300,
        warmupTime=45, roundWarmupTime=10,
    )
    for i, (team, x, y, z, yaw) in enumerate(spots, 2):
        obj = devices[2, i]
        # Match the team assignment and detection settings of luv-高打低.pugc.
        cfg = json.loads(obj["devicePropertyData"])
        cfg["applyTarget"].update(targetType="SelectedParty", teamId=team)
        cfg.update(bBaseSpawner=True, enemyDetectionSize=1000, activationRoundPhase="None")
        obj["devicePropertyData"] = json.dumps(cfg, separators=(",", ":"))
        half = math.radians(yaw) / 2
        obj["spawnTransform"].update(
            translation={"x": x, "y": y, "z": z},
            rotation={"x": 0, "y": 0, "z": math.sin(half), "w": math.cos(half)},
        )
    return game
