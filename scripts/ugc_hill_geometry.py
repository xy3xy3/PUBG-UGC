"""Resize the original 50m shallow hills without distorting its cover props."""
from collections import Counter
from copy import deepcopy
from math import cos, radians, sin

CENTER = (38900, 45450)
FACTOR = 1.4
SKY_Z = 5000
TERRAIN = {15026, 15027}
WALL = 12023
# Native mesh pivots in world XYZ centimetres, seated on the stretched
# relief: six brick screens, six rocks, four blocks and four concrete screens.
COVER = (
    (12060, 35945.72, 43531.17, 1330.48, 0, (.62, 1, 1.03)),
    (15013, 37930.28, 42986.76, 1251.67, 42, (.90, .90, .95)),
    (16042, 39630, 42810, 1301.70, 27, (1.08, 1, .93)),
    (12052, 41038.65, 42805.19, 1407.70, 38, (1.10, 1, 1)),
    (15012, 41780.02, 43879.75, 1285.64, 193, (.87, .87, .98)),
    (12060, 37162.20, 44177.96, 1312.75, 120, (.61, 1, .95)),
    (16042, 38230, 44330, 1289.97, 11, (.93, 1.02, .96)),
    (15013, 40475.67, 44026.91, 1352.93, 81, (.81, .81, .94)),
    (12060, 41018.53, 45295.48, 1312.60, 69, (.55, 1, 1.04)),
    (15025, 36292.50, 45179.58, 1224.08, 20, (.79, .79, .95)),
    (12052, 37153.03, 46001.91, 1114.97, -35, (1.02, 1, .89)),
    (16042, 38780, 45850, 1236.03, 64, (.90, 1.08, .96)),
    (15012, 39795.44, 46017.21, 1304, 137, (.71, .71, .93)),
    (12060, 35866.85, 46887.23, 1289.29, 61, (.66, 1, 1.02)),
    (12052, 37904.65, 46943.76, 1202.13, 14, (1.07, 1, .95)),
    (15013, 39618.50, 47354.24, 1259.74, 102, (.83, .83, .92)),
    (16042, 41410, 46970, 1218.12, 0, (1.02, .95, .90)),
    (12060, 40679.02, 47788.25, 1327.66, 128, (.68, 1, 1.01)),
    (12052, 35910, 48137.89, 1269.04, 31, (1, 1, .91)),
    (12060, 37890.60, 48111.17, 1291.59, 0, (.52, 1, .92)),
)


def _cover(oid, x, y, z, yaw, scale):
    angle = radians(yaw) / 2
    return {
        "deviceIndex": -1, "userDeviceName": "", "objectId": oid,
        "spawnTransform": {
            "scale3D": dict(zip("xyz", scale)),
            "translation": dict(x=x, y=y, z=z),
            "rotation": dict(x=0, y=0, z=sin(angle), w=cos(angle)),
        },
    }


def expand_hill(game):
    """Mutate only the known 50m ground, keep spawn IDs/rules and sky intact."""
    objects = game["objects"]
    ground = [i for i,o in enumerate(objects)
              if o["spawnTransform"]["translation"]["z"] < SKY_Z]
    src = [objects[i] for i in ground]
    counts = Counter(o["objectId"] for o in src)
    spawns = {o["deviceIndex"] for o in src if o["objectId"] == 2}
    if (len(src) != 137 or counts[15026] != 54 or counts[15027] != 8
            or counts[WALL] != 8 or spawns != set(range(2, 14))):
        raise ValueError("Expected the native 50m shallow-hill ground layout")
    out = list(objects)
    for i in ground:
        obj = deepcopy(objects[i])
        transform = obj["spawnTransform"]
        xy = transform["translation"]
        for axis, centre in zip("xy", CENTER):
            xy[axis] = round(centre + (xy[axis] - centre) * FACTOR, 5)
        scale = transform["scale3D"]
        if obj["objectId"] in TERRAIN:
            for axis in "xy":
                scale[axis] = round(scale[axis] * FACTOR, 2)
        elif obj["objectId"] == WALL:
            # The local X sets the interior face. Round Y upward to overlap seams.
            scale.update(x=.70, y=1.35)
        out[i] = obj
    game["objects"] = out + [_cover(*row) for row in COVER]
    return {"arena_cm": (7000, 7000), "new_cover": len(COVER), "ground_spawns": len(spawns)}
