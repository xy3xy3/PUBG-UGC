"""Change only game-mode settings and device graph; input is raw game cm.

Call apply_mode() separately on the same, geometry-complete ground-rejoin base.
New settings are format-validated; the Steam UGC match is the runtime authority.
"""
from copy import deepcopy
import json
from math import isfinite


AIRBORNE_NAME = "SKY ROUND AIRBORNE"
WARMUP = (2, 1)
FALLBACK = (2, 2)


def _key(ref):
    return ref.get("objectId"), ref.get("deviceIndex")


def _ref(instance, name):
    return {
        "deviceInstanceId": {"objectId": instance[0], "deviceIndex": instance[1]},
        "eventName": name,
    }


def _settings(obj):
    fields = obj["devicePropertyData"]
    fields = json.loads(fields) if isinstance(fields, str) else fields
    if not isinstance(fields, dict):
        raise ValueError("invalid device settings")
    return fields


def _add_link(game, source, action):
    events = game["deviceEventList"]
    matches = [row for row in events if row["eventId"] == source]
    if len(matches) > 1:
        raise ValueError("ambiguous source event; refusing to duplicate dispatch")
    if matches:
        targets = matches[0]["relationEventId"]
        if action not in targets:
            targets.append(action)
    else:
        events.append({"eventId": source, "relationEventId": [action]})


def apply_mode(game, mode, *, launch_anchor_cm=None):
    """Return a detached `respawn` or `parachute` copy, not an in-place edit.

    Respawn preserves the stock 3-second ground rejoin and selected loadout
    re-grants. Parachute mode turns off post-death respawn and attaches a
    native Airborne action to the real per-player round-start fallback
    spawn, not to a generic round timer or a position-only teleport.
    """
    if mode not in {"respawn", "parachute"}:
        raise ValueError("mode must be 'respawn' or 'parachute'")
    out = deepcopy(game)
    objects = out["objects"]
    instances = {}
    for o in objects:
        key = _key(o)
        if key[1] is None or key[1] <= 0:
            continue
        if key in instances:
            raise ValueError(f"ambiguous device id: {key}")
        instances[key] = o
    planes = [o for o in objects if o.get("objectId") == 30 and o.get("userDeviceName") == AIRBORNE_NAME]
    if len(planes) > 1:
        raise ValueError("this map already has more than one generated plane")
    if mode == "respawn":
        if planes:
            raise ValueError("apply respawn to the geometry-complete pre-mode base instead")
        out["gameRuleData"].update(
            useRespawn=True, respawnPeriod=3, respawnBuffEnabled=True, respawnInvincibleDuration=3
        )
        return out

    if WARMUP not in instances or FALLBACK not in instances:
        raise ValueError("expected validated warm-up and ground fallback spawn devices (2,1) and (2,2)")
    if _settings(instances[WARMUP]).get("activationRoundPhase") != "DeviceCreation":
        raise ValueError("warm-up spawner does not use the expected original warm-up activation")
    if _settings(instances[FALLBACK]).get("activationRoundPhase") != "None":
        raise ValueError("fallback must not be active during warm-up")
    switches = []
    for row in out["deviceEventList"]:
        event = row["eventId"]
        source = _key(event["deviceInstanceId"])
        wanted = _ref(WARMUP, "DeactivateDevice")
        if source[0] != 9 or source not in instances or wanted not in row["relationEventId"]:
            continue
        setting = _settings(instances[source])
        if setting.get("sendRoundEvent", {}).get("roundEventCondition") == "RoundStart_BeforeSpawn":
            switches.append(row)
    if len(switches) != 1:
        raise ValueError("expected exactly one native round-start spawn switch")
    switch = switches[0]
    fallback_activation = _ref(FALLBACK, "ActivateDevice")
    if fallback_activation not in switch["relationEventId"]:
        raise ValueError("missing known round-start activation for the fallback spawner")
    switch["relationEventId"] = [
        action for action in switch["relationEventId"]
        if action["deviceInstanceId"]["objectId"] != 2
        or action["eventName"] != "ActivateDevice"
        or action == fallback_activation
    ]
    out["gameRuleData"].update(useRespawn=False, respawnBuffEnabled=False)

    fallback = instances[FALLBACK]["spawnTransform"]
    anchor = deepcopy(fallback["translation"]) if launch_anchor_cm is None else dict(zip("xyz", launch_anchor_cm, strict=True))
    if not all(type(anchor.get(k)) in (int, float) and isfinite(anchor[k]) for k in "xyz"):
        raise ValueError("air-route anchor must be a finite world-space position")
    # Baseline warmup selection/tag/inventory events remain untouched. The
    # fallback is needed to create an active player once, then the Airborne
    # device moves that live player; this does not wire global spawn to itself.
    cfg = {
        "targetInfo": {"targetType": "ActivatingPlayer", "teamId": 1, "squadMemberId": 1, "targetPlayerTag": ""},
        "routeType": "Device",
        "ejectMinDistancePercent": 20,
        "aircraftStartRadiusPercent": 100,
        "aircraftFlyingSpeed": 2000,
        "aircraftFlyingDistanceToTarget": 5000,
        "aircraftAltitude": 12000,
        "parachuteStartDeployAltitude": 7500,
        "parachuteAutoDeployAltitude": 7500,
        "activationRoundPhase": "DeviceCreation",
    }
    if planes:
        plane = planes[0]
        plane_id = _key(plane)
    else:
        plane_id = (30, max([idx for kind, idx in instances if kind == 30], default=0) + 1)
        plane = {}
        objects.append(plane)
    plane.update(
        objectId=plane_id[0],
        deviceIndex=plane_id[1],
        userDeviceName=AIRBORNE_NAME,
        devicePropertyData=json.dumps(cfg, ensure_ascii=False, separators=(",", ":")),
        spawnTransform={
            "translation": anchor,
            "rotation": deepcopy(fallback["rotation"]),
            "scale3D": dict.fromkeys("xyz", 1),
        },
        spawnWeight=1,
        groupId=-1,
    )
    _add_link(out, _ref(FALLBACK, "TriggerPlayerSpawnInDevice"), _ref(plane_id, "Airborne"))
    return out
