"""Apply a native per-player speed change to the completed two-bank sky deck.

The serialized #6 Trigger Area and #20 Player Status settings/actions follow
editor saves already in this repository. Only SetSpeedScale is dispatched;
ApplyAll would also change health, jump, gravity and other player settings.
"""

from collections import Counter
from copy import deepcopy
import json
from math import isfinite


SKY_SPAWN = (2, 1)
FLOOR = 13001  # Native 10 m floor, pivot at the -X/+Y corner.
AREA = 6
STATUS = 20
TILE_CM = 1000
NAMES = ("SKY Speed Area", "SKY Speed Boost", "Ground Speed Reset")
SPAWN_EVENT = "TriggerPlayerSpawnInDevice"
SPEED_ACTION = "SetSpeedScale"


def _key(obj):
    return obj["objectId"], obj["deviceIndex"]


def _point(obj):
    return tuple(obj["spawnTransform"]["translation"][axis] for axis in "xyz")


def _ref(key, event):
    return {"deviceInstanceId": {"objectId": key[0], "deviceIndex": key[1]}, "eventName": event}


def _evt(endpoint):
    return _key(endpoint["deviceInstanceId"]), endpoint["eventName"]


def _single(records, what):
    records = list(records)
    if len(records) != 1:
        raise ValueError(f"expected one {what}, got {len(records)}")
    return records[0]


def _device(key, name, point, properties):
    return {
        "objectId": key[0], "deviceIndex": key[1], "userDeviceName": name,
        "devicePropertyData": json.dumps(properties, ensure_ascii=False, separators=(",", ":")),
        "spawnTransform": {
            "translation": dict(zip("xyz", point, strict=True)),
            "rotation": dict(x=0, y=0, z=0, w=1),
            "scale3D": dict.fromkeys("xyz", 1),
        },
        "spawnWeight": 1, "groupId": -1,
    }


def _sky_deck(objects, select):
    """Recover the actual contiguous 80 x 40 m world-space floor."""
    tiles = [
        obj for obj in objects if _key(obj) == (FLOOR, -1) and
        abs(_point(obj)[2] - _point(select)[2]) < 45
    ]
    if len(tiles) != 32:
        raise ValueError("speed area requires the finished 32-tile sky deck")
    if any(obj["spawnTransform"]["rotation"] != dict(x=0, y=0, z=0, w=1)
           or obj["spawnTransform"]["scale3D"] != dict.fromkeys("xyz", 1)
           for obj in tiles):
        raise ValueError("expected unrotated, unit-scale sky tiles")
    points = [_point(obj) for obj in tiles]
    if not all(isfinite(v) for p in points for v in p):
        raise ValueError("non-finite sky floor position")
    x0, y_pivot, z0 = map(min, zip(*points, strict=True))
    if set(points) != {(x0 + i*TILE_CM, y_pivot + j*TILE_CM, z0)
                       for i in range(8) for j in range(4)}:
        raise ValueError("sky tiles do not form one contiguous native grid")
    # Floor top is 20 cm above its pivot. A shallow box covers players' bodies
    # and normal jumps on the deck, but ends well above the ground arena.
    lows = (x0, y_pivot - TILE_CM, z0 - 30)
    highs = (x0 + 8*TILE_CM, y_pivot + 3*TILE_CM, z0 + 400)
    return lows, highs


def _append_link(routes, source, dest):
    match = [row for row in routes if row["eventId"] == source]
    if len(match) > 1:
        raise ValueError("duplicate native source route")
    if not match:
        routes.append({"eventId": source, "relationEventId": [dest]})
    elif dest not in match[0]["relationEventId"]:
        match[0]["relationEventId"].append(dest)


def apply_sky_speed(game, *, speed_percent=150):
    """Mutate a clean, finished two-bank arena after its spawn layout is final."""
    if type(speed_percent) is not int or not 100 < speed_percent <= 200:
        raise ValueError("sky speed ratio must be an integer from 101 to 200")
    objects = game["objects"]
    if any(o.get("userDeviceName") in NAMES for o in objects):
        raise ValueError("speed devices already exist; rebuild from the clean deck")
    native = [o for o in objects if o["deviceIndex"] >= 0]
    devices = {_key(o): o for o in native}
    if len(native) != len(devices):
        raise ValueError("duplicate native device key")
    select = devices.get(SKY_SPAWN)
    if not select or select["userDeviceName"].strip().upper() != "SELECT" or \
            json.loads(select["devicePropertyData"]).get("activationRoundPhase") != "DeviceCreation":
        raise ValueError("expected native warmup SELECT spawn")
    lo, hi = _sky_deck(objects, select)

    def contains(point):
        return all(a <= x <= b for a, x, b in zip(lo, point, hi, strict=True))

    selectors = [o for o in native if o["objectId"] == 18 and
                 o["userDeviceName"].startswith(("1号位 ", "2号位 "))]
    if len(selectors) != 38 or not all(contains(_point(o)) for o in [select, *selectors]):
        raise ValueError("sky speed volume does not cover warm-up spawn and both banks")

    routes = deepcopy(game["deviceEventList"])
    switch = _single(
        (row for row in routes if _evt(row["eventId"])[0][0] == 9 and
         _ref(SKY_SPAWN, "DeactivateDevice") in row["relationEventId"] and
         json.loads(devices[_evt(row["eventId"])[0]]["devicePropertyData"])
             .get("sendRoundEvent", {}).get("roundEventCondition") == "RoundStart_BeforeSpawn"),
        "native round-start spawn switch",
    )
    ground_ids = sorted(
        key for key, action in map(_evt, switch["relationEventId"])
        if key[0] == 2 and key != SKY_SPAWN and action == "ActivateDevice"
    )
    all_ground_spawners = sorted(key for key in devices if key[0] == 2 and key != SKY_SPAWN)
    if (not ground_ids or ground_ids != all_ground_spawners or
            any(_point(devices[key])[2] >= lo[2] for key in ground_ids)):
        raise ValueError("round-start does not activate exactly the ground-level spawners")

    # Copy the native HEALTH schema, but preserve that device's original role.
    template = _single((o for o in native if o["objectId"] == STATUS and
                        o["userDeviceName"].strip().upper() == "HEALTH"), "native HEALTH device")
    stock = json.loads(template["devicePropertyData"])
    if stock.get("targetInfo", {}).get("targetType") != "ActivatingPlayer" or \
            stock.get("speedScalePercent") != 100 or stock.get("activationRoundPhase") != "DeviceCreation":
        raise ValueError("unexpected native HEALTH status schema")

    area_key = (AREA, 1 + max((i for kind, i in devices if kind == AREA), default=0))
    boost_key = (STATUS, 1 + max(i for kind, i in devices if kind == STATUS))
    reset_key = (STATUS, boost_key[1] + 1)
    all_players = dict(stock["targetInfo"], targetType="AllPlayers")
    center = tuple((a+b)/2 for a, b in zip(lo, hi, strict=True))
    extent = tuple((b-a)/2 for a, b in zip(lo, hi, strict=True))
    area_properties = {
        "applyTarget": all_players, "checkInterval": 0.10000000149011612,
        "triggerType": "Both", "visualizeColor": "None", "volumeShape": "Box",
        "boxExtent": dict(zip("xyz", extent, strict=True)), "cubeExtent": 50, "sphereRadius": 50,
        "activationRoundPhase": "DeviceCreation",
    }
    # Place the non-physical status helpers near the long back edge so the
    # match area and interaction rows stay unchanged.
    spot = (center[0] - 150, hi[1] - 350, lo[2] + 60)
    new = [
        _device(area_key, NAMES[0], center, area_properties),
        _device(boost_key, NAMES[1], spot, dict(stock, speedScalePercent=speed_percent)),
        _device(reset_key, NAMES[2], (spot[0] + 300, spot[1], spot[2]), dict(stock)),
    ]
    boost, reset = _ref(boost_key, SPEED_ACTION), _ref(reset_key, SPEED_ACTION)
    # Initial spawn can already be inside the zone. Also restore explicitly at
    # every ground spawn in case the transition destroys the old actor before
    # the region receives a normal OnExitEvent.
    _append_link(routes, _ref(SKY_SPAWN, SPAWN_EVENT), boost)
    _append_link(routes, _ref(area_key, "OnEnterEvent"), boost)
    _append_link(routes, _ref(area_key, "OnExitEvent"), reset)
    for key in ground_ids:
        _append_link(routes, _ref(key, SPAWN_EVENT), reset)
    counts = Counter()
    for row in routes:
        counts[_evt(row["eventId"])[0]] += len(row["relationEventId"])
    if len(devices) + len(new) > 1100 or max(counts.values()) > 100:
        raise ValueError("speed patch would exceed native device/action limits")
    game["objects"] = objects + new
    game["deviceEventList"] = routes
    return {
        "sky_speed_percent": speed_percent, "ground_speed_percent": 100,
        "area_min_cm": lo, "area_max_cm": hi, "ground_spawns": len(ground_ids),
        "device_keys": [area_key, boost_key, reset_key],
    }
