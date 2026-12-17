"""Original twin-slope courtyard layout for the continuous sky-lobby template.

All units are centimetres, game XYZ, Z-up. Only native UGC object IDs and
transforms are emitted; the editor mesh library is NOT a runtime dependency.
"""
from collections import Counter
import math

CX, CY, GROUND = 38900, 45450, 1075.59375
HALF = 3000
FLOOR, WALL = 13001, 12023


def _prop(oid, x, y, dz=0, yaw=0, scale=(1, 1, 1), pitch=0):
    # Qz(yaw) * Qy(-pitch): positive pitch climbs along the local +X axis.
    a, b = math.radians(yaw) / 2, math.radians(pitch) / 2
    sa, ca, sb, cb = math.sin(a), math.cos(a), math.sin(b), math.cos(b)
    return dict(deviceIndex=-1, userDeviceName='', objectId=oid, spawnTransform={
        'scale3D': dict(zip('xyz', scale)),
        'translation': dict(x=CX+x, y=CY+y, z=GROUND+dz),
        'rotation': dict(x=sa*sb, y=-ca*sb, z=sa*cb, w=ca*cb),
    })


def _mid_cover():
    """Two walk-through arcades and two open-front shelters, rotated as pairs."""
    for sign in (1, -1):
        yaw = 0 if sign == 1 else 180
        # No floor: the original continuous incline runs right through the
        # arcade. Opposite L-shaped brick returns offset the two entrances,
        # leaving >2.3 m at each end and the other half of the ramp open.
        for x, y, angle, length in (
            (-1320, 455, -90, .49), (-1110, 463, 180, .40),
            (-800, -55, 90, .49), (-1010, -63, 0, .40),
        ):
            yield _prop(12060, sign*x, sign*y, 249, yaw+angle, (length, 1, 1))
        # Posts sit just inside the slope at two different elevations. All
        # four corners meet the flat canopy, 2.64 m clear at the uphill lip.
        for x, y, base, height in ((-1300, -50, 33, 1.23), (-820, 450, 129, .92)):
            yield _prop(12088, sign*x, sign*y, base, yaw, (.90, .90, height))
        yield _prop(FLOOR, -1350*sign, 490*sign, 410, yaw, (.58, .58, .70))

        # The shelter has an off-centre pivot and opens toward local +Y.
        # Face downhill on the opposite shoulder, clear of the arch itself.
        yield _prop(16131, -412*sign, -390*sign, 200, yaw+90, (1, .85, 1))


def _court():
    # #13001 origin is the bottom-left (min X, max Y, min Z) corner.
    for x in range(-HALF, HALF, 1000):
        for y in range(-HALF+1000, HALF+1, 1000):
            yield _prop(FLOOR, x, y, -20)

    # Native #12023 inner face is -366.29 cm from its pivot. Half thickness
    # outside the pad; its 1.01x length gives ~20cm overlap at the joins.
    for yaw, dx, dy in [(0, 1, 0), (90, 0, 1), (180, -1, 0), (270, 0, -1)]:
        for start in (-3019, -18):
            r = HALF + 366.29 * .5
            yield _prop(WALL, dx*r-dy*start, dy*r+dx*start, 722, yaw, (.5, 1.01, .8))

    # Solid pad, central arch, two solid opposing slopes. To align the true
    # top edges, compensate for the tilted slab's thickness at its pivot.
    yield _prop(FLOOR, -500, 500, 0, scale=(1, 1, 10))
    yield _prop(12082, 0, -420, 193, 90, (.70, .82, .42))
    rise, length = 200, 1020
    run = math.sqrt(length**2 - rise**2)
    pitch = math.degrees(math.asin(rise / length))
    thickness = 204.2
    for sign in (1, -1):
        yaw = 0 if sign == 1 else 180
        yield _prop(FLOOR, sign*(-500-run+thickness*rise/length), sign*500,
                    -thickness*run/length, yaw, (1.02, 1, 10.21), pitch)
        # Entrances face open lanes. Keep the original 1:1 house scale and
        # seat their actual floor surfaces at +5 cm (#10516 and #10257).
        for oid, x, y, z, angle in [
            (10516, -1550, 1340, -55, 0),  # storehouse + yard
            (10257, -1680, -1440, -45, 0), # hut
            (10054, -580, -2250, 0, 0),    # long open shed
            (10053, -440, -1250, 0, 90),   # small shed
        ]:
            yield _prop(oid, sign*x, sign*y, z, angle+yaw)
        # Leave two 5.5m exits through three offset brick screens per side.
        for row in (-1400, 0, 1400):
            yield _prop(12060, -2272*sign, sign*(row-423), 0, yaw+90, (1.70, 1, 1.51))
        # Rock gardens, pairs of poplars and end-court partitions.
        for oid, x, y, z, angle, size in [
            (15006, -2170, -2440, 0, 41, (.72,.72,.62)),
            (15006, -2180, 2470, 0, 18, (.68,.68,.54)),
            (15011, -1870, 325, 0, 38, (1.05,.86,1.12)),
            (15013, -1660, 2360, -22, 28, (1.03,1.04,.99)),
            (15026, -1490, -2350, -12, 25, (.72,.72,.65)),
            (12052, -132, -1630, 0, 90, (1.42,1,.87)),
            (16035, -1370, -780, 0, 7, (.81,.68,1)),
        ]:
            yield _prop(oid, sign*x, sign*y, z, angle+yaw, size)

    yield from _mid_cover()


def apply_arena(game):
    """Replace only the original 40m ground props; return team spawn tuples."""
    old, keep = [], []
    for obj in game['objects']:
        if obj['deviceIndex'] == -1 and obj['spawnTransform']['translation']['z'] < 3000:
            old.append(obj)
        else:
            keep.append(obj)
    if Counter(o['objectId'] for o in old) != {FLOOR:16, WALL:8}:
        raise ValueError("Expected the unmodified continuous template's 40m pad")
    game['objects'] = keep + list(_court())
    return [(team, CX-2670*sign, CY+y*sign, GROUND+9, yaw)
            for team, sign, yaw in ((1, 1, 0), (2, -1, 180))
            for y in (-1620,-1180,-220,220,1180,1620)]
